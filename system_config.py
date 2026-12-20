"""system_config.json：保存当前选用的屏幕配置索引与主题方案（与 screen_config / theme_config 同步）。"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(__file__).resolve().parent / "system_config.json"

SCHEMA_VERSION = 1
THEME_LIGHT = "light"
THEME_DARK = "dark"


def _default_document() -> dict[str, Any]:
    return {
        "version": SCHEMA_VERSION,
        "screen": {"active_config_index": 0},
        "theme": {"active_theme": THEME_LIGHT},
    }


def _bootstrap_from_existing_files() -> dict[str, Any]:
    """首次生成 system_config 时，从已有 screen_config / theme_config 推断。"""
    doc = _default_document()
    screen_path = CONFIG_PATH.parent / "screen_config.json"
    if screen_path.is_file():
        try:
            raw = json.loads(screen_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                doc["screen"]["active_config_index"] = max(
                    0, int(raw.get("active_config_index", 0))
                )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
    theme_path = CONFIG_PATH.parent / "theme_config.json"
    if theme_path.is_file():
        try:
            raw = json.loads(theme_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                t = str(raw.get("active_theme", THEME_LIGHT))
                if t in (THEME_LIGHT, THEME_DARK):
                    doc["theme"]["active_theme"] = t
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
    return doc


def _normalize(raw: dict[str, Any] | None) -> dict[str, Any]:
    base = _default_document()
    if not isinstance(raw, dict):
        return base
    try:
        ver = int(raw.get("version", SCHEMA_VERSION))
    except (TypeError, ValueError):
        ver = SCHEMA_VERSION
    screen = raw.get("screen")
    idx = base["screen"]["active_config_index"]
    if isinstance(screen, dict):
        try:
            idx = max(0, int(screen.get("active_config_index", idx)))
        except (TypeError, ValueError):
            idx = base["screen"]["active_config_index"]
    theme = raw.get("theme")
    active_theme = base["theme"]["active_theme"]
    if isinstance(theme, dict):
        t = str(theme.get("active_theme", active_theme))
        if t in (THEME_LIGHT, THEME_DARK):
            active_theme = t
    doc = {
        "version": ver,
        "screen": {"active_config_index": idx},
        "theme": {"active_theme": active_theme},
    }
    raw_lang = raw.get("language")
    if isinstance(raw_lang, str):
        token = raw_lang.strip()
        if token and token.replace("-", "").replace("_", "").isalnum():
            doc["language"] = token
    doc["annotation"] = {
        "original_offset_mm": _original_ann_offset_mm(raw),
    }
    return doc


def load() -> dict[str, Any]:
    if not CONFIG_PATH.is_file():
        doc = _bootstrap_from_existing_files()
        save(doc)
        return doc
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _bootstrap_from_existing_files()
    return _normalize(raw)


def save(doc: dict[str, Any]) -> None:
    normalized = _normalize(doc)
    normalized["version"] = SCHEMA_VERSION
    text = json.dumps(normalized, ensure_ascii=False, indent=2) + "\n"
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    # Windows 上目标文件刚被编辑器或杀毒软件打开时，replace 会拒绝访问。
    last_error: OSError | None = None
    for _ in range(8):
        try:
            tmp.replace(CONFIG_PATH)
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(0.05)
    try:
        CONFIG_PATH.write_text(text, encoding="utf-8")
    except OSError:
        if last_error is not None:
            raise last_error
        raise
    try:
        tmp.unlink()
    except OSError:
        pass


def get_screen_active_index() -> int:
    return int(load()["screen"]["active_config_index"])


def get_theme_active() -> str:
    t = str(load()["theme"]["active_theme"])
    return t if t in (THEME_LIGHT, THEME_DARK) else THEME_LIGHT


def record_screen_active_index(index: int) -> None:
    """在屏幕配置保存或切换后更新 system_config（与 screen_config.json 中的索引一致）。"""
    doc = load()
    doc["screen"]["active_config_index"] = max(0, int(index))
    save(doc)


def _original_ann_offset_mm(raw: dict[str, Any] | None) -> float:
    if not isinstance(raw, dict):
        return 0.0
    ann = raw.get("annotation")
    if not isinstance(ann, dict) or "original_offset_mm" not in ann:
        return 0.0
    try:
        value = float(ann.get("original_offset_mm"))
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(value):
        return 0.0
    return value


def get_original_ann_offset_mm() -> float:
    """原始标记相对基础位置的垂直偏移，单位 mm。正值向上。"""
    return float(load()["annotation"]["original_offset_mm"])


def record_original_ann_offset_mm(offset_mm: float) -> None:
    try:
        value = float(offset_mm)
    except (TypeError, ValueError):
        value = 0.0
    if not math.isfinite(value):
        value = 0.0
    doc = load()
    doc["annotation"] = {"original_offset_mm": value}
    save(doc)


def get_language_code() -> str:
    lang = str(load().get("language") or "cn").strip()
    return lang or "cn"


def record_language(code: str) -> None:
    """保存界面语言代码（对应 string_<code>.xml）。缺省为 cn。"""
    lang = str(code).strip() or "cn"
    if not lang.replace("-", "").replace("_", "").isalnum():
        lang = "cn"
    doc = load()
    doc["language"] = lang
    save(doc)


def record_theme_active(theme_key: str) -> None:
    """在主题确定后更新 system_config（theme_key 为 light / dark）。"""
    key = str(theme_key)
    if key not in (THEME_LIGHT, THEME_DARK):
        key = THEME_LIGHT
    doc = load()
    doc["theme"]["active_theme"] = key
    save(doc)


SCREEN_CONFIG_PATH = CONFIG_PATH.parent / "screen_config.json"
THEME_CONFIG_PATH = CONFIG_PATH.parent / "theme_config.json"


def persist_screen_selection(index: int) -> None:
    """更新 system_config，并同步 screen_config.json 的 active_config_index。"""
    idx = max(0, int(index))
    record_screen_active_index(idx)
    if SCREEN_CONFIG_PATH.is_file():
        try:
            data = json.loads(SCREEN_CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data["active_config_index"] = idx
                SCREEN_CONFIG_PATH.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            pass


def persist_theme_selection(theme_key: str) -> None:
    """更新 system_config，并同步 theme_config.json 的 active_theme。"""
    key = str(theme_key)
    if key not in (THEME_LIGHT, THEME_DARK):
        key = THEME_LIGHT
    record_theme_active(key)
    if not THEME_CONFIG_PATH.is_file():
        return
    try:
        data = json.loads(THEME_CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data["active_theme"] = key
            tmp = THEME_CONFIG_PATH.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(THEME_CONFIG_PATH)
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        pass


def read_screen_profile_labels() -> tuple[list[str], int]:
    """返回 (配置名称列表, 当前应选中的下标)。"""
    names: list[str] = []
    if not SCREEN_CONFIG_PATH.is_file():
        return ([], 0)
    try:
        data = json.loads(SCREEN_CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return ([], 0)
        configs = data.get("configs", [])
        if not isinstance(configs, list):
            return ([], 0)
        for i, c in enumerate(configs):
            if isinstance(c, dict):
                names.append(str(c.get("config_name", f"配置 {i + 1}")))
            else:
                names.append(f"配置 {i + 1}")
        try:
            sel = get_screen_active_index()
        except Exception:
            try:
                sel = int(data.get("active_config_index", 0))
            except (TypeError, ValueError):
                sel = 0
        if names:
            sel = max(0, min(sel, len(names) - 1))
        else:
            sel = 0
    except (OSError, json.JSONDecodeError):
        return ([], 0)
    return (names, sel)
