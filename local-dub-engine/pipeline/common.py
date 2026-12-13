import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
from string import Formatter
from typing import Any, Mapping, Sequence


def run_command(
    command: Sequence[str],
    replacements: Mapping[str, object] | None = None,
    env_overrides: Mapping[str, str] | None = None,
) -> None:
    if not command:
        raise ValueError("A local adapter command must be configured for this stage.")

    values = {key: str(value) for key, value in (replacements or {}).items()}
    formatter = Formatter()
    args = [
        formatter.vformat(argument, (), values)
        for argument in command
    ]
    environment = os.environ.copy()
    environment.update(env_overrides or {})
    subprocess.run(args, check=True, env=environment)


def run_ffmpeg(config: Mapping[str, Any], args: Sequence[str]) -> None:
    executable = str(config.get("media", {}).get("ffmpeg", "ffmpeg"))
    subprocess.run(
        [executable, "-hide_banner", "-loglevel", "error", "-y", *args],
        check=True,
    )


def probe_duration(path: Path, config: Mapping[str, Any]) -> float:
    executable = str(config.get("media", {}).get("ffprobe", "ffprobe"))
    result = subprocess.run(
        [
            executable,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    try:
        duration = float(result.stdout.strip())
    except ValueError as error:
        raise ValueError(f"Could not read media duration from {path}") from error
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Media has an invalid duration: {path}")
    return duration


def read_segments(path: Path, text_key: str = "text") -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("segments")
    if not isinstance(data, list):
        raise ValueError(f"Transcript must be a JSON array or contain a segments array: {path}")

    segments: list[dict[str, Any]] = []
    for index, value in enumerate(data, start=1):
        if not isinstance(value, dict):
            raise ValueError(f"Transcript segment {index} must be a JSON object")
        try:
            start = float(value["start"])
            end = float(value["end"])
            text = str(value[text_key]).strip()
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(
                f"Transcript segment {index} requires numeric start/end and {text_key!r}"
            ) from error
        if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
            raise ValueError(f"Transcript segment {index} has an invalid time range")
        if not text:
            raise ValueError(f"Transcript segment {index} has empty {text_key!r}")

        segment = dict(value)
        segment["id"] = value.get("id", index)
        segment["start"] = start
        segment["end"] = end
        segment["duration"] = end - start
        segment[text_key] = text
        segments.append(segment)

    if not segments:
        raise ValueError(f"Transcript has no segments: {path}")
    return segments


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        json.dump(value, temporary, ensure_ascii=False, indent=2)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    temporary_path.replace(path)


def sha256_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
