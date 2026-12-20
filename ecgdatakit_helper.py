"""ECGDataKit 读取封装：HL7 aECG / Sierra / MUSE / EDF / DICOM / ISHNE / SCP 等。

SCP 绕过 Kit 把 Section 0 CRC 当成 ID 的偏移错误，并按 ECGToolkit 还原差分。
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any

import numpy as np

_KIT_INCREMENT_RE = re.compile(
    r'increment[^>]*value=["\']([0-9.]+)["\'][^>]*unit=["\']([^"\']+)["\']',
    re.I,
)
_KIT_INCREMENT_RE_FLIP = re.compile(
    r'increment[^>]*unit=["\']([^"\']+)["\'][^>]*value=["\']([0-9.]+)["\']',
    re.I,
)
_COMMON_ECG_HZ = (100, 125, 128, 200, 250, 256, 360, 500, 1000)

# EN 1064 / SCP-ECG：1–8 为 I/II/V1–V6，61–64 为 III/aVR/aVL/aVF。
_SCP_LEAD_LABELS = {
    1: "I", 2: "II", 3: "V1", 4: "V2", 5: "V3", 6: "V4", 7: "V5", 8: "V6",
    9: "III", 10: "aVR", 11: "aVL", 12: "aVF",
    61: "III", 62: "aVR", 63: "aVL", 64: "aVF",
}

_KIT_MISSING_MSG = (
    "当前 Python 环境未安装 ECGDataKit。\n"
    '请在该环境执行: pip install "ecgdatakit[holter,dicom]"'
)


def _snap_ecg_hz(hz: float) -> int:
    if hz <= 0:
        return 0
    for cand in _COMMON_ECG_HZ:
        if abs(hz - cand) / cand <= 0.02:
            return cand
    return int(round(hz))


def _hz_from_increment(value: float, unit: str | None) -> int:
    if value <= 0:
        return 0
    u = (unit or "").strip().lower()
    if u == "s":
        return _snap_ecg_hz(1.0 / value)
    if u == "ms":
        return _snap_ecg_hz(1000.0 / value)
    if u in ("us", "µs", "μs"):
        return _snap_ecg_hz(1_000_000.0 / value)
    if value < 1:
        return _snap_ecg_hz(1.0 / value)
    return _snap_ecg_hz(1_000_000.0 / value)


def _hz_from_aecg_xml(file_path: str) -> int:
    raw = Path(file_path).read_bytes()[:400_000]
    if raw.startswith(b"\xff\xfe"):
        text = raw.decode("utf-16le", errors="ignore")
    elif raw.startswith(b"\xfe\xff"):
        text = raw.decode("utf-16be", errors="ignore")
    else:
        text = raw.decode("utf-8", errors="ignore")
    m = _KIT_INCREMENT_RE.search(text)
    if m:
        return _hz_from_increment(float(m.group(1)), m.group(2))
    m = _KIT_INCREMENT_RE_FLIP.search(text)
    if m:
        return _hz_from_increment(float(m.group(2)), m.group(1))
    return 0


def _scp_header_ok(head: bytes, file_size: int | None = None) -> bool:
    """记录头 6 字节 + Section 0 的 Section ID（uint16，offset 8）为 0。"""
    if len(head) < 14:
        return False
    rec_len = int.from_bytes(head[2:6], "little")
    if rec_len < 16 or rec_len > 50_000_000:
        return False
    if file_size is not None and rec_len != file_size:
        return False
    return int.from_bytes(head[8:10], "little") == 0


def _scp_read_bit(data: bytes, bit_pos: int) -> int:
    return (data[bit_pos >> 3] >> (7 - (bit_pos & 7))) & 1


def _scp_apply_difference(diffs: list[int], encoding_flag: int) -> list[int]:
    """与 ECGToolkit SCPSection2.Decode 一致：0 原始，1 一阶差分，2 二阶差分。"""
    if encoding_flag == 2:
        if len(diffs) < 2:
            return list(diffs)
        out = [diffs[0], diffs[1]]
        for i in range(2, len(diffs)):
            out.append(diffs[i] + (out[-1] << 1) - out[-2])
        return out
    if encoding_flag == 1:
        if not diffs:
            return []
        out = [diffs[0]]
        for i in range(1, len(diffs)):
            out.append(out[-1] + diffs[i])
        return out
    return list(diffs)


def _scp_inhouse_decode(data: bytes, num_samples: int, difference: int) -> list[int]:
    """ECGToolkit SCPSection2.InhouseDecode：默认 Huffman 表 + 差分还原。"""
    samples = [0] * max(0, num_samples)
    if not data or num_samples <= 0:
        return samples
    total_bits = len(data) * 8
    current_bit = 0
    current_time = 0
    max_ones = 9
    while current_bit < total_bits and current_time < num_samples:
        started = current_bit
        limit = current_bit + max_ones
        while (
            current_bit < limit
            and current_bit < total_bits
            and _scp_read_bit(data, current_bit)
        ):
            current_bit += 1
        count = current_bit - started
        if count != max_ones:
            current_bit += 1
        if current_bit >= total_bits:
            break
        if count >= max_ones:
            extra = 8 if _scp_read_bit(data, current_bit) == 0 else 16
            current_bit += 1
            stop = current_bit + extra
            if stop > total_bits:
                break
            value = 0
            first = current_bit
            while current_bit < stop:
                value = (value << 1) | _scp_read_bit(data, current_bit)
                if current_bit == first and value != 0:
                    value = -1
                current_bit += 1
            count = value
        elif count != 0:
            if current_bit >= total_bits:
                break
            if _scp_read_bit(data, current_bit):
                count = -count
            current_bit += 1
        if difference == 0:
            samples[current_time] = count
        elif difference == 1:
            samples[current_time] = (
                count if current_time == 0 else count + samples[current_time - 1]
            )
        elif difference == 2:
            if current_time < 2:
                samples[current_time] = count
            else:
                samples[current_time] = (
                    count + (samples[current_time - 1] << 1) - samples[current_time - 2]
                )
        else:
            return []
        current_time += 1
    return samples


def _scp_decode_section_leads(
    data: bytes,
    offset: int,
    length: int,
    lead_defs: list[dict],
    use_default_huffman: bool,
    *,
    use_lead_sample_count: bool,
):
    """按 ECGToolkit Section 5/6 规则解码 Huffman + 差分。"""
    from ecgdatakit.models import Lead
    from ecgdatakit.parsing.parsers.scp_ecg import _read_u16

    header_size = 16
    pos = offset + header_size
    end = min(offset + length, len(data))
    if pos + 6 > end:
        return []

    avm = _read_u16(data, pos)
    sample_time = _read_u16(data, pos + 2)
    encoding_flag = data[pos + 4]
    compression = data[pos + 5] if pos + 5 < end else 0
    pos += 6
    sampling_rate = int(1_000_000 / sample_time) if sample_time > 0 else 500

    num_leads = len(lead_defs) if lead_defs else 1
    lead_byte_lengths: list[int] = []
    for _ in range(num_leads):
        if pos + 2 > end:
            break
        lead_byte_lengths.append(_read_u16(data, pos))
        pos += 2

    leads: list = []
    for i, stored_len in enumerate(lead_byte_lengths):
        byte_len = stored_len
        if pos + byte_len > len(data):
            byte_len = len(data) - pos
        if byte_len <= 0:
            continue
        lead_data = data[pos: pos + byte_len]
        if use_lead_sample_count and i < len(lead_defs):
            num_samples = (
                lead_defs[i]["end_sample"] - lead_defs[i]["start_sample"] + 1
            )
        else:
            num_samples = byte_len // 2 if not use_default_huffman else byte_len * 4

        if use_default_huffman and compression == 0:
            samples_list = _scp_inhouse_decode(
                lead_data, num_samples, encoding_flag
            )
        else:
            diffs = [
                int.from_bytes(lead_data[j:j + 2], "little", signed=True)
                for j in range(0, min(len(lead_data), num_samples * 2), 2)
            ]
            samples_list = _scp_apply_difference(diffs, encoding_flag)
        avm_f = float(avm) if avm > 0 else 1.0
        res = avm_f / 1000.0
        label = lead_defs[i]["label"] if i < len(lead_defs) else f"Lead{i}"
        raw = res != 1.0
        leads.append(Lead(
            label=label,
            samples=np.array(samples_list, dtype=np.float64),
            sampling_rate=sampling_rate,
            resolution=res,
            resolution_unit="uV",
            adc_resolution=avm_f,
            adc_resolution_unit="nV",
            units="" if raw else "uV",
            is_raw=raw,
        ))
        pos += stored_len
    return leads


def _parse_scp_with_kit_fix(file_path: Path):
    """绕过 ECGDataKit 的 Section 0 偏移错误，并按 ECGToolkit 还原差分。"""
    from ecgdatakit.parsing.parsers.scp_ecg import SCPECGParser

    class _FixedSCPECGParser(SCPECGParser):
        def _parse_section0(self, data, sections) -> None:
            if len(data) < 16:
                raise ValueError("SCP 文件过短")
            if int.from_bytes(data[8:10], "little") != 0:
                raise ValueError("offset 8 不是 Section 0")
            sec0_len = int.from_bytes(data[10:14], "little")
            ptr_offset = 22
            ptr_end = 6 + sec0_len
            while ptr_offset + 10 <= ptr_end and ptr_offset + 10 <= len(data):
                section_id = int.from_bytes(data[ptr_offset:ptr_offset + 2], "little")
                section_length = int.from_bytes(data[ptr_offset + 2:ptr_offset + 6], "little")
                section_index = int.from_bytes(data[ptr_offset + 6:ptr_offset + 10], "little")
                if section_length > 0 and section_index > 0:
                    sections[section_id] = (section_index - 1, section_length)
                ptr_offset += 10

        def _parse_section3(self, data, offset, length):
            num_leads, lead_defs = super()._parse_section3(data, offset, length)
            for item in lead_defs:
                lid = int(item.get("lead_id") or 0)
                if lid in _SCP_LEAD_LABELS:
                    item["label"] = _SCP_LEAD_LABELS[lid]
            return num_leads, lead_defs

        def _parse_section5(self, data, offset, length, lead_defs, use_default_huffman):
            return _scp_decode_section_leads(
                data, offset, length, lead_defs, use_default_huffman,
                use_lead_sample_count=False,
            )

        def _parse_section6(self, data, offset, length, lead_defs, use_default_huffman):
            return _scp_decode_section_leads(
                data, offset, length, lead_defs, use_default_huffman,
                use_lead_sample_count=True,
            )

    return _FixedSCPECGParser().parse(file_path)


def parse_ecgdatakit_record(file_path: str):
    """解析文件，返回 ECGDataKit record。无法识别则抛 ValueError / ImportError。"""
    from ecgdatakit import FileParser
    from ecgdatakit.parsing.parsers.sierra_xml import SierraXMLParser

    path = Path(file_path)
    head = path.read_bytes()[:4096]
    if _scp_header_ok(head, path.stat().st_size):
        return _parse_scp_with_kit_fix(path)
    try:
        return FileParser().parse(path)
    except ValueError:
        pass
    text = ""
    if head.startswith(b"\xff\xfe"):
        text = head.decode("utf-16le", errors="ignore")
    elif head.startswith(b"\xfe\xff"):
        text = head.decode("utf-16be", errors="ignore")
    if "restingecgdata" in text.lower():
        return SierraXMLParser().parse(path)
    raise ValueError(f"ECGDataKit 无法识别: {path.name}")


def _kit_lead_mv(lead) -> list[float]:
    cur = lead
    if getattr(cur, "is_raw", False):
        try:
            cur = cur.to_physical()
        except Exception:
            pass
    units = str(getattr(cur, "units", "") or "").strip()
    key = units.lower().replace("µ", "u").replace("μ", "u")
    if key and key not in ("mv", "millivolt", "millivolts"):
        try:
            cur = cur.convert_units("mV")
        except Exception:
            arr = [float(x) for x in cur.samples]
            if key in ("uv", "microv", "microvolt", "microvolts"):
                return [v * 0.001 for v in arr]
            return arr
    return [float(x) for x in cur.samples]


def _center_lead_mv(samples: list[float]) -> list[float]:
    """去掉直流偏置，让等电位落在 0 mV，避免 Holter/EDF 中点偏置把波画出本行。"""
    if not samples:
        return samples
    arr = np.asarray(samples, dtype=np.float64)
    med = float(np.median(arr))
    if abs(med) < 1e-9:
        return samples
    return (arr - med).tolist()


def _unique_lead_name(label: str, used: set[str], index: int) -> str:
    name = (label or "").strip() or f"ch{index + 1}"
    if name not in used:
        used.add(name)
        return name
    n = 2
    while f"{name}_{n}" in used:
        n += 1
    uniq = f"{name}_{n}"
    used.add(uniq)
    return uniq


def _record_sampling_rate(rec: Any, file_path: str, leads: list) -> int:
    hz = 0
    try:
        hz = int(rec.recording.acquisition.signal.sampling_rate or 0)
    except Exception:
        hz = 0
    if hz <= 0:
        hz = int(leads[0].sampling_rate or 0)
    if hz <= 0:
        hz = _hz_from_aecg_xml(file_path)
    if hz <= 0:
        duration = getattr(rec.recording, "duration", None)
        n = len(leads[0].samples)
        if duration is not None and n > 1:
            try:
                sec = float(duration.total_seconds())
                if sec > 0:
                    hz = _snap_ecg_hz(n / sec)
            except Exception:
                hz = 0
    if hz <= 0:
        hz = 500
    return hz


class EcgDataKitHelper:
    """读取 ECGDataKit 支持的厂商格式，输出导联名与 mV 波形。"""

    def __init__(self):
        self._load_ok = False
        self._last_error = ""
        self._file_path = ""
        self._file_size = 0
        self._source_format = ""
        self._sample_rate = 0
        self._sig_names: list[str] = []
        self._channels_mv: list[list[float]] = []
        self._base_datetime: datetime.datetime | None = None

    def get_load_ok(self) -> bool:
        return self._load_ok

    def get_last_error(self) -> str:
        return self._last_error

    def get_file_path(self) -> str:
        return self._file_path

    def get_file_size(self) -> int:
        return self._file_size

    def get_source_format(self) -> str:
        return self._source_format

    def get_fs(self) -> int:
        return self._sample_rate

    def get_sig_name(self) -> list[str]:
        return list(self._sig_names)

    def get_channel_mv(self, index: int) -> list[float]:
        return self._channels_mv[index]

    def get_n_samples(self) -> int:
        if not self._channels_mv:
            return 0
        return max(len(ch) for ch in self._channels_mv)

    def get_seconds(self) -> float:
        n = self.get_n_samples()
        hz = self._sample_rate
        if n <= 0 or hz <= 0:
            return 0.0
        return n / hz

    def get_base_datetime(self) -> datetime.datetime | None:
        return self._base_datetime

    def load(self, file_path: str) -> bool:
        path = Path(file_path)
        self._load_ok = False
        self._last_error = ""
        self._file_path = str(path)
        self._file_size = 0
        self._source_format = ""
        self._sample_rate = 0
        self._sig_names = []
        self._channels_mv = []
        self._base_datetime = None

        if not path.is_file():
            self._last_error = f"找不到文件: {path}"
            return False
        try:
            record = parse_ecgdatakit_record(str(path))
        except ImportError:
            self._last_error = _KIT_MISSING_MSG
            return False
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            return False

        rec = record
        if hasattr(record, "to_physical"):
            try:
                rec = record.to_physical()
            except Exception:
                rec = record
        leads = list(getattr(rec, "leads", None) or [])
        if not leads:
            self._last_error = "解析成功但没有导联波形"
            return False

        hz = _record_sampling_rate(rec, str(path), leads)
        n = max(len(lead.samples) for lead in leads)
        used: set[str] = set()
        names: list[str] = []
        channels: list[list[float]] = []
        for i, lead in enumerate(leads):
            name = _unique_lead_name(str(getattr(lead, "label", "") or ""), used, i)
            samples = _center_lead_mv(_kit_lead_mv(lead))
            if len(samples) < n:
                samples = samples + [0.0] * (n - len(samples))
            names.append(name)
            channels.append(samples[:n])

        rec_date = getattr(rec.recording, "date", None)
        self._file_size = path.stat().st_size
        self._source_format = str(getattr(rec, "source_format", "") or "")
        self._sample_rate = hz
        self._sig_names = names
        self._channels_mv = channels
        self._base_datetime = rec_date if isinstance(rec_date, datetime.datetime) else None
        self._load_ok = True
        return True
