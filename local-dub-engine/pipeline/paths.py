from pathlib import Path


def stage_path(workspace: Path, stage: str, filename: str) -> Path:
    return workspace / stage / filename


def extracted(workspace: Path, filename: str) -> Path:
    return stage_path(workspace, "01_extracted", filename)


def stems(workspace: Path, filename: str) -> Path:
    return stage_path(workspace, "02_stems", filename)


def transcript(workspace: Path, filename: str) -> Path:
    return stage_path(workspace, "03_transcript", filename)


def translation(workspace: Path, filename: str) -> Path:
    return stage_path(workspace, "04_translation", filename)


def translated_transcript(workspace: Path, target_language: str) -> Path:
    return translation(workspace, f"transcript_{target_language}.json")


def translated_text_key(target_language: str) -> str:
    return f"text_{target_language}"


def tts(workspace: Path, filename: str) -> Path:
    return stage_path(workspace, "05_tts_segments", filename)


def audio_mix(workspace: Path, filename: str) -> Path:
    return stage_path(workspace, "06_audio_mix", filename)


def final(workspace: Path, filename: str) -> Path:
    return stage_path(workspace, "07_final", filename)
