from pathlib import Path
from typing import Any

import yaml


def load_config(path: Path) -> dict[str, Any]:
    config_path = path.expanduser().resolve()
    if not config_path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"Configuration must be a YAML mapping: {config_path}")

    config: dict[str, Any] = loaded
    config["_config_dir"] = config_path.parent
    for key in ("workspace", "models"):
        configured_path = Path(str(config.get(key, key))).expanduser()
        if not configured_path.is_absolute():
            configured_path = config_path.parent / configured_path
        config[f"{key}_dir"] = configured_path.resolve()

    return config
