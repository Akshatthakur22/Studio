import hashlib
import importlib
import json
from pathlib import Path
from typing import Any

from pipeline.common import sha256_file, write_json
from pipeline.context import StageContext, validate_language_code

STAGES = {
    1: ("Extracting media", "pipeline.s1_extract"),
    2: ("Separating speech and background", "pipeline.s2_separate"),
    3: ("Transcribing speech", "pipeline.s3_transcribe"),
    4: ("Translating dialogue", "pipeline.s4_translate"),
    5: ("Generating cloned-voice segments", "pipeline.s5_voice_clone"),
    6: ("Aligning and mixing audio", "pipeline.s6_audio_mix"),
    7: ("Lip syncing and final rendering", "pipeline.s7_lipsync"),
}


def _manifest_path(context: StageContext, stage_number: int) -> Path:
    return context.workspace / ".cache" / f"stage_{stage_number:02d}.json"


def _hash_inputs(paths: list[Path]) -> list[dict[str, str]]:
    return [
        {"path": str(path.resolve()), "sha256": sha256_file(path)}
        for path in paths
    ]


def _fingerprint(parameters: dict[str, Any]) -> str:
    serialized = json.dumps(parameters, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _cache_is_valid(
    manifest_path: Path,
    input_hashes: list[dict[str, str]],
    parameter_hash: str,
    output_paths: list[Path],
) -> bool:
    if not manifest_path.is_file() or not output_paths:
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    if manifest.get("inputs") != input_hashes:
        return False
    if manifest.get("parameters") != parameter_hash:
        return False
    recorded_outputs = manifest.get("outputs", [])
    if len(recorded_outputs) != len(output_paths):
        return False
    return all(
        output.is_file()
        and output.stat().st_size > 0
        and recorded.get("path") == str(output.resolve())
        and recorded.get("sha256") == sha256_file(output)
        for output, recorded in zip(output_paths, recorded_outputs)
    )


def run_pipeline(
    context: StageContext,
    start_stage: int = 1,
    end_stage: int = 6,
    force: bool = False,
) -> None:
    validate_language_code(context.target_language)
    if start_stage < 1 or end_stage > len(STAGES) or start_stage > end_stage:
        raise ValueError("Stage range must satisfy 1 <= start-stage <= end-stage <= 7")
    context.workspace.mkdir(parents=True, exist_ok=True)

    for stage_number in range(start_stage, end_stage + 1):
        title, module_name = STAGES[stage_number]
        module = importlib.import_module(module_name)
        input_paths = module.inputs(context)
        output_paths = module.outputs(context)
        parameters = module.parameters(context)
        input_hashes = _hash_inputs(input_paths)
        parameter_hash = _fingerprint(parameters)
        manifest_path = _manifest_path(context, stage_number)

        if not force and _cache_is_valid(
            manifest_path, input_hashes, parameter_hash, output_paths
        ):
            print(f"[{stage_number}/7] Cached: {title}")
            continue

        print(f"[{stage_number}/7] {title}")
        manifest_path.unlink(missing_ok=True)
        module.run(context)
        missing_outputs = [
            str(path) for path in output_paths if not path.is_file() or path.stat().st_size == 0
        ]
        if missing_outputs:
            raise FileNotFoundError(
                f"Stage {stage_number} did not create valid output(s): "
                + ", ".join(missing_outputs)
            )
        manifest = {
            "inputs": input_hashes,
            "parameters": parameter_hash,
            "outputs": [
                {"path": str(path.resolve()), "sha256": sha256_file(path)}
                for path in output_paths
            ],
        }
        write_json(manifest_path, manifest)
