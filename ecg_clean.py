"""波形清洗 Session：P1 ECGDataKit + P2 NeuroKit2（按组作用域 + 整通道缓存）。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

from data_source import (
    DATA_GROUP_ECG,
    DATA_GROUP_PPG,
    DATA_GROUP_RESP,
    DataSource,
    DataWaveList,
    resolve_wave_data_group,
)
from ecg_filter_kit import (
    is_kit_filter_available,
    kit_filter_unavailable_reason,
)
from neurokit2_helper import (
    is_neurokit2_available,
    neurokit2_unavailable_reason,
)
from i18n import tr

PRESET_OFF = "ecg_off"
PRESET_DIAGNOSTIC = "ecg_kit_diagnostic"
PRESET_MONITORING = "ecg_kit_monitoring"
PRESET_DEFAULT = "ecg_kit_default"
PRESET_BASELINE = "ecg_kit_baseline"
PRESET_CUSTOM = "ecg_kit_custom"

# NeuroKit2 ECG
PRESET_NK_NEUROKIT = "ecg_nk_neurokit"
PRESET_NK_BIOSPPY = "ecg_nk_biosppy"
PRESET_NK_PANTOMPKINS = "ecg_nk_pantompkins"
PRESET_NK_HAMILTON = "ecg_nk_hamilton"
PRESET_NK_ELGENDI = "ecg_nk_elgendi"
PRESET_NK_ENGZEE = "ecg_nk_engzee"
PRESET_NK_VG = "ecg_nk_vg"
PRESET_NK_TC = "ecg_nk_tc"

# RESP / PPG
PRESET_RSP_OFF = "rsp_off"
PRESET_RSP_KHODADAD = "rsp_nk_khodadad"
PRESET_RSP_BIOSPPY = "rsp_nk_biosppy"
PRESET_RSP_HAMPEL = "rsp_nk_hampel"

PRESET_PPG_OFF = "ppg_off"
PRESET_PPG_ELGENDI = "ppg_nk_elgendi"
PRESET_PPG_NABIAN = "ppg_nk_nabian"
PRESET_PPG_LANGEVIN = "ppg_nk_langevin"

# UI 分区分隔（不可选；ASCII，避免 DearPyGui 缺字）
ECG_SEP_KIT = "--- Kit ---"
ECG_SEP_NK = "--- NeuroKit2 ---"

OVERVIEW_RAW = "raw"
OVERVIEW_CLEAN = "clean"

def _preset_labels() -> dict[str, str]:
    """下拉显示名。每次读取当前语言，避免进程启动后切换语言仍用旧文案。"""
    return {
        PRESET_OFF: tr("preset.off"),
        PRESET_DIAGNOSTIC: tr("preset.ecg_diagnostic"),
        PRESET_MONITORING: tr("preset.ecg_monitoring"),
        PRESET_DEFAULT: tr("preset.ecg_default"),
        PRESET_BASELINE: tr("preset.baseline"),
        PRESET_CUSTOM: tr("preset.custom"),
        PRESET_NK_NEUROKIT: "NK neurokit",
        PRESET_NK_BIOSPPY: "NK biosppy",
        PRESET_NK_PANTOMPKINS: "NK Pan-Tompkins",
        PRESET_NK_HAMILTON: "NK Hamilton",
        PRESET_NK_ELGENDI: "NK Elgendi",
        PRESET_NK_ENGZEE: "NK EngZeeMod",
        PRESET_NK_VG: "NK VG",
        PRESET_NK_TC: "NK TemplateConv",
        PRESET_RSP_OFF: tr("preset.off"),
        PRESET_RSP_KHODADAD: "NK Khodadad2018",
        PRESET_RSP_BIOSPPY: "NK biosppy",
        PRESET_RSP_HAMPEL: "NK Hampel",
        PRESET_PPG_OFF: tr("preset.off"),
        PRESET_PPG_ELGENDI: "NK Elgendi",
        PRESET_PPG_NABIAN: "NK Nabian2018",
        PRESET_PPG_LANGEVIN: "NK Langevin2021",
    }


_ECG_PRESET_IDS = (
    PRESET_OFF,
    PRESET_DIAGNOSTIC,
    PRESET_MONITORING,
    PRESET_DEFAULT,
    PRESET_BASELINE,
    PRESET_CUSTOM,
    PRESET_NK_NEUROKIT,
    PRESET_NK_BIOSPPY,
    PRESET_NK_PANTOMPKINS,
    PRESET_NK_HAMILTON,
    PRESET_NK_ELGENDI,
    PRESET_NK_ENGZEE,
    PRESET_NK_VG,
    PRESET_NK_TC,
)
_RSP_PRESET_IDS = (
    PRESET_RSP_OFF,
    PRESET_RSP_KHODADAD,
    PRESET_RSP_BIOSPPY,
    PRESET_RSP_HAMPEL,
)
_PPG_PRESET_IDS = (
    PRESET_PPG_OFF,
    PRESET_PPG_ELGENDI,
    PRESET_PPG_NABIAN,
    PRESET_PPG_LANGEVIN,
)



# 下拉预设名义参数（高频在运行时按 Nyquist 自动下调）
ECG_PRESET_SPECS: dict[str, dict[str, Any]] = {
    PRESET_DIAGNOSTIC: {
        "name_key": "preset.diag",
        "band": "0.05–150 Hz",
        "low": 0.05,
        "high": 150.0,
        "order": 4,
        "notch_key": "preset.notch_adjustable",
        "note_key": "preset.note_diag",
    },
    PRESET_MONITORING: {
        "name_key": "preset.mon",
        "band": "0.67–40 Hz",
        "low": 0.67,
        "high": 40.0,
        "order": 4,
        "notch_key": "preset.notch_adjustable",
        "note_key": "preset.note_mon",
    },
    PRESET_DEFAULT: {
        "name_key": "preset.default_prefix",
        "band": "0.5–40 Hz",
        "low": 0.5,
        "high": 40.0,
        "order": 4,
        "notch_key": "preset.notch_fixed50",
        "note_key": "preset.note_default",
    },
    PRESET_BASELINE: {
        "name_key": "preset.baseline",
        "band_key": "preset.band_baseline",
        "low": None,
        "high": None,
        "order": 2,
        "notch_key": "common.none",
        "note_key": "preset.note_baseline",
    },
    PRESET_CUSTOM: {
        "name_key": "preset.custom",
        "band_key": "preset.band_custom",
        "low": None,
        "high": None,
        "order": None,
        "notch_key": "preset.notch_optional",
        "note_key": "preset.note_custom",
    },
}


def preset_spec_text(preset_id: str) -> dict[str, Any]:
    """参数对话框用的预设说明。name / band / notch / note 为当前语言。"""
    spec = ECG_PRESET_SPECS[preset_id]
    band = spec.get("band")
    if band is None and spec.get("band_key"):
        band = tr(str(spec["band_key"]))
    return {
        "name": tr(str(spec["name_key"])),
        "band": band or "",
        "low": spec.get("low"),
        "high": spec.get("high"),
        "order": spec.get("order"),
        "notch": tr(str(spec["notch_key"])),
        "note": tr(str(spec["note_key"])),
    }


@dataclass
class CleanParams:
    notch_freq: float = 50.0  # 0 = 关
    baseline_cutoff: float = 0.5
    custom_low: float = 0.5
    custom_high: float = 40.0
    custom_order: int = 4
    custom_notch: bool = True
    notch_quality: float = 30.0
    # NeuroKit2 额外参数
    hampel_threshold: float = 3.0
    nabian_heart_rate: float = 75.0

    def hash_key(self) -> str:
        payload = {
            "notch_freq": self.notch_freq,
            "baseline_cutoff": self.baseline_cutoff,
            "custom_low": self.custom_low,
            "custom_high": self.custom_high,
            "custom_order": self.custom_order,
            "custom_notch": self.custom_notch,
            "notch_quality": self.notch_quality,
            "hampel_threshold": self.hampel_threshold,
            "nabian_heart_rate": self.nabian_heart_rate,
        }
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]


@dataclass
class CleanPreset:
    id: str
    label: str
    applies_to: tuple[str, ...] = (DATA_GROUP_ECG,)
    backend: str = "ecgdatakit"
    kit_op: str = ""
    nk_function: str = ""
    nk_method: str = ""


ECG_PRESETS: tuple[CleanPreset, ...] = (
    CleanPreset(PRESET_OFF, PRESET_OFF, backend="off"),
    CleanPreset(PRESET_DIAGNOSTIC, PRESET_DIAGNOSTIC, kit_op="diagnostic_filter"),
    CleanPreset(PRESET_MONITORING, PRESET_MONITORING, kit_op="monitoring_filter"),
    CleanPreset(PRESET_DEFAULT, PRESET_DEFAULT, kit_op="default_clean"),
    CleanPreset(PRESET_BASELINE, PRESET_BASELINE, kit_op="remove_baseline"),
    CleanPreset(PRESET_CUSTOM, PRESET_CUSTOM, kit_op="custom"),
    CleanPreset(
        PRESET_NK_NEUROKIT,
        PRESET_NK_NEUROKIT,
        backend="neurokit2",
        nk_function="ecg_clean",
        nk_method="neurokit",
    ),
    CleanPreset(
        PRESET_NK_BIOSPPY,
        PRESET_NK_BIOSPPY,
        backend="neurokit2",
        nk_function="ecg_clean",
        nk_method="biosppy",
    ),
    CleanPreset(
        PRESET_NK_PANTOMPKINS,
        PRESET_NK_PANTOMPKINS,
        backend="neurokit2",
        nk_function="ecg_clean",
        nk_method="pantompkins1985",
    ),
    CleanPreset(
        PRESET_NK_HAMILTON,
        PRESET_NK_HAMILTON,
        backend="neurokit2",
        nk_function="ecg_clean",
        nk_method="hamilton2002",
    ),
    CleanPreset(
        PRESET_NK_ELGENDI,
        PRESET_NK_ELGENDI,
        backend="neurokit2",
        nk_function="ecg_clean",
        nk_method="elgendi2010",
    ),
    CleanPreset(
        PRESET_NK_ENGZEE,
        PRESET_NK_ENGZEE,
        backend="neurokit2",
        nk_function="ecg_clean",
        nk_method="engzeemod2012",
    ),
    CleanPreset(
        PRESET_NK_VG,
        PRESET_NK_VG,
        backend="neurokit2",
        nk_function="ecg_clean",
        nk_method="vg",
    ),
    CleanPreset(
        PRESET_NK_TC,
        PRESET_NK_TC,
        backend="neurokit2",
        nk_function="ecg_clean",
        nk_method="templateconvolution",
    ),
)

RSP_PRESETS: tuple[CleanPreset, ...] = (
    CleanPreset(
        PRESET_RSP_OFF,
        PRESET_RSP_OFF,
        applies_to=(DATA_GROUP_RESP,),
        backend="off",
    ),
    CleanPreset(
        PRESET_RSP_KHODADAD,
        PRESET_RSP_KHODADAD,
        applies_to=(DATA_GROUP_RESP,),
        backend="neurokit2",
        nk_function="rsp_clean",
        nk_method="khodadad2018",
    ),
    CleanPreset(
        PRESET_RSP_BIOSPPY,
        PRESET_RSP_BIOSPPY,
        applies_to=(DATA_GROUP_RESP,),
        backend="neurokit2",
        nk_function="rsp_clean",
        nk_method="biosppy",
    ),
    CleanPreset(
        PRESET_RSP_HAMPEL,
        PRESET_RSP_HAMPEL,
        applies_to=(DATA_GROUP_RESP,),
        backend="neurokit2",
        nk_function="rsp_clean",
        nk_method="hampel",
    ),
)

PPG_PRESETS: tuple[CleanPreset, ...] = (
    CleanPreset(
        PRESET_PPG_OFF,
        PRESET_PPG_OFF,
        applies_to=(DATA_GROUP_PPG,),
        backend="off",
    ),
    CleanPreset(
        PRESET_PPG_ELGENDI,
        PRESET_PPG_ELGENDI,
        applies_to=(DATA_GROUP_PPG,),
        backend="neurokit2",
        nk_function="ppg_clean",
        nk_method="elgendi",
    ),
    CleanPreset(
        PRESET_PPG_NABIAN,
        PRESET_PPG_NABIAN,
        applies_to=(DATA_GROUP_PPG,),
        backend="neurokit2",
        nk_function="ppg_clean",
        nk_method="nabian2018",
    ),
    CleanPreset(
        PRESET_PPG_LANGEVIN,
        PRESET_PPG_LANGEVIN,
        applies_to=(DATA_GROUP_PPG,),
        backend="neurokit2",
        nk_function="ppg_clean",
        nk_method="langevin2021",
    ),
)

_ALL_PRESETS: tuple[CleanPreset, ...] = ECG_PRESETS + RSP_PRESETS + PPG_PRESETS

_ECG_KIT_IDS = frozenset(
    {
        PRESET_DIAGNOSTIC,
        PRESET_MONITORING,
        PRESET_DEFAULT,
        PRESET_BASELINE,
        PRESET_CUSTOM,
    }
)
_OFF_IDS = frozenset({PRESET_OFF, PRESET_RSP_OFF, PRESET_PPG_OFF})


def list_ecg_preset_labels(*, include_separators: bool = True) -> list[str]:
    """ECG 下拉项：关闭 + Kit +（可选分隔）+ NK。"""
    labels = _preset_labels()
    kit = [labels[pid] for pid in _ECG_PRESET_IDS[:6]]
    nk = [labels[pid] for pid in _ECG_PRESET_IDS[6:]]
    if include_separators:
        return kit[:1] + [ECG_SEP_KIT] + kit[1:] + [ECG_SEP_NK] + nk
    return kit + nk


def list_resp_preset_labels() -> list[str]:
    labels = _preset_labels()
    return [labels[pid] for pid in _RSP_PRESET_IDS]


def list_ppg_preset_labels() -> list[str]:
    labels = _preset_labels()
    return [labels[pid] for pid in _PPG_PRESET_IDS]


def is_separator_label(label: str) -> bool:
    text = str(label or "").strip()
    if text in (ECG_SEP_KIT, ECG_SEP_NK):
        return True
    # 兼容旧 Unicode 横线分隔，以及 ASCII --- 前缀
    return text.startswith("---") or text.startswith("──") or text.startswith("—")


def _preset_id_from_label_in(
    label: str, presets: tuple[CleanPreset, ...], default_id: str
) -> str:
    text = str(label or "").strip()
    if is_separator_label(text):
        return default_id
    labels = _preset_labels()
    for p in presets:
        if labels.get(p.id) == text:
            return p.id
    return default_id


def preset_id_from_label(label: str, *, group: str = DATA_GROUP_ECG) -> str:
    """按信号组解析下拉标签，避免「关闭 / NK biosppy」跨组歧义。"""
    text = str(label or "").strip()
    if group == DATA_GROUP_RESP:
        return _preset_id_from_label_in(text, RSP_PRESETS, PRESET_RSP_OFF)
    if group == DATA_GROUP_PPG:
        return _preset_id_from_label_in(text, PPG_PRESETS, PRESET_PPG_OFF)
    if is_separator_label(text):
        return PRESET_OFF
    labels = _preset_labels()
    for p in ECG_PRESETS:
        if labels.get(p.id) == text:
            return p.id
    short = (
        (tr("preset.default_prefix"), PRESET_DEFAULT),
        (tr("preset.baseline"), PRESET_BASELINE),
        (tr("preset.diag"), PRESET_DIAGNOSTIC),
        (tr("preset.mon"), PRESET_MONITORING),
        (tr("preset.custom"), PRESET_CUSTOM),
        (tr("preset.off"), PRESET_OFF),
    )
    for name, pid in short:
        if text == name or text.startswith(name):
            return pid
    return PRESET_OFF


def preset_label_from_id(preset_id: str) -> str:
    return _preset_labels().get(preset_id, tr("preset.off"))

def get_preset(preset_id: str) -> CleanPreset:
    for p in _ALL_PRESETS:
        if p.id == preset_id:
            return p
    return ECG_PRESETS[0]


def is_nk_preset(preset_id: str) -> bool:
    return get_preset(preset_id).backend == "neurokit2"


def is_kit_preset(preset_id: str) -> bool:
    return get_preset(preset_id).backend == "ecgdatakit"


@dataclass
class CleanSession:
    overview: str = OVERVIEW_RAW
    ecg_preset_id: str = PRESET_OFF
    resp_preset_id: str = PRESET_RSP_OFF
    ppg_preset_id: str = PRESET_PPG_OFF
    params: CleanParams = field(default_factory=CleanParams)
    _cache: dict[tuple[Any, ...], np.ndarray] = field(default_factory=dict, repr=False)
    _last_error: str = ""
    _on_changed: Callable[[], None] | None = field(default=None, repr=False)

    def set_on_changed(self, callback: Callable[[], None] | None) -> None:
        self._on_changed = callback

    def reset(self) -> None:
        self._cache.clear()
        self._last_error = ""

    def get_last_error(self) -> str:
        return self._last_error

    def is_kit_available(self) -> bool:
        return is_kit_filter_available()

    def is_nk_available(self) -> bool:
        return is_neurokit2_available()

    def is_filter_available(self) -> bool:
        """任一后端可用即可启用「预处理」总览。"""
        return self.is_kit_available() or self.is_nk_available()

    def unavailable_reason(self) -> str:
        parts: list[str] = []
        if not self.is_kit_available():
            parts.append(kit_filter_unavailable_reason())
        if not self.is_nk_available():
            parts.append(neurokit2_unavailable_reason())
        if not self.is_kit_available() and not self.is_nk_available():
            return "; ".join(parts) if parts else tr("plot.018")
        return ""

    def reason_for_preset(self, preset_id: str) -> str:
        """选某预设时的拒绝原因；空串表示可用。"""
        if preset_id in _OFF_IDS or not preset_id:
            return ""
        p = get_preset(preset_id)
        if p.backend == "ecgdatakit":
            if not self.is_kit_available():
                return kit_filter_unavailable_reason()
            return ""
        if p.backend == "neurokit2":
            if not self.is_nk_available():
                return neurokit2_unavailable_reason()
            return ""
        return ""

    def set_overview(self, overview: str, *, notify: bool = True) -> None:
        ov = OVERVIEW_CLEAN if overview == OVERVIEW_CLEAN else OVERVIEW_RAW
        if ov == self.overview:
            return
        self.overview = ov
        if notify:
            self._notify()

    def set_ecg_preset(self, preset_id: str, *, notify: bool = True) -> None:
        pid = preset_id if preset_id in _ECG_PRESET_IDS else PRESET_OFF
        if pid == self.ecg_preset_id:
            return
        self.ecg_preset_id = pid
        self._invalidate_group_cache(DATA_GROUP_ECG)
        if notify:
            self._notify()

    def set_resp_preset(self, preset_id: str, *, notify: bool = True) -> None:
        pid = preset_id if preset_id in _RSP_PRESET_IDS else PRESET_RSP_OFF
        if pid == self.resp_preset_id:
            return
        self.resp_preset_id = pid
        self._invalidate_group_cache(DATA_GROUP_RESP)
        if notify:
            self._notify()

    def set_ppg_preset(self, preset_id: str, *, notify: bool = True) -> None:
        pid = preset_id if preset_id in _PPG_PRESET_IDS else PRESET_PPG_OFF
        if pid == self.ppg_preset_id:
            return
        self.ppg_preset_id = pid
        self._invalidate_group_cache(DATA_GROUP_PPG)
        if notify:
            self._notify()

    def set_params(self, params: CleanParams, *, notify: bool = True) -> None:
        self.params = replace(params)
        self._cache.clear()
        if notify:
            self._notify()

    def _invalidate_group_cache(self, group: str) -> None:
        keys = [k for k in self._cache if len(k) >= 1 and k[0] == group]
        for k in keys:
            del self._cache[k]

    def _notify(self) -> None:
        if self._on_changed is not None:
            self._on_changed()

    def has_any_group_preset(self) -> bool:
        return (
            self.ecg_preset_id not in ("", PRESET_OFF)
            or self.resp_preset_id not in ("", PRESET_RSP_OFF)
            or self.ppg_preset_id not in ("", PRESET_PPG_OFF)
        )

    def is_active(self) -> bool:
        if self.overview != OVERVIEW_CLEAN:
            return False
        return self.has_any_group_preset()

    def _group_preset_id(self, group: str) -> str:
        if group == DATA_GROUP_ECG:
            return self.ecg_preset_id
        if group == DATA_GROUP_RESP:
            return self.resp_preset_id
        if group == DATA_GROUP_PPG:
            return self.ppg_preset_id
        return PRESET_OFF

    def status_text(self) -> str:
        if not self.is_active():
            return tr("common.original")
        parts: list[str] = []
        if self.ecg_preset_id not in ("", PRESET_OFF):
            p = get_preset(self.ecg_preset_id)
            extra = ""
            if p.id == PRESET_CUSTOM:
                notch = (
                    f"+{self.params.notch_freq:g}Hz"
                    if self.params.custom_notch and self.params.notch_freq > 0
                    else ""
                )
                extra = f" {self.params.custom_low:g}–{self.params.custom_high:g}{notch}"
            elif p.id in (PRESET_DIAGNOSTIC, PRESET_MONITORING):
                extra = f" notch={self.params.notch_freq:g}"
            elif p.id == PRESET_BASELINE:
                extra = f" {self.params.baseline_cutoff:g}Hz"
            elif p.backend == "neurokit2":
                extra = f" [{p.nk_method}]"
            parts.append(f"ECG:{preset_label_from_id(p.id)}{extra}")
        if self.resp_preset_id not in ("", PRESET_RSP_OFF):
            p = get_preset(self.resp_preset_id)
            extra = ""
            if p.nk_method == "hampel":
                extra = f" thr={self.params.hampel_threshold:g}"
            parts.append(f"RESP:{preset_label_from_id(p.id)}{extra}")
        if self.ppg_preset_id not in ("", PRESET_PPG_OFF):
            p = get_preset(self.ppg_preset_id)
            extra = ""
            if p.nk_method == "nabian2018":
                extra = f" HR={self.params.nabian_heart_rate:g}"
            parts.append(f"PPG:{preset_label_from_id(p.id)}{extra}")
        if not parts:
            return tr("common.original")
        return tr("plot.014") + " | " + "; ".join(parts)

    @staticmethod
    def _filename_safe_token(text: str) -> str:
        raw = str(text or "").strip().lower()
        out: list[str] = []
        for ch in raw:
            if ch.isalnum() or ch in "._-":
                out.append(ch)
            elif ch in " +/\\|:;,.()[]{}":
                out.append("-")
        token = "".join(out)
        while "--" in token:
            token = token.replace("--", "-")
        return token.strip("-._")

    def filename_token(self) -> str:
        """导出文件名用短标记；未启用预处理时返回空串。"""
        if not self.is_active():
            return ""
        parts: list[str] = []

        def _add(group: str, preset_id: str, off_id: str) -> None:
            if preset_id in ("", off_id):
                return
            p = get_preset(preset_id)
            base = preset_id
            for prefix in ("ecg_", "rsp_", "ppg_"):
                if base.startswith(prefix):
                    base = base[len(prefix) :]
                    break
            bits = [group, base.replace("_", "-")]
            if p.id == PRESET_CUSTOM:
                bits.append(f"{self.params.custom_low:g}-{self.params.custom_high:g}")
                if self.params.custom_notch and self.params.notch_freq > 0:
                    bits.append(f"n{self.params.notch_freq:g}")
            elif p.id in (PRESET_DIAGNOSTIC, PRESET_MONITORING):
                bits.append(f"n{self.params.notch_freq:g}")
            elif p.id == PRESET_BASELINE:
                bits.append(f"c{self.params.baseline_cutoff:g}")
            elif p.nk_method == "hampel":
                bits.append(f"thr{self.params.hampel_threshold:g}")
            elif p.nk_method == "nabian2018":
                bits.append(f"hr{self.params.nabian_heart_rate:g}")
            parts.append(self._filename_safe_token("-".join(bits)))

        _add("ecg", self.ecg_preset_id, PRESET_OFF)
        _add("rsp", self.resp_preset_id, PRESET_RSP_OFF)
        _add("ppg", self.ppg_preset_id, PRESET_PPG_OFF)
        return "+".join(p for p in parts if p)

    def metadata_dict(self) -> dict[str, Any]:
        if not self.is_active():
            return {
                "clean_overview": OVERVIEW_RAW,
                "clean_ecg": {"enabled": False},
                "clean_resp": {"enabled": False},
                "clean_ppg": {"enabled": False},
            }

        def _group_md(preset_id: str, off_id: str) -> dict[str, Any]:
            if preset_id in ("", off_id):
                return {"enabled": False}
            p = get_preset(preset_id)
            md: dict[str, Any] = {
                "enabled": True,
                "backend": p.backend,
                "preset": p.id,
                "label": preset_label_from_id(p.id),
            }
            if p.backend == "ecgdatakit":
                md["op"] = p.kit_op
                if p.id in (PRESET_DIAGNOSTIC, PRESET_MONITORING):
                    md["notch_freq"] = self.params.notch_freq
                elif p.id == PRESET_BASELINE:
                    md["cutoff"] = self.params.baseline_cutoff
                elif p.id == PRESET_CUSTOM:
                    md.update(
                        {
                            "low": self.params.custom_low,
                            "high": self.params.custom_high,
                            "order": self.params.custom_order,
                            "notch_freq": (
                                self.params.notch_freq if self.params.custom_notch else None
                            ),
                        }
                    )
                elif p.id == PRESET_DEFAULT:
                    md["note"] = "bandpass 0.5-40 + notch 50"
            elif p.backend == "neurokit2":
                md["function"] = p.nk_function
                md["method"] = p.nk_method
                if p.nk_method == "hampel":
                    md["threshold"] = self.params.hampel_threshold
                if p.nk_method == "nabian2018":
                    md["heart_rate"] = self.params.nabian_heart_rate
            return md

        ecg = _group_md(self.ecg_preset_id, PRESET_OFF)
        resp = _group_md(self.resp_preset_id, PRESET_RSP_OFF)
        ppg = _group_md(self.ppg_preset_id, PRESET_PPG_OFF)
        libs: list[str] = []
        if ecg.get("enabled") and ecg.get("backend") == "ecgdatakit":
            libs.append("ecgdatakit.processing.filters")
        if any(
            m.get("backend") == "neurokit2"
            for m in (ecg, resp, ppg)
            if m.get("enabled")
        ):
            libs.append("neurokit2")
        out: dict[str, Any] = {
            "clean_overview": OVERVIEW_CLEAN,
            "clean_ecg": ecg,
            "clean_resp": resp,
            "clean_ppg": ppg,
        }
        if libs:
            out["clean_lib"] = "+".join(libs)
        return out

    def metadata_comment_lines(self) -> list[str]:
        md = self.metadata_dict()
        return [f"# {k}: {json.dumps(v, ensure_ascii=False)}" for k, v in md.items()]

    def get_wave(
        self, data: DataSource, name: str, start_time_ms: int, end_time_ms: int
    ) -> list[float]:
        wave = data.get_data_by_name(name)
        if not isinstance(wave, DataWaveList):
            return data.get_wave(name, start_time_ms, end_time_ms)
        if not self._should_clean_wave(wave):
            return wave.get_wave(start_time_ms, end_time_ms)
        cleaned = self._ensure_cached(wave)
        if cleaned is None:
            return wave.get_wave(start_time_ms, end_time_ms)
        return self._slice_array(wave, cleaned, start_time_ms, end_time_ms)

    def get_full_wave_array(self, data: DataSource, name: str) -> list[float] | None:
        """导出用：返回整通道（clean 或 raw）。失败返回 None。"""
        wave = data.get_data_by_name(name)
        if not isinstance(wave, DataWaveList):
            return None
        if not self._should_clean_wave(wave):
            return list(wave.get_wave_data())
        cleaned = self._ensure_cached(wave)
        if cleaned is None:
            return list(wave.get_wave_data())
        return cleaned.tolist()

    def build_export_overrides(
        self, data: DataSource, channel_names: list[str] | None = None
    ) -> dict[str, list[float]]:
        names = channel_names or list(data.get_data_wave_name_list())
        out: dict[str, list[float]] = {}
        for name in names:
            arr = self.get_full_wave_array(data, name)
            if arr is not None:
                out[name] = arr
        return out

    def _wave_group(self, wave: DataWaveList) -> str:
        """有效信号组：纠正误标成 ecg 的 RESP/PLETH 等。"""
        return resolve_wave_data_group(wave.get_wave_name(), wave.get_data_group())

    def _should_clean_wave(self, wave: DataWaveList) -> bool:
        if self.overview != OVERVIEW_CLEAN:
            return False
        group = self._wave_group(wave)
        pid = self._group_preset_id(group)
        if pid in _OFF_IDS or not pid:
            return False
        preset = get_preset(pid)
        if preset.backend == "off":
            return False
        if group not in preset.applies_to:
            return False
        # ECG 滤波 / ecg_clean 绝不作用于非 ECG
        if self._is_ecg_only_preset(preset) and group != DATA_GROUP_ECG:
            return False
        if self.reason_for_preset(pid):
            return False
        return True

    @staticmethod
    def _is_ecg_only_preset(preset: CleanPreset) -> bool:
        if preset.backend == "ecgdatakit":
            return True
        if preset.backend == "neurokit2" and preset.nk_function == "ecg_clean":
            return True
        return False

    def _cache_key(self, wave: DataWaveList) -> tuple[Any, ...]:
        group = self._wave_group(wave)
        return (
            group,
            wave.get_wave_name(),
            self._group_preset_id(group),
            self.params.hash_key(),
            int(wave.get_wave_sample_rate()),
            id(wave.get_wave_data()),
            len(wave.get_wave_data()),
        )

    def _ensure_cached(self, wave: DataWaveList) -> np.ndarray | None:
        key = self._cache_key(wave)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        try:
            y = self._apply_preset(wave)
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)
            return None
        self._last_error = ""
        self._cache[key] = y
        return y

    def _apply_preset(self, wave: DataWaveList) -> np.ndarray:
        x = wave.get_wave_data()
        fs = int(wave.get_wave_sample_rate())
        if fs <= 0:
            raise ValueError(f"无效采样率: {fs}")
        group = self._wave_group(wave)
        pid = self._group_preset_id(group)
        preset = get_preset(pid)
        p = self.params

        if self._is_ecg_only_preset(preset) and group != DATA_GROUP_ECG:
            raise ValueError(
                f"ECG 处理不可用于通道 {wave.get_wave_name()}（组={group}）"
            )

        if preset.backend == "neurokit2":
            from neurokit2_helper import clean_ecg, clean_ppg, clean_rsp

            if preset.nk_function == "ecg_clean":
                if group != DATA_GROUP_ECG:
                    raise ValueError("ecg_clean 仅用于 ECG")
                return clean_ecg(x, fs, method=preset.nk_method)
            if preset.nk_function == "rsp_clean":
                if group != DATA_GROUP_RESP:
                    raise ValueError("rsp_clean 仅用于 RESP")
                return clean_rsp(
                    x,
                    fs,
                    method=preset.nk_method,
                    threshold=float(p.hampel_threshold),
                )
            if preset.nk_function == "ppg_clean":
                if group != DATA_GROUP_PPG:
                    raise ValueError("ppg_clean 仅用于 PPG/PLETH")
                return clean_ppg(
                    x,
                    fs,
                    method=preset.nk_method,
                    heart_rate=float(p.nabian_heart_rate),
                )
            raise ValueError(f"未知 NK function: {preset.nk_function}")

        from ecg_filter_kit import (
            filter_custom,
            filter_default_clean,
            filter_diagnostic,
            filter_monitoring,
            filter_remove_baseline,
        )

        if pid == PRESET_DIAGNOSTIC:
            return filter_diagnostic(
                x, fs, notch_freq=float(p.notch_freq) if p.notch_freq > 0 else 0.0
            )
        if pid == PRESET_MONITORING:
            return filter_monitoring(
                x, fs, notch_freq=float(p.notch_freq) if p.notch_freq > 0 else 0.0
            )
        if pid == PRESET_DEFAULT:
            return filter_default_clean(x, fs)
        if pid == PRESET_BASELINE:
            return filter_remove_baseline(x, fs, cutoff=float(p.baseline_cutoff))
        if pid == PRESET_CUSTOM:
            notch_f = float(p.notch_freq) if p.custom_notch and p.notch_freq > 0 else None
            return filter_custom(
                x,
                fs,
                low=float(p.custom_low),
                high=float(p.custom_high),
                order=int(p.custom_order),
                notch_freq=notch_f,
                notch_quality=float(p.notch_quality),
            )
        raise ValueError(f"未知预设: {pid}")

    def list_pending_clean_waves(
        self, data: DataSource, channel_names: list[str] | None = None
    ) -> list[DataWaveList]:
        """需要重新计算清洗缓存的通道（可见/指定列表）。"""
        if not self.is_active() or data is None:
            return []
        names = channel_names or list(data.get_data_wave_name_list())
        pending: list[DataWaveList] = []
        for name in names:
            wave = data.get_data_by_name(name)
            if not isinstance(wave, DataWaveList):
                continue
            if not self._should_clean_wave(wave):
                continue
            if self._cache_key(wave) in self._cache:
                continue
            pending.append(wave)
        return pending

    def precompute_waves(
        self,
        waves: list[DataWaveList],
        *,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> None:
        """同步预计算清洗缓存（宜在后台线程调用）。"""
        total = len(waves)
        for i, wave in enumerate(waves):
            if progress_cb is not None:
                progress_cb(i, total, wave.get_wave_name())
            self._ensure_cached(wave)
        if progress_cb is not None and total > 0:
            progress_cb(total, total, waves[-1].get_wave_name())

    @staticmethod
    def _slice_array(
        wave: DataWaveList, arr: np.ndarray, start_time_ms: int, end_time_ms: int
    ) -> list[float]:
        start_ms = max(int(start_time_ms), wave.get_wave_start_time_ms())
        end_ms = min(int(end_time_ms), wave.get_wave_end_time_ms())
        sr = wave.get_wave_sample_rate()
        i0 = int(np.floor((start_ms - wave.get_wave_start_time_ms()) / 1000.0 * sr))
        i1 = int(np.floor((end_ms - wave.get_wave_start_time_ms()) / 1000.0 * sr))
        i0 = max(0, i0)
        i1 = min(len(arr), max(i0, i1))
        return arr[i0:i1].tolist()
