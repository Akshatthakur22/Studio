import math
from pathlib import Path
from typing import Any

from pipeline.common import (
    probe_duration,
    read_segments,
    run_ffmpeg,
    write_json,
)
from pipeline.context import StageContext
from pipeline.paths import (
    audio_mix,
    extracted,
    stems,
    tts,
    translated_text_key,
    translated_transcript,
)


def inputs(context: StageContext) -> list[Path]:
    translated_path = translated_transcript(context.workspace, context.target_language)
    segments = read_segments(
        translated_path, text_key=translated_text_key(context.target_language)
    )
    segment_paths = [
        tts(context.workspace, f"seg_{index:04d}.wav")
        for index in range(1, len(segments) + 1)
    ]
    return [
        translated_path,
        stems(context.workspace, "background_music_sfx.wav"),
        extracted(context.workspace, "video_silent.mp4"),
        *segment_paths,
    ]


def outputs(context: StageContext) -> list[Path]:
    return [
        audio_mix(context.workspace, "dubbed_vocals_only.wav"),
        audio_mix(context.workspace, "dubbed_full_mix.wav"),
        audio_mix(
            context.workspace, f"subtitles_{context.target_language}.srt"
        ),
        audio_mix(
            context.workspace, f"dubbed_audio_only_{context.target_language}.mp4"
        ),
    ]


def parameters(context: StageContext) -> dict[str, object]:
    return context.config.get("audio_mix", {})


def plan_segment_timing(
    segments: list[dict[str, Any]],
    generated_durations: list[float],
    track_duration: float,
    minimum_speed: float,
    maximum_speed: float,
) -> list[dict[str, float]]:
    if len(segments) != len(generated_durations):
        raise ValueError("Each translated segment must have one generated audio file")
    if not 0 < minimum_speed <= maximum_speed:
        raise ValueError("Audio tempo limits must satisfy 0 < min_atempo <= max_atempo")

    plan: list[dict[str, float]] = []
    for index, (segment, generated_duration) in enumerate(
        zip(segments, generated_durations)
    ):
        start = float(segment["start"])
        next_start = (
            float(segments[index + 1]["start"])
            if index + 1 < len(segments)
            else track_duration
        )
        end = min(
            start + float(segment["duration"]),
            next_start,
            track_duration,
        )
        slot = end - start
        if slot <= 0 or not math.isfinite(generated_duration) or generated_duration <= 0:
            raise ValueError(f"Segment {segment['id']} has an invalid timeline slot or WAV")

        speed = min(max(generated_duration / slot, minimum_speed), maximum_speed)
        adjusted_duration = generated_duration / speed
        if adjusted_duration > slot + 0.02:
            raise ValueError(
                f"Generated segment {segment['id']} needs {adjusted_duration:.2f}s "
                f"after the {minimum_speed:.2f}-{maximum_speed:.2f}x tempo limit, "
                f"but only {slot:.2f}s are available. Shorten its translation or "
                "increase the allowed speed range."
            )
        plan.append(
            {
                "start": start,
                "slot": slot,
                "speed": speed,
                "adjusted_duration": adjusted_duration,
            }
        )
    return plan


def _format_srt_time(seconds: float) -> str:
    milliseconds = round(seconds * 1000)
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, milliseconds = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{whole_seconds:02},{milliseconds:03}"


def _write_srt(
    path: Path, segments: list[dict[str, Any]], text_key: str
) -> None:
    lines: list[str] = []
    for index, segment in enumerate(segments, start=1):
        lines.extend(
            [
                str(index),
                f"{_format_srt_time(segment['start'])} --> "
                f"{_format_srt_time(segment['end'])}",
                str(segment[text_key]),
                "",
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def run(context: StageContext) -> None:
    translated_path = translated_transcript(context.workspace, context.target_language)
    target_text_key = translated_text_key(context.target_language)
    segments = read_segments(translated_path, text_key=target_text_key)
    background = stems(context.workspace, "background_music_sfx.wav")
    silent_video = extracted(context.workspace, "video_silent.mp4")
    vocals_output, full_mix_output, subtitles_output, mux_output = outputs(context)
    for output in (vocals_output, full_mix_output, subtitles_output, mux_output):
        output.parent.mkdir(parents=True, exist_ok=True)

    track_duration = probe_duration(silent_video, context.config)
    generated_paths = [
        tts(context.workspace, f"seg_{index:04d}.wav")
        for index in range(1, len(segments) + 1)
    ]
    generated_durations = [
        probe_duration(path, context.config) for path in generated_paths
    ]
    settings: dict[str, Any] = context.config.get("audio_mix", {})
    minimum_speed = float(settings.get("min_atempo", 0.85))
    maximum_speed = float(settings.get("max_atempo", 1.15))
    plan = plan_segment_timing(
        segments, generated_durations, track_duration, minimum_speed, maximum_speed
    )
    write_json(audio_mix(context.workspace, "timing_plan.json"), plan)

    filter_parts = [
        f"[0:a]atrim=duration={track_duration:.6f},asetpts=PTS-STARTPTS[base]"
    ]
    mix_inputs = ["[base]"]
    for index, (path, timing) in enumerate(zip(generated_paths, plan), start=1):
        delay_ms = round(timing["start"] * 1000)
        label = f"seg{index}"
        filter_parts.append(
            f"[{index}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"atempo={timing['speed']:.6f},atrim=duration={timing['slot']:.6f},"
            f"asetpts=PTS-STARTPTS,adelay={delay_ms}|{delay_ms}[{label}]"
        )
        mix_inputs.append(f"[{label}]")
    filter_parts.append(
        f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:"
        f"dropout_transition=0:normalize=0,atrim=duration={track_duration:.6f}[out]"
    )
    run_ffmpeg(
        context.config,
        [
            "-f",
            "lavfi",
            "-t",
            f"{track_duration:.6f}",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            *[argument for path in generated_paths for argument in ("-i", str(path))],
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[out]",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(vocals_output),
        ],
    )

    duck_filter = (
        f"[0:a]aresample=44100,aformat=channel_layouts=stereo,apad,"
        f"atrim=duration={track_duration:.6f}[bg];"
        f"[1:a]aresample=44100,aformat=channel_layouts=stereo,"
        f"atrim=duration={track_duration:.6f}[voice];"
        f"[bg][voice]sidechaincompress="
        f"threshold={float(settings.get('duck_threshold', 0.02)):.6f}:"
        f"ratio={float(settings.get('duck_ratio', 4)):.3f}:"
        f"attack={float(settings.get('duck_attack_ms', 15)):.3f}:"
        f"release={float(settings.get('duck_release_ms', 250)):.3f}[ducked];"
        f"[ducked][voice]amix=inputs=2:duration=first:dropout_transition=0:"
        f"normalize=0,atrim=duration={track_duration:.6f}[out]"
    )
    run_ffmpeg(
        context.config,
        [
            "-i",
            str(background),
            "-i",
            str(vocals_output),
            "-filter_complex",
            duck_filter,
            "-map",
            "[out]",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(full_mix_output),
        ],
    )

    _write_srt(subtitles_output, segments, target_text_key)
    run_ffmpeg(
        context.config,
        [
            "-i",
            str(silent_video),
            "-i",
            str(full_mix_output),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-t",
            f"{track_duration:.6f}",
            "-movflags",
            "+faststart",
            str(mux_output),
        ],
    )
