import json
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pipeline.common import read_segments, run_command, write_json
from pipeline.context import StageContext
from pipeline.paths import translated_text_key, translated_transcript, transcript

LANGUAGE_NAMES = {
    "hi": "Hindi",
    "bn": "Bengali",
    "ta": "Tamil",
    "te": "Telugu",
    "mr": "Marathi",
    "gu": "Gujarati",
    "kn": "Kannada",
    "ml": "Malayalam",
    "pa": "Punjabi",
    "or": "Odia",
}


def inputs(context: StageContext) -> list[Path]:
    return [transcript(context.workspace, "transcript_en.json")]


def outputs(context: StageContext) -> list[Path]:
    return [translated_transcript(context.workspace, context.target_language)]


def parameters(context: StageContext) -> dict[str, object]:
    settings = dict(context.config.get("translation", {}))
    settings["target_language"] = context.target_language
    return settings


def _ollama_generate(settings: dict[str, Any], prompt: str) -> str:
    endpoint = str(settings.get("ollama_url", "http://127.0.0.1:11434/api/generate"))
    hostname = urlparse(endpoint).hostname
    if hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Ollama must use a loopback URL to keep audio transcripts local")
    model = str(settings.get("model", "qwen2.5:7b"))
    request_body = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.1},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=request_body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        payload = json.loads(response.read().decode("utf-8"))
    translated = payload.get("response")
    if not isinstance(translated, str) or not translated.strip():
        raise ValueError("Ollama returned an empty translation")
    return translated.strip()


def _source_translations(
    context: StageContext,
    source_path: Path,
    output_path: Path,
    source_segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    settings: dict[str, Any] = context.config.get("translation", {})
    command = settings.get("command", [])
    if not command:
        return source_segments

    initial_path = output_path.with_name(
        f"transcript_{context.target_language}.indictrans2.json"
    )
    initial_path.unlink(missing_ok=True)
    run_command(
        command,
        {
            "input": source_path,
            "output": initial_path,
            "target_language": context.target_language,
        },
    )
    if not initial_path.is_file():
        raise FileNotFoundError(
            f"IndicTrans2 adapter did not create its output: {initial_path}"
        )
    translated = read_segments(
        initial_path, text_key=translated_text_key(context.target_language)
    )
    source_ids = {str(item["id"]) for item in source_segments}
    translated_ids = {str(item["id"]) for item in translated}
    if translated_ids != source_ids:
        raise ValueError(
            "IndicTrans2 adapter output segment IDs must match transcript_en.json"
        )
    return translated


def run(context: StageContext) -> None:
    source_path = inputs(context)[0]
    output_path = outputs(context)[0]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    target_text_key = translated_text_key(context.target_language)
    source_segments = read_segments(source_path)
    translated_segments = _source_translations(
        context, source_path, output_path, source_segments
    )
    initial_by_id = {str(item["id"]): item for item in translated_segments}
    language = LANGUAGE_NAMES.get(context.target_language, context.target_language)
    settings: dict[str, Any] = context.config.get("translation", {})

    result: list[dict[str, Any]] = []
    for source in source_segments:
        initial = initial_by_id.get(str(source["id"]), {})
        draft = str(initial.get(target_text_key, source["text"])).strip()
        prompt = (
            f"Translate or rewrite the following dialogue into natural spoken {language}. "
            "Keep the original meaning and speaker intent. Make the spoken length fit "
            f"approximately {source['duration']:.2f} seconds; be concise rather than "
            "adding explanations. Return only the translated dialogue, with no quotes "
            "or commentary.\n\n"
            f"Dialogue: {draft}"
        )
        text_hi = _ollama_generate(settings, prompt)
        result.append(
            {
                "id": source["id"],
                "start": source["start"],
                "end": source["end"],
                "duration": source["duration"],
                "text": source["text"],
                target_text_key: text_hi,
                "target_duration": source["duration"],
            }
        )
    write_json(output_path, result)
