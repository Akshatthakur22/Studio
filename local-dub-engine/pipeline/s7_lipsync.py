from pathlib import Path
from typing import Any

from pipeline.common import run_command, run_ffmpeg
from pipeline.context import StageContext
from pipeline.paths import audio_mix, extracted, final


def inputs(context: StageContext) -> list[Path]:
    return [
        extracted(context.workspace, "video_silent.mp4"),
        audio_mix(context.workspace, "dubbed_vocals_only.wav"),
        audio_mix(context.workspace, "dubbed_full_mix.wav"),
        audio_mix(
            context.workspace, f"subtitles_{context.target_language}.srt"
        ),
    ]


def outputs(context: StageContext) -> list[Path]:
    return [
        final(context.workspace, "lipsynced_silent.mp4"),
        final(context.workspace, f"output_dubbed_{context.target_language}.mp4"),
        final(context.workspace, f"subtitles_{context.target_language}.srt"),
    ]


def parameters(context: StageContext) -> dict[str, object]:
    return context.config.get("lipsync", {})


def run(context: StageContext) -> None:
    silent_video, vocals, full_mix, subtitles = inputs(context)
    silent_output, final_output, final_subtitles = outputs(context)
    silent_output.parent.mkdir(parents=True, exist_ok=True)
    settings: dict[str, Any] = context.config.get("lipsync", {})
    command = settings.get("command", [])
    run_command(
        command,
        {
            "video": silent_video,
            "audio": vocals,
            "output": silent_output,
        },
    )
    if not silent_output.is_file():
        raise FileNotFoundError(
            f"Lip-sync adapter did not create its video output: {silent_output}"
        )

    subtitle_mode = str(settings.get("subtitles", "attach"))
    if subtitle_mode != "attach":
        raise ValueError(
            "Only subtitle attachment is currently supported; set "
            "lipsync.subtitles to 'attach'."
        )
    final_subtitles.write_bytes(subtitles.read_bytes())
    run_ffmpeg(
        context.config,
        [
            "-i",
            str(silent_output),
            "-i",
            str(full_mix),
            "-i",
            str(final_subtitles),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-map",
            "2:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-c:s",
            "mov_text",
            "-shortest",
            "-movflags",
            "+faststart",
            str(final_output),
        ],
    )
