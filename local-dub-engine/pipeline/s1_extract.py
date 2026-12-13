from pathlib import Path

from pipeline.common import run_ffmpeg
from pipeline.context import StageContext
from pipeline.paths import extracted


def inputs(context: StageContext) -> list[Path]:
    return [context.input_video]


def outputs(context: StageContext) -> list[Path]:
    return [
        extracted(context.workspace, "video_silent.mp4"),
        extracted(context.workspace, "audio_44k.wav"),
        extracted(context.workspace, "audio_16k.wav"),
    ]


def parameters(context: StageContext) -> dict[str, object]:
    return {"media": context.config.get("media", {})}


def run(context: StageContext) -> None:
    video_silent, audio_44k, audio_16k = outputs(context)
    for output in (video_silent, audio_44k, audio_16k):
        output.parent.mkdir(parents=True, exist_ok=True)

    run_ffmpeg(
        context.config,
        [
            "-i",
            str(context.input_video),
            "-map",
            "0:v:0",
            "-c:v",
            "copy",
            "-an",
            "-movflags",
            "+faststart",
            str(video_silent),
        ],
    )
    run_ffmpeg(
        context.config,
        [
            "-i",
            str(context.input_video),
            "-map",
            "0:a:0",
            "-vn",
            "-ac",
            "2",
            "-ar",
            "44100",
            "-c:a",
            "pcm_s16le",
            str(audio_44k),
        ],
    )
    run_ffmpeg(
        context.config,
        [
            "-i",
            str(context.input_video),
            "-map",
            "0:a:0",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(audio_16k),
        ],
    )
