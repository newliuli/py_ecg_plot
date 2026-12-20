import datetime
import math
import re
from typing import Any

from ecg_file_aha_txt import AHA_LEAD_NAMES, AHA_SAMPLE_RATE_HZ, EcgFileAhaTxt
from ecg_file_txt import ECG_FILE_LEAD_NAME_12OUT, EcgFileTxt12bit
from ecg_helper import EcgHelper
from ecgdatakit_helper import EcgDataKitHelper
from wfdb_helper import (
    MITDB_DIR,
    WFDB_BOUNDARY_ANNOTATORS,
    WfdbHelper,
    read_record_fs,
)
import csv
from pathlib import Path

_SAMPLE_RATE_COMMENT_RE = re.compile(
    r"^#\s*sample_rate\s*[:=]\s*(\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)
_RESAMPLE_COMMENT_RE = re.compile(
    r"^#\s*resample\s*:.*?->\s*(\d+(?:\.\d+)?)\s*Hz\b",
    re.IGNORECASE,
)

DATA_GROUP_ECG = "ecg"
DATA_GROUP_PPG = "ppg"
DATA_GROUP_RESP = "resp"
DATA_GROUP_SPO2 = "spo2"
DATA_GROUP_OTHER = "other"

DATA_GROUP_R_TYPE = "rtype"
DATA_GROUP_EVENT_TYPE = "event"
DATA_GROUP_RHYTHM = "rhythm"
DATA_GROUP_ANNOTATION = "annotation"
DATA_GROUP_EDIT = "edit"

ANN_CHANNEL_BEAT = "BEAT"
ANN_CHANNEL_RHYTHM = "RHYTHM"
ANN_CHANNEL_WAVE = "WAVE"
ANN_CHANNEL_EDIT = "EDIT"
_ORIGINAL_ANN_CHANNELS = (ANN_CHANNEL_BEAT, ANN_CHANNEL_RHYTHM, ANN_CHANNEL_WAVE)
ANN_EDIT_DISPLAY_NAME = "标记"
ANN_LAYER_ORIGINAL = "original"
ANN_LAYER_EXTENDED = "extended"

# 标记文件格式：ATM 对齐 PhysioBank 100.atr.txt；simple 仅 Time,Ann
ANN_FILE_FORMAT_ATM = "atm"
ANN_FILE_FORMAT_SIMPLE = "simple"
# 时间列：秒 / 毫秒 / hh:mm:ss.sss
ANN_TIME_FORMAT_S = "time_s"
ANN_TIME_FORMAT_MS = "time_ms"
ANN_TIME_FORMAT_STR = "time_str"

WAVE_UNIT_MV = "mV"
WAVE_UNIT_UV = "uV"


def _normalize_wave_name_key(name: str) -> str:
    text = str(name or "").strip().upper()
    for ch in (" ", "-", "_", ".", "/"):
        text = text.replace(ch, "")
    return text


def infer_wave_data_group(name: str) -> str:
    """按通道名推断信号组。ECG 滤波/clean 不得作用于非 ECG 组。"""
    key = _normalize_wave_name_key(name)
    if not key:
        return DATA_GROUP_OTHER

    if (
        key in {"RESP", "RESPIRATION", "RESPIRATORY", "CO2", "ETCO2", "AIRFLOW", "NASAL"}
        or key.startswith("RESP")
    ):
        return DATA_GROUP_RESP

    if (
        key in {"PLETH", "PPG", "PULSEOX", "PULSEOXI", "SPO2WAVE", "PHOTOPLETH"}
        or "PLETH" in key
        or key.startswith("PPG")
    ):
        return DATA_GROUP_PPG

    if key in {"SPO2", "SAO2", "O2SAT", "OSAT"}:
        return DATA_GROUP_SPO2

    # 数值/压力等非 ECG 波形：旁路 ECG 滤波
    if key in {
        "HR",
        "PULSE",
        "PR",
        "ABP",
        "ART",
        "NIBP",
        "CVP",
        "ICP",
        "CO",
        "TEMP",
        "T1",
        "T2",
    }:
        return DATA_GROUP_OTHER

    return DATA_GROUP_ECG


def resolve_wave_data_group(name: str, stored_group: str | None = None) -> str:
    """合并存储分组与通道名推断；明确非 ECG 名优先生效，避免误标成 ecg。"""
    inferred = infer_wave_data_group(name)
    stored = str(stored_group or "").strip().lower()
    if inferred in (DATA_GROUP_RESP, DATA_GROUP_PPG, DATA_GROUP_SPO2, DATA_GROUP_OTHER):
        return inferred
    if stored in (
        DATA_GROUP_ECG,
        DATA_GROUP_RESP,
        DATA_GROUP_PPG,
        DATA_GROUP_SPO2,
        DATA_GROUP_OTHER,
    ):
        return stored
    return inferred

# 由 I、II 推导的肢体导联（标准 Einthoven / Goldberger）
DERIVED_LIMB_LEAD_NAMES = ("III", "aVR", "aVL", "aVF")
_LEAD_I_ALIASES = frozenset({"I", "LI", "LEADI", "LEAD_I", "MLI"})
_LEAD_II_ALIASES = frozenset({"II", "LII", "LEADII", "LEAD_II", "MLII"})
_STANDARD_ECG_ORDER = (
    "I", "II", "III", "aVR", "aVL", "aVF",
    "V1", "V2", "V3", "V4", "V5", "V6",
)
# WFDB 等常见写法 → 规范导联名（incartdb: AVR/AVL/AVF）
_CANONICAL_ECG_LEAD = {
    "I": "I",
    "LI": "I",
    "LEADI": "I",
    "LEAD_I": "I",
    "MLI": "I",
    "II": "II",
    "LII": "II",
    "LEADII": "II",
    "LEAD_II": "II",
    "MLII": "II",
    "III": "III",
    "LIII": "III",
    "LEADIII": "III",
    "AVR": "aVR",
    "AVL": "aVL",
    "AVF": "aVF",
    "V1": "V1",
    "V2": "V2",
    "V3": "V3",
    "V4": "V4",
    "V5": "V5",
    "V6": "V6",
}


def normalize_lead_key(name: str) -> str:
    return (
        str(name or "")
        .strip()
        .upper()
        .replace(" ", "")
        .replace("-", "")
        .replace("_", "")
    )


def canonical_ecg_lead_name(name: str) -> str:
    """将 AVR/AVL 等写法规范为 aVR/aVL；无法识别则原样返回。"""
    key = normalize_lead_key(name)
    return _CANONICAL_ECG_LEAD.get(key, str(name or "").strip() or str(name))

TXT_KIND_AHA = "aha_txt"
TXT_KIND_SIGNAL = "signal_txt"

_TIME_COL_HEADERS = {
    ANN_TIME_FORMAT_S: "time_s",
    ANN_TIME_FORMAT_MS: "time_ms",
    ANN_TIME_FORMAT_STR: "time_str",
}
_TIME_UNIT_HEADERS = {
    ANN_TIME_FORMAT_S: "s",
    ANN_TIME_FORMAT_MS: "ms",
    ANN_TIME_FORMAT_STR: "hh:mm:ss.sss",
}

# MIT-BIH Type → (code)，与 rdann label_store 一致
_MIT_ANN_CODES: dict[str, int] = {
    "N": 1, "L": 2, "R": 3, "a": 4, "V": 5, "F": 6, "J": 7, "A": 8,
    "S": 9, "E": 10, "j": 11, "/": 12, "Q": 13, "~": 14, "|": 16,
    "s": 18, "T": 19, "*": 20, "D": 21, '"': 22, "=": 23, "p": 24,
    "B": 25, "^": 26, "t": 27, "+": 28, "u": 29, "?": 30, "!": 31,
    "[": 32, "]": 33, "e": 34, "n": 35, "@": 36, "x": 37, "f": 38,
    "(": 39, ")": 40, "r": 41,
}

# 数据源类型
class DataSourceType:
    WAVEFORM = "waveform"
    ANNOTATION = "annotation"
    MARK = "mark"
    RESULT = "result"
    OTHER = "other"

class DataSourceClass:
    ECG_12BIT_TXT = "ecg_12bit_txt"
    CSV = "csv"
    AHA_TXT = "aha_txt"
    WFDB = "wfdb"
    WFDB_ONLINE = "wfdb_online"
    HL7_AECG = "hl7_aecg"
    SCP_ECG = "scp_ecg"
    SIERRA_XML = "sierra_xml"
    GE_MUSE_XML = "ge_muse_xml"
    EDF = "edf"
    EDF_PLUS = "edf_plus"
    MFER = "mfer"
    ISHNE_HOLTER = "ishne_holter"
    DICOM_WAVEFORM = "dicom_waveform"
    MORTARA_EL250 = "mortara_el250"
    GE_MAC2000 = "ge_mac2000"
    BENEHEART_R12 = "beneheart_r12"
    EDAN_ARC = "edan_arc"
    OTHER_CLASS = "other_class"
    DATA_SOURCE_CLASS_LIST = [
        ECG_12BIT_TXT, CSV, AHA_TXT, WFDB, WFDB_ONLINE,
        HL7_AECG, SCP_ECG, SIERRA_XML, GE_MUSE_XML,
        EDF, EDF_PLUS, MFER, ISHNE_HOLTER, DICOM_WAVEFORM,
        MORTARA_EL250, GE_MAC2000, BENEHEART_R12, EDAN_ARC,
        OTHER_CLASS,
    ]

class DataAnnotation:
    _annotation_name: str
    _annotation_time_start_ms: int
    _annotation_time_end_ms: int
    def __init__(self, name: str, time_start_ms: int, time_end_ms: int | None = None):
        self._annotation_name = name
        self._annotation_time_start_ms = time_start_ms
        self._annotation_time_end_ms = time_end_ms if time_end_ms is not None else time_start_ms
        self._plot_visible = True
    def get_annotation_name(self):
        return self._annotation_name
    def get_annotation_time_start_ms(self):
        return self._annotation_time_start_ms
    def get_annotation_time_end_ms(self):
        return self._annotation_time_end_ms
    def set_annotation_name(self, name: str) -> None:
        self._annotation_name = str(name or "")
    def set_annotation_time_ms(self, time_ms: int) -> None:
        t = int(time_ms)
        self._annotation_time_start_ms = t
        self._annotation_time_end_ms = t
    def is_plot_visible(self) -> bool:
        return bool(getattr(self, "_plot_visible", True))
    def set_plot_visible(self, visible: bool) -> None:
        self._plot_visible = bool(visible)

class DataAnnotationList:
    _annotation_list: list[DataAnnotation]
    _annotation_time_start_ms: int
    _annotation_time_end_ms: int
    _data_type: str
    _data_group: str   #r type，rhythm、event、etc
    def __init__(
        self,
        annotation_list: list[DataAnnotation],
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
    ):
        self._annotation_list = annotation_list
        if start_time_ms is not None:
            self._annotation_time_start_ms = start_time_ms
        else:
            self._annotation_time_start_ms = annotation_list[0].get_annotation_time_start_ms()
        if end_time_ms is not None:
            self._annotation_time_end_ms = end_time_ms
        else:
            self._annotation_time_end_ms = annotation_list[-1].get_annotation_time_end_ms()
        self._data_type = DataSourceType.ANNOTATION
        pass

    def get_data_type(self) -> str:
        return self._data_type
    def get_data_group(self) -> str:
        return self._data_group
        
    def get_annotation_list(self) -> list[DataAnnotation]:
        return self._annotation_list
    def get_annotation_time_start_ms(self) -> int:
        return self._annotation_time_start_ms
    def get_annotation_time_end_ms(self) -> int:
        return self._annotation_time_end_ms
    def get_annotation_by_time(self, time_ms: int) -> DataAnnotation | None:
        for annotation in self._annotation_list:
            if time_ms >= annotation.get_annotation_time_start_ms() and time_ms <= annotation.get_annotation_time_end_ms():
                return annotation
        return None
    def get_annotation_by_name(self,name:str) -> list[DataAnnotation]:
        annotation_list = []
        for annotation in self._annotation_list:
            if annotation.get_annotation_name() == name:
                annotation_list.append(annotation)
        return annotation_list
    def get_annotation_by_time_range(self,time_start_ms:int,time_end_ms:int) -> list[DataAnnotation]:
        # 说明：这里沿用原有语义（annotation 完整覆盖 [time_start_ms, time_end_ms] 才返回）
        # 为了加速，假设 _annotation_list 按 start_ms 非递减排序；若未排序则回退到线性扫描。
        if time_start_ms > time_end_ms:
            time_start_ms, time_end_ms = time_end_ms, time_start_ms

        n = len(self._annotation_list)
        if n == 0:
            return []


        # 二分查找：找到最后一个 start_ms <= time_start_ms 的位置
        lo, hi = 0, n  # [lo, hi)
        while lo < hi:
            mid = (lo + hi) // 2
            if self._annotation_list[mid].get_annotation_time_start_ms() <= time_start_ms:
                lo = mid + 1
            else:
                hi = mid
        last_start_le = lo - 1
        if last_start_le < 0:
            return []

        # 从该位置向左扫描：更早的 start_ms 也满足 start<=time_start，但越早越可能覆盖更久
        # 直到 start_ms 已经大于 time_start_ms（不会发生）或扫描到头。
        # 注意：end_ms 没有单调性，无法纯二分确定全部覆盖项，所以这里在局部范围线性收集。
        result = []
        i = last_start_le
        while i >= 0 and self._annotation_list[i].get_annotation_time_start_ms() <= time_start_ms:
            ann = self._annotation_list[i]
            if time_end_ms <= ann.get_annotation_time_end_ms():
                result.append(ann)
            i -= 1
        result.reverse()
        return result

    def get_points_in_range(self, time_start_ms: int, time_end_ms: int) -> list[DataAnnotation]:
        """返回 start 落在 [time_start_ms, time_end_ms] 内的注释（心拍点）。"""
        if time_start_ms > time_end_ms:
            time_start_ms, time_end_ms = time_end_ms, time_start_ms
        anns = self._annotation_list
        n = len(anns)
        if n == 0:
            return []
        lo, hi = 0, n
        while lo < hi:
            mid = (lo + hi) // 2
            if anns[mid].get_annotation_time_start_ms() < time_start_ms:
                lo = mid + 1
            else:
                hi = mid
        i0 = lo
        lo, hi = i0, n
        while lo < hi:
            mid = (lo + hi) // 2
            if anns[mid].get_annotation_time_start_ms() <= time_end_ms:
                lo = mid + 1
            else:
                hi = mid
        return anns[i0:lo]

    def get_last_at_or_before(self, time_ms: int) -> DataAnnotation | None:
        """返回 start <= time_ms 的最后一条（当前节律）。"""
        anns = self._annotation_list
        n = len(anns)
        if n == 0:
            return None
        lo, hi = 0, n
        while lo < hi:
            mid = (lo + hi) // 2
            if anns[mid].get_annotation_time_start_ms() <= time_ms:
                lo = mid + 1
            else:
                hi = mid
        idx = lo - 1
        if idx < 0:
            return None
        return anns[idx]

    def find_nearest_index(
        self, time_ms: int, max_delta_ms: int = 150
    ) -> int | None:
        anns = self._annotation_list
        if not anns:
            return None
        lo, hi = 0, len(anns)
        t = int(time_ms)
        while lo < hi:
            mid = (lo + hi) // 2
            if anns[mid].get_annotation_time_start_ms() < t:
                lo = mid + 1
            else:
                hi = mid
        best_i: int | None = None
        best_d = int(max_delta_ms) + 1
        for i in (lo - 1, lo):
            if i < 0 or i >= len(anns):
                continue
            d = abs(anns[i].get_annotation_time_start_ms() - t)
            if d < best_d:
                best_d = d
                best_i = i
        if best_i is None or best_d > int(max_delta_ms):
            return None
        return best_i

    def update_at(
        self,
        index: int,
        *,
        name: str | None = None,
        time_ms: int | None = None,
    ) -> int:
        if index < 0 or index >= len(self._annotation_list):
            return -1
        ann = self._annotation_list[index]
        if name is not None:
            ann.set_annotation_name(name)
        if time_ms is not None:
            ann.set_annotation_time_ms(int(time_ms))
        self._annotation_list.sort(key=lambda a: a.get_annotation_time_start_ms())
        try:
            return self._annotation_list.index(ann)
        except ValueError:
            return index



class DataWaveList:
    _wave_name: str
    _wave_sample_rate: int
    _wave_data: list[float]  #mv
    _wave_start_time_ms: int
    _wave_end_time_ms: int
    # 与 DataSourceType 常量一致，存字符串（如 "waveform"），便于与注释/其他数据源统一比较
    _data_type: str
    _data_group: str    #ecg、ppg、resp、spo2、etc

    def __init__(self, name: str,data_group: str, sample_rate: int, data: list[float], start_time_ms: int, end_time_ms: int):
        self._wave_name = name
        self._wave_sample_rate = sample_rate
        self._wave_data = data
        self._wave_start_time_ms = start_time_ms
        self._wave_end_time_ms = end_time_ms
        self._data_type = DataSourceType.WAVEFORM
        self._data_group = data_group

    def get_data_type(self) -> str:
        return self._data_type
    def get_data_group(self) -> str:
        return self._data_group
    def get_wave_name(self) -> str:
        return self._wave_name
    def get_wave_sample_rate(self) -> int:
        return self._wave_sample_rate
    def get_wave_data(self) -> list[float]:
        return self._wave_data
    def get_wave_start_time_ms(self) -> int:
        return self._wave_start_time_ms
    def get_wave_end_time_ms(self) -> int:
        return self._wave_end_time_ms
    def get_wave(self,start_time_ms:int,end_time_ms:int) -> list[float]:
        if start_time_ms < self._wave_start_time_ms:
            start_time_ms = self._wave_start_time_ms
        if end_time_ms > self._wave_end_time_ms:
            end_time_ms = self._wave_end_time_ms

        offset_time_start_ms = start_time_ms - self._wave_start_time_ms
        offset_index_start = int(math.floor(offset_time_start_ms / 1000 * self._wave_sample_rate))
        offset_time_end_ms = end_time_ms - self._wave_start_time_ms
        offset_index_end = int(math.floor(offset_time_end_ms / 1000 * self._wave_sample_rate))
        if offset_index_start < 0:
            offset_index_start = 0
        if offset_index_end >= len(self._wave_data):
            offset_index_end = len(self._wave_data) - 1
        return self._wave_data[offset_index_start:offset_index_end]




# 数据源访问接口，不同的数据实例实现相同的接口
#获得数据头信息，按时间点或者时间段获取数据
class DataSource:

    _data_name: str
    _data: dict[str, Any]
    _data_wave_name_list: list[str]
    _data_annotation_name_list: list[str]
    _data_start_time_ms: int
    _data_end_time_ms: int
    _data_source_type: str
    _data_source_class: str
    _data_file_size: int
    _base_datetime: datetime.datetime | None

    def __init__(self):
        self._data_start_time_ms = 0
        self._data_end_time_ms = 0
        self._data = {}
        self._data_name = ""
        self._data_wave_name_list = []
        self._data_annotation_name_list = []
        self._data_source_type = DataSourceType.OTHER
        self._data_source_class = DataSourceClass.OTHER_CLASS
        self._data_file_size = 0
        self._base_datetime = None
        self._edit_display_name = ANN_EDIT_DISPLAY_NAME
        self._original_ann_source = ""
        self._edit_ann_source = ""
        self._derived_wave_names: set[str] = set()
        pass

    def get_edit_display_name(self) -> str:
        name = str(getattr(self, "_edit_display_name", "") or "").strip()
        return name if name else ANN_EDIT_DISPLAY_NAME

    def set_edit_display_name(self, name: str | None) -> None:
        text = str(name or "").strip()
        self._edit_display_name = text if text else ANN_EDIT_DISPLAY_NAME

    def get_original_ann_source(self) -> str:
        return str(getattr(self, "_original_ann_source", "") or "")

    def set_original_ann_source(self, source: str | None) -> None:
        self._original_ann_source = str(source or "").strip()

    def get_edit_ann_source(self) -> str:
        return str(getattr(self, "_edit_ann_source", "") or "")

    def set_edit_ann_source(self, source: str | None) -> None:
        self._edit_ann_source = str(source or "").strip()

    def original_annotation_counts(self) -> list[tuple[str, int]]:
        counts: list[tuple[str, int]] = []
        for name in _ORIGINAL_ANN_CHANNELS:
            item = self._data.get(name)
            if isinstance(item, DataAnnotationList):
                n = len(item.get_annotation_list())
                if n:
                    counts.append((name, n))
        return counts
    def get_data_file_size(self) -> int:
        return self._data_file_size
    def get_data_source_class(self) -> str:
        return self._data_source_class
    def set_data_source_class(self, data_source_class: str):
        self._data_source_class = data_source_class
    def set_data_source_type(self, data_source_type: str):
        self._data_source_type = data_source_type
    def get_data_source_type(self) -> str:
        return self._data_source_type
    def get_data_wave_name_list(self) -> list[str]:
        return self._data_wave_name_list
    def get_data_annotation_name_list(self) -> list[str]:
        return self._data_annotation_name_list
    def set_data_annotation_name_list(self, data_annotation_name_list: list[str]):
        self._data_annotation_name_list = data_annotation_name_list
    def get_all_data_names(self) -> list[str]:
        names = []
        for name in self._data_wave_name_list:
            names.append(name)
        for name in self._data_annotation_name_list:
            names.append(name)
        return names
    def get_data_wave_list(self) -> list[DataWaveList]:
        wave_list = []
        for name in self._data_wave_name_list:
            wave_list.append(self._data[name])
        return wave_list
    def get_data_annotation_list(self) -> list[DataAnnotationList]:
        annotation_list = []
        for name in self._data_annotation_name_list:
            annotation_list.append(self._data[name])
        return annotation_list

    def get_data_start_time_ms(self) -> int:
        return self._data_start_time_ms
    def get_data_end_time_ms(self) -> int:
        return self._data_end_time_ms

    def get_base_datetime(self) -> datetime.datetime | None:
        return self._base_datetime

    def set_base_datetime(self, base_datetime: datetime.datetime | None) -> None:
        self._base_datetime = base_datetime

    def has_base_datetime(self) -> bool:
        return self._base_datetime is not None
                
    def get_data_names(self) -> list[str]:
        return list(self._data.keys())

    def get_data_name(self) -> str:
        return self._data_name
    def get_data(self) -> dict[str, Any]:
        return self._data
    def get_data_by_name(self, name: str) -> Any:
        return self._data.get(name)

    def get_wave(self, name: str, start_time_ms: int, end_time_ms: int) -> list[float]:
        item = self._data.get(name)
        if item is None or not hasattr(item, "get_wave"):
            return []
        return item.get_wave(start_time_ms, end_time_ms)
    def get_annotation(self, name: str, start_time_ms: int, end_time_ms: int) -> list[DataAnnotation]:
        item = self._data[name]
        if hasattr(item, "get_points_in_range"):
            return item.get_points_in_range(start_time_ms, end_time_ms)
        return item.get_annotation_by_time_range(start_time_ms, end_time_ms)

    def get_derived_wave_names(self) -> set[str]:
        return set(getattr(self, "_derived_wave_names", set()) or set())

    def is_derived_wave(self, name: str) -> bool:
        return str(name) in self.get_derived_wave_names()

    @staticmethod
    def _normalize_lead_key(name: str) -> str:
        return normalize_lead_key(name)

    def _find_wave_name_by_aliases(self, aliases: frozenset[str]) -> str | None:
        for name in self._data_wave_name_list:
            key = self._normalize_lead_key(name)
            if key in aliases:
                return name
        return None

    def _reorder_wave_names(self, names: list[str]) -> list[str]:
        rank = {n: i for i, n in enumerate(_STANDARD_ECG_ORDER)}
        # 已有名称优先用规范大小写匹配排序键
        def sort_key(name: str) -> tuple[int, int, str]:
            key = self._normalize_lead_key(name)
            # 把 AVR 等归一到 aVR
            canon = {
                "AVR": "aVR",
                "AVL": "aVL",
                "AVF": "aVF",
                "III": "III",
                "I": "I",
                "II": "II",
            }.get(key, name)
            if canon in rank:
                return (0, rank[canon], name)
            # V1..V6
            if key in rank:
                return (0, rank[key], name)
            return (1, 0, name)

        return sorted(names, key=sort_key)

    def ensure_derived_limb_leads(self) -> list[str]:
        """若存在 I、II，则补齐缺失的 III/aVR/aVL/aVF（mV 浮点公式）。

        返回本次新加入的导联名；已存在的同名导联不覆盖。
        """
        if not hasattr(self, "_derived_wave_names") or self._derived_wave_names is None:
            self._derived_wave_names = set()
        name_i = self._find_wave_name_by_aliases(_LEAD_I_ALIASES)
        name_ii = self._find_wave_name_by_aliases(_LEAD_II_ALIASES)
        if not name_i or not name_ii:
            return []
        wave_i = self._data.get(name_i)
        wave_ii = self._data.get(name_ii)
        if not isinstance(wave_i, DataWaveList) or not isinstance(wave_ii, DataWaveList):
            return []
        data_i = wave_i.get_wave_data()
        data_ii = wave_ii.get_wave_data()
        n = min(len(data_i), len(data_ii))
        if n < 1:
            return []
        if wave_i.get_wave_sample_rate() != wave_ii.get_wave_sample_rate():
            return []
        # 已有导联名（大小写不敏感）
        existing_keys = {
            self._normalize_lead_key(n): n for n in self._data_wave_name_list
        }
        want = {
            "III": "III",
            "AVR": "aVR",
            "AVL": "aVL",
            "AVF": "aVF",
        }
        missing = [canon for key, canon in want.items() if key not in existing_keys]
        if not missing:
            return []

        import numpy as np

        i_arr = np.asarray(data_i[:n], dtype=np.float64)
        ii_arr = np.asarray(data_ii[:n], dtype=np.float64)
        derived = {
            "III": (ii_arr - i_arr),
            "aVR": (-(i_arr + ii_arr) / 2.0),
            "aVL": (i_arr - ii_arr / 2.0),
            "aVF": (ii_arr - i_arr / 2.0),
        }
        fs = int(wave_i.get_wave_sample_rate())
        t0 = int(wave_i.get_wave_start_time_ms())
        t1 = int(wave_i.get_wave_end_time_ms())
        added: list[str] = []
        for canon in missing:
            series = derived[canon].tolist()
            self._data[canon] = DataWaveList(
                canon, DATA_GROUP_ECG, fs, series, t0, t1
            )
            self._data_wave_name_list.append(canon)
            self._derived_wave_names.add(canon)
            added.append(canon)
        self._data_wave_name_list = self._reorder_wave_names(
            list(self._data_wave_name_list)
        )
        return added

    def mark_derived_limb_leads_if_present(self) -> None:
        """将已存在的 III/aVR/aVL/aVF 标为派生（如 8→12 展开）。"""
        if not hasattr(self, "_derived_wave_names") or self._derived_wave_names is None:
            self._derived_wave_names = set()
        if not self._find_wave_name_by_aliases(_LEAD_I_ALIASES):
            return
        if not self._find_wave_name_by_aliases(_LEAD_II_ALIASES):
            return
        existing = {
            self._normalize_lead_key(n): n for n in self._data_wave_name_list
        }
        for key, canon in (
            ("III", "III"),
            ("AVR", "aVR"),
            ("AVL", "aVL"),
            ("AVF", "aVF"),
        ):
            if key in existing:
                self._derived_wave_names.add(existing[key])

    def _annotation_channels(self) -> list[tuple[str, "DataAnnotationList"]]:
        out: list[tuple[str, DataAnnotationList]] = []
        for name in self._data_annotation_name_list:
            item = self._data.get(name)
            if isinstance(item, DataAnnotationList):
                out.append((name, item))
        return out

    @staticmethod
    def _ms_to_sample(
        time_ms: int, start_ms: int, sample_rate: int, n: int | None = None
    ) -> int | None:
        idx = int(round((int(time_ms) - int(start_ms)) * sample_rate / 1000.0))
        if idx < 0:
            return None
        if n is not None and idx >= n:
            return None
        return idx

    @staticmethod
    def _format_elapsed_str(rel_ms: int, *, with_ms: bool = True) -> str:
        """时分秒：只对第一个有值的字段不补零，其后字段两位补零。

        1:02:03.047 / 2:03.047 / 5.047 / 0.047
        """
        total_ms = max(0, int(rel_ms))
        h, rem = divmod(total_ms, 3_600_000)
        m, rem = divmod(rem, 60_000)
        s, ms = divmod(rem, 1000)
        frac = f".{ms:03d}" if with_ms else ""
        if h:
            return f"{h}:{m:02d}:{s:02d}{frac}"
        if m:
            return f"{m}:{s:02d}{frac}"
        return f"{s}{frac}"

    @staticmethod
    def _format_ann_time(
        rel_ms: int,
        time_format: str,
        *,
        atm_bracket: bool = False,
    ) -> str:
        if time_format == ANN_TIME_FORMAT_MS:
            return str(int(rel_ms))
        if time_format == ANN_TIME_FORMAT_S:
            return f"{rel_ms / 1000.0:.3f}"
        if time_format != ANN_TIME_FORMAT_STR:
            raise ValueError(
                f"time_format 应为 {ANN_TIME_FORMAT_S}/{ANN_TIME_FORMAT_MS}/{ANN_TIME_FORMAT_STR}"
            )
        text = DataSource._format_elapsed_str(rel_ms, with_ms=True)
        if atm_bracket:
            return f"[{text}]"
        return text

    @staticmethod
    def _normalize_wave_unit(unit: str) -> str:
        u = (unit or WAVE_UNIT_MV).strip()
        key = u.lower().replace("µ", "u").replace("μ", "u")
        if key in ("uv", "microv"):
            return WAVE_UNIT_UV
        return WAVE_UNIT_MV

    def _mixed_ann_column(self, n: int, sample_rate: int, start_ms: int) -> list[str]:
        """按采样点合成一列 MIT-BIH 符号：心拍优先，空位再放节律/警告。"""
        col = [""] * n
        rhythm_or_warn: list[tuple[int, str]] = []
        beats: list[tuple[int, str]] = []
        for ch_name, ann_list in self._annotation_channels():
            if ch_name.upper() == ANN_CHANNEL_EDIT:
                continue
            is_beat = ch_name.upper() == ANN_CHANNEL_BEAT
            for ann in ann_list.get_annotation_list():
                idx = DataSource._ms_to_sample(
                    ann.get_annotation_time_start_ms(), start_ms, sample_rate, n
                )
                if idx is None:
                    continue
                label = ann.get_annotation_name() or ""
                if not label:
                    continue
                if is_beat:
                    beats.append((idx, label))
                else:
                    rhythm_or_warn.append((idx, label))
        for idx, label in rhythm_or_warn:
            if not col[idx]:
                col[idx] = label
        for idx, label in beats:
            col[idx] = label
        return col

    @staticmethod
    def _atm_type_code_aux(channel: str, label: str) -> tuple[str, int, str]:
        """节律通道或 ( 开头的 aux 写成 Type=+、Aux=原文。"""
        name = label or ""
        if channel.upper() == ANN_CHANNEL_WAVE:
            sym = name[:1]
            return sym, _MIT_ANN_CODES.get(sym, 0), name
        if channel.upper() == ANN_CHANNEL_RHYTHM or (name.startswith("(") and name != "("):
            return "+", _MIT_ANN_CODES.get("+", 28), name
        return name, _MIT_ANN_CODES.get(name, 0), ""

    def _collect_annotation_events(
        self,
        sample_rate: int,
        start_ms: int,
        *,
        end_ms: int | None = None,
        layer: str = ANN_LAYER_ORIGINAL,
    ) -> list[tuple[int, int | str, str, str]]:
        """按时间排序：(rel_ms, sample, channel, label)。

        end_ms:
            若给定，仅保留 ``[start_ms, end_ms)`` 内标记；rel_ms / sample 相对 start_ms。
        """
        rows: list[tuple[int, int | str, str, str, int]] = []
        sr = int(sample_rate or 0)
        want_edit = (layer or ANN_LAYER_ORIGINAL) == ANN_LAYER_EXTENDED
        for ch_name, ann_list in self._annotation_channels():
            is_edit = ch_name.upper() == ANN_CHANNEL_EDIT
            if want_edit != is_edit:
                continue
            rhythm_first = 0 if ch_name.upper() == ANN_CHANNEL_RHYTHM else 1
            for ann in ann_list.get_annotation_list():
                t0 = int(ann.get_annotation_time_start_ms())
                if t0 < int(start_ms):
                    continue
                if end_ms is not None and t0 >= int(end_ms):
                    continue
                rel_ms = t0 - int(start_ms)
                sample: int | str = ""
                if sr > 0:
                    idx = DataSource._ms_to_sample(t0, start_ms, sr)
                    sample = "" if idx is None else idx
                rows.append((rel_ms, sample, ch_name, ann.get_annotation_name(), rhythm_first))
        rows.sort(key=lambda r: (r[0], r[4], str(r[1])))
        return [(r[0], r[1], r[2], r[3]) for r in rows]

    def export_annotations_to_csv(
        self,
        csv_path: str,
        *,
        sample_rate: int | None = None,
        start_ms: int | None = None,
        end_ms: int | None = None,
        delimiter: str = ",",
        encoding: str = "utf-8-sig",
        ann_format: str = ANN_FILE_FORMAT_ATM,
        time_format: str = ANN_TIME_FORMAT_STR,
        layer: str = ANN_LAYER_ORIGINAL,
    ) -> bool:
        """导出标记文件。

        ann_format:
            ``atm`` — 与 PhysioBank ``100.atr.txt`` 相同：
            Time,Sample#,Type,(code),Sub,Chan,Num,Aux
            ``simple`` — 仅 Time,Ann
        time_format:
            ``time_s`` 秒、``time_ms`` 毫秒、``time_str`` 为 hh:mm:ss.sss；
            atm + time_str 时 Time 写成 ``[hh:mm:ss.sss]``。
        end_ms:
            可选；与 ``start_ms`` 组成半开区间，仅导出窗内标记。
        """
        if ann_format not in (ANN_FILE_FORMAT_ATM, ANN_FILE_FORMAT_SIMPLE):
            raise ValueError(
                f"ann_format 应为 {ANN_FILE_FORMAT_ATM} 或 {ANN_FILE_FORMAT_SIMPLE}"
            )
        channels = self._annotation_channels()
        if not channels:
            return False
        waves = self.get_data_wave_list()
        if sample_rate is None:
            sample_rate = waves[0].get_wave_sample_rate() if waves else 0
        if start_ms is None:
            start_ms = waves[0].get_wave_start_time_ms() if waves else self.get_data_start_time_ms()
        events = self._collect_annotation_events(
            int(sample_rate or 0),
            int(start_ms),
            end_ms=int(end_ms) if end_ms is not None else None,
            layer=layer or ANN_LAYER_ORIGINAL,
        )
        if not events:
            return False
        use_atm = ann_format == ANN_FILE_FORMAT_ATM
        path = Path(csv_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding=encoding) as f:
            writer = csv.writer(f, delimiter=delimiter)
            if use_atm:
                writer.writerow(
                    ["Time", "Sample#", "Type", "(code)", "Sub", "Chan", "Num", "Aux"]
                )
            else:
                writer.writerow(["Time", "Ann"])
            for rel_ms, sample, ch_name, label in events:
                time_cell = DataSource._format_ann_time(
                    rel_ms, time_format, atm_bracket=use_atm and time_format == ANN_TIME_FORMAT_STR
                )
                if use_atm:
                    typ, code, aux = DataSource._atm_type_code_aux(ch_name, label)
                    writer.writerow([time_cell, sample, typ, code, 0, 0, 0, aux])
                else:
                    writer.writerow([time_cell, label])
        return True

    def import_annotations_from_file(
        self,
        file_path: str,
        *,
        ann_format: str | None = None,
        layer: str = ANN_LAYER_ORIGINAL,
        display_name: str | None = None,
    ) -> bool:
        """把标记 txt/csv 载入当前数据源。须已有波形。

        layer=original：覆盖只读的 BEAT / RHYTHM，保留 EDIT。
        layer=extended：写入波形上方的 EDIT 行，保留原始标记。
        display_name：图上扩展行标题；空则用「标记」。
        """
        waves = self.get_data_wave_list()
        if not waves:
            return False
        parsed = parse_annotation_file(
            file_path,
            ann_format=ann_format,
            sample_rate=int(waves[0].get_wave_sample_rate() or 0),
            start_ms=int(self.get_data_start_time_ms()),
        )
        if not parsed.get("ok"):
            return False
        beats: list[DataAnnotation] = parsed["beats"]
        rhythms: list[DataAnnotation] = parsed["rhythms"]
        if not beats and not rhythms:
            return False
        remark = str(display_name or "").strip()
        if remark:
            self.set_edit_display_name(remark)
        source = str(file_path or "").strip()
        start_ms = self.get_data_start_time_ms()
        end_ms = self.get_data_end_time_ms()
        names = list(self._data_annotation_name_list)
        if (layer or ANN_LAYER_ORIGINAL) == ANN_LAYER_EXTENDED:
            items = list(beats) + list(rhythms)
            items.sort(key=lambda a: a.get_annotation_time_start_ms())
            edit_obj = DataAnnotationList(
                items, start_time_ms=start_ms, end_time_ms=end_ms
            )
            edit_obj._data_group = DATA_GROUP_EDIT
            self._data[ANN_CHANNEL_EDIT] = edit_obj
            if ANN_CHANNEL_EDIT not in names:
                names.append(ANN_CHANNEL_EDIT)
            self._data_annotation_name_list = names
            self.set_edit_ann_source(source)
            return True
        for name in (ANN_CHANNEL_BEAT, ANN_CHANNEL_RHYTHM):
            self._data.pop(name, None)
            if name in names:
                names.remove(name)
        if beats:
            beat_obj = DataAnnotationList(
                beats, start_time_ms=start_ms, end_time_ms=end_ms
            )
            beat_obj._data_group = DATA_GROUP_R_TYPE
            self._data[ANN_CHANNEL_BEAT] = beat_obj
            names.append(ANN_CHANNEL_BEAT)
        if rhythms:
            rhythm_obj = DataAnnotationList(
                rhythms, start_time_ms=start_ms, end_time_ms=end_ms
            )
            rhythm_obj._data_group = DATA_GROUP_RHYTHM
            self._data[ANN_CHANNEL_RHYTHM] = rhythm_obj
            names.append(ANN_CHANNEL_RHYTHM)
        self._data_annotation_name_list = names
        self.set_original_ann_source(source)
        return True

    def import_wfdb_annotations(
        self,
        record_base: str,
        exts: list[str],
        *,
        layer: str = ANN_LAYER_ORIGINAL,
    ) -> int:
        """把 WFDB 标注载入当前波形。

        exts 为 atr、man、q1c、qt1、pu 等。界点写成 (p、)N、t 这类短标签。
        多种一起导入时，标签前加扩展名。
        layer=original 替换 BEAT / RHYTHM / WAVE，保留扩展标记。
        layer=extended 写入扩展标记行。
        返回导入条数。
        """
        waves = self.get_data_wave_list()
        if not waves:
            raise ValueError("请先打开波形文件")
        chosen: list[str] = []
        for ext in exts:
            key = str(ext or "").strip().lstrip(".").lower()
            if key and key not in chosen:
                chosen.append(key)
        if not chosen:
            raise ValueError("请选择至少一种标注")
        open_fs = float(waves[0].get_wave_sample_rate() or 0)
        ann_fs = read_record_fs(record_base) or open_fs
        if ann_fs <= 0:
            raise ValueError("无法确定标注采样率")
        start_ms = int(self.get_data_start_time_ms())

        def to_ms(sample: int) -> int:
            return start_ms + int(round(int(sample) * 1000.0 / ann_fs))

        helper = WfdbHelper(str(Path(record_base).parent))
        loaded: list[tuple[str, list[tuple[int, str]], list[tuple[int, str]], list[tuple[int, str]]]] = []
        for ext in chosen:
            if not helper.load_annotation_only(record_base, ext):
                raise FileNotFoundError(f"没有 .{ext} 标注")
            loaded.append(
                (
                    ext,
                    helper.get_beat_annotations(),
                    helper.get_rhythm_annotations(),
                    helper.get_wave_annotations(),
                )
            )
        end_ms = int(self.get_data_end_time_ms())
        if (layer or ANN_LAYER_ORIGINAL) == ANN_LAYER_EXTENDED:
            multi = len(loaded) > 1
            items: list[DataAnnotation] = []
            for ext, beat_items, rhythm_items, wave_items in loaded:
                rows = wave_items if ext in WFDB_BOUNDARY_ANNOTATORS else (
                    list(beat_items) + list(rhythm_items)
                )
                for sample, label in rows:
                    name = f"{ext}:{label}" if multi else label
                    items.append(DataAnnotation(name, to_ms(sample)))
            if not items:
                raise ValueError("所选标注里没有可显示的标记")
            items.sort(key=lambda ann: ann.get_annotation_time_start_ms())
            self.set_edit_display_name("+".join(chosen))
            edit_obj = DataAnnotationList(
                items, start_time_ms=start_ms, end_time_ms=end_ms
            )
            edit_obj._data_group = DATA_GROUP_EDIT
            self._data[ANN_CHANNEL_EDIT] = edit_obj
            names = list(self._data_annotation_name_list)
            if ANN_CHANNEL_EDIT not in names:
                names.append(ANN_CHANNEL_EDIT)
            self._data_annotation_name_list = names
            self.set_edit_ann_source(f"{record_base} ({', '.join(chosen)})")
            return len(items)

        boundary_n = sum(1 for ext, *_rest in loaded if ext in WFDB_BOUNDARY_ANNOTATORS)
        beats: list[DataAnnotation] = []
        rhythms: list[DataAnnotation] = []
        wave_anns: list[DataAnnotation] = []
        for ext, beat_items, rhythm_items, wave_items in loaded:
            if ext in WFDB_BOUNDARY_ANNOTATORS:
                rows = wave_items
                if boundary_n > 1:
                    rows = [(sample, f"{ext}:{label}") for sample, label in rows]
                wave_anns.extend(
                    DataAnnotation(label, to_ms(sample)) for sample, label in rows
                )
            else:
                beats.extend(
                    DataAnnotation(label, to_ms(sample)) for sample, label in beat_items
                )
                rhythms.extend(
                    DataAnnotation(label, to_ms(sample)) for sample, label in rhythm_items
                )
        if not beats:
            for ext, beat_items, _rhythm_items, _wave_items in loaded:
                if ext in WFDB_BOUNDARY_ANNOTATORS and beat_items:
                    beats.extend(
                        DataAnnotation(label, to_ms(sample))
                        for sample, label in beat_items
                    )
                    break
        if not beats and not rhythms and not wave_anns:
            raise ValueError("所选标注里没有可显示的标记")
        names = list(self._data_annotation_name_list)
        for name in _ORIGINAL_ANN_CHANNELS:
            self._data.pop(name, None)
            if name in names:
                names.remove(name)
        if beats:
            beat_obj = DataAnnotationList(
                beats, start_time_ms=start_ms, end_time_ms=end_ms
            )
            beat_obj._data_group = DATA_GROUP_R_TYPE
            self._data[ANN_CHANNEL_BEAT] = beat_obj
            names.append(ANN_CHANNEL_BEAT)
        if rhythms:
            rhythm_obj = DataAnnotationList(
                rhythms, start_time_ms=start_ms, end_time_ms=end_ms
            )
            rhythm_obj._data_group = DATA_GROUP_RHYTHM
            self._data[ANN_CHANNEL_RHYTHM] = rhythm_obj
            names.append(ANN_CHANNEL_RHYTHM)
        if wave_anns:
            wave_obj = DataAnnotationList(
                wave_anns, start_time_ms=start_ms, end_time_ms=end_ms
            )
            wave_obj._data_group = DATA_GROUP_ANNOTATION
            self._data[ANN_CHANNEL_WAVE] = wave_obj
            names.append(ANN_CHANNEL_WAVE)
        self._data_annotation_name_list = names
        self.set_original_ann_source(f"{record_base} ({', '.join(chosen)})")
        return len(beats) + len(rhythms) + len(wave_anns)

    def get_edit_list(self) -> DataAnnotationList | None:
        item = self._data.get(ANN_CHANNEL_EDIT)
        if isinstance(item, DataAnnotationList):
            return item
        return None

    def get_edit_items(self) -> list[DataAnnotation]:
        edit = self.get_edit_list()
        if edit is None:
            return []
        return list(edit.get_annotation_list())

    def get_original_items(self) -> list[DataAnnotation]:
        items: list[DataAnnotation] = []
        for name in _ORIGINAL_ANN_CHANNELS:
            item = self._data.get(name)
            if isinstance(item, DataAnnotationList):
                items.extend(item.get_annotation_list())
        items.sort(key=lambda a: a.get_annotation_time_start_ms())
        return items

    def get_beat_items_for_rr(self) -> list[DataAnnotation]:
        """用于 RR：优先 BEAT，否则扩展 EDIT；不含 RHYTHM。"""
        beat = self._data.get(ANN_CHANNEL_BEAT)
        if isinstance(beat, DataAnnotationList):
            items = list(beat.get_annotation_list())
            if items:
                items.sort(key=lambda a: a.get_annotation_time_start_ms())
                return items
        edit = self.get_edit_items()
        if edit:
            edit = sorted(edit, key=lambda a: a.get_annotation_time_start_ms())
            return edit
        return []

    def compute_rr_from_annotations(
        self,
        *,
        rr_units: str = "seconds",
    ) -> dict[str, Any]:
        """用现有心拍标记经 ``wfdb.processing.calc_rr`` 生成 RR（不设 min/max 过滤）。

        返回 dict：
            source, n_beats, fs, qrs_samples, rr, time_s（RR 终点时间，秒）
        """
        import numpy as np
        from wfdb.processing import calc_rr

        beats = self.get_beat_items_for_rr()
        if len(beats) < 2:
            raise ValueError("心拍标记不足 2 个，无法生成 RR")
        waves = self.get_data_wave_list()
        if not waves:
            raise ValueError("无波形数据，无法换算采样点")
        fs = int(waves[0].get_wave_sample_rate() or 0)
        if fs <= 0:
            raise ValueError("采样率无效")
        start_ms = int(self.get_data_start_time_ms())
        qrs = np.asarray(
            [
                int(
                    round(
                        (int(a.get_annotation_time_start_ms()) - start_ms)
                        * fs
                        / 1000.0
                    )
                )
                for a in beats
            ],
            dtype=np.int64,
        )
        qrs = np.unique(qrs)
        if len(qrs) < 2:
            raise ValueError("有效心拍采样点不足 2 个，无法生成 RR")
        # 不传 min_rr / max_rr，保留全部间隔
        rr = calc_rr(
            qrs,
            fs=float(fs),
            qrs_units="samples",
            rr_units=rr_units,
        )
        source = (
            ANN_CHANNEL_BEAT
            if isinstance(self._data.get(ANN_CHANNEL_BEAT), DataAnnotationList)
            and self._data[ANN_CHANNEL_BEAT].get_annotation_list()
            else ANN_CHANNEL_EDIT
        )
        if rr_units == "seconds":
            time_s = qrs[1:].astype(np.float64) / float(fs)
        else:
            time_s = qrs[1:].astype(np.float64) / float(fs)
        return {
            "source": source,
            "n_beats": int(len(qrs)),
            "fs": fs,
            "qrs_samples": qrs,
            "rr": np.asarray(rr, dtype=np.float64),
            "time_s": time_s,
            "rr_units": rr_units,
        }

    def find_edit_nearest(
        self, time_ms: int, max_delta_ms: int = 150
    ) -> int | None:
        edit = self.get_edit_list()
        if edit is None:
            return None
        return edit.find_nearest_index(time_ms, max_delta_ms=max_delta_ms)

    def update_edit_annotation(
        self,
        index: int,
        *,
        name: str | None = None,
        time_ms: int | None = None,
    ) -> int:
        edit = self.get_edit_list()
        if edit is None:
            return -1
        return edit.update_at(index, name=name, time_ms=time_ms)

    def has_original_annotations(self) -> bool:
        for name in _ORIGINAL_ANN_CHANNELS:
            item = self._data.get(name)
            if isinstance(item, DataAnnotationList) and item.get_annotation_list():
                return True
        return False

    def copy_original_to_edit(self) -> int:
        """把只读 BEAT/RHYTHM/WAVE 复制到 EDIT。返回复制条数，0 表示没有原始标记。"""
        items: list[DataAnnotation] = []
        for name in _ORIGINAL_ANN_CHANNELS:
            item = self._data.get(name)
            if not isinstance(item, DataAnnotationList):
                continue
            for ann in item.get_annotation_list():
                items.append(
                    DataAnnotation(
                        ann.get_annotation_name(),
                        ann.get_annotation_time_start_ms(),
                        ann.get_annotation_time_end_ms(),
                    )
                )
        if not items:
            return 0
        items.sort(key=lambda a: a.get_annotation_time_start_ms())
        start_ms = self.get_data_start_time_ms()
        end_ms = self.get_data_end_time_ms()
        edit_obj = DataAnnotationList(
            items, start_time_ms=start_ms, end_time_ms=end_ms
        )
        edit_obj._data_group = DATA_GROUP_EDIT
        self._data[ANN_CHANNEL_EDIT] = edit_obj
        names = list(self._data_annotation_name_list)
        if ANN_CHANNEL_EDIT not in names:
            names.append(ANN_CHANNEL_EDIT)
        self._data_annotation_name_list = names
        self.set_edit_ann_source(self.get_original_ann_source())
        return len(items)

    def clear_edit_annotations(self) -> int:
        """清空扩展标记（EDIT）。返回被清除条数；无数据则返回 0。"""
        n = len(self.get_edit_items())
        if n == 0 and ANN_CHANNEL_EDIT not in self._data:
            return 0
        self._data.pop(ANN_CHANNEL_EDIT, None)
        names = list(self._data_annotation_name_list)
        if ANN_CHANNEL_EDIT in names:
            names.remove(ANN_CHANNEL_EDIT)
        self._data_annotation_name_list = names
        self.set_edit_display_name(None)
        self.set_edit_ann_source("")
        return n

    def apply_ibi_series_to_edit(
        self,
        time_s: Any,
        ibi_s: Any,
        *,
        display_name: str | None = "IBI",
        source: str | None = None,
    ) -> int:
        """把 (time_s, ibi_s) 写入扩展标记行；标签为 ``0.800``（秒，3 位小数）。"""
        import numpy as np

        waves = self.get_data_wave_list()
        if not waves:
            raise ValueError("请先打开波形文件")
        t_arr = np.asarray(time_s, dtype=float).reshape(-1)
        i_arr = np.asarray(ibi_s, dtype=float).reshape(-1)
        if t_arr.shape != i_arr.shape or len(t_arr) == 0:
            raise ValueError("IBI 序列为空或长度不一致")
        start_ms = int(self.get_data_start_time_ms())
        end_ms = int(self.get_data_end_time_ms())
        items: list[DataAnnotation] = []
        for t_s, v in zip(t_arr, i_arr):
            if t_s != t_s or v != v:
                continue
            t_ms = start_ms + int(round(float(t_s) * 1000.0))
            if t_ms < start_ms or t_ms > end_ms:
                continue
            items.append(DataAnnotation(f"{float(v):.3f}", t_ms))
        if not items:
            raise ValueError("IBI 点均超出数据时间范围")
        items.sort(key=lambda a: a.get_annotation_time_start_ms())
        remark = str(display_name or "").strip()
        if remark:
            self.set_edit_display_name(remark)
        edit_obj = DataAnnotationList(
            items, start_time_ms=start_ms, end_time_ms=end_ms
        )
        edit_obj._data_group = DATA_GROUP_EDIT
        self._data[ANN_CHANNEL_EDIT] = edit_obj
        names = list(self._data_annotation_name_list)
        if ANN_CHANNEL_EDIT not in names:
            names.append(ANN_CHANNEL_EDIT)
        self._data_annotation_name_list = names
        if source is not None:
            self.set_edit_ann_source(source)
        return len(items)

    def copy_ibi_from_annotations(self, *, display_name: str | None = "IBI") -> dict[str, Any]:
        """用已加载心拍标记计算 IBI，写入扩展标记。返回 compute_rr 结果并含 n_written。"""
        result = self.compute_rr_from_annotations(rr_units="seconds")
        if result.get("source") == ANN_CHANNEL_BEAT:
            src = self.get_original_ann_source()
        else:
            src = self.get_edit_ann_source()
        n = self.apply_ibi_series_to_edit(
            result["time_s"],
            result["rr"],
            display_name=display_name,
            source=src or str(result.get("source") or ""),
        )
        out = dict(result)
        out["n_written"] = int(n)
        return out

    def resolve_ibi_series(self) -> dict[str, Any]:
        """从扩展标记解析 IBI 数值（不新算 RR）。

        返回 dict：time_s, ibi_s, source（``EDIT``）, n
        """
        from hrvas_helper import ibi_from_edit_items

        series = ibi_from_edit_items(self.get_edit_items())
        if series is None:
            raise ValueError("扩展标记中没有可导出的 IBI 数据，请先复制/导入/整理 IBI")
        t_arr, i_arr = series
        return {
            "time_s": t_arr,
            "ibi_s": i_arr,
            "source": ANN_CHANNEL_EDIT,
            "n": int(len(i_arr)),
        }

    def export_ibi_to_csv(
        self,
        csv_path: str,
        *,
        encoding: str = "utf-8-sig",
    ) -> dict[str, Any]:
        """导出扩展标记中的 Time,IBI（秒，3 位小数）；不从心拍新生成。"""
        series = self.resolve_ibi_series()
        path = Path(csv_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding=encoding, newline="") as f:
            f.write("Time,IBI\n")
            for t, ibi in zip(series["time_s"], series["ibi_s"]):
                f.write(f"{float(t):.3f},{float(ibi):.3f}\n")
        out = dict(series)
        out["path"] = str(path)
        return out

    def import_ibi_as_edit(
        self,
        file_path: str,
        *,
        display_name: str | None = "IBI",
    ) -> int:
        """导入 Time,IBI（秒，3 位小数）到扩展标记行；标签为 IBI 秒值。

        Time 视为相对数据起点的秒。返回写入条数。
        """
        import csv

        waves = self.get_data_wave_list()
        if not waves:
            raise ValueError("请先打开波形文件")
        path = Path(file_path)
        if not path.is_file():
            raise ValueError("文件不存在")
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            text = path.read_text(encoding="utf-8")
        rows = list(csv.reader(text.splitlines()))
        if not rows:
            raise ValueError("IBI 文件为空")
        start_i = 0
        first = [c.strip().lower() for c in rows[0]]
        if first and (
            first[0] in ("time", "time_s", "t")
            or (len(first) > 1 and first[1] in ("ibi", "rr", "nni"))
        ):
            start_i = 1
        times: list[float] = []
        ibis: list[float] = []
        for row in rows[start_i:]:
            if not row or len(row) < 2:
                continue
            try:
                t_s = float(str(row[0]).strip())
                ibi_s = float(str(row[1]).strip())
            except ValueError:
                continue
            if t_s != t_s or ibi_s != ibi_s:  # NaN
                continue
            times.append(t_s)
            ibis.append(ibi_s)
        if not times:
            raise ValueError("未解析到有效 IBI 行")
        return self.apply_ibi_series_to_edit(
            times, ibis, display_name=display_name, source=str(path)
        )

    def apply_ibi_clean_to_edit(
        self,
        result: Any,
        *,
        display_name: str | None = "IBI",
    ) -> int:
        """把 ``IbiCleanResult.display`` 写入扩展标记；标签为 ``|0.800`` 形式。"""
        display = getattr(result, "display", None) or []
        if not display:
            raise ValueError("没有可写入的 IBI 点")
        prev_source = self.get_edit_ann_source() or self.get_original_ann_source()
        start_ms = int(self.get_data_start_time_ms())
        end_ms = int(self.get_data_end_time_ms())
        items: list[DataAnnotation] = []
        for p in display:
            tag = str(getattr(p, "tag", "|") or "|")
            t_s = float(getattr(p, "time_s", 0.0))
            ibi_s = float(getattr(p, "ibi_s", 0.0))
            t_ms = start_ms + int(round(t_s * 1000.0))
            if t_ms < start_ms - 1 or t_ms > end_ms + 1:
                continue
            label = f"{tag}{ibi_s:.3f}"
            items.append(DataAnnotation(label, t_ms))
        if not items:
            raise ValueError("IBI 点均超出数据时间范围")
        items.sort(key=lambda a: a.get_annotation_time_start_ms())
        remark = str(display_name or "").strip()
        if remark:
            self.set_edit_display_name(remark)
        edit_obj = DataAnnotationList(
            items, start_time_ms=start_ms, end_time_ms=end_ms
        )
        edit_obj._data_group = DATA_GROUP_EDIT
        self._data[ANN_CHANNEL_EDIT] = edit_obj
        names = list(self._data_annotation_name_list)
        if ANN_CHANNEL_EDIT not in names:
            names.append(ANN_CHANNEL_EDIT)
        self._data_annotation_name_list = names
        self.set_edit_ann_source(prev_source or str(display_name or "").strip())
        return len(items)

    def export_waveforms_to_csv(
        self,
        csv_path: str,
        *,
        delimiter: str = ",",
        encoding: str = "utf-8-sig",  # Excel 中文友好
        time_format: str = ANN_TIME_FORMAT_STR,
        unit: str = WAVE_UNIT_MV,
        write_header: bool = True,
        include_ann_column: bool = False,
        write_ann_file: bool = False,
        ann_format: str = ANN_FILE_FORMAT_ATM,
        channel_names: list[str] | None = None,
        ann_path: str | None = None,
        channel_data: dict[str, list[float]] | None = None,
        meta_comment_lines: list[str] | None = None,
        output_sample_rate: int | None = None,
        time_origin_ms: int | None = None,
        time_end_ms: int | None = None,
    ) -> bool:
        """导出心电宽表（.csv / .txt 相同）。内部数值为 mV。

        include_ann_column:
            波形文件末列 ``ann``（混合心拍 / 节律 / 警告，MIT-BIH 符号）。
        write_ann_file:
            另写标记文件；可与波形内 ``ann`` 列同时开启。
        ann_path:
            独立标记文件路径；缺省为 ``{波形stem}_ann{后缀}``。
        unit:
            ``mV`` 或 ``uV``。无表头时按 mV；选 uV 时强制写两行表头（第二行为单位）。
        channel_data:
            可选；按通道名覆盖导出数值（如当前预处理视图 / 重采样），各通道长度须一致。
        meta_comment_lines:
            可选；写在表头前的 ``# ...`` 注释行（预处理元数据等）。
        output_sample_rate:
            可选；导出时间轴采样率。缺省用原通道采样率；与 ``channel_data`` 重采样结果配套。
        time_origin_ms / time_end_ms:
            可选；导出时间原点与结束（绝对 ms）。输出时间列从 0 起算；
            标记相对 ``time_origin_ms``，并限制在 ``[origin, end)``。
        """
        import math

        wave_list = self.get_data_wave_list()
        if channel_names:
            want = [n for n in channel_names if n]
            by_name = {w.get_wave_name(): w for w in wave_list}
            wave_list = [by_name[n] for n in want if n in by_name]
        if not wave_list:
            return False
        series: list[list[float]] = []
        for w in wave_list:
            name = w.get_wave_name()
            if channel_data and name in channel_data:
                series.append(list(channel_data[name]))
            else:
                series.append(list(w.get_wave_data()))
        n = len(series[0])
        for col in series[1:]:
            if len(col) != n:
                raise ValueError("各导联长度不一致，无法合并为宽表")
        native_sr = int(wave_list[0].get_wave_sample_rate() or 0)
        for w in wave_list[1:]:
            if int(w.get_wave_sample_rate() or 0) != native_sr and channel_data is None:
                raise ValueError("各导联采样率不一致，无法合并为宽表")
        sr = int(output_sample_rate) if output_sample_rate and int(output_sample_rate) > 0 else native_sr
        if sr <= 0:
            raise ValueError("采样率无效，无法导出")
        start_ms = (
            int(time_origin_ms)
            if time_origin_ms is not None
            else int(wave_list[0].get_wave_start_time_ms())
        )
        end_ms = int(time_end_ms) if time_end_ms is not None else None
        unit = DataSource._normalize_wave_unit(unit)
        if unit == WAVE_UNIT_UV:
            write_header = True
        if time_format not in _TIME_COL_HEADERS:
            raise ValueError(
                f"time_format 应为 {ANN_TIME_FORMAT_S}/{ANN_TIME_FORMAT_MS}/{ANN_TIME_FORMAT_STR}"
            )
        lead_names = [w.get_wave_name() for w in wave_list]
        time_header = _TIME_COL_HEADERS[time_format]
        name_row = [time_header, *lead_names]
        unit_row = [_TIME_UNIT_HEADERS[time_format], *([unit] * len(lead_names))]
        ann_col: list[str] | None = None
        if include_ann_column and self._annotation_channels():
            ann_col = self._mixed_ann_column(n, sr, start_ms)
            name_row.append("ann")
            unit_row.append("")
        scale = 1000.0 if unit == WAVE_UNIT_UV else 1.0
        val_fmt = "{:.1f}" if unit == WAVE_UNIT_UV else "{:.3f}"

        def _fmt_val(v: float) -> str:
            try:
                fv = float(v) * scale
            except Exception:
                return ""
            if math.isnan(fv) or math.isinf(fv):
                return ""
            return val_fmt.format(fv)

        path = Path(csv_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding=encoding) as f:
            wrote_fs = False
            if meta_comment_lines:
                for line in meta_comment_lines:
                    text = str(line).rstrip("\n")
                    if not text.startswith("#"):
                        text = "# " + text
                    if _SAMPLE_RATE_COMMENT_RE.match(text.strip()):
                        wrote_fs = True
                    f.write(text + "\n")
            if not wrote_fs:
                f.write(f"# sample_rate: {sr}\n")
            writer = csv.writer(f, delimiter=delimiter)
            if write_header:
                writer.writerow(name_row)
                if unit == WAVE_UNIT_UV:
                    writer.writerow(unit_row)
            dt_ms = 1000.0 / sr
            for i in range(n):
                rel_ms = int(round(i * dt_ms))
                time_cell = DataSource._format_ann_time(rel_ms, time_format)
                row: list[Any] = [time_cell]
                for col in series:
                    row.append(_fmt_val(col[i]))
                if ann_col is not None:
                    row.append(ann_col[i])
                writer.writerow(row)
        if write_ann_file and self._annotation_channels():
            suffix = path.suffix if path.suffix else ".csv"
            out_ann = Path(ann_path) if ann_path else path.with_name(f"{path.stem}_ann{suffix}")
            out_ann.parent.mkdir(parents=True, exist_ok=True)
            self.export_annotations_to_csv(
                str(out_ann),
                sample_rate=sr,
                start_ms=start_ms,
                end_ms=end_ms,
                delimiter=delimiter,
                encoding=encoding,
                ann_format=ann_format,
                time_format=time_format,
            )
        return True


class DataSourceAhaTxt(DataSource):
    def __init__(self):
        super().__init__()
        self._data_source_type = DataSourceType.WAVEFORM
        self._data_source_class = DataSourceClass.AHA_TXT
        pass
    def load(self, file_path: str, *, sample_rate: int | None = None) -> bool:
        aha_txt = EcgFileAhaTxt()
        sr = int(sample_rate) if sample_rate and int(sample_rate) > 0 else AHA_SAMPLE_RATE_HZ
        ok = aha_txt.load(file_path, sample_rate_hz=sr)
        if not ok:
            return False
        sample_rate = aha_txt.get_sample_rate_hz()
        start_time_ms = 0
        end_time_ms = int(aha_txt.get_seconds() * 1000)
        lead_names = aha_txt.get_lead_name() or list(AHA_LEAD_NAMES)
        data_dict: dict[str, Any] = {}
        wave_names: list[str] = []
        for i, lead_name in enumerate(lead_names[:2]):
            wave = DataWaveList(
                lead_name,
                DATA_GROUP_ECG,
                sample_rate,
                aha_txt.get_channel_mv(i).tolist(),
                start_time_ms,
                end_time_ms,
            )
            data_dict[lead_name] = wave
            wave_names.append(lead_name)

        ann_items = aha_txt.get_annotations()
        annotation_list = [
            DataAnnotation(
                label,
                int(index * 1000 / sample_rate),
            )
            for index, label in ann_items
        ]
        beat_anns = DataAnnotationList(
            annotation_list,
            start_time_ms=start_time_ms,
            end_time_ms=end_time_ms,
        )
        beat_anns._data_group = DATA_GROUP_R_TYPE
        data_dict["BEAT"] = beat_anns
        if annotation_list:
            self.set_original_ann_source(file_path)

        self._data_name = file_path
        self._data_file_size = aha_txt.get_file_size()
        self._data = data_dict
        self._data_wave_name_list = wave_names
        self._data_annotation_name_list = ["BEAT"]
        self._data_start_time_ms = start_time_ms
        self._data_end_time_ms = end_time_ms
        self.set_base_datetime(None)
        self.ensure_derived_limb_leads()
        return True
class DataSourceEcgFileTxt12bit(DataSource):
    def __init__(self):
        super().__init__()
        self._data_source_type = DataSourceType.WAVEFORM
        self._data_source_class = DataSourceClass.ECG_12BIT_TXT
        pass

    def load(self,file_path:str):
        ecg_file_txt_12bit = EcgFileTxt12bit()
        ok = ecg_file_txt_12bit.load(file_path)
        load_ok = False
        if ok:
            self._data_name = file_path
            self._data_file_size = ecg_file_txt_12bit.get_file_size()
            if ecg_file_txt_12bit.get_channel_num() == 8:
                
                sample_rate = ecg_file_txt_12bit.get_sample_rate_hz()
                start_time_ms = 0
                end_time_ms = int(ecg_file_txt_12bit.get_seconds() * 1000)
                data = ecg_file_txt_12bit.get_data()
                data_len = len(data)
                data_dict = {}
                for lead_name in ECG_FILE_LEAD_NAME_12OUT:
                    data_dict[lead_name] = DataWaveList(lead_name,DATA_GROUP_ECG,sample_rate,[0.0] * data_len,start_time_ms,end_time_ms)
                
                helper = EcgHelper()
                for i in range(data_len):
                    sample_uv = data[i]
                    sample_mv = helper.input8output12mv(sample_uv)
                    lead_name_out = len(ECG_FILE_LEAD_NAME_12OUT)
                    for j in range(lead_name_out):
                        lead_name = ECG_FILE_LEAD_NAME_12OUT[j]
                        data_dict[lead_name].get_wave_data()[i] = sample_mv[j]

                self._data = data_dict
                self._data_wave_name_list = ECG_FILE_LEAD_NAME_12OUT
                self._data_start_time_ms = start_time_ms
                self._data_end_time_ms = end_time_ms
                self.set_base_datetime(None)
                self.mark_derived_limb_leads_if_present()
                load_ok = True
            elif ecg_file_txt_12bit.get_channel_num() == 1:
                sample_rate = ecg_file_txt_12bit.get_sample_rate_hz()
                start_time_ms = 0
                end_time_ms = int(ecg_file_txt_12bit.get_seconds() * 1000)
                data = ecg_file_txt_12bit.get_data()
                data_len = len(data)
                data_dict = {}
                data_dict["ECG"] = DataWaveList("ECG",DATA_GROUP_ECG,sample_rate,[0.0] * data_len,start_time_ms,end_time_ms)
                
                helper = EcgHelper()
                for i in range(data_len):
                    sample_uv = data[i]
                    sample_mv = helper.input8output12mv(sample_uv)
                    data_dict["ECG"].get_wave_data()[i] = sample_mv[0]
                        

                self._data = data_dict
                self._data_wave_name_list = ["ECG"]
                self._data_start_time_ms = start_time_ms
                self._data_end_time_ms = end_time_ms
                self.set_base_datetime(None)
                load_ok = True

        if load_ok:
            self.ensure_derived_limb_leads()
        return load_ok

class DataSourceWfdb(DataSource):
    def __init__(self):
        super().__init__()
        self._data_source_type = DataSourceType.WAVEFORM
        self._data_source_class = DataSourceClass.WFDB

    def load_from_physionet(
        self,
        record_name: str,
        pn_dir: str,
        ann_ext: str | None = None,
    ) -> bool:
        """
        从PhysioNet加载WFDB文件，record_name为文件名，pn_dir为PhysioNet目录
        返回True表示加载成功，False表示加载失败。
        ann_ext 指定标注者（atr、q1c、pu 等）；空则按库默认。
        指定了标注者但记录没有该文件时抛出 FileNotFoundError。
        """
        helper = WfdbHelper(pn_dir)
        ok = helper.load_from_physionet(record_name, pn_dir, ann_ext=ann_ext)
        if not ok:
            return False
        self._require_ann_ext(helper, record_name, ann_ext)
        return self._fill_data(helper)

    def load(
        self,
        record_name: str = "100",
        dir_path: str = MITDB_DIR,
        ann_ext: str | None = None,
    ) -> bool:
        """
        加载本地WFDB文件，record_name为文件名，dir_path为文件所在目录
        返回True表示加载成功，False表示加载失败。
        ann_ext 指定标注者；空则按库默认。
        """
        helper = WfdbHelper(dir_path)
        ok = helper.load(record_name, dir_path, ann_ext=ann_ext)
        if not ok:
            return False
        self._require_ann_ext(helper, record_name, ann_ext)
        return self._fill_data(helper)

    @staticmethod
    def _require_ann_ext(helper: WfdbHelper, record_name: str, ann_ext: str | None) -> None:
        ext = (ann_ext or "").strip().lstrip(".")
        if ext and not helper.get_ann_ext():
            raise FileNotFoundError(f"{record_name} 没有 .{ext} 标注")

    def _fill_data(self,helper: WfdbHelper):
        sample_rate = int(round(helper.get_fs()))
        start_time_ms = 0
        end_time_ms = int(helper.get_seconds() * 1000)
        data_dict: dict[str, Any] = {}
        wave_names: list[str] = []
        for i, lead_name in enumerate(helper.get_sig_name()):
            name = canonical_ecg_lead_name(lead_name)
            if name in data_dict:
                # 规范名冲突时保留原始名，避免覆盖
                name = str(lead_name)
            wave = DataWaveList(
                name,
                infer_wave_data_group(name),
                sample_rate,
                helper.get_channel_mv(i).tolist(),
                start_time_ms,
                end_time_ms,
            )
            data_dict[name] = wave
            wave_names.append(name)

        beat_list = [
            DataAnnotation(label, int(index * 1000 / sample_rate))
            for index, label in helper.get_beat_annotations()
        ]
        beat_anns = DataAnnotationList(
            beat_list,
            start_time_ms=start_time_ms,
            end_time_ms=end_time_ms,
        )
        beat_anns._data_group = DATA_GROUP_R_TYPE
        data_dict["BEAT"] = beat_anns
        ann_names = ["BEAT"]

        wave_items = helper.get_wave_annotations()
        if wave_items:
            wave_list = [
                DataAnnotation(label, int(index * 1000 / sample_rate))
                for index, label in wave_items
            ]
            wave_anns = DataAnnotationList(
                wave_list,
                start_time_ms=start_time_ms,
                end_time_ms=end_time_ms,
            )
            wave_anns._data_group = DATA_GROUP_ANNOTATION
            data_dict[ANN_CHANNEL_WAVE] = wave_anns
            ann_names.append(ANN_CHANNEL_WAVE)

        rhythm_items = helper.get_rhythm_annotations()
        if rhythm_items:
            rhythm_list = [
                DataAnnotation(label, int(index * 1000 / sample_rate))
                for index, label in rhythm_items
            ]
            rhythm_anns = DataAnnotationList(
                rhythm_list,
                start_time_ms=start_time_ms,
                end_time_ms=end_time_ms,
            )
            rhythm_anns._data_group = DATA_GROUP_RHYTHM
            data_dict["RHYTHM"] = rhythm_anns
            ann_names.append("RHYTHM")

        record_path = str(Path(helper.get_dir_path()) / helper.get_record_name())
        loaded_ext = str(helper.get_ann_ext() or "").lstrip(".")
        if loaded_ext and loaded_ext.lower() != "atr":
            record_path = f"{record_path} [{loaded_ext}]"
        has_ann = any(
            isinstance(data_dict.get(name), DataAnnotationList)
            and data_dict[name].get_annotation_list()
            for name in ann_names
        )
        if has_ann:
            ext = loaded_ext or "atr"
            directory = str(helper.get_dir_path() or "").rstrip("\\/")
            record = helper.get_record_name()
            ann_file = f"{record}.{ext}"
            self.set_original_ann_source(
                f"{directory}/{ann_file}" if directory else ann_file
            )
        self._data_name = record_path
        self._data_file_size = helper.get_file_size()
        self._data = data_dict
        self._data_wave_name_list = wave_names
        self._data_annotation_name_list = ann_names
        self._data_start_time_ms = start_time_ms
        self._data_end_time_ms = end_time_ms
        self.set_base_datetime(helper.get_base_datetime())
        self.ensure_derived_limb_leads()
        return True


def _strip_table_cell(text: str) -> str:
    return (text or "").strip().strip("'\"")


def _parse_time_to_seconds(text: str, time_kind: str | None = None) -> float | None:
    s = _strip_table_cell(text)
    if not s:
        return None
    if s.startswith("[") and s.endswith("]"):
        s = s[1:-1]
    if time_kind == ANN_TIME_FORMAT_MS:
        try:
            return float(s) / 1000.0
        except ValueError:
            return None
    if s.count(":") == 2:
        try:
            h, m, rest = s.split(":")
            return int(h) * 3600 + int(m) * 60 + float(rest)
        except ValueError:
            return None
    if s.count(":") == 1:
        try:
            a, b = s.split(":")
            return int(a) * 60 + float(b)
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def _is_unit_token(text: str) -> bool:
    t = _strip_table_cell(text).lower().replace("µ", "u").replace("μ", "u")
    return t in {
        "mv", "uv", "s", "ms",
        "hh:mm:ss.sss", "hh:mm:ss.mmm",
    }


def _is_float_token(text: str) -> bool:
    try:
        float(_strip_table_cell(text))
        return True
    except ValueError:
        return False


def _parse_fs_from_comment_text(text: str) -> int | None:
    """从导出元数据注释中读取采样率（# sample_rate: / # resample: ... -> N Hz）。"""
    found: int | None = None
    for ln in text.splitlines():
        s = ln.strip()
        if not s.startswith("#"):
            continue
        m = _SAMPLE_RATE_COMMENT_RE.match(s)
        if m:
            hz = int(round(float(m.group(1))))
            if hz >= 1:
                return hz
        m = _RESAMPLE_COMMENT_RE.match(s)
        if m:
            hz = int(round(float(m.group(1))))
            if hz >= 1:
                found = hz
    return found


def _parse_text_to_rows(text: str) -> list[list[str]]:
    # 跳过空行与导出元数据注释（# ...），避免被当成表头
    lines: list[str] = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        lines.append(s)
    if not lines:
        return []
    rows = list(csv.reader(lines))
    if rows and len(rows[0]) < 2:
        rows = [ln.split() for ln in lines]
    return rows


def _infer_hz_from_times(times_s: list[float]) -> int | None:
    if len(times_s) < 2:
        return None
    n = min(len(times_s) - 1, 40)
    dts: list[float] = []
    for i in range(n):
        d = times_s[i + 1] - times_s[i]
        if d > 1e-9:
            dts.append(d)
    if not dts:
        return None
    hz = int(round(1.0 / (sum(dts) / len(dts))))
    if hz < 1:
        return None
    for common in (100, 125, 128, 200, 250, 256, 360, 500, 512, 1000, 1024):
        if abs(hz - common) <= max(1, int(common * 0.02)):
            return common
    return hz


def _guess_time_kind_from_values(values: list[str]) -> str:
    cleaned = [_strip_table_cell(v) for v in values if _strip_table_cell(v)]
    if any(":" in v for v in cleaned):
        return ANN_TIME_FORMAT_STR
    nums: list[float] = []
    for v in cleaned:
        t = _parse_time_to_seconds(v)
        if t is None:
            return ANN_TIME_FORMAT_S
        nums.append(t)
    dts = [nums[i + 1] - nums[i] for i in range(len(nums) - 1) if nums[i + 1] > nums[i]]
    if dts and min(dts) >= 1.0:
        return ANN_TIME_FORMAT_MS
    return ANN_TIME_FORMAT_S


def _looks_like_time_column(values: list[str], time_kind: str | None = None) -> bool:
    cleaned = [_strip_table_cell(v) for v in values if str(v).strip()]
    if len(cleaned) < 2:
        return False
    if any(":" in v or "[" in v for v in cleaned):
        return True
    parsed: list[float] = []
    for v in cleaned:
        t = _parse_time_to_seconds(v, time_kind)
        if t is None:
            return False
        parsed.append(t)
    dts = [parsed[i + 1] - parsed[i] for i in range(len(parsed) - 1)]
    pos = [d for d in dts if d > 1e-9]
    if len(pos) < max(1, len(dts) // 2):
        return False
    mean_dt = sum(pos) / len(pos)
    return 1e-5 <= mean_dt <= 2.0


def _read_head_tail_lines(path: Path, head_n: int = 80, tail_n: int = 80) -> tuple[list[str], list[str], int]:
    size = path.stat().st_size

    def _decode(buf: bytes) -> str:
        for enc in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                return buf.decode(enc)
            except UnicodeDecodeError:
                continue
        return buf.decode("utf-8", errors="replace")

    with path.open("rb") as f:
        head_buf = f.read(256_000)
        tail_buf = b""
        if size > len(head_buf):
            f.seek(max(0, size - 64_000))
            tail_buf = f.read()
    head_lines = [ln for ln in _decode(head_buf).splitlines() if ln.strip()][:head_n]
    tail_lines: list[str] = []
    if tail_buf:
        tail_lines = [ln for ln in _decode(tail_buf).splitlines() if ln.strip()][-tail_n:]
    return head_lines, tail_lines, size


def _inspect_wide_rows(rows: list[list[str]]) -> dict[str, Any] | None:
    if not rows or len(rows[0]) < 2:
        return None
    if _strip_table_cell(rows[0][0]).lower() == "time" and len(rows[0]) >= 3:
        if _strip_table_cell(rows[0][1]).lower() in ("sample#", "sample"):
            return None

    idx = 0
    names: list[str] | None = None
    unit = WAVE_UNIT_MV
    time_kind: str | None = None
    first = [_strip_table_cell(c) for c in rows[0]]
    first_wave_numeric = False
    if len(first) > 1:
        first_wave_numeric = _is_float_token(first[1])
    first_is_data = _parse_time_to_seconds(first[0]) is not None and first_wave_numeric
    if not first_is_data:
        names = first
        time_h = names[0].lower()
        if "ms" in time_h and "time" in time_h.replace(" ", ""):
            time_kind = ANN_TIME_FORMAT_MS
        elif time_h in ("time_ms",):
            time_kind = ANN_TIME_FORMAT_MS
        elif time_h in ("time_s", "time [s]", "time[s]"):
            time_kind = ANN_TIME_FORMAT_S
        elif "elapsed" in time_h or time_h in ("time_str", "time"):
            time_kind = ANN_TIME_FORMAT_STR
        idx = 1
        if idx < len(rows) and any(_is_unit_token(c) for c in rows[idx]):
            unit_cells = [_strip_table_cell(c) for c in rows[idx]]
            for cell in unit_cells[1:]:
                nu = DataSource._normalize_wave_unit(cell) if cell else ""
                if cell and _is_unit_token(cell) and nu == WAVE_UNIT_UV:
                    unit = WAVE_UNIT_UV
                    break
            idx += 1
        has_header = True
        has_time = bool(time_kind) or any(k in time_h for k in ("time", "elapsed"))
    else:
        has_header = False
        has_time = False

    data_rows = rows[idx:]
    if not data_rows:
        return None
    n_col = max(len(r) for r in data_rows)
    probe_vals = [_strip_table_cell(r[0]) for r in data_rows[:12] if r]
    if not has_header:
        if not time_kind:
            time_kind = _guess_time_kind_from_values(probe_vals)
        has_time = _looks_like_time_column(probe_vals, time_kind)

    has_ann = False
    if names is not None and names and names[-1].lower() == "ann":
        has_ann = True
    else:
        last_vals = [_strip_table_cell(r[-1]) for r in data_rows[:30] if r]
        nonempty = [v for v in last_vals if v]
        if nonempty and not all(_is_float_token(v) for v in nonempty):
            has_ann = True

    n_wave = n_col - (1 if has_time else 0) - (1 if has_ann else 0)
    if n_wave < 1:
        return None
    if names is None:
        lead_names = [f"ch{i + 1}" for i in range(n_wave)]
    elif has_time:
        lead_names = names[1:1 + n_wave]
    else:
        lead_names = names[:n_wave]
        if names and names[0].lower() in ("time", "elapsed time", "time_s", "time_ms", "time_str"):
            lead_names = names[1:1 + n_wave]
    while len(lead_names) < n_wave:
        lead_names.append(f"ch{len(lead_names) + 1}")

    inferred_hz = None
    if has_time:
        times: list[float] = []
        for row in data_rows[:40]:
            if not row:
                continue
            t = _parse_time_to_seconds(_strip_table_cell(row[0]), time_kind)
            if t is not None:
                times.append(t)
        inferred_hz = _infer_hz_from_times(times)

    return {
        "has_header": has_header,
        "names": names,
        "unit": unit,
        "time_kind": time_kind,
        "has_time": has_time,
        "has_ann": has_ann,
        "data_index": idx,
        "n_wave": n_wave,
        "n_col": n_col,
        "lead_names": lead_names,
        "inferred_hz": inferred_hz,
    }


def _detect_ann_file_format(rows: list[list[str]]) -> str:
    if not rows:
        return ANN_FILE_FORMAT_SIMPLE
    first = [_strip_table_cell(c) for c in rows[0]]
    low = [c.lower() for c in first]
    if any(k in low for k in ("sample#", "sample", "(code)")):
        return ANN_FILE_FORMAT_ATM
    if "time" in low and "type" in low:
        return ANN_FILE_FORMAT_ATM
    if len(first) >= 7:
        return ANN_FILE_FORMAT_ATM
    return ANN_FILE_FORMAT_SIMPLE


def parse_annotation_file(
    file_path: str,
    *,
    ann_format: str | None = None,
    sample_rate: int = 0,
    start_ms: int = 0,
) -> dict[str, Any]:
    """解析 atm / simple 标记文件，返回 beats / rhythms。"""
    path = Path(file_path)
    out: dict[str, Any] = {
        "ok": False,
        "error": "",
        "format": "",
        "beats": [],
        "rhythms": [],
        "count": 0,
    }
    if not path.is_file():
        out["error"] = "文件不存在"
        return out
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raw = path.read_text(encoding="utf-8")
    rows = _parse_text_to_rows(raw)
    if not rows:
        out["error"] = "文件为空"
        return out
    fmt = (ann_format or "").strip().lower()
    if fmt not in (ANN_FILE_FORMAT_ATM, ANN_FILE_FORMAT_SIMPLE):
        fmt = _detect_ann_file_format(rows)
    out["format"] = fmt
    idx = 0
    first = [_strip_table_cell(c).lower() for c in rows[0]]
    if first and first[0] in ("time", "time_s", "time_ms", "time_str", "elapsed time"):
        idx = 1
    data_rows = rows[idx:]
    if not data_rows:
        out["error"] = "没有标记数据"
        return out
    time_kind = _guess_time_kind_from_values(
        [_strip_table_cell(r[0]) for r in data_rows[:12] if r]
    )
    beats: list[DataAnnotation] = []
    rhythms: list[DataAnnotation] = []
    sr = int(sample_rate or 0)

    def _row_time_ms(cells: list[str]) -> int | None:
        t = _parse_time_to_seconds(cells[0], time_kind) if cells else None
        if t is not None:
            return int(start_ms) + int(round(t * 1000))
        if fmt == ANN_FILE_FORMAT_ATM and sr > 0 and len(cells) > 1:
            sample_txt = _strip_table_cell(cells[1])
            try:
                sample = int(float(sample_txt))
            except ValueError:
                return None
            return int(start_ms) + int(round(sample * 1000 / sr))
        return None

    for row in data_rows:
        cells = [_strip_table_cell(c) for c in row]
        if not cells:
            continue
        t_ms = _row_time_ms(cells)
        if t_ms is None:
            continue
        if fmt == ANN_FILE_FORMAT_ATM:
            if len(cells) < 3:
                continue
            typ = cells[2]
            aux = cells[7] if len(cells) > 7 else ""
            if typ == "+":
                label = aux or "+"
                rhythms.append(DataAnnotation(label, t_ms))
            else:
                label = typ or aux
                if not label:
                    continue
                if label.startswith("(") and label != "(":
                    rhythms.append(DataAnnotation(label, t_ms))
                else:
                    beats.append(DataAnnotation(label, t_ms))
        else:
            if len(cells) < 2:
                continue
            label = cells[1]
            if not label:
                continue
            if label.startswith("(") or label == "+":
                rhythms.append(DataAnnotation(label, t_ms))
            else:
                beats.append(DataAnnotation(label, t_ms))

    if not beats and not rhythms:
        out["error"] = "未能解析到标记"
        return out
    out["ok"] = True
    out["beats"] = beats
    out["rhythms"] = rhythms
    out["count"] = len(beats) + len(rhythms)
    return out


def analyze_txt_file(file_path: str, kind: str) -> dict[str, Any]:
    """分析 txt/csv：通道名、是否有 ann、能否从时间列推算采样率。不读入全部波形。"""
    path = Path(file_path)
    kind = (kind or "").strip().lower()
    if kind in ("singal_txt", "ecg_plot_txt", "csv"):
        kind = TXT_KIND_SIGNAL
    result: dict[str, Any] = {
        "ok": False,
        "error": "",
        "kind": kind,
        "path": str(path),
        "channel_names": [],
        "has_ann": False,
        "has_time": False,
        "time_kind": None,
        "sample_rate": None,
        "sample_rate_locked": False,
        "sample_rate_note": "",
        "unit": WAVE_UNIT_MV,
        "has_header": False,
        "n_cols": 0,
        "file_size": 0,
    }
    if not path.is_file():
        result["error"] = "文件不存在"
        return result
    try:
        head_lines, tail_lines, size = _read_head_tail_lines(path)
    except OSError as exc:
        result["error"] = str(exc)
        return result
    result["file_size"] = size
    if not head_lines:
        result["error"] = "文件为空"
        return result

    if kind == TXT_KIND_AHA:
        rows = _parse_text_to_rows("\n".join(head_lines))
        if not rows or len(rows[0]) < 2:
            result["error"] = "不像 AHA TXT（需要至少两列整数采样）"
            return result
        n_col = len(rows[0])
        ch1_ok = _is_float_token(rows[0][0]) and _is_float_token(rows[0][1])
        if not ch1_ok:
            result["error"] = "首行不是 AHA 整数采样（ch1,ch2[,ann]）"
            return result
        has_ann_col = n_col >= 3
        ann_seen = False
        if has_ann_col:
            scan = rows + _parse_text_to_rows("\n".join(tail_lines))
            for row in scan:
                if len(row) >= 3 and _strip_table_cell(row[2]):
                    ann_seen = True
                    break
        result.update({
            "ok": True,
            "channel_names": list(AHA_LEAD_NAMES),
            "has_ann": has_ann_col,
            "has_time": False,
            "time_kind": None,
            "sample_rate": AHA_SAMPLE_RATE_HZ,
            "sample_rate_locked": False,
            "sample_rate_note": f"AHA 约定 {AHA_SAMPLE_RATE_HZ} Hz，可修改"
            + ("；预览已见到标记" if ann_seen else "；前段可能无标记，注释常在末段"),
            "unit": WAVE_UNIT_MV,
            "has_header": False,
            "n_cols": n_col,
        })
        return result

    if kind != TXT_KIND_SIGNAL:
        result["error"] = f"未知类型：{kind}"
        return result

    rows = _parse_text_to_rows("\n".join(head_lines))
    meta = _inspect_wide_rows(rows)
    if meta is None:
        result["error"] = "无法按 signal_txt 解析（需要逗号或空格分隔的宽表）"
        return result
    comment_sr = _parse_fs_from_comment_text("\n".join(head_lines))
    sr = comment_sr if comment_sr else meta["inferred_hz"]
    if comment_sr:
        note = f"注释标明 {comment_sr} Hz，可修改"
    elif meta["has_time"] and sr:
        note = f"由时间列推算 {sr} Hz，可修改"
    elif meta["has_time"]:
        note = "有时间列但未能推算采样率，请手动填写"
    else:
        note = "无时间列，无法推算采样率，请手动填写"
    result.update({
        "ok": True,
        "channel_names": list(meta["lead_names"]),
        "has_ann": bool(meta["has_ann"]),
        "has_time": bool(meta["has_time"]),
        "time_kind": meta["time_kind"],
        "sample_rate": sr,
        "sample_rate_locked": False,
        "sample_rate_note": note,
        "unit": meta["unit"],
        "has_header": bool(meta["has_header"]),
        "n_cols": int(meta["n_col"]),
    })
    return result


def load_txt_file(
    file_path: str,
    kind: str,
    *,
    sample_rate: int | None = None,
) -> DataSource | None:
    kind = (kind or "").strip().lower()
    if kind in ("singal_txt", "ecg_plot_txt", "csv"):
        kind = TXT_KIND_SIGNAL
    if kind == TXT_KIND_AHA:
        src: DataSource = DataSourceAhaTxt()
        ok = src.load(file_path, sample_rate=sample_rate)
        return src if ok else None
    if kind == TXT_KIND_SIGNAL:
        src = DataSourceCsv()
        ok = src.load(file_path, sample_rate=sample_rate)
        return src if ok else None
    return None


class DataSourceCsv(DataSource):
    """宽表心电 .csv / .txt，解析不区分后缀。"""

    def __init__(self):
        super().__init__()
        self._data_source_type = DataSourceType.WAVEFORM
        self._data_source_class = DataSourceClass.CSV

    def load(self, file_path: str, *, sample_rate: int | None = None) -> bool:
        path = Path(file_path)
        if not path.is_file():
            return False
        try:
            raw = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            raw = path.read_text(encoding="utf-8")
        if sample_rate is None:
            sample_rate = _parse_fs_from_comment_text(raw)
        rows = _parse_text_to_rows(raw)
        meta = _inspect_wide_rows(rows)
        if meta is None:
            return False
        data_rows = rows[int(meta["data_index"]):]
        if not data_rows:
            return False
        has_time = bool(meta["has_time"])
        has_ann = bool(meta["has_ann"])
        n_wave = int(meta["n_wave"])
        lead_names = list(meta["lead_names"])
        time_kind = meta["time_kind"]
        unit = str(meta["unit"] or WAVE_UNIT_MV)
        times_s: list[float] = []
        waves: list[list[float]] = [[] for _ in range(n_wave)]
        anns: list[tuple[int, str]] = []
        scale = 0.001 if unit == WAVE_UNIT_UV else 1.0
        for row in data_rows:
            cells = [_strip_table_cell(c) for c in row]
            if has_time:
                if len(cells) < 1 + n_wave:
                    continue
                t = _parse_time_to_seconds(cells[0], time_kind)
                if t is None:
                    continue
                times_s.append(t)
                wave_off = 1
            else:
                if len(cells) < n_wave:
                    continue
                wave_off = 0
            sample_i = len(waves[0])
            for j in range(n_wave):
                try:
                    waves[j].append(float(cells[wave_off + j]) * scale)
                except (TypeError, ValueError):
                    waves[j].append(0.0)
            if has_ann and len(cells) > wave_off + n_wave:
                label = cells[wave_off + n_wave]
                if label:
                    anns.append((sample_i, label))

        n = len(waves[0]) if waves else 0
        if n < 2:
            return False
        if sample_rate is None:
            if has_time:
                sample_rate = _infer_hz_from_times(times_s)
            else:
                sample_rate = None
        if sample_rate is None or int(sample_rate) < 1:
            return False
        sample_rate = int(sample_rate)
        start_time_ms = 0
        if has_time and times_s:
            end_time_ms = int(round(times_s[-1] * 1000))
        else:
            end_time_ms = int(round((n - 1) * 1000 / sample_rate))
        data_dict: dict[str, Any] = {}
        for name, series in zip(lead_names, waves):
            data_dict[name] = DataWaveList(
                name,
                infer_wave_data_group(name),
                sample_rate,
                series,
                start_time_ms,
                end_time_ms,
            )
        ann_names: list[str] = []
        if anns:
            beat_list: list[DataAnnotation] = []
            rhythm_list: list[DataAnnotation] = []
            for idx, label in anns:
                if has_time and idx < len(times_s):
                    t_ms = int(round(times_s[idx] * 1000))
                else:
                    t_ms = int(idx * 1000 / sample_rate)
                if label.startswith("(") or label == "+":
                    rhythm_list.append(DataAnnotation(label, t_ms))
                else:
                    beat_list.append(DataAnnotation(label, t_ms))
            if beat_list:
                beat_obj = DataAnnotationList(
                    beat_list, start_time_ms=start_time_ms, end_time_ms=end_time_ms
                )
                beat_obj._data_group = DATA_GROUP_R_TYPE
                data_dict["BEAT"] = beat_obj
                ann_names.append("BEAT")
            if rhythm_list:
                rhythm_obj = DataAnnotationList(
                    rhythm_list, start_time_ms=start_time_ms, end_time_ms=end_time_ms
                )
                rhythm_obj._data_group = DATA_GROUP_RHYTHM
                data_dict["RHYTHM"] = rhythm_obj
                ann_names.append("RHYTHM")

        self._data_name = str(path)
        self._data_file_size = path.stat().st_size
        self._data = data_dict
        self._data_wave_name_list = lead_names
        self._data_annotation_name_list = ann_names
        self._data_start_time_ms = start_time_ms
        self._data_end_time_ms = end_time_ms
        self.set_base_datetime(None)
        self.ensure_derived_limb_leads()
        return True


_KIT_FORMAT_TO_CLASS = {
    "hl7_aecg": DataSourceClass.HL7_AECG,
    "scp_ecg": DataSourceClass.SCP_ECG,
    "scp": DataSourceClass.SCP_ECG,
    "sierra_xml": DataSourceClass.SIERRA_XML,
    "sierra": DataSourceClass.SIERRA_XML,
    "ge_muse_xml": DataSourceClass.GE_MUSE_XML,
    "muse": DataSourceClass.GE_MUSE_XML,
    "edf": DataSourceClass.EDF,
    "edf_plus": DataSourceClass.EDF_PLUS,
    "edf+": DataSourceClass.EDF_PLUS,
    "mfer": DataSourceClass.MFER,
    "ishne_holter": DataSourceClass.ISHNE_HOLTER,
    "ishne": DataSourceClass.ISHNE_HOLTER,
    "dicom_waveform": DataSourceClass.DICOM_WAVEFORM,
    "dicom": DataSourceClass.DICOM_WAVEFORM,
    "mortara_el250": DataSourceClass.MORTARA_EL250,
    "ge_mac2000": DataSourceClass.GE_MAC2000,
    "beneheart_r12": DataSourceClass.BENEHEART_R12,
    "neutral_holter_arc": DataSourceClass.EDAN_ARC,
    "edan_arc": DataSourceClass.EDAN_ARC,
}

_KIT_EXT_TO_CLASS = {
    ".scp": DataSourceClass.SCP_ECG,
    ".edf": DataSourceClass.EDF,
    ".dcm": DataSourceClass.DICOM_WAVEFORM,
    ".ecg": DataSourceClass.ISHNE_HOLTER,
    ".hol": DataSourceClass.ISHNE_HOLTER,
    ".mwf": DataSourceClass.MFER,
    ".mfer": DataSourceClass.MFER,
}


def _class_from_kit_format(source_format: str, file_path: Path) -> str:
    key = (source_format or "").strip().lower().replace("-", "_").replace(" ", "_")
    if key in _KIT_FORMAT_TO_CLASS:
        return _KIT_FORMAT_TO_CLASS[key]
    by_ext = _KIT_EXT_TO_CLASS.get(file_path.suffix.lower())
    if by_ext:
        return by_ext
    if key and key not in ("ecgdatakit", "unknown"):
        return key
    return DataSourceClass.OTHER_CLASS


class DataSourceEcgDataKit(DataSource):
    """ECGDataKit 适配：HL7 aECG / Sierra / MUSE / EDF / DICOM / ISHNE / SCP 等。

    解析走 EcgDataKitHelper。WFDB 仍走 DataSourceWfdb。
    """

    def __init__(self):
        super().__init__()
        self._data_source_type = DataSourceType.WAVEFORM
        self._data_source_class = DataSourceClass.OTHER_CLASS
        self._kit_format = ""
        self._last_error = ""

    def get_kit_format(self) -> str:
        return self._kit_format

    def get_last_error(self) -> str:
        return self._last_error

    def load(self, file_path: str) -> bool:
        helper = EcgDataKitHelper()
        ok = helper.load(file_path)
        if not ok:
            self._last_error = helper.get_last_error()
            return False
        return self._fill_data(helper)

    def _fill_data(self, helper: EcgDataKitHelper) -> bool:
        path = Path(helper.get_file_path())
        hz = int(helper.get_fs())
        n = helper.get_n_samples()
        start_ms = 0
        end_ms = int(round(n * 1000.0 / hz)) if hz else 0
        data_dict: dict[str, Any] = {}
        wave_names: list[str] = []
        for i, name in enumerate(helper.get_sig_name()):
            samples = helper.get_channel_mv(i)
            data_dict[name] = DataWaveList(
                name, infer_wave_data_group(name), hz, samples, start_ms, end_ms
            )
            wave_names.append(name)

        self._kit_format = helper.get_source_format()
        self._data_source_class = _class_from_kit_format(self._kit_format, path)
        self._data_name = path.name
        self._data_file_size = helper.get_file_size()
        self._data = data_dict
        self._data_wave_name_list = wave_names
        self._data_annotation_name_list = []
        self._data_start_time_ms = start_ms
        self._data_end_time_ms = end_ms
        self.set_base_datetime(helper.get_base_datetime())
        self.ensure_derived_limb_leads()
        return True


if __name__ == "__main__":
    # 测试解析
    file_path = "12lead_500hz_12bit.ecg"

    print(f"正在解析文件: {file_path}")
    data_source = DataSourceEcgFileTxt12bit()
    ok = data_source.load(file_path)
    if ok:
        print(f"文件解析成功")
    else:
        print(f"文件解析失败")

    print(f"数据源名称: {data_source.get_data_name()}")
    print(f"数据源数据: {data_source.get_data_names()}")
    start_time_ms = data_source.get_data_start_time_ms()
    end_time_ms = data_source.get_data_end_time_ms()
    print(f"数据源数据开始时间: {start_time_ms}")
    print(f"数据源数据结束时间: {end_time_ms}")
    seconds = (end_time_ms - start_time_ms) / 1000
    print(f"数据源数据时长: {seconds}秒")
    for name in data_source.get_data_names():
        print(f"数据源数据: {name}")
        data_list = data_source.get_data_by_name(name)
        data_type = data_list.get_data_type()
        print(f"数据源数据类型: {data_type}")
        if data_type == DataSourceType.WAVEFORM:
            if not isinstance(data_list, DataWaveList):
                print(f"期望波形类型，实际: {type(data_list)}")
            else:
                wave_list: DataWaveList = data_list
                sample_rate = wave_list.get_wave_sample_rate()
                sample_len = len(wave_list.get_wave_data())
                sample_duration_s = sample_len / sample_rate
                print(f"波形长度 {sample_rate}，sample_duration_s: {sample_duration_s}")
                
        elif data_type == DataSourceType.ANNOTATION:
            if not isinstance(data_list, DataAnnotationList):
                print(f"期望注释类型，实际: {type(data_list)}")
            else:
                annotation_list: DataAnnotationList = data_list

                ann_list = annotation_list.get_annotation_list()
                ann_len = len(ann_list)
                start_time_ms = ann_list[0].get_annotation_time_start_ms()
                end_time_ms = ann_list[-1].get_annotation_time_end_ms()
                print(f"数据源数据({start_time_ms}–{end_time_ms}ms 注释长度 {ann_len})")
        else:
            print(f"未知数据源数据类型: {data_type}")
    csv_path = file_path
    data_source.export_waveforms_to_csv(f"{csv_path}.csv")
