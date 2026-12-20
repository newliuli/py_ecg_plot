"""
用 wfdb 读取本地 PhysioBank 记录（默认 MIT-BIH Arrhythmia）。

目录示例：
  D:\\physiobank-ecg\\mitdb_1.0.0\\mit-bih-arrhythmia-database-1.0.0
记录由 .hea / .dat / .atr 组成；rdrecord 的 p_signal 已是物理量（mV）。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, time
from pathlib import Path
from time import sleep
from typing import Any, Optional

import numpy as np
import wfdb

from i18n import tr

from ecg_helper import seconds_to_hms_str, seconds_to_hmss_str

MITDB_DIR = r"D:\physiobank-ecg\mitdb_1.0.0\mit-bih-arrhythmia-database-1.0.0"
BIDMC_DIR = r"D:\physiobank-ecg\bidmc_1.0.0"
# D:\physiobank-ecg\bidmc_1.0.0
MITDB_ANN_EXT = "atr"

# 打开 WFDB 时可直接选择的标注者。QT Database 的界点与 .atr 同为 WFDB 标注文件。
WFDB_ANN_CHOICES: tuple[str, ...] = (
    "atr",
    "man",
    "q1c",
    "q2c",
    "qt1",
    "qt2",
    "pu",
    "pu0",
    "pu1",
)
WFDB_ANN_NOTES: dict[str, str] = {
    "atr": "参考心拍",
    "man": "选中心拍",
    "q1c": "人工界点 · 标注者1 · 第二遍",
    "q2c": "人工界点 · 标注者2 · 第二遍",
    "qt1": "人工界点 · 标注者1 · 第一遍",
    "qt2": "人工界点 · 标注者2 · 第一遍",
    "pu": "自动界点 · 双导联",
    "pu0": "自动界点 · 信号0",
    "pu1": "自动界点 · 信号1",
}
WFDB_BOUNDARY_ANNOTATORS = frozenset({"q1c", "q2c", "qt1", "qt2", "pu", "pu0", "pu1"})
# 覆盖全部心拍的自动界点，导入时默认不勾选
WFDB_DENSE_ANNOTATORS = frozenset({"pu", "pu0", "pu1"})
WFDB_ANN_FILE_SUFFIXES = frozenset(
    {".hea", ".dat", ".atr", ".man", ".q1c", ".q2c", ".qt1", ".qt2", ".pu", ".pu0", ".pu1"}
)
# `(` / `)` 的 num：0=P，1=QRS，2=T，3=U
_QT_WAVE_BY_NUM = {0: "p", 1: "N", 2: "t", 3: "u"}


def annotator_menu_label(ext: str) -> str:
    """下拉项：扩展名在前，说明在后。"""
    name = (ext or "").strip().lstrip(".")
    if not name:
        return ""
    note = WFDB_ANN_NOTES.get(name.lower(), "")
    return f"{name}  {note}" if note else name


def annotator_ext_from_menu_label(label: str) -> str | None:
    """从下拉项取扩展名。自动项返回 None。"""
    raw = (label or "").strip()
    auto = tr("common.auto")
    if not raw or raw.startswith("自动") or (auto and raw.startswith(auto)):
        return None
    ext = raw.split()[0].strip().lstrip(".")
    return ext or None


def default_checked_ann_exts(present: list[str]) -> list[str]:
    """存在的类型里，默认勾选参考心拍和人工界点；pu/pu0/pu1 留给手动勾选。"""
    chosen = [ext for ext in present if ext.lower() not in WFDB_DENSE_ANNOTATORS]
    return chosen or list(present)


def resolve_wfdb_record(path: str) -> tuple[str, str] | None:
    """从目录、.hea 或 atr/q1c/pu 等标注文件得到 (目录, 记录名)。"""
    raw = (path or "").strip().strip('"')
    if not raw:
        return None
    p = Path(raw).expanduser()
    if p.is_dir():
        heas = sorted(p.glob("*.hea"))
        if len(heas) == 1:
            return str(heas[0].parent), heas[0].stem
        return None
    suffix = p.suffix.lower()
    if suffix in WFDB_ANN_FILE_SUFFIXES:
        stem = p.name[: -len(suffix)]
        parent = p.parent
    else:
        stem = p.name
        parent = p.parent
    base = parent / stem
    if (
        Path(str(base) + ".hea").is_file()
        or Path(str(base) + ".dat").is_file()
        or any(Path(str(base) + f".{ext}").is_file() for ext in WFDB_ANN_CHOICES)
    ):
        return str(parent), stem
    return None


def read_record_fs(record_base: str) -> float:
    """读头文件采样率。没有 .hea 时返回 0。"""
    try:
        header = wfdb.rdheader(str(record_base))
        return float(getattr(header, "fs", 0) or 0)
    except Exception:
        return 0.0


def format_boundary_marker(
    symbol: str,
    num: int,
    chan: int,
    *,
    with_chan: bool,
) -> str:
    """把界点标成短标签，例如 (p、p、)p、(N、N、)N、t、)t。双导联时末尾加通道号。"""
    sym = (symbol or "").strip()
    if not sym:
        return ""
    if sym in ("(", ")"):
        wave = _QT_WAVE_BY_NUM.get(int(num), "")
        text = f"{sym}{wave}" if wave else sym
    else:
        text = sym
    if with_chan:
        text = f"{text}{int(chan)}"
    return text

# PhysioNet 已下线 /rest/database-list/，wfdb.get_dbs()（含 4.3.1）仍指向该地址，会 404。
# 见 https://github.com/MIT-LCP/wfdb-python/issues/439
PN_PUBLISHED_API = "https://physionet.org/api/v1/project/published/"
PN_S3_BUCKET_URL = "https://physionet-open.s3.amazonaws.com/"
PN_S3_LIST_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
# CPSC2018 12 导联在 CinC 2020 训练集里，没有独立 PhysioNet slug。
PN_DB_ALIASES: dict[str, tuple[str, str]] = {
    "cpsc2018": ("challenge-2020", "training/cpsc_2018/"),
}


def _fetch_physionet_s3_prefixes() -> tuple[list[str], int, bool]:
    """ListBucket delimiter=/，返回 (slugs, http_status, truncated)。"""
    query = urllib.parse.urlencode({"delimiter": "/", "max-keys": "1000"})
    url = f"{PN_S3_BUCKET_URL}?{query}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "python_ecg_plot_wfdb"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        status = resp.status
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    truncated_el = root.find(f"{PN_S3_LIST_NS}IsTruncated")
    truncated = truncated_el is not None and (truncated_el.text or "").lower() == "true"
    slugs: list[str] = []
    for prefix_el in root.findall(f"{PN_S3_LIST_NS}CommonPrefixes"):
        pre = prefix_el.find(f"{PN_S3_LIST_NS}Prefix")
        if pre is not None and pre.text:
            slugs.append(pre.text.rstrip("/"))
    return slugs, status, truncated


def get_physionet_dbs_amazon_s3() -> list[str]:
    """列出 S3 桶 physionet-open 的顶层库名（slug）。"""
    slugs, _, _ = _fetch_physionet_s3_prefixes()
    return slugs


def save_physionet_s3_dbs(path: str | Path = "amazon_s3_dbs.txt") -> Path:
    """把 S3 顶层库名写入本地 txt（默认 amazon_s3_dbs.txt）。"""
    slugs, status, truncated = _fetch_physionet_s3_prefixes()
    out = Path(path)
    lines = [
        "# PhysioNet open data on AWS S3",
        f"# {PN_S3_BUCKET_URL}?delimiter=/",
        "# 无 delimiter 的默认列表每次最多 1000 个对象且 IsTruncated=true，不是完整库目录。",
        f"# 本文件用 delimiter=/ 列出全部顶层前缀（数据库 slug），共 {len(slugs)} 个。",
        f"# HTTP {status}, truncated={truncated}",
        "",
        *slugs,
        "",
    ]
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def _s3_list_xml(params: dict[str, str]) -> ET.Element:
    req = urllib.request.Request(
        f"{PN_S3_BUCKET_URL}?{urllib.parse.urlencode(params)}",
        headers={"User-Agent": "python_ecg_plot_wfdb"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return ET.fromstring(resp.read())


def list_physionet_s3_objects(prefix: str) -> list[tuple[str, int]]:
    prefix = prefix.lstrip("/").replace("\\", "/")
    objects: list[tuple[str, int]] = []
    token: Optional[str] = None
    while True:
        params = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
        if token:
            params["continuation-token"] = token
        root = _s3_list_xml(params)
        for contents in root.findall(f"{PN_S3_LIST_NS}Contents"):
            key_el = contents.find(f"{PN_S3_LIST_NS}Key")
            size_el = contents.find(f"{PN_S3_LIST_NS}Size")
            if key_el is None or not key_el.text or key_el.text.endswith("/"):
                continue
            size = int(size_el.text) if size_el is not None and size_el.text else 0
            objects.append((key_el.text, size))
        truncated_el = root.find(f"{PN_S3_LIST_NS}IsTruncated")
        truncated = truncated_el is not None and (truncated_el.text or "").lower() == "true"
        if not truncated:
            break
        next_el = root.find(f"{PN_S3_LIST_NS}NextContinuationToken")
        token = next_el.text if next_el is not None else None
        if not token:
            break
    return objects


def _http_download_file(url: str, dest: Path, expected_size: Optional[int] = None) -> str:
    if dest.is_file() and dest.stat().st_size > 0:
        if expected_size is None or dest.stat().st_size == expected_size:
            return "skip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_err: Optional[Exception] = None
    for attempt in range(4):
        tmp = dest.with_name(f"{dest.name}.{os.getpid()}.{attempt}.part")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "python_ecg_plot_wfdb"})
            with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as f:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
            os.replace(str(tmp), str(dest))
            return "ok"
        except Exception as e:
            last_err = e
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            delay = 15 * (attempt + 1) if isinstance(e, urllib.error.HTTPError) and e.code in (403, 429, 502, 503) else 0.8 * (attempt + 1)
            sleep(delay)
    assert last_err is not None
    raise last_err


def _download_url_items(
    items: list[tuple[str, str, Optional[int]]],
    dest_root: Path,
    *,
    workers: int = 2,
    label: str = "",
) -> None:
    dest_root.mkdir(parents=True, exist_ok=True)
    known = [size for _, _, size in items if size]
    size_note = f", {sum(known) / (1024 * 1024):.1f} MB" if known else ""
    print(f"{label}{len(items)} 个文件{size_note} -> {dest_root}")

    def _one(item: tuple[str, str, Optional[int]]) -> str:
        rel, url, size = item
        return _http_download_file(url, dest_root / rel.replace("/", os.sep), size)

    ok = skip = fail = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_one, item): item[0] for item in items}
        done = 0
        for fut in as_completed(futs):
            done += 1
            rel = futs[fut]
            try:
                status = fut.result()
            except Exception as e:
                fail += 1
                print(f"fail {rel}: {e}")
            else:
                if status == "skip":
                    skip += 1
                else:
                    ok += 1
            if done % 200 == 0 or done == len(items):
                print(f"{done}/{len(items)} downloaded={ok} skip={skip} fail={fail}")
    if fail:
        raise RuntimeError(f"下载失败 {fail} 个文件: {label or dest_root}")


def download_physionet_s3_prefix(prefix: str, dl_dir: str | Path, *, workers: int = 8) -> None:
    prefix = prefix.lstrip("/").replace("\\", "/")
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    objects = list_physionet_s3_objects(prefix)
    if not objects:
        raise FileNotFoundError(f"S3 前缀为空: {PN_S3_BUCKET_URL}{prefix}")
    items = [
        (
            key[len(prefix) :] if key.startswith(prefix) else key,
            PN_S3_BUCKET_URL + urllib.parse.quote(key, safe="/"),
            size,
        )
        for key, size in objects
    ]
    _download_url_items(items, Path(dl_dir), workers=workers, label=f"S3 {prefix}: ")


def _cpsc2018_file_items(version: str = "1.0.2") -> list[tuple[str, str, Optional[int]]]:
    base = f"https://physionet.org/files/challenge-2020/{version}/training/cpsc_2018"
    items: list[tuple[str, str, Optional[int]]] = []
    for i in range(1, 6878):
        rec = f"A{i:04d}"
        group = i // 1000 + 1
        for ext in (".hea", ".mat"):
            rel = f"g{group}/{rec}{ext}"
            items.append((rel, f"{base}/{rel}", None))
    return items


def download_cpsc2018(dl_dir: str = "./cpsc2018") -> None:
    """下载 CPSC2018 12 导联：优先 S3，否则只拉 challenge-2020 的 cpsc_2018 子集。"""
    s3_prefix = "challenge-2020/1.0.2/training/cpsc_2018/"
    try:
        download_physionet_s3_prefix(s3_prefix, dl_dir)
        return
    except FileNotFoundError as e:
        print(e)
        print("Amazon S3 无 CPSC2018，改从 PhysioNet files 只下 training/cpsc_2018")
    _download_url_items(_cpsc2018_file_items(), Path(dl_dir), workers=2, label="PhysioNet cpsc_2018: ")


def get_physionet_dbs() -> list[list[str]]:
    """列出 PhysioNet 已发布数据库，返回 [[slug, title], ...]，形状与旧 wfdb.get_dbs() 一致。"""
    req = urllib.request.Request(
        PN_PUBLISHED_API,
        headers={
            "User-Agent": "python_ecg_plot_wfdb",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    dbs: list[list[str]] = []
    seen: set[str] = set()
    for item in payload:
        if item.get("resource_type") != "Database":
            continue
        if not item.get("is_latest_version", True):
            continue
        slug = str(item.get("slug") or "")
        title = str(item.get("title") or "")
        if not slug or slug in seen:
            continue
        seen.add(slug)
        dbs.append([slug, title])
    dbs.sort()
    return dbs


def get_physionet_existing_records(db: str) -> list[str]:
    """返回服务器上真实存在的记录（.hea 出现在 SHA256SUMS 中）。

    部分库的 RECORDS 含空条目（如 cpsc2021 的 data_51_7），
    wfdb.dl_database / get_record_list 会按 RECORDS 去拉 .hea 然后 404。
    """
    from wfdb.io import download as wfdb_download

    version = wfdb_download.get_version(db)
    url = f"{wfdb_download.PN_INDEX_URL}{db}/{version}/SHA256SUMS.txt"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "python_ecg_plot_wfdb"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            text = resp.read().decode("utf-8", "replace")
    except Exception:
        return list(wfdb.get_record_list(db))

    recs: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        name = parts[-1].replace("\\", "/")
        if not name.endswith(".hea"):
            continue
        rec = name[:-4]
        if rec in seen:
            continue
        seen.add(rec)
        recs.append(rec)
    return recs


def download_physionet_database(db: str, dl_dir: str, records: Optional[list[str]] = None) -> None:
    """下载 PhysioNet 库；默认跳过 RECORDS 里不存在的条目。"""
    alias = PN_DB_ALIASES.get(db)
    if alias is not None:
        real_db, prefix = alias
        print(f"{db} 不是独立 PhysioNet 库，对应 {real_db}/{prefix}")
        if db == "cpsc2018":
            download_cpsc2018(dl_dir)
            return
        db = real_db
        if records is None:
            records = [
                rec
                for rec in get_physionet_existing_records(db)
                if rec.replace("\\", "/").startswith(prefix)
            ]
    if records is None:
        listed = list(wfdb.get_record_list(db))
        existing = get_physionet_existing_records(db)
        missing = [r for r in listed if r not in set(existing)]
        if missing:
            print(f"{db}: RECORDS 有 {len(listed)} 条，实际 .hea {len(existing)} 条，跳过 {len(missing)} 条空记录")
            for r in missing:
                print(f"  skip {r}")
        records = existing
    wfdb.dl_database(db, dl_dir=dl_dir, records=records)

# MIT-BIH 非心拍符号（节律/信号质量等），其余视为心拍
MITDB_NON_BEAT = set(list("[]!x()ptu`'^|~+sT*D=\"@"))

_ANNOTATORS_FILE_NAMES = ("ANNOTATORS", "annotators", "ANNOTATORS.txt")
_PHYSIONET_ANNOTATORS_CACHE: dict[str, list[str]] = {}
# 多扩展名时优先尝试的顺序（其余保持 ANNOTATORS 原序）
_ANN_EXT_PREFER = ("atr", "ecg", "qrs", "qrsc", "event")


def parse_annotators_text(text: str) -> list[str]:
    """解析 ANNOTATORS 文件正文，返回扩展名列表（不含点）。"""
    out: list[str] = []
    seen: set[str] = set()
    for line in (text or "").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        ext = raw.split("\t")[0].split()[0].strip().lstrip(".")
        if not ext or ext.lower() in seen:
            continue
        seen.add(ext.lower())
        out.append(ext)
    return out


def prefer_annotator_extensions(exts: list[str]) -> list[str]:
    """ANNOTATORS 扩展名排序：常见心拍/节律优先，其余保持原相对顺序。"""
    rank = {name: i for i, name in enumerate(_ANN_EXT_PREFER)}
    indexed = list(enumerate(exts))
    indexed.sort(
        key=lambda pair: (
            rank.get(pair[1].lower(), len(_ANN_EXT_PREFER)),
            pair[0],
        )
    )
    return [ext for _, ext in indexed]


def get_physionet_annotators(db: str) -> list[str]:
    """读取 PhysioNet 库 ANNOTATORS（带版本路径）。无文件则返回空列表。"""
    from wfdb.io import download as wfdb_download

    slug = (db or "").strip().replace("\\", "/").split("/")[0]
    if not slug:
        return []
    cached = _PHYSIONET_ANNOTATORS_CACHE.get(slug.lower())
    if cached is not None:
        return list(cached)
    try:
        version = wfdb_download.get_version(slug)
        url = f"{wfdb_download.PN_INDEX_URL}{slug}/{version}/ANNOTATORS"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "python_ecg_plot_wfdb"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            text = resp.read().decode("utf-8", "replace")
        exts = parse_annotators_text(text)
    except Exception:
        exts = []
    _PHYSIONET_ANNOTATORS_CACHE[slug.lower()] = exts
    return list(exts)


def find_annotators_file(dir_path: str | Path) -> Path | None:
    root = Path(dir_path)
    if not root.is_dir():
        return None
    seen: set[str] = set()
    for name in _ANNOTATORS_FILE_NAMES:
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        path = root / name
        if path.is_file():
            return path
    return None


def get_local_annotators(dir_path: str | Path) -> list[str]:
    """读取本地库根目录 ANNOTATORS；无则返回空列表。"""
    path = find_annotators_file(dir_path)
    if path is None:
        return []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return parse_annotators_text(text)


def resolve_annotator_extensions(
    *,
    pn_dir: str | None = None,
    dir_path: str | Path | None = None,
    ann_ext: str | None = None,
) -> list[str]:
    """决定尝试哪些标注扩展名：显式优先，否则按库 ANNOTATORS，再回退 atr。"""
    if ann_ext:
        ext = str(ann_ext).strip().lstrip(".")
        return [ext] if ext else [MITDB_ANN_EXT]
    exts: list[str] = []
    if pn_dir:
        exts = get_physionet_annotators(pn_dir)
    elif dir_path is not None:
        exts = get_local_annotators(dir_path)
    if not exts:
        return [MITDB_ANN_EXT]
    return prefer_annotator_extensions(exts)


def _record_base(dir_path: str, record_name: str) -> str:
    """返回 wfdb 可用的记录路径（不含扩展名）。"""
    name = record_name
    if name.lower().endswith(".hea"):
        name = name[:-4]
    p = Path(dir_path) / name
    return str(p)


def normalize_physionet_record_path(
    record_name: str, pn_dir: str
) -> tuple[str, str]:
    """把 RECORDS 中的子目录并入 pn_dir，供 wfdb 在线读取。

    wfdb.rdrecord / rdheader 在设置 pn_dir 时会用 os.path.split 只取 basename，
    丢掉前缀目录，例如 data/001c → 请求 .../staffiii/.../001c.hea 而 404。
    正确拼法：record_name=001c，pn_dir=staffiii/data。
    """
    rec = (record_name or "").strip().replace("\\", "/")
    db = (pn_dir or "").strip().replace("\\", "/")
    if rec.lower().endswith(".hea"):
        rec = rec[:-4]
    if "/" in rec:
        sub, base = rec.rsplit("/", 1)
        if base:
            db = f"{db}/{sub}" if db else sub
            rec = base
    return rec, db


class WfdbHelper:
    """读取 wfdb 文件：列出记录、rdrecord / rdann。"""

    _annotation: wfdb.Annotation | None = None
    _record: wfdb.Record | wfdb.MultiRecord | None = None
    _load_ok: bool = False
    _file_size: int = 0

    def __init__(self, dir_path: str = MITDB_DIR):
        self._dir_path = dir_path
        self._record_name = ""
        self._record = None
        self._annotation = None
        self._ann_ext = ""
        self._load_ok = False
        self._file_size = 0

    def get_dir_path(self) -> str:
        return self._dir_path

    def set_dir_path(self, dir_path: str) -> None:
        self._dir_path = dir_path

    def list_records(self, dir_path: Optional[str] = None) -> list[str]:
        """只扫目录下一层 *.hea，不含 x_mitdb 等子目录。"""
        root = Path(dir_path or self._dir_path)
        if not root.is_dir():
            return []
        return sorted(p.stem for p in root.glob("*.hea"))

    def get_ann_ext(self) -> str:
        return self._ann_ext

    def load_annotation_only(self, record_base: str, ext: str) -> bool:
        """只读一条标注，不读信号。成功时 get_ann_ext / get_*_annotations 可用。"""
        name = str(ext or "").strip().lstrip(".")
        self._annotation = None
        self._ann_ext = ""
        self._record_name = Path(record_base).name
        if not name:
            return False
        self._load_annotation(str(record_base), candidates=[name])
        return bool(self._ann_ext)

    def _load_annotation(
        self,
        record_ref: str,
        *,
        pn_dir: str | None = None,
        candidates: list[str],
    ) -> None:
        self._annotation = None
        self._ann_ext = ""
        last_err: Exception | None = None
        for ext in candidates:
            try:
                if pn_dir is not None:
                    self._annotation = wfdb.rdann(record_ref, ext, pn_dir=pn_dir)
                else:
                    self._annotation = wfdb.rdann(record_ref, ext)
                self._ann_ext = ext
                return
            except Exception as exc:
                last_err = exc
                continue
        if last_err is not None:
            print(f"wfdb.rdann 失败: {last_err}")

    def load_from_physionet(
        self,
        record_name: str,
        pn_dir: str,
        ann_ext: str | None = None,
    ) -> bool:
        """
        从PhysioNet加载WFDB文件，record_name为文件名，pn_dir为PhysioNet目录
        返回True表示加载成功，False表示加载失败。
        ann_ext 为空时按库 ANNOTATORS 筛选扩展名（如 atr / event）。
        """
        rec, db = normalize_physionet_record_path(record_name, pn_dir)
        self._dir_path = pn_dir
        self._load_ok = False
        self._record = None
        self._annotation = None
        self._ann_ext = ""
        self._record_name = record_name

        try:
            self._record = wfdb.rdrecord(rec, pn_dir=db)
        except Exception as e:
            print(f"wfdb.rdrecord 失败: {e}")
            return False

        self._file_size = 0
        candidates = resolve_annotator_extensions(pn_dir=pn_dir, ann_ext=ann_ext)
        self._load_annotation(rec, pn_dir=db, candidates=candidates)

        self._load_ok = self._record is not None
        return self._load_ok

    def load(
        self,
        record_name: str,
        dir_path: Optional[str] = None,
        *,
        ann_ext: str | None = None,
    ) -> bool:
        directory = dir_path or self._dir_path
        self._dir_path = directory
        self._load_ok = False
        self._record = None
        self._annotation = None
        self._ann_ext = ""
        self._record_name = record_name

        rec_path = _record_base(directory, record_name)
        hea = Path(rec_path + ".hea")
        if not hea.is_file():
            print(f"WFDB 头文件不存在: {hea}")
            return False

        try:
            self._record = wfdb.rdrecord(rec_path)
        except Exception as e:
            print(f"wfdb.rdrecord 失败: {e}")
            return False

        candidates = resolve_annotator_extensions(dir_path=directory, ann_ext=ann_ext)
        self._file_size = 0
        for ext in (".hea", ".dat", *[f".{e}" for e in candidates]):
            fp = Path(rec_path + ext)
            if fp.is_file():
                self._file_size += fp.stat().st_size

        self._load_annotation(rec_path, candidates=candidates)

        self._load_ok = self._record is not None
        return self._load_ok

    def get_load_ok(self) -> bool:
        return self._load_ok

    def get_record_name(self) -> str:
        return Path(self._record_name).stem

    def get_file_size(self) -> int:
        return self._file_size

    def get_record(self):
        return self._record

    def get_annotation(self):
        return self._annotation

    def get_base_datetime(self) -> datetime | None:
        """头文件中的记录起始日历时间；无日期则返回 None。"""
        rec = self._record
        if rec is None:
            return None
        dt = getattr(rec, "base_datetime", None)
        if dt is not None:
            return dt
        base_date = getattr(rec, "base_date", None)
        base_time = getattr(rec, "base_time", None)
        if base_date is not None and base_time is not None:
            return datetime.combine(base_date, base_time)
        if base_date is not None:
            return datetime.combine(base_date, time(0, 0, 0))
        return None

    def get_fs(self) -> float:
        if self._record is None:
            return 0.0
        return float(getattr(self._record, "fs", 0) or 0)

    def get_sig_name(self) -> list[str]:
        if self._record is None:
            return []
        names = getattr(self._record, "sig_name", None)
        if names:
            return [str(n).rstrip(", ").strip() or str(n) for n in names]
        nsig = int(getattr(self._record, "nsig", 0) or 0)
        return [f"ch{i + 1}" for i in range(nsig)]

    def get_sample_count(self) -> int:
        sig = self._p_signal()
        return 0 if sig is None else int(sig.shape[0])

    def get_seconds(self) -> float:
        fs = self.get_fs()
        n = self.get_sample_count()
        if fs <= 0 or n <= 0:
            return 0.0
        return n / fs

    def get_channel_mv(self, channel: int) -> np.ndarray:
        sig = self._p_signal()
        if sig is None:
            return np.array([], dtype=np.float64)
        return np.asarray(sig[:, channel], dtype=np.float64)

    def get_beat_annotations(self) -> list[tuple[int, str]]:
        """心拍注释：(sample_index, symbol)。"""
        ann = self._annotation
        if ann is None:
            return []
        samples = getattr(ann, "sample", None)
        symbols = getattr(ann, "symbol", None)
        if samples is None or symbols is None:
            return []
        out: list[tuple[int, str]] = []
        for i, samp in enumerate(samples):
            sym = str(symbols[i]) if i < len(symbols) else ""
            if not sym or sym in MITDB_NON_BEAT:
                continue
            out.append((int(samp), sym))
        return out

    def get_wave_annotations(self) -> list[tuple[int, str]]:
        """波形界点：(sample_index, 短标签)。仅 q1c/qt1/pu 等界点标注者。"""
        if self._ann_ext.lower() not in WFDB_BOUNDARY_ANNOTATORS:
            return []
        ann = self._annotation
        if ann is None:
            return []
        samples = getattr(ann, "sample", None)
        symbols = getattr(ann, "symbol", None)
        if samples is None or symbols is None:
            return []
        nums = getattr(ann, "num", None)
        chans = getattr(ann, "chan", None)
        n = len(samples)
        chan_ids: set[int] = set()
        if chans is not None:
            for i in range(min(n, len(chans))):
                chan_ids.add(int(chans[i]))
        with_chan = len(chan_ids) > 1
        out: list[tuple[int, str]] = []
        for i, samp in enumerate(samples):
            sym = str(symbols[i]) if i < len(symbols) else ""
            num = int(nums[i]) if nums is not None and i < len(nums) else 0
            chan = int(chans[i]) if chans is not None and i < len(chans) else 0
            label = format_boundary_marker(sym, num, chan, with_chan=with_chan)
            if label:
                out.append((int(samp), label))
        return out

    def get_rhythm_annotations(self) -> list[tuple[int, str]]:
        """节律注释：'+' 且 aux_note 非空，如 (N、(AFIB。"""
        ann = self._annotation
        if ann is None:
            return []
        samples = getattr(ann, "sample", None)
        symbols = getattr(ann, "symbol", None)
        aux = getattr(ann, "aux_note", None)
        if samples is None:
            return []
        out: list[tuple[int, str]] = []
        for i, samp in enumerate(samples):
            note = ""
            if aux is not None and i < len(aux) and aux[i]:
                note = str(aux[i]).replace("\x00", "").strip()
            if not note:
                continue
            out.append((int(samp), note))
        return out

    def _p_signal(self) -> Optional[np.ndarray]:
        rec = self._record
        if rec is None:
            return None
        sig = getattr(rec, "p_signal", None)
        if sig is None:
            sig = getattr(rec, "d_signal", None)
        if sig is None:
            return None
        return np.asarray(sig)

def test_wfdb():
    # 1) 查看数据库列表（勿用 wfdb.get_dbs()，旧 REST 已 404）
    # dbs = get_physionet_dbs()
    # print(f"PhysioNet databases: {len(dbs)}")
    # print(dbs[:20])
    # 2) 查看某个数据库中的记录
    dbname = "mitdb"
    record_name = '100'
    dbname = "bidmc"
    record_name = 'bidmc01'
    dbname = 'challenge-2020/training/cpsc_2018/g1'
    record_name = 'A0001'
    # records = wfdb.get_record_list(dbname)
    # print(records[:10])
    # 3) 读取某条记录
    # record = wfdb.rdrecord('100', pn_dir='mitdb')
    record = wfdb.rdrecord(record_name, pn_dir=dbname)
    print(f"fs: {record.fs}")
    print(f"n_sig: {record.n_sig}")
    print(f"sig_len: {record.sig_len}")
    print(f"sig_name: {record.sig_name}")


def test_save_s3_dbs():
    print_list = True
    write_file = True
    write_file = False
    if print_list:
        slugs = get_physionet_dbs_amazon_s3()
        print(f"PhysioNet databases: {len(slugs)}")
        print(slugs)
    if write_file:
        path = save_physionet_s3_dbs("amazon_s3_dbs.txt")
        slugs = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
        print(f"wrote {path} ({len(slugs)} slugs)")


def test_download_wfdb():
    # cpsc2021 的 RECORDS 含 11 条服务器上没有的记录，直接 dl_database 会 404。
    # download_physionet_database("cpsc2021", dl_dir="./cpsc2021")
    # download_physionet_database("challenge-2020", dl_dir="./challenge-2020")
    download_physionet_database("cpsc2018", dl_dir="./cpsc2018")
    # download_physionet_database("bidmc", dl_dir="./bidmc")
    # download_physionet_database("mitdb", dl_dir="./mitdb")


def test_wfdb_load():
    directory = MITDB_DIR
    print(f"WFDB 目录: {directory}")
    helper = WfdbHelper(directory)
    records = helper.list_records()
    print(f"记录数: {len(records)}")
    print(f"记录: {', '.join(records[:12])}{' ...' if len(records) > 12 else ''}")

    rec_name = "100" if "100" in records else (records[0] if records else "")
    if not rec_name:
        print("目录下没有 .hea 记录")
        raise SystemExit(1)

    ok = helper.load(rec_name)
    if not ok:
        print(f"加载失败: {rec_name}")
        raise SystemExit(1)

    duration = seconds_to_hms_str(int(helper.get_seconds()))
    print(
        f"记录 {helper.get_record_name()} 加载成功，"
        f"采样率：{helper.get_fs():.0f}Hz，"
        f"通道：{helper.get_sig_name()}，"
        f"点数：{helper.get_sample_count()}，"
        f"时长：{duration}，"
        f"心拍：{len(helper.get_beat_annotations())}，"
        f"节律：{len(helper.get_rhythm_annotations())}"
    )
    beats = helper.get_beat_annotations()
    if beats:
        i0, s0 = beats[0]
        t0 = i0 / helper.get_fs()
        print(f"首条心拍：index={i0}, t={seconds_to_hmss_str(t0)}, {s0}")
    rhythms = helper.get_rhythm_annotations()
    if rhythms:
        print(f"首条节律：index={rhythms[0][0]}, {rhythms[0][1]}")
def test_wfdb_plot():
    pn_dir = "mitdb"
    record_name = '100'
    record = wfdb.rdrecord(record_name, pn_dir=pn_dir)
    print(f"fs: {record.fs}")
    print(f"n_sig: {record.n_sig}")
    print(f"sig_len: {record.sig_len}")
    print(f"sig_name: {record.sig_name}")
    annotation = wfdb.rdann(record_name, "atr", pn_dir=pn_dir)
    print(f"annotation: {annotation}")
    wfdb.plot_wfdb(record, annotation=annotation)
    pass
def test_wfdb_qrs():
    from wfdb import processing

    pn_dir = "mitdb"
    record_name = "100"
    plot_seconds = 10
    header = wfdb.rdheader(record_name, pn_dir=pn_dir)
    fs = float(header.fs)
    sampto = int(round(plot_seconds * fs))
    record = wfdb.rdrecord(
        record_name, pn_dir=pn_dir, channels=[0], sampfrom=0, sampto=sampto
    )
    sig = np.asarray(record.p_signal[:, 0], dtype=np.float64)
    qrs_inds = np.asarray(
        processing.xqrs_detect(sig=sig, fs=fs, verbose=False), dtype=int
    )
    print(f"fs={fs:.0f} Hz, samples={len(sig)}, qrs={len(qrs_inds)}")
    if len(qrs_inds):
        print(f"samples: {qrs_inds}")
        print(f"times (s): {(qrs_inds / fs).round(3)}")
    qrs_ann = wfdb.Annotation(
        record_name=record_name,
        extension="qrs",
        sample=qrs_inds,
        symbol=["N"] * len(qrs_inds),
        chan=np.zeros(len(qrs_inds), dtype=int),
        fs=fs,
    )
    wfdb.plot_wfdb(
        record=record,
        annotation=qrs_ann,
        plot_sym=True,
        title=f"{record_name} XQRS 0-{plot_seconds}s",
    )

if __name__ == "__main__":
    # test_wfdb()
    # test_wfdb_plot()
    test_wfdb_qrs()
    # test_download_wfdb()
    # test_save_s3_dbs()
    # test_wfdb_load()

