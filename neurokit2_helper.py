"""NeuroKit2 可选封装：懒加载，未安装时主程序仍可运行。"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray

_NK: Any | None | bool = None  # None=未探测; False=不可用; module=已加载
_NK_ERROR: str | None = None

ECG_METHODS: tuple[str, ...] = (
    "neurokit",
    "biosppy",
    "pantompkins1985",
    "hamilton2002",
    "elgendi2010",
    "engzeemod2012",
    "vg",
    "templateconvolution",
)

RSP_METHODS: tuple[str, ...] = (
    "khodadad2018",
    "biosppy",
    "hampel",
)

PPG_METHODS: tuple[str, ...] = (
    "elgendi",
    "nabian2018",
    "langevin2021",
)


def is_neurokit2_available() -> bool:
    global _NK, _NK_ERROR
    if _NK is False:
        return False
    if _NK is not None and _NK is not False:
        return True
    try:
        import neurokit2 as nk  # noqa: WPS433

        _NK = nk
        _NK_ERROR = None
        return True
    except Exception as exc:  # noqa: BLE001
        _NK = False
        _NK_ERROR = str(exc)
        return False


def neurokit2_unavailable_reason() -> str:
    is_neurokit2_available()
    if _NK is not False and _NK is not None:
        return ""
    return (
        _NK_ERROR
        or "未安装 neurokit2。请执行: pip install neurokit2 "
        "或 pip install -r requirements-optional.txt"
    )


def _require_nk() -> Any:
    if not is_neurokit2_available():
        raise RuntimeError(neurokit2_unavailable_reason())
    return _NK


def _as_float64(x: Any) -> NDArray[np.float64]:
    return np.asarray(x, dtype=np.float64).reshape(-1)


def clean_ecg(x: Any, fs: int, method: str = "neurokit") -> NDArray[np.float64]:
    nk = _require_nk()
    method = str(method or "neurokit")
    if method not in ECG_METHODS:
        raise ValueError(f"未知 ECG method: {method}；可选 {ECG_METHODS}")
    out = nk.ecg_clean(_as_float64(x), sampling_rate=int(fs), method=method)
    return np.asarray(out, dtype=np.float64).reshape(-1)


def clean_rsp(
    x: Any,
    fs: int,
    method: str = "khodadad2018",
    *,
    threshold: float = 3.0,
) -> NDArray[np.float64]:
    nk = _require_nk()
    method = str(method or "khodadad2018")
    if method not in RSP_METHODS:
        raise ValueError(f"未知 RSP method: {method}；可选 {RSP_METHODS}")
    kwargs: dict[str, Any] = {}
    if method == "hampel":
        kwargs["threshold"] = float(threshold)
    out = nk.rsp_clean(
        _as_float64(x), sampling_rate=int(fs), method=method, **kwargs
    )
    return np.asarray(out, dtype=np.float64).reshape(-1)


def clean_ppg(
    x: Any,
    fs: int,
    method: str = "elgendi",
    *,
    heart_rate: float | None = 75.0,
) -> NDArray[np.float64]:
    nk = _require_nk()
    method = str(method or "elgendi")
    if method not in PPG_METHODS:
        raise ValueError(f"未知 PPG method: {method}；可选 {PPG_METHODS}")
    kwargs: dict[str, Any] = {"sampling_rate": int(fs), "method": method}
    if method == "nabian2018":
        kwargs["heart_rate"] = float(heart_rate) if heart_rate else 75.0
    out = nk.ppg_clean(_as_float64(x), **kwargs)
    return np.asarray(out, dtype=np.float64).reshape(-1)


def list_ecg_methods() -> list[str]:
    return list(ECG_METHODS)


def list_rsp_methods() -> list[str]:
    return list(RSP_METHODS)


def list_ppg_methods() -> list[str]:
    return list(PPG_METHODS)
