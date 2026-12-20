"""界面文案。默认简体中文（string_cn.xml）。

语言文件为同目录下的 string_<代码>.xml。根节点 label 用作系统设置里的显示名。
已保存的语言在 system_config.json 的 language 字段；未保存时可用环境变量 ECG_LANG。
"""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

_DIR = Path(__file__).resolve().parent
_LANG = "cn"
_TABLE: dict[str, str] = {}
_FALLBACK_LABELS = {
    "cn": "简体中文",
    "en": "English",
    "zh-CN": "简体中文",
    "zh-Hans": "简体中文",
}


def _xml_path(lang: str) -> Path:
    return _DIR / f"string_{lang}.xml"


def _saved_language() -> str | None:
    path = _DIR / "system_config.json"
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    if not isinstance(raw, dict):
        return None
    lang = raw.get("language")
    if isinstance(lang, str) and lang.strip():
        return lang.strip()
    return None


def available_languages() -> list[tuple[str, str]]:
    """扫描 string_*.xml，返回 (代码, 显示名)。简体中文排在最前。"""
    found: list[tuple[str, str]] = []
    for path in sorted(_DIR.glob("string_*.xml")):
        code = path.stem[len("string_") :]
        if not code:
            continue
        label = code
        try:
            root = ET.parse(path).getroot()
            label = (root.attrib.get("label") or "").strip()
            if not label:
                lang_attr = (root.attrib.get("lang") or "").strip()
                label = _FALLBACK_LABELS.get(code) or _FALLBACK_LABELS.get(lang_attr) or code
        except (ET.ParseError, OSError):
            label = _FALLBACK_LABELS.get(code, code)
        found.append((code, label))
    found.sort(key=lambda item: (item[0] != "cn", item[0]))
    return found


def load_language(lang: str | None = None) -> str:
    """加载 string_<lang>.xml。找不到时回退到简体中文。"""
    global _LANG, _TABLE
    chosen = (lang or _saved_language() or os.environ.get("ECG_LANG") or "cn").strip() or "cn"
    path = _xml_path(chosen)
    if not path.is_file():
        chosen = "cn"
        path = _xml_path(chosen)
    table: dict[str, str] = {}
    if path.is_file():
        root = ET.parse(path).getroot()
        for node in root.iter("string"):
            name = (node.attrib.get("name") or "").strip()
            if not name:
                continue
            table[name] = node.text or ""
    _LANG = chosen
    _TABLE = table
    return chosen


def get_language() -> str:
    return _LANG


def tr(key: str, *args: object, **kwargs: object) -> str:
    """按 name 取当前语言的文案。缺少条目时返回 key。"""
    text = _TABLE.get(key, key)
    if args or kwargs:
        return text.format(*args, **kwargs)
    return text


load_language()
