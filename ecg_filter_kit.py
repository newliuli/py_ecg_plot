"""ECGDataKit processing.filters / clean 薄封装（ndarray + fs）。

P1 基本预处理；不依赖 neurokit2。
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray

_SCIPY_OK: bool | None = None
_SCIPY_ERR: str | None = None


def is_kit_filter_available() -> bool:
    """Kit 滤波依赖 scipy；探测一次并缓存结果。"""
    global _SCIPY_OK, _SCIPY_ERR
    if _SCIPY_OK is not None:
        return _SCIPY_OK
    try:
        from ecgdatakit.processing._core import require_scipy

        require_scipy("signal")
        _SCIPY_OK = True
        _SCIPY_ERR = None
    except Exception as exc:  # noqa: BLE001 — 探测用
        _SCIPY_OK = False
        _SCIPY_ERR = str(exc)
    return bool(_SCIPY_OK)


def kit_filter_unavailable_reason() -> str:
    is_kit_filter_available()
    if _SCIPY_OK:
        return ""
    return (
        _SCIPY_ERR
        or "滤波需要 scipy。请执行: pip install scipy 或 pip install \"ecgdatakit[processing]\""
    )


def _as_float64(x: Any) -> NDArray[np.float64]:
    arr = np.asarray(x, dtype=np.float64).reshape(-1)
    return arr


def _samples_from_lead(lead: Any) -> NDArray[np.float64]:
    return np.asarray(lead.samples, dtype=np.float64).reshape(-1)


def _require_ready() -> None:
    if not is_kit_filter_available():
        raise RuntimeError(kit_filter_unavailable_reason())


def nyquist_hz(fs: int) -> float:
    return float(fs) * 0.5


def max_filter_hz(fs: int) -> float:
    """严格低于 Nyquist，避免 Kit/scipy 校验失败。"""
    return nyquist_hz(int(fs)) * 0.99


def clamp_hz(freq: float, fs: int) -> float:
    lim = max_filter_hz(fs)
    f = float(freq)
    if f <= 0:
        raise ValueError(f"截止频率必须为正，得到 {f}")
    return min(f, lim)


def clamp_band(low: float, high: float, fs: int) -> tuple[float, float]:
    lim = max_filter_hz(fs)
    lo = max(0.01, float(low))
    hi = min(float(high), lim)
    if lo >= hi:
        hi = lim
        lo = min(max(0.01, float(low)), hi * 0.25)
        if lo >= hi:
            lo = max(0.01, hi * 0.05)
    return lo, hi


def notch_applicable(freq: float, fs: int) -> bool:
    f = float(freq)
    return 0 < f < max_filter_hz(fs)


def filter_lowpass(
    x: Any, fs: int, cutoff: float, *, order: int = 4
) -> NDArray[np.float64]:
    _require_ready()
    from ecgdatakit.processing import filters as kf

    cutoff = clamp_hz(cutoff, fs)
    lead = kf.lowpass(_as_float64(x), cutoff=cutoff, order=int(order), fs=int(fs))
    return _samples_from_lead(lead)


def filter_highpass(
    x: Any, fs: int, cutoff: float, *, order: int = 4
) -> NDArray[np.float64]:
    _require_ready()
    from ecgdatakit.processing import filters as kf

    cutoff = clamp_hz(cutoff, fs)
    lead = kf.highpass(_as_float64(x), cutoff=cutoff, order=int(order), fs=int(fs))
    return _samples_from_lead(lead)


def filter_bandpass(
    x: Any, fs: int, low: float, high: float, *, order: int = 4
) -> NDArray[np.float64]:
    _require_ready()
    from ecgdatakit.processing import filters as kf

    low, high = clamp_band(low, high, fs)
    lead = kf.bandpass(
        _as_float64(x), low=low, high=high, order=int(order), fs=int(fs)
    )
    return _samples_from_lead(lead)


def filter_notch(
    x: Any, fs: int, freq: float = 50.0, *, quality: float = 30.0
) -> NDArray[np.float64]:
    _require_ready()
    if not notch_applicable(freq, fs):
        # 采样率过低时工频陷波不可用，原样返回
        return _as_float64(x)
    from ecgdatakit.processing import filters as kf

    lead = kf.notch(
        _as_float64(x), freq=float(freq), quality=float(quality), fs=int(fs)
    )
    return _samples_from_lead(lead)


def filter_remove_baseline(
    x: Any, fs: int, *, cutoff: float = 0.5, order: int = 2
) -> NDArray[np.float64]:
    _require_ready()
    from ecgdatakit.processing import filters as kf

    cutoff = clamp_hz(cutoff, fs)
    lead = kf.remove_baseline(
        _as_float64(x), cutoff=cutoff, order=int(order), fs=int(fs)
    )
    return _samples_from_lead(lead)


def filter_diagnostic(
    x: Any, fs: int, *, notch_freq: float = 50.0
) -> NDArray[np.float64]:
    """诊断级：目标 0.05–150 Hz + 陷波；高频按 Nyquist 自动下调。"""
    y = filter_bandpass(x, fs, 0.05, 150.0, order=4)
    if notch_freq and float(notch_freq) > 0:
        y = filter_notch(y, fs, float(notch_freq))
    return y


def filter_monitoring(
    x: Any, fs: int, *, notch_freq: float = 50.0
) -> NDArray[np.float64]:
    """监护级：目标 0.67–40 Hz + 陷波；按 Nyquist 自动下调。"""
    y = filter_bandpass(x, fs, 0.67, 40.0, order=4)
    if notch_freq and float(notch_freq) > 0:
        y = filter_notch(y, fs, float(notch_freq))
    return y


def filter_default_clean(x: Any, fs: int) -> NDArray[np.float64]:
    """对齐 Kit default：0.5–40 Hz + 50 Hz 陷波（截止/陷波按 fs 钳位）。"""
    y = filter_bandpass(x, fs, 0.5, 40.0, order=4)
    y = filter_notch(y, fs, 50.0, quality=30.0)
    return y


def filter_custom(
    x: Any,
    fs: int,
    *,
    low: float = 0.5,
    high: float = 40.0,
    order: int = 4,
    notch_freq: float | None = 50.0,
    notch_quality: float = 30.0,
) -> NDArray[np.float64]:
    """自定义带通，可选陷波（notch_freq=None 表示关闭）。"""
    y = filter_bandpass(x, fs, low, high, order=order)
    if notch_freq is not None and float(notch_freq) > 0:
        y = filter_notch(y, fs, float(notch_freq), quality=float(notch_quality))
    return y
