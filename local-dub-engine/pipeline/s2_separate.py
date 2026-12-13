from pathlib import Path
from typing import Any

from pipeline.common import run_command
from pipeline.context import StageContext
from pipeline.paths import stems, extracted


def inputs(context: StageContext) -> list[Path]:
    return [extracted(context.workspace, "audio_44k.wav")]


def outputs(context: StageContext) -> list[Path]:
    return [
        stems(context.workspace, "vocals_clean.wav"),
        stems(context.workspace, "background_music_sfx.wav"),
    ]


def parameters(context: StageContext) -> dict[str, object]:
    return context.config.get("separation", {})


def _find_demucs_outputs(directory: Path, model: str, source: str) -> tuple[Path, Path]:
    expected = directory / model / source
    candidates = [
        expected / "vocals.wav",
        expected / "no_vocals.wav",
    ]
    if not all(path.is_file() for path in candidates):
        raise FileNotFoundError(
            "Demucs completed but expected stem files were not found under "
            f"{directory / model}; checked {candidates[0]} and {candidates[1]}"
        )
    return candidates[0], candidates[1]


def run(context: StageContext) -> None:
    source_audio = inputs(context)[0]
    vocals_path, background_path = outputs(context)
    vocals_path.parent.mkdir(parents=True, exist_ok=True)
    output_dir = context.workspace / "02_stems" / "demucs_output"
    output_dir.mkdir(parents=True, exist_ok=True)
    torch_home = context.config["models_dir"] / "torch"
    torch_home.mkdir(parents=True, exist_ok=True)

    settings: dict[str, Any] = context.config.get("separation", {})
    model = str(settings.get("model", "htdemucs_ft"))
    command = settings.get("command", [])
    run_command(
        command,
        {
            "python": settings.get("python", "python3"),
            "model": model,
            "input": source_audio,
            "output_dir": output_dir,
        },
        {"TORCH_HOME": str(torch_home)},
    )

    source = source_audio.stem
    vocals, background = _find_demucs_outputs(output_dir, model, source)
    import shutil

    shutil.copyfile(vocals, vocals_path)
    shutil.copyfile(background, background_path)
