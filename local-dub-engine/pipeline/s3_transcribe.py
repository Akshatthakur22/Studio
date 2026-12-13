from pathlib import Path
from typing import Any

from pipeline.common import read_segments, run_command, write_json
from pipeline.context import StageContext
from pipeline.paths import stems, transcript


def inputs(context: StageContext) -> list[Path]:
    return [stems(context.workspace, "vocals_clean.wav")]


def outputs(context: StageContext) -> list[Path]:
    return [transcript(context.workspace, "transcript_en.json")]


def parameters(context: StageContext) -> dict[str, object]:
    return context.config.get("transcription", {})


def _select_command(settings: dict[str, Any]) -> tuple[str, list[str]]:
    backend = str(settings.get("backend", "auto"))
    apple = settings.get("apple_command", [])
    whisper = settings.get("whisper_command", [])
    if backend not in {"auto", "apple", "whisper"}:
        raise ValueError(f"Unknown transcription backend: {backend}")

    preferred = ("apple", "whisper") if backend == "auto" else (backend,)
    commands = {"apple": apple, "whisper": whisper}
    for selected in preferred:
        if commands[selected]:
            return selected, commands[selected]
    raise ValueError(
        "No transcription adapter is configured. Set transcription.apple_command "
        "or transcription.whisper_command in config.yaml."
    )


def run(context: StageContext) -> None:
    source_audio = inputs(context)[0]
    output = outputs(context)[0]
    output.parent.mkdir(parents=True, exist_ok=True)
    settings: dict[str, Any] = context.config.get("transcription", {})
    _, command = _select_command(settings)
    run_command(
        command,
        {
            "input": source_audio,
            "output": output,
            "config_dir": context.config["_config_dir"],
        },
    )
    segments = read_segments(output)
    normalized = [
        {
            "id": segment["id"],
            "start": segment["start"],
            "end": segment["end"],
            "duration": segment["duration"],
            "text": segment["text"],
        }
        for segment in segments
    ]
    write_json(output, normalized)
