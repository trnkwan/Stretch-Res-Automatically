import json
import os
import sys
from pathlib import Path


CONFIG_FILE = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "VASR" / "config.json"


def load_config():
    legacy_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    path = CONFIG_FILE if CONFIG_FILE.exists() else legacy_dir / "config.json"
    try:
        with path.open(encoding="utf-8") as stream:
            config = json.load(stream)
        if not isinstance(config, dict):
            raise ValueError(f"Invalid config object: {path}")
        return config
    except FileNotFoundError:
        return {}


def save_config(changes):
    config = load_config()
    config.update(changes)
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG_FILE.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(config, stream, indent=4)
    os.replace(temporary, CONFIG_FILE)
