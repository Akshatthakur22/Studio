"""Extract video frames, audio, and metadata with FFmpeg."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path


VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".mkv", ".webm"}


def find_video() -> Path | None:
    """Find a default input video when one was not supplied on the command line."""
    default_video = Path("input.mp4")
    if default_video.is_file():
        return default_video

    input_directory = Path("input")
    search_directory = input_directory if input_directory.is_dir() else Path(".")
    videos = sorted(
        path
        for path in search_directory.iterdir()
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
    )
    return videos[0] if len(videos) == 1 else None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract video frames, audio, and stream information."
    )
    parser.add_argument(
        "video",
        nargs="?",
        type=Path,
        help="video file (defaults to input.mp4 or the only video in ./input)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="output directory (defaults to ./extracted/<video-name>)",
    )
    args = parser.parse_args()

    video = args.video or find_video()
    if video is None:
        parser.error("provide a video path, or put a single video in ./input")
    if not video.is_file():
        parser.error(f"video file does not exist: {video}")

    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if ffmpeg is None or ffprobe is None:
        parser.error("ffmpeg and ffprobe must be installed and available on PATH")

    output_directory = args.output or Path("extracted") / video.stem
    frames_directory = output_directory / "frames"
    frames_directory.mkdir(parents=True, exist_ok=True)

    probe = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(video),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    metadata = json.loads(probe.stdout)
    (output_directory / "info.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    video_streams = [
        stream for stream in metadata.get("streams", [])
        if stream.get("codec_type") == "video"
    ]
    if not video_streams:
        parser.error(f"no video stream found in: {video}")

    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video),
            "-map",
            "0:v:0",
            "-fps_mode",
            "passthrough",
            "-q:v",
            "2",
            str(frames_directory / "frame_%06d.jpg"),
        ],
        check=True,
    )

    audio_streams = [
        stream for stream in metadata.get("streams", [])
        if stream.get("codec_type") == "audio"
    ]
    if audio_streams:
        subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(video),
                "-map",
                "0:a:0",
                "-vn",
                "-c:a",
                "pcm_s16le",
                str(output_directory / "audio.wav"),
            ],
            check=True,
        )

    print(f"Frames:   {frames_directory}")
    if audio_streams:
        print(f"Audio:    {output_directory / 'audio.wav'}")
    else:
        print("Audio:    no audio stream found")
    print(f"Info:     {output_directory / 'info.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())