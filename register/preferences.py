"""Preferences for the clinic PC, independent of register restores and user accounts."""
import json
from pathlib import Path

TEXT_SIZES = {"small", "standard", "large"}
NAME = "display-preferences.json"


def read(data_dir):
    try:
        value = json.loads(Path(data_dir, NAME).read_text(encoding="utf-8")).get("text_size")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) and value in TEXT_SIZES else None


def save(data_dir, value):
    if not isinstance(value, str) or value not in TEXT_SIZES:
        raise ValueError("Choose Small, Standard or Large text.")
    file = Path(data_dir, NAME)
    temp = file.with_suffix(".part")
    try:
        temp.write_text(json.dumps({"text_size": value}), encoding="utf-8")
        temp.replace(file)
    finally:
        temp.unlink(missing_ok=True)
