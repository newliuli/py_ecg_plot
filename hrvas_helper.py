# hrvas_helper.py
"""HRVAS IBI 预处理封装（检测 / 替换 / 去趋势 + 标记）。

懒加载：未安装 hrvas 时本模块仍可导入，主程序可以打开。
调用清洗 / 读 IBI / 时域指标时才会要求该库。

安装::

    pip install -r requirements-optional.txt

标记约定（见 ``hrvas_helper.md``）::

    |  原始保留
    +  替换后新增/修正
    -  删除
    o  检出异常/伪差（未替换时）
    d  去趋势后的序列
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, TypeVar

import numpy as np
import pandas as pd
from numpy.typing import NDArray

_E = TypeVar("_E", bound=Enum)

# 与 hrvas 枚举 value 一致；库装上后会按实际枚举刷新。
DETECT_METHOD_ITEMS = [
    "percent",
    "sd",
    "median",
    "threshold_above",
    "threshold_below",
]
REPLACE_METHOD_ITEMS = ["remove", "mean", "median", "spline", "cubic"]
DETREND_METHOD_ITEMS = ["none", "polynomial", "smoothness_priors", "wavelet"]

_HRVAS: dict[str, Any] | None | bool = None  # None=未探测; False=不可用
_HRVAS_ERROR: str | None = None

TAG_ORIGINAL = "|"
TAG_ADDED = "+"
TAG_REMOVED = "-"
TAG_OUTLIER = "o"
TAG_DETREND = "d"


@dataclass
class IbiCleanParams:
    """与 detect_outliers / replace_outliers / detrend_ibi 对齐的可调参数。"""

    detect_method: str = "percent"
    detect_limit: float = 0.2
    do_replace: bool = True
    replace_method: str = "mean"
    replace_window_size: int = 5
    detrend_method: str = "none"
    detrend_lambda: float = 500.0
    detrend_poly_order: int = 2
    detrend_wavelet: str = "db4"
    detrend_wavelet_level: int = 6
    detrend_sampling_rate: float = 4.0


@dataclass
class IbiPoint:
    time_s: float
    ibi_s: float
    tag: str


@dataclass
class IbiCleanResult:
    """清洗结果：分析用序列 + 扩展标记显示点。"""

    time_s: NDArray[np.float64]
    ibi_s: NDArray[np.float64]
    tags: list[str]
    display: list[IbiPoint] = field(default_factory=list)
    n_outliers: int = 0
    n_removed: int = 0
    n_added: int = 0
    detrended: bool = False
    params: IbiCleanParams | None = None

    def to_edit_rows(self) -> list[tuple[str, float]]:
        """(标记名含数值, 时间秒) 列表，如 ``('|0.800', 1.2)``。"""
        rows: list[tuple[str, float]] = []
        for p in self.display:
            rows.append((f"{p.tag}{p.ibi_s:.3f}", float(p.time_s)))
        return rows


def is_hrvas_available() -> bool:
    """探测 hrvas。失败时主程序仍可运行，只是不能做 IBI 整理。"""
    global _HRVAS, _HRVAS_ERROR
    if _HRVAS is False:
        return False
    if isinstance(_HRVAS, dict):
        return True
    try:
        from hrvas.analysis.time_domain import calculate_standard_metrics
        from hrvas.io import load_ibi
        from hrvas.preprocessing import (
            DetectionMethod,
            DetrendMethod,
            ReplacementMethod,
            detect_outliers,
            detrend_ibi,
            replace_outliers,
        )

        _HRVAS = {
            "calculate_standard_metrics": calculate_standard_metrics,
            "load_ibi": load_ibi,
            "DetectionMethod": DetectionMethod,
            "DetrendMethod": DetrendMethod,
            "ReplacementMethod": ReplacementMethod,
            "detect_outliers": detect_outliers,
            "detrend_ibi": detrend_ibi,
            "replace_outliers": replace_outliers,
        }
        DETECT_METHOD_ITEMS[:] = [m.value for m in DetectionMethod]
        REPLACE_METHOD_ITEMS[:] = [m.value for m in ReplacementMethod]
        DETREND_METHOD_ITEMS[:] = [m.value for m in DetrendMethod]
        _HRVAS_ERROR = None
        return True
    except Exception as exc:  # noqa: BLE001
        _HRVAS = False
        _HRVAS_ERROR = str(exc)
        return False


def hrvas_unavailable_reason() -> str:
    is_hrvas_available()
    if isinstance(_HRVAS, dict):
        return ""
    try:
        from i18n import tr

        msg = tr("ibi.006")
    except Exception:  # noqa: BLE001
        msg = (
            "未安装 hrvas，无法进行 IBI 整理。"
            "请执行: pip install -r requirements-optional.txt"
        )
    if _HRVAS_ERROR and "No module named" not in _HRVAS_ERROR:
        return f"{msg}\n{_HRVAS_ERROR}"
    return msg


def _require_hrvas() -> dict[str, Any]:
    if not is_hrvas_available() or not isinstance(_HRVAS, dict):
        raise RuntimeError(hrvas_unavailable_reason())
    return _HRVAS


def load_ibi_seconds(path: str | Path) -> tuple[np.ndarray, np.ndarray]:
    """读取 IBI 文件，返回 (time_s, ibi_s)。"""
    df = _require_hrvas()["load_ibi"](path)
    return df["Time"].to_numpy(dtype=float), df["IBI"].to_numpy(dtype=float)


def _enum_or(enum_cls: type[_E], value: str, default: _E) -> _E:
    raw = str(value or "").strip().lower()
    for m in enum_cls:
        if str(m.value).lower() == raw or m.name.lower() == raw:
            return m
    return default


def clean_ibi(
    time_s: np.ndarray,
    ibi_s: np.ndarray,
    params: IbiCleanParams | None = None,
    **kwargs: Any,
) -> IbiCleanResult:
    """检测异常 →（可选）替换 →（可选）去趋势，并生成 | + - o d 标记。

    兼容旧调用：``clean_ibi(t, ibi, detrend=DetrendMethod.XXX)``。
    """
    api = _require_hrvas()
    DetectionMethod = api["DetectionMethod"]
    ReplacementMethod = api["ReplacementMethod"]
    DetrendMethod = api["DetrendMethod"]
    detect_outliers = api["detect_outliers"]
    replace_outliers = api["replace_outliers"]
    detrend_ibi = api["detrend_ibi"]

    if params is None:
        params = IbiCleanParams()
    if "detrend" in kwargs and kwargs["detrend"] is not None:
        d = kwargs["detrend"]
        params.detrend_method = d.value if isinstance(d, DetrendMethod) else str(d)

    time = np.asarray(time_s, dtype=np.float64)
    ibi = np.asarray(ibi_s, dtype=np.float64)
    if time.shape != ibi.shape or len(ibi) == 0:
        raise ValueError("time / ibi 长度无效")

    detect_m = _enum_or(DetectionMethod, params.detect_method, DetectionMethod.PERCENT)
    outliers = detect_outliers(ibi, method=detect_m, limit=float(params.detect_limit))
    outliers = np.asarray(outliers, dtype=bool)
    n_out = int(np.sum(outliers))

    display: list[IbiPoint] = []
    n_removed = 0
    n_added = 0

    if params.do_replace:
        replace_m = _enum_or(
            ReplacementMethod, params.replace_method, ReplacementMethod.MEAN
        )
        win = max(int(params.replace_window_size), 1)
        time2, ibi2 = replace_outliers(
            time, ibi, outliers, method=replace_m, window_size=win
        )
        time2 = np.asarray(time2, dtype=np.float64)
        ibi2 = np.asarray(ibi2, dtype=np.float64)

        if replace_m == ReplacementMethod.REMOVE:
            # 删除的异常 → '-'；保留 → '|'
            for i in range(len(ibi)):
                if outliers[i]:
                    display.append(
                        IbiPoint(float(time[i]), float(ibi[i]), TAG_REMOVED)
                    )
                    n_removed += 1
            tags = [TAG_ORIGINAL] * len(ibi2)
            for i in range(len(ibi2)):
                display.append(
                    IbiPoint(float(time2[i]), float(ibi2[i]), TAG_ORIGINAL)
                )
        else:
            # 同长度：被替换点 → '+'，其余 → '|'
            tags = []
            for i in range(len(ibi)):
                if outliers[i]:
                    tags.append(TAG_ADDED)
                    n_added += 1
                    display.append(
                        IbiPoint(float(time2[i]), float(ibi2[i]), TAG_ADDED)
                    )
                else:
                    tags.append(TAG_ORIGINAL)
                    display.append(
                        IbiPoint(float(time2[i]), float(ibi2[i]), TAG_ORIGINAL)
                    )
    else:
        # 只检测：异常 → 'o'，其余 → '|'
        time2, ibi2 = time.copy(), ibi.copy()
        tags = []
        for i in range(len(ibi)):
            if outliers[i]:
                tags.append(TAG_OUTLIER)
                display.append(
                    IbiPoint(float(time[i]), float(ibi[i]), TAG_OUTLIER)
                )
            else:
                tags.append(TAG_ORIGINAL)
                display.append(
                    IbiPoint(float(time[i]), float(ibi[i]), TAG_ORIGINAL)
                )

    detrend_m = _enum_or(DetrendMethod, params.detrend_method, DetrendMethod.NONE)
    detrended = detrend_m != DetrendMethod.NONE
    if detrended:
        # hrvas.detrend_ibi 返回 (detrended_ibi, trend)，不是 (time, ibi)。
        # smoothness_priors 内部会按 sampling_rate 重采样算趋势，再插值回原时间点。
        ibi_det, _trend = detrend_ibi(
            time2,
            ibi2,
            method=detrend_m,
            lambda_param=float(params.detrend_lambda),
            poly_order=int(params.detrend_poly_order),
            wavelet=str(params.detrend_wavelet),
            wavelet_level=int(params.detrend_wavelet_level),
            sampling_rate=float(params.detrend_sampling_rate),
        )
        ibi2 = np.asarray(ibi_det, dtype=np.float64)
        if len(ibi2) != len(time2):
            raise ValueError(
                f"去趋势后长度变化（{len(time2)} → {len(ibi2)}），无法对齐原时间"
            )
        # 去趋势后的分析序列全部标 d；删除点仍保留并标 -
        kept_display = [p for p in display if p.tag == TAG_REMOVED]
        display = list(kept_display)
        tags = [TAG_DETREND] * len(ibi2)
        for i in range(len(ibi2)):
            display.append(
                IbiPoint(float(time2[i]), float(ibi2[i]), TAG_DETREND)
            )

    display.sort(key=lambda p: (p.time_s, p.tag))
    return IbiCleanResult(
        time_s=time2,
        ibi_s=ibi2,
        tags=tags,
        display=display,
        n_outliers=n_out,
        n_removed=n_removed,
        n_added=n_added,
        detrended=detrended,
        params=params,
    )


def time_domain_report(ibi_s: np.ndarray):
    """时域指标（IBI 单位：秒）。"""
    calculate_standard_metrics = _require_hrvas()["calculate_standard_metrics"]
    return calculate_standard_metrics(np.asarray(ibi_s, dtype=float))


def ibi_from_edit_items(items: list) -> tuple[np.ndarray, np.ndarray] | None:
    """从扩展标记恢复 (time_s, ibi_s)。

    支持纯数字（导入 IBI），或 ``|0.800`` / ``+0.800`` / ``d0.800`` / ``o0.800``。
    跳过删除点（``-…``）与无法解析数值的标记。
    """
    times: list[float] = []
    ibis: list[float] = []
    for ann in items:
        name = str(ann.get_annotation_name() or "").strip()
        t_ms = int(ann.get_annotation_time_start_ms())
        raw = name
        if raw[:1] == TAG_REMOVED:
            continue
        if raw[:1] in (TAG_ORIGINAL, TAG_ADDED, TAG_OUTLIER, TAG_DETREND):
            raw = raw[1:].strip()
        try:
            ibi_v = float(raw) if raw else float("nan")
        except ValueError:
            continue
        if ibi_v != ibi_v:
            continue
        times.append(t_ms / 1000.0)
        ibis.append(ibi_v)
    if len(ibis) < 2:
        return None
    order = np.argsort(times)
    t_arr = np.asarray(times, dtype=float)[order]
    i_arr = np.asarray(ibis, dtype=float)[order]
    return t_arr, i_arr


def _demo_synthetic_ibi(n: int = 300, mean_s: float = 0.8) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    ibi = mean_s + 0.05 * rng.standard_normal(n)
    ibi = np.clip(ibi, 0.4, 1.5)
    # 掺入少量异常便于演示
    ibi[50] = 2.5
    ibi[120] = 0.2
    time = np.cumsum(ibi)
    return pd.DataFrame({"Time": time, "IBI": ibi})


if __name__ == "__main__":
    demo_path = Path(__file__).with_name("_demo_hrvas.ibi.csv")
    if not demo_path.is_file():
        _demo_synthetic_ibi().to_csv(demo_path, index=False)
        print(f"已生成演示文件: {demo_path}")

    t, ibi = load_ibi_seconds(demo_path)
    result = clean_ibi(t, ibi, IbiCleanParams(detrend_method="none"))
    print(
        f"outliers={result.n_outliers} removed={result.n_removed} "
        f"added={result.n_added} display={len(result.display)}"
    )
    print(time_domain_report(result.ibi_s))
