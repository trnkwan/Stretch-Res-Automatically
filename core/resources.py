import sys
from pathlib import Path


def get_resource_path(relative_path):
    base = Path(sys._MEIPASS) if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parents[1]
    return str(base / relative_path)
