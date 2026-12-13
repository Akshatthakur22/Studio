from pathlib import Path
from typing import Any

from pipeline.common import probe_duration, read_segments, run_command, run_ffmpeg
from pipeline.context import StageContext
from pipeline.paths import (
    stems,
    tts,
    translated_text_key,
    translated_transcript,
    transcript,
)


def inputs(context: StageContext) -> list[Path]:
    return [
        translated_transcript(context.workspace, context.target_language),
        stems(context.workspace, "vocals_clean.wav"),
        transcript(context.workspace, "transcript_en.json"),
    ]


def outputs(context: StageContext) -> list[Path]:
    transcript_path, _, _ = inputs(context)
    segments = read_segments(
        transcript_path, text_key=translated_text_key(context.target_language)
    )
    return [
        tts(context.workspace, "ref_voice.wav"),
        tts(context.workspace, "ref_text.txt"),
        *[
            tts(context.workspace, f"seg_{index:04d}.wav")
            for index in range(1, len(segments) + 1)
        ],
    ]


def parameters(context: StageContext) -> dict[str, object]:
    settings = dict(context.config.get("tts", {}))
    settings["target_language"] = context.target_language
    return settings


def _reference_window(
    segments: list[dict[str, Any]], audio_duration: float, minimum: float, maximum: float
) -> tuple[float, float, str]:
    clip_duration = min(maximum, audio_duration)
    if clip_duration < minimum:
        raise ValueError(
            f"Clean vocals are only {audio_duration:.2f}s; at least {minimum:.2f}s "
            "are required for a voice reference."
        )

    last_start = audio_duration - minimum
    candidates = {0.0}
    candidates.update(
        float(item["start"])
        for item in segments
        if 0 <= float(item["start"]) <= last_start
    )
    best: tuple[float, float, float] | None = None
    for start in sorted(candidates):
        end = min(start + clip_duration, audio_duration)
        coverage = sum(
            max(0.0, min(end, item["end"]) - max(start, item["start"]))
            for item in segments
        )
        if best is None or coverage > best[2]:
            best = (start, end, coverage)

    if best is None or best[2] <= 0:
        raise ValueError("Could not select a voice reference from the transcript.")
    start, end, _ = best
    reference_text = " ".join(
        str(item["text"])
        for item in segments
        if item["start"] < end and item["end"] > start
    ).strip()
    if not reference_text:
        raise ValueError("The selected voice reference has no matching transcript text.")
    return start, end, reference_text


def run(context: StageContext) -> None:
    translated_path, vocals_path, source_transcript_path = inputs(context)
    target_text_key = translated_text_key(context.target_language)
    segments = read_segments(translated_path, text_key=target_text_key)
    source_segments = read_segments(source_transcript_path)
    outputs_for_stage = outputs(context)
    reference_audio, reference_text_path = outputs_for_stage[:2]
    reference_audio.parent.mkdir(parents=True, exist_ok=True)
    settings: dict[str, Any] = context.config.get("tts", {})
    minimum = float(settings.get("reference_min_seconds", 5))
    maximum = float(settings.get("reference_max_seconds", 10))
    if minimum <= 0 or maximum < minimum:
        raise ValueError("tts.reference_min_seconds/max_seconds are invalid")

    audio_duration = probe_duration(vocals_path, context.config)
    start, end, reference_text = _reference_window(
        source_segments, audio_duration, minimum, maximum
    )
    run_ffmpeg(
        context.config,
        [
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{end - start:.3f}",
            "-i",
            str(vocals_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "pcm_s16le",
            str(reference_audio),
        ],
    )
    reference_text_path.write_text(reference_text + "\n", encoding="utf-8")

    command = settings.get("command", [])
    for index, segment in enumerate(segments, start=1):
        output = tts(context.workspace, f"seg_{index:04d}.wav")
        run_command(
            command,
            {
                "text": segment[target_text_key],
                "target_language": context.target_language,
                "reference_audio": reference_audio,
                "reference_text": reference_text,
                "output": output,
            },
        )
        if not output.is_file():
            raise FileNotFoundError(f"TTS adapter did not create its output: {output}")
