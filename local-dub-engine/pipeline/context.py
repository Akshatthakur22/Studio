import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_LANGUAGE_CODE = re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*\Z")


def validate_language_code(value: str) -> str:
    if not _LANGUAGE_CODE.fullmatch(value):
        raise ValueError(
            "Target language must be a language code such as 'hi' or 'zh-Hans'."
        )
    return value


@dataclass(frozen=True)
class StageContext:
    input_video: Path
    workspace: Path
    target_language: str
    config: dict[str, Any]
