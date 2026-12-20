"""theme_config.json 的读写与默认结构（供 dialog_theme 等模块使用）。"""

from __future__ import annotations

import json
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent / "theme_config.json"

SCHEMA_VERSION = 1
PRESET_LIGHT = "light"
PRESET_DARK = "dark"

COLOR_KEYS = (
    "grid",
    "background",
    "ecg",
    "resp",
    "pleth",
    "spo2",
    "hr",
    "pulse",
    "pace",
)


def default_light_colors() -> dict[str, list[int]]:
    return {
        "grid": [255, 0, 0, 255],
        "background": [255, 255, 255, 255],
        "ecg": [0, 0, 0, 255],
        "resp": [255, 255, 0, 255],
        "pleth": [255, 192, 203, 255],
        "spo2": [0, 100, 0, 255],
        "hr": [255, 0, 0, 255],
        "pulse": [255, 0, 255, 255],
        "pace": [0, 255, 255, 255],
    }


def default_dark_colors() -> dict[str, list[int]]:
    return {
        "grid": [90, 90, 110, 255],
        "background": [26, 26, 30, 255],
        "ecg": [160, 210, 255, 255],
        "resp": [210, 200, 120, 255],
        "pleth": [255, 160, 190, 255],
        "spo2": [120, 210, 150, 255],
        "hr": [255, 120, 120, 255],
        "pulse": [220, 150, 255, 255],
        "pace": [0, 220, 220, 255],
    }


def default_document() -> dict:
    return {
        "version": SCHEMA_VERSION,
        "active_theme": PRESET_LIGHT,
        "themes": {
            PRESET_LIGHT: default_light_colors(),
            PRESET_DARK: default_dark_colors(),
        },
    }


def _norm_color_list(v, fallback: list[int]) -> list[int]:
    if not isinstance(v, list) or len(v) < 3:
        return list(fallback)
    r, g, b = int(v[0]), int(v[1]), int(v[2])
    a = int(v[3]) if len(v) > 3 else 255
    return [r, g, b, a]


def _norm_theme_entry(entry: dict | None, fallback: dict[str, list[int]]) -> dict[str, list[int]]:
    out = dict(fallback)
    if not isinstance(entry, dict):
        return out
    for k in COLOR_KEYS:
        if k in entry:
            out[k] = _norm_color_list(entry[k], fallback[k])
    return out


def normalize_document(raw: dict | None) -> dict:
    base = default_document()
    if not isinstance(raw, dict):
        return base
    try:
        ver = int(raw.get("version", SCHEMA_VERSION))
    except (TypeError, ValueError):
        ver = SCHEMA_VERSION
    active = raw.get("active_theme", base["active_theme"])
    if active not in (PRESET_LIGHT, PRESET_DARK):
        active = PRESET_LIGHT
    themes_in = raw.get("themes")
    themes_out = {
        PRESET_LIGHT: _norm_theme_entry(
            themes_in.get(PRESET_LIGHT) if isinstance(themes_in, dict) else None,
            base["themes"][PRESET_LIGHT],
        ),
        PRESET_DARK: _norm_theme_entry(
            themes_in.get(PRESET_DARK) if isinstance(themes_in, dict) else None,
            base["themes"][PRESET_DARK],
        ),
    }
    return {"version": ver, "active_theme": active, "themes": themes_out}


def load_document() -> dict:
    if not CONFIG_PATH.is_file():
        doc = default_document()
        save_document(doc)
        return doc
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        return default_document()
    return normalize_document(raw)


def save_document(doc: dict) -> None:
    normalized = normalize_document(doc)
    normalized["version"] = SCHEMA_VERSION
    tmp = CONFIG_PATH.with_suffix(".tmp")
    text = json.dumps(normalized, ensure_ascii=False, indent=2)
    with tmp.open("w", encoding="utf-8") as f:
        f.write(text)
    tmp.replace(CONFIG_PATH)


def get_theme_colors(doc: dict, preset_key: str) -> dict[str, list[int]]:
    themes = doc.get("themes") if isinstance(doc, dict) else None
    if not isinstance(themes, dict):
        themes = default_document()["themes"]
    if preset_key not in themes:
        preset_key = PRESET_LIGHT
    return _norm_theme_entry(
        themes.get(preset_key),
        default_document()["themes"][PRESET_LIGHT],
    )


def set_theme_colors(doc: dict, preset_key: str, colors: dict[str, list[int]]) -> dict:
    d = normalize_document(doc)
    if preset_key not in d["themes"]:
        preset_key = PRESET_LIGHT
    merged = _norm_theme_entry(colors, d["themes"][preset_key])
    d["themes"][preset_key] = merged
    return d
