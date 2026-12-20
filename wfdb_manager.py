"""WFDB 记录列表与加载：在线 PhysioNet / 本地库根目录。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import wfdb

from data_source import DataSourceWfdb
from wfdb_helper import (
    MITDB_ANN_EXT,
    PN_PUBLISHED_API,
    WFDB_ANN_CHOICES,
    get_local_annotators,
    get_physionet_annotators,
    resolve_annotator_extensions,
    resolve_wfdb_record,
)

ONLINE_DBS_PATH = Path(__file__).resolve().parent / "online_dbs.txt"
RECENT_ONLINE_DBS_PATH = Path(__file__).resolve().parent / "wfdb_recent_online.json"
RECENT_LOCAL_DIRS_PATH = Path(__file__).resolve().parent / "wfdb_recent_local.json"
OPEN_PREFS_PATH = Path(__file__).resolve().parent / "wfdb_open_prefs.json"
_RECENT_ONLINE_DBS_MAX = 20
_RECENT_LOCAL_DIRS_MAX = 20
_OPEN_MODE_ONLINE = "online"
_OPEN_MODE_LOCAL = "local"
_OPEN_MODE_DEFAULT = _OPEN_MODE_LOCAL
_ONLINE_DB_CATALOG: list[dict[str, Any]] | None = None

_RECORDS_FILE_NAMES = ("RECORDS", "records", "RECORDS.txt", "records.txt")
_PLACEHOLDER = "（无记录）"


def is_placeholder_record(name: str) -> bool:
    return not name or name == _PLACEHOLDER


def find_records_file(dir_path: str | Path) -> Path | None:
    root = Path(dir_path)
    if not root.is_dir():
        return None
    seen: set[str] = set()
    for name in _RECORDS_FILE_NAMES:
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        path = root / name
        if path.is_file():
            return path
    return None


def parse_records_file(path: str | Path) -> list[str]:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    recs: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        name = line.strip()
        if not name or name.startswith("#"):
            continue
        name = name.replace("\\", "/")
        if name.lower().endswith(".hea"):
            name = name[:-4]
        if name in seen:
            continue
        seen.add(name)
        recs.append(name)
    return recs


def _scan_hea_dat_records(root: Path) -> list[str]:
    recs: list[str] = []
    seen: set[str] = set()
    for hea in root.rglob("*.hea"):
        if not hea.is_file():
            continue
        dat = hea.with_suffix(".dat")
        if not dat.is_file():
            continue
        rel = hea.with_suffix("").relative_to(root).as_posix()
        if rel in seen:
            continue
        seen.add(rel)
        recs.append(rel)
    recs.sort()
    return recs


def online_dbs_file() -> Path:
    return ONLINE_DBS_PATH


def clear_online_db_catalog_cache() -> None:
    global _ONLINE_DB_CATALOG
    _ONLINE_DB_CATALOG = None


def download_online_db_catalog(path: str | Path | None = None) -> list[dict[str, Any]]:
    """从 PhysioNet published API 拉取库目录，写入本地 online_dbs.txt（无则新建，有则覆盖）。"""
    import urllib.request

    dest = Path(path) if path else ONLINE_DBS_PATH
    req = urllib.request.Request(
        PN_PUBLISHED_API,
        headers={
            "User-Agent": "python_ecg_plot_wfdb",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        text = resp.read().decode("utf-8")
    payload = json.loads(text)
    if not isinstance(payload, list):
        raise ValueError("PhysioNet 返回的不是 JSON 数组")
    dest.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if path is None or Path(path).resolve() == ONLINE_DBS_PATH.resolve():
        clear_online_db_catalog_cache()
        return load_online_db_catalog()
    return load_online_db_catalog(dest)


def load_online_db_catalog(path: str | Path | None = None) -> list[dict[str, Any]]:
    """读取 online_dbs.txt（PhysioNet published API 的 JSON 数组）。"""
    global _ONLINE_DB_CATALOG
    src = Path(path) if path else ONLINE_DBS_PATH
    if path is None and _ONLINE_DB_CATALOG is not None:
        return _ONLINE_DB_CATALOG
    if not src.is_file():
        raise FileNotFoundError(f"找不到库目录文件：{src}")
    payload = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError(f"{src.name} 不是 JSON 数组")
    items: list[dict[str, Any]] = []
    for raw in payload:
        if isinstance(raw, dict) and str(raw.get("slug") or "").strip():
            items.append(raw)
    if path is None:
        _ONLINE_DB_CATALOG = items
    return items


def catalog_access_policies(items: list[dict[str, Any]] | None = None) -> list[str]:
    rows = items if items is not None else load_online_db_catalog()
    seen: set[str] = set()
    out: list[str] = []
    for item in rows:
        policy = str(item.get("access_policy") or "").strip()
        if policy and policy not in seen:
            seen.add(policy)
            out.append(policy)
    out.sort()
    return out


def catalog_resource_types(items: list[dict[str, Any]] | None = None) -> list[str]:
    rows = items if items is not None else load_online_db_catalog()
    seen: set[str] = set()
    out: list[str] = []
    for item in rows:
        kind = str(item.get("resource_type") or "").strip()
        if kind and kind not in seen:
            seen.add(kind)
            out.append(kind)
    prefer = ["Database", "Software", "Challenge", "Model"]
    ordered = [k for k in prefer if k in seen]
    ordered.extend(k for k in out if k not in prefer)
    return ordered


def _catalog_haystack(item: dict[str, Any]) -> str:
    topics = item.get("topics") or []
    topic_text = " ".join(str(t) for t in topics)
    parts = [
        str(item.get("slug") or ""),
        str(item.get("title") or ""),
        str(item.get("short_description") or ""),
        str(item.get("access_policy") or ""),
        str(item.get("resource_type") or ""),
        topic_text,
    ]
    return " ".join(parts).lower()


def filter_online_db_catalog(
    items: list[dict[str, Any]] | None = None,
    *,
    query: str = "",
    resource_type: str | None = None,
    access_policy: str | None = None,
    latest_only: bool = True,
    slug_desc: bool = False,
) -> list[dict[str, Any]]:
    rows = items if items is not None else load_online_db_catalog()
    kind = (resource_type or "").strip()
    policy = (access_policy or "").strip()
    tokens = [t.lower() for t in (query or "").split() if t.strip()]
    out: list[dict[str, Any]] = []
    for item in rows:
        if latest_only and not item.get("is_latest_version", True):
            continue
        if kind and str(item.get("resource_type") or "") != kind:
            continue
        if policy and str(item.get("access_policy") or "") != policy:
            continue
        if tokens:
            hay = _catalog_haystack(item)
            if any(tok not in hay for tok in tokens):
                continue
        out.append(item)
    out.sort(key=lambda x: str(x.get("slug") or "").lower(), reverse=bool(slug_desc))
    return out


def catalog_item_label(item: dict[str, Any]) -> str:
    slug = str(item.get("slug") or "").strip()
    if item.get("is_latest_version", True):
        return slug
    ver = str(item.get("version") or "").strip()
    return f"{slug} ({ver})" if ver else slug


def catalog_item_url(item: dict[str, Any]) -> str:
    url = str(item.get("source_url") or "").strip()
    if url:
        return url
    slug = str(item.get("slug") or "").strip()
    ver = str(item.get("version") or "").strip()
    if slug and ver:
        return f"https://physionet.org/content/{slug}/{ver}/"
    if slug:
        return f"https://physionet.org/content/{slug}/"
    return ""


def catalog_item_detail(item: dict[str, Any]) -> str:
    title = str(item.get("title") or "").strip() or "（无全名）"
    desc = str(item.get("short_description") or "").strip() or "（无简介）"
    url = catalog_item_url(item)
    meta = (
        f"版本 {item.get('version') or '—'}    "
        f"{item.get('resource_type') or '—'}    "
        f"{item.get('access_policy') or '—'}    "
        f"{item.get('publish_date') or ''}"
    ).rstrip()
    lines = [title, meta]
    if url:
        lines.append(url)
    lines.extend(["", desc])
    return "\n".join(lines)


def catalog_item_topics(item: dict[str, Any]) -> str:
    topics = [str(t).strip() for t in (item.get("topics") or []) if str(t).strip()]
    if not topics:
        return "主题：—"
    return "主题：" + "  ·  ".join(topics)


def load_recent_online_dbs(path: str | Path | None = None) -> list[str]:
    src = Path(path) if path else RECENT_ONLINE_DBS_PATH
    if not src.is_file():
        return []
    try:
        raw = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return []
    if isinstance(raw, dict):
        names = raw.get("dbs")
    else:
        names = raw
    if not isinstance(names, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in names:
        name = str(item or "").strip()
        key = name.lower()
        if not name or key in seen:
            continue
        seen.add(key)
        out.append(name)
    return out


def remember_online_db(db_name: str, path: str | Path | None = None) -> list[str]:
    name = (db_name or "").strip()
    names = load_recent_online_dbs(path)
    if name:
        names = [n for n in names if n.lower() != name.lower()]
        names.insert(0, name)
        names = names[:_RECENT_ONLINE_DBS_MAX]
        dest = Path(path) if path else RECENT_ONLINE_DBS_PATH
        dest.write_text(
            json.dumps({"dbs": names}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return names


def _normalize_local_dir(dir_path: str) -> str:
    text = (dir_path or "").strip()
    if not text:
        return ""
    try:
        return str(Path(text).expanduser().resolve())
    except OSError:
        return str(Path(text).expanduser())


def load_recent_local_dirs(path: str | Path | None = None) -> list[str]:
    src = Path(path) if path else RECENT_LOCAL_DIRS_PATH
    if not src.is_file():
        return []
    try:
        raw = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return []
    if isinstance(raw, dict):
        names = raw.get("dirs")
    else:
        names = raw
    if not isinstance(names, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in names:
        name = _normalize_local_dir(str(item or ""))
        key = name.lower()
        if not name or key in seen:
            continue
        seen.add(key)
        out.append(name)
    return out


def remember_local_dir(dir_path: str, path: str | Path | None = None) -> list[str]:
    """成功打开本地 WFDB 后记住目录；置顶，最多保留若干条。"""
    name = _normalize_local_dir(dir_path)
    names = load_recent_local_dirs(path)
    if name:
        names = [n for n in names if n.lower() != name.lower()]
        names.insert(0, name)
        names = names[:_RECENT_LOCAL_DIRS_MAX]
        dest = Path(path) if path else RECENT_LOCAL_DIRS_PATH
        dest.write_text(
            json.dumps({"dirs": names}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return names


def load_last_open_mode(path: str | Path | None = None) -> str:
    """上次打开 WFDB 的来源：``online`` / ``local``；无记录时默认本地。"""
    src = Path(path) if path else OPEN_PREFS_PATH
    if not src.is_file():
        return _OPEN_MODE_DEFAULT
    try:
        raw = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return _OPEN_MODE_DEFAULT
    if not isinstance(raw, dict):
        return _OPEN_MODE_DEFAULT
    mode = str(raw.get("mode") or "").strip().lower()
    if mode in (_OPEN_MODE_ONLINE, "在线"):
        return _OPEN_MODE_ONLINE
    if mode in (_OPEN_MODE_LOCAL, "本地"):
        return _OPEN_MODE_LOCAL
    return _OPEN_MODE_DEFAULT


def remember_open_mode(mode: str, path: str | Path | None = None) -> str:
    """成功打开 WFDB 后记住来源（在线/本地）。"""
    text = str(mode or "").strip().lower()
    if text in (_OPEN_MODE_ONLINE, "在线"):
        saved = _OPEN_MODE_ONLINE
    elif text in (_OPEN_MODE_LOCAL, "本地"):
        saved = _OPEN_MODE_LOCAL
    else:
        saved = _OPEN_MODE_DEFAULT
    dest = Path(path) if path else OPEN_PREFS_PATH
    try:
        dest.write_text(
            json.dumps({"mode": saved}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass
    return saved


def list_online_records(db_name: str) -> list[str]:
    """用 wfdb.get_record_list 拉取 PhysioNet 库的记录名。失败抛异常。"""
    db = (db_name or "").strip()
    if not db:
        raise ValueError("请输入数据库名称")
    recs = list(wfdb.get_record_list(db))
    out: list[str] = []
    seen: set[str] = set()
    for rec in recs:
        name = str(rec).strip().replace("\\", "/")
        if not name or name in seen:
            continue
        seen.add(name)
        out.append(name)
    return out


def list_local_records(dir_path: str) -> tuple[list[str], str]:
    """
    列出本地库根目录下的记录。
    有 RECORDS/records 则解析该文件；否则筛选同时有 .hea 与 .dat 的记录。
    返回 (记录列表, 来源说明)。
    """
    root = Path(dir_path or "").expanduser()
    if not str(root) or not root.is_dir():
        raise ValueError("请选择有效的本地目录")
    rec_file = find_records_file(root)
    if rec_file is not None:
        recs = parse_records_file(rec_file)
        return recs, f"来自 {rec_file.name}，共 {len(recs)} 条"
    recs = _scan_hea_dat_records(root)
    return recs, f"未找到 RECORDS，已筛选 .hea+.dat，共 {len(recs)} 条"


def directory_ann_exts(dir_path: str) -> list[str]:
    """目录里的标注格式。有 ANNOTATORS 用该列表，否则扫记录上实际存在的后缀。"""
    declared = get_local_annotators(dir_path)
    if declared:
        return declared
    try:
        recs, _note = list_local_records(dir_path)
    except Exception:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for rec in recs:
        for ext in present_ann_exts(dir_path, rec):
            key = ext.lower()
            if key in seen:
                continue
            seen.add(key)
            found.append(ext)
    return found


def locate_open_record(data_name: str) -> tuple[str, str]:
    """从已打开波形的名字推断库根目录和 RECORDS 中的记录名。找不到则返回空串。"""
    text = (data_name or "").strip()
    if "[" in text:
        text = text[: text.rfind("[")].strip()
    resolved = resolve_wfdb_record(text)
    if resolved is None:
        return "", ""
    directory, record = resolved
    folder = Path(directory)
    rel = record.replace("\\", "/")
    for _ in range(4):
        if find_records_file(folder) is not None:
            try:
                rec_path = (Path(directory) / record).resolve()
                root = folder.resolve()
                rel_rec = rec_path.relative_to(root).as_posix()
                if rel_rec.lower().endswith(".hea"):
                    rel_rec = rel_rec[:-4]
                return str(root), rel_rec
            except (OSError, ValueError):
                return str(folder), rel
        parent = folder.parent
        if parent == folder:
            break
        rel = f"{folder.name}/{rel}"
        folder = parent
    return str(Path(directory)), record.replace("\\", "/")


def record_base_path(dir_path: str, record_name: str) -> Path:
    name = (record_name or "").strip().replace("\\", "/")
    if name.lower().endswith(".hea"):
        name = name[:-4]
    return Path(dir_path) / name


def present_ann_exts(dir_path: str, record_name: str) -> list[str]:
    """这条记录实际存在的标注文件。库声明的扩展名在前，再补 QT 常用后缀。"""
    base = record_base_path(dir_path, record_name)
    declared = resolve_annotator_extensions(dir_path=dir_path)
    order: list[str] = []
    seen: set[str] = set()
    for ext in [*declared, *WFDB_ANN_CHOICES]:
        key = str(ext).strip().lstrip(".").lower()
        if not key or key in seen:
            continue
        seen.add(key)
        if Path(str(base) + f".{key}").is_file():
            order.append(key)
    return order


def inspect_local_record(dir_path: str, record_name: str) -> dict[str, Any]:
    """检查记录对应的 .hea / .dat / 标注文件是否存在。"""
    base = record_base_path(dir_path, record_name)
    hea = Path(str(base) + ".hea")
    dat = Path(str(base) + ".dat")
    ann_exts = resolve_annotator_extensions(dir_path=dir_path)
    ann_hits = present_ann_exts(dir_path, record_name)
    atr = Path(str(base) + ".atr")
    return {
        "record": record_name,
        "base": str(base),
        "hea": hea.is_file(),
        "dat": dat.is_file(),
        "atr": atr.is_file(),
        "ann_exts": ann_exts,
        "ann_hits": ann_hits,
        "hea_path": str(hea),
        "dat_path": str(dat),
        "atr_path": str(atr),
    }


def format_file_status(info: dict[str, Any]) -> str:
    def mark(ok: bool) -> str:
        return "有" if ok else "无"

    ann_hits = info.get("ann_hits") or []
    ann_exts = info.get("ann_exts") or [MITDB_ANN_EXT]
    if ann_hits:
        ann_text = "、".join(f".{e}" for e in ann_hits)
    elif ann_exts:
        ann_text = f"无（期望 {'/'.join('.' + e for e in ann_exts)}）"
    else:
        ann_text = mark(bool(info.get("atr")))
    return (
        f".hea {mark(bool(info.get('hea')))}    "
        f".dat {mark(bool(info.get('dat')))}    "
        f"标注 {ann_text}"
    )


def load_online_record(
    db_name: str,
    record_name: str,
    ann_ext: str | None = None,
) -> DataSourceWfdb:
    db = (db_name or "").strip()
    rec = (record_name or "").strip()
    if not db:
        raise ValueError("请输入数据库名称")
    if is_placeholder_record(rec):
        raise ValueError("请选择一条记录")
    src = DataSourceWfdb()
    if not src.load_from_physionet(rec, db, ann_ext=ann_ext):
        raise RuntimeError(f"在线加载失败：{db} / {rec}")
    return src


def load_local_record(
    dir_path: str,
    record_name: str,
    ann_ext: str | None = None,
) -> DataSourceWfdb:
    rec = (record_name or "").strip()
    if is_placeholder_record(rec):
        raise ValueError("请选择一条记录")
    root = Path(dir_path or "").expanduser()
    if not root.is_dir():
        raise ValueError("请选择有效的本地目录")
    info = inspect_local_record(str(root), rec)
    if not info["hea"]:
        raise FileNotFoundError(f"缺少 .hea：{info['hea_path']}")
    if not info["dat"]:
        raise FileNotFoundError(f"缺少 .dat：{info['dat_path']}")
    src = DataSourceWfdb()
    if not src.load(rec, str(root), ann_ext=ann_ext):
        raise RuntimeError(f"本地加载失败：{root} / {rec}")
    return src
