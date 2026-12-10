"""Separate speech from background audio using Demucs v4."""

import argparse
import importlib.metadata
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path


MODEL_NAME = "htdemucs_ft"
SAMPLE_RATE = 48_000
DURATION_TOLERANCE_SECONDS = 0.1


def wav_details(path: Path) -> tuple[int, int, float]:
    """Return a WAV file's sample rate, channel count, and duration."""
    with wave.open(str(path), "rb") as audio_file:
        sample_rate = audio_file.getframerate()
        channels = audio_file.getnchannels()
        duration = audio_file.getnframes() / sample_rate
    return sample_rate, channels, duration


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Separate vocals from background audio with Demucs v4."
    )
    parser.add_argument(
        "--job",
        required=True,
        type=Path,
        help="job directory containing audio/original_hq.wav",
    )
    args = parser.parse_args()

    audio_directory = args.job / "audio"
    input_path = audio_directory / "original_hq.wav"
    if not input_path.is_file():
        parser.error(f"input file does not exist: {input_path}")

    try:
        demucs_version = importlib.metadata.version("demucs")
    except importlib.metadata.PackageNotFoundError:
        parser.error("Demucs v4 is required; install it with: pip install 'demucs>=4,<5'")
    if demucs_version.split(".", maxsplit=1)[0] != "4":
        parser.error(f"Demucs v4 is required; found version {demucs_version}")

    try:
        import torch
    except ImportError as error:
        parser.error(f"Demucs dependencies are unavailable: {error}")

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        parser.error("ffmpeg must be installed and available on PATH")

    input_rate, input_channels, input_duration = wav_details(input_path)
    if input_rate != SAMPLE_RATE or input_channels != 2:
        parser.error(
            f"expected 48 kHz stereo input, got {input_rate} Hz, "
            f"{input_channels} channel(s)"
        )

    if torch.cuda.is_available():
        device = "cuda"
    else:
        mps_backend = getattr(torch.backends, "mps", None)
        device = "mps" if mps_backend and mps_backend.is_available() else "cpu"

    vocals_path = audio_directory / "vocals.wav"
    background_path = audio_directory / "background.wav"

    with tempfile.TemporaryDirectory(
        prefix=".demucs-", dir=audio_directory
    ) as temporary_directory:
        temporary_path = Path(temporary_directory)
        demucs_output = temporary_path / "demucs"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "demucs",
                "--two-stems=vocals",
                "--name",
                MODEL_NAME,
                "--device",
                device,
                "--out",
                str(demucs_output),
                str(input_path),
            ],
            check=True,
        )

        model_output = demucs_output / MODEL_NAME / input_path.stem
        demucs_vocals = model_output / "vocals.wav"
        demucs_background = model_output / "no_vocals.wav"
        for output in (demucs_vocals, demucs_background):
            if not output.is_file():
                raise FileNotFoundError(f"Demucs did not create expected output: {output}")

        staged_vocals = temporary_path / "vocals_48k.wav"
        staged_background = temporary_path / "background_48k.wav"
        for source, destination in (
            (demucs_vocals, staged_vocals),
            (demucs_background, staged_background),
        ):
            subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(source),
                    "-map",
                    "0:a:0",
                    "-ar",
                    str(SAMPLE_RATE),
                    "-ac",
                    str(input_channels),
                    "-c:a",
                    "pcm_s16le",
                    str(destination),
                ],
                check=True,
            )

        for output in (staged_vocals, staged_background):
            output_rate, output_channels, output_duration = wav_details(output)
            if output_rate != SAMPLE_RATE or output_channels != input_channels:
                raise ValueError(
                    f"unexpected output format for {output.name}: "
                    f"{output_rate} Hz, {output_channels} channel(s)"
                )
            if abs(output_duration - input_duration) > DURATION_TOLERANCE_SECONDS:
                raise ValueError(
                    f"{output.name} duration ({output_duration:.3f}s) does not match "
                    f"input ({input_duration:.3f}s) within "
                    f"{DURATION_TOLERANCE_SECONDS:.1f}s"
                )

        staged_vocals.replace(vocals_path)
        staged_background.replace(background_path)

    print(
        f"Separated {input_duration:.2f}s of audio on {device}: "
        f"{vocals_path} and {background_path} (48 kHz stereo)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
