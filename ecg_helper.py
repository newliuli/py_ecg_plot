import time
import datetime

# 扩展基础颜色列表
BASIC_COLORS = {
    "红色": (255, 0, 0, 255),
    "深红": (139, 0, 0, 255),     # 新增
    "绿色": (0, 255, 0, 255),
    "深绿": (0, 100, 0, 255),     # 新增
    "蓝色": (0, 0, 255, 255),
    "黄色": (255, 255, 0, 255),
    "青色": (0, 255, 255, 255),
    "品红": (255, 0, 255, 255),
    "黑色": (0, 0, 0, 255),
    "白色": (255, 255, 255, 255),
    "灰色": (128, 128, 128, 255),
    "深灰": (64, 64, 64, 255),
    "浅灰": (192, 192, 192, 255),
    "橙色": (255, 165, 0, 255),
    "紫色": (128, 0, 128, 255),
    "棕色": (165, 42, 42, 255),
    "粉色": (255, 192, 203, 255),
}

DISPLAY_MODE_SCAN = 0
DISPLAY_MODE_SCROLL = 1

COLOR_STAND1MV = BASIC_COLORS["红色"] #标准线1mv颜色
COLOR_ECG = BASIC_COLORS["黑色"] #心电波形颜色
COLOR_PACE = BASIC_COLORS["青色"]  #起搏标记颜色
COLOR_EVENT = BASIC_COLORS["橙色"]  #事件标记颜色
COLOR_RESP = BASIC_COLORS["黄色"]  #呼吸波形颜色
COLOR_GRID = BASIC_COLORS["红色"]  #网格颜色
COLOR_BACKGROUD = BASIC_COLORS["白色"]  #背景颜色
COLOR_PLETH = BASIC_COLORS["粉色"]
COLOR_SPO2 = BASIC_COLORS["深绿"]
COLOR_HR = BASIC_COLORS["红色"]
COLOR_PULSE = BASIC_COLORS["品红"]

COLOR_ECG_TAG = BASIC_COLORS["黑色"] #心电标高颜色
COLOR_EDIT_SELECTED = (20, 90, 220, 255)  # 扩展标记选中（蓝） 

DEFAULT_SAMPLE_RATE = 500 #hz

DEFAULT_WINDOW_WIDTH = 1024  # 默认窗口宽度 单位像素
DEFAULT_WINDOW_HEIGHT = 768  # 默认窗口高度 单位像素

DEFAULT_LEAD_HIGH_MM = 40  # mm
DEFAULT_ANNOTATION_HEIGHT_MM = 5  # mm
DEFAULT_EDIT_ANN_HEIGHT_MM = 8  # mm，波形上方扩展标记行
DEFAULT_TIMELINE_HEIGHT_MM = 8  # mm
DEFAULT_TIMELINE_TICK_HEIGHT_MM = 2  # mm
DEFAULT_LEAD_NUM = 12  # 导联数量

DEFAULT_GAIN = 10  # 增益 单位 mm/mV
DEFAULT_SPEED = 25  # 走速 单位  mm/s

# 标准线1mv数据  几字形
# STAND1MV_X: list[float] = [0.1, 0.2, 0.2, 0.4, 0.4, 0.5] #x轴数据 单位s
# STAND1MV_Y: list[float] = [0, 0, 1, 1, 0, 0] #y轴数据 单位mv

# 标准线1mv数据  工字形
STAND1MV_X: list[float] = [0.25, 0.35, 0.3, 0.3, 0.25, 0.35] #x轴数据 单位s
STAND1MV_Y: list[float] = [1, 1, 1, 0, 0, 0] #y轴数据 单位mv

import tkinter as tk
from typing import Callable, Optional

import dearpygui.dearpygui as dpg


# 将秒数转换为HH:MM:SS.SSS字符串
def seconds_to_hmss_str(seconds: float, with_ms: bool = True) -> str:
    """将秒数转换为时:分:秒格式的字符串

        Args:
        seconds (int): 秒数

        Returns:
            str: 格式为 'HH:MM:SS.SSS' 的字符串
    """
    total = float(seconds)
    if total < 0:
        total = 0.0
    h = int(total // 3600)
    m = int((total % 3600) // 60)
    s = int(total % 60)
    ms = int(round((total - int(total)) * 1000))
    if ms >= 1000:
        ms = 999
    if with_ms:
        ret = f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"
    else:
        ret = f"{h:02d}:{m:02d}:{s:02d}"
    # print(f"seconds_to_hmss_str: {ret}")
    return ret
# 将秒数转换为时分秒字符串
def seconds_to_hms_str(seconds: int) -> str:
    """将秒数转换为时:分:秒格式的字符串

        Args:
        seconds (int): 秒数

        Returns:
            str: 格式为 'HH:MM:SS' 的字符串
    """
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    ret = f"{h:02d}:{m:02d}:{s:02d}"
    # print(f"seconds_to_hms_str: {ret}")
    return ret


def format_timeline_time(
    offset_ms: float,
    base_datetime: datetime.datetime | None = None,
    with_ms: bool = True,
) -> str:
    """时间轴标签：无基准日期用 HH:MM:SS.sss；有则用 YYYY-MM-DD HH:MM:SS.sss。"""
    # print(f"format_timeline_time: offset_ms: {offset_ms}, base_datetime: {base_datetime}, with_ms: {with_ms}")
    if base_datetime is None:
        if with_ms:
            return seconds_to_hmss_str(offset_ms / 1000.0, True)
        return seconds_to_hms_str(int(round(offset_ms / 1000.0)))
    dt = base_datetime + datetime.timedelta(milliseconds=float(offset_ms))
    ms = dt.microsecond // 1000
    if with_ms:
        ret = (
        f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d} "
        f"{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}.{ms:03d}"
    )
    else:
        ret = (
            f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d} "
            f"{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}"
        )
    # print(f"format_timeline_time: {ret}")
    return ret


def format_timeline_tick(
    offset_ms: float,
    base_datetime: datetime.datetime | None = None,
    with_ms: bool = False,
) -> str:
    """刻度文字默认时分秒；列表等需要精度时带毫秒。年月日由窗口时间范围单独显示。"""
    if base_datetime is None:
        return seconds_to_hmss_str(offset_ms / 1000.0, with_ms)
    dt = base_datetime + datetime.timedelta(milliseconds=float(offset_ms))
    if with_ms:
        ms = dt.microsecond // 1000
        return f"{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}.{ms:03d}"
    return f"{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}"

def get_dpi() -> int:
    """获取屏幕DPI"""
    root = tk.Tk()
    root.withdraw()  # 隐藏主窗口
    dpi = root.winfo_fpixels("1i")  # 获取每英寸像素数
    root.destroy()
    return int(dpi)


def mm_to_pixels(mm: float, dpi: int) -> int:
    """毫米转换为像素"""
    inches:float = float(mm) / 25.4  # 1英寸 = 25.4毫米

    pixels:float = inches * dpi
    return int(pixels)


def pixels_to_mm(pixels: int, dpi: int) -> float:
    """像素转换为毫米"""
    inches:float = float(pixels) / dpi
    mm:float = inches * 25.4
    return float(mm)


ANNOTATION_HIT_SHIFT_DOWN_MM = 3.0


def annotation_hit_half_s(speed_mm_s: float, size_mm: float = DEFAULT_ANNOTATION_HEIGHT_MM) -> float:
    """标记碰撞盒半宽（秒）：字符按 size_mm 见方。"""
    return (float(size_mm) * 0.5) / max(float(speed_mm_s), 0.001)


def annotation_hit_half_mv(gain_mm_mv: float, size_mm: float = DEFAULT_ANNOTATION_HEIGHT_MM) -> float:
    """标记碰撞盒半高（mV）：字符按 size_mm 见方。"""
    return (float(size_mm) * 0.5) / max(float(gain_mm_mv), 0.001)


def annotation_hit_center_y(ay: float, gain: float, size_mm: float = DEFAULT_ANNOTATION_HEIGHT_MM) -> float:
    """碰撞盒中心 Y：字底上方半高，再整体下移 3 mm。"""
    half_mv = annotation_hit_half_mv(gain, size_mm)
    shift_mv = ANNOTATION_HIT_SHIFT_DOWN_MM / max(float(gain), 0.001)
    return float(ay) + half_mv - shift_mv


ANN_HIT_VERIFY = False


def viewport_mouse_pos() -> tuple[float, float] | None:
    """视口坐标。get_mouse_pos() 默认是窗口本地坐标，不能和图的 rect 比。"""
    try:
        pos = dpg.get_mouse_pos(local=False)
        if pos is not None and len(pos) >= 2:
            return float(pos[0]), float(pos[1])
    except TypeError:
        pass
    except Exception:
        pass
    try:
        pos = dpg.get_mouse_pos()
        if pos is not None and len(pos) >= 2:
            return float(pos[0]), float(pos[1])
    except Exception:
        return None
    return None


def _local_mouse_pos() -> tuple[float, float] | None:
    try:
        pos = dpg.get_mouse_pos()
        if pos is not None and len(pos) >= 2:
            return float(pos[0]), float(pos[1])
    except Exception:
        return None
    return None


def _point_in_rect(
    point: tuple[float, float] | None,
    origin,
    size,
) -> bool:
    if point is None or origin is None or size is None:
        return False
    ox, oy = float(origin[0]), float(origin[1])
    sx, sy = float(size[0]), float(size[1])
    return ox <= point[0] <= ox + sx and oy <= point[1] <= oy + sy


def mouse_for_item_rect(tag: str) -> tuple[tuple[float, float] | None, str]:
    """选和 item rect 同一坐标系的鼠标点，避免 local/viewport 混用。"""
    vp = viewport_mouse_pos()
    local = _local_mouse_pos()
    try:
        origin = dpg.get_item_rect_min(tag)
        size = dpg.get_item_rect_size(tag)
    except Exception:
        origin, size = None, None
    in_vp = _point_in_rect(vp, origin, size)
    in_local = _point_in_rect(local, origin, size)
    chosen = vp if in_vp else (local if in_local else (vp or local))
    space = "vp" if chosen is vp and in_vp else ("local" if chosen is local and in_local else "guess")
    detail = (
        f"mouse={chosen} space={space} in_vp={in_vp} in_local={in_local}\n"
        f"vp={vp} local={local}\n"
        f"rect={origin} size={size}"
    )
    return chosen, detail


def item_contains_mouse(tag: str) -> tuple[bool, str]:
    if not tag or not dpg.does_item_exist(tag):
        return False, "plot不存在"
    hovered = False
    try:
        hovered = bool(dpg.is_item_hovered(tag))
    except Exception:
        pass
    _mouse, rect_detail = mouse_for_item_rect(tag)
    vp = viewport_mouse_pos()
    local = _local_mouse_pos()
    try:
        origin = dpg.get_item_rect_min(tag)
        size = dpg.get_item_rect_size(tag)
    except Exception:
        origin, size = None, None
    in_rect = _point_in_rect(vp, origin, size) or _point_in_rect(local, origin, size)
    ok = hovered or in_rect
    detail = f"hover={hovered} in_rect={in_rect}\n{rect_detail}"
    return ok, detail


_ANN_HIT_DEBUG_TAG = "ann_hit_debug_panel"
_ANN_HIT_DEBUG_TEXT = "ann_hit_debug_text"
_ann_hit_report_ms = 0.0
_ann_hit_report_claimed = False


def is_right_mouse_app_data(app_data) -> bool:
    if app_data is None:
        try:
            return bool(
                dpg.is_mouse_button_down(dpg.mvMouseButton_Right)
                or dpg.is_mouse_button_released(dpg.mvMouseButton_Right)
            )
        except Exception:
            return True
    raw = app_data[0] if isinstance(app_data, (list, tuple)) and app_data else app_data
    try:
        return int(raw) == int(dpg.mvMouseButton_Right)
    except Exception:
        return False


def is_right_mouse_released() -> bool:
    for name in ("is_mouse_button_released", "is_mouse_button_clicked"):
        fn = getattr(dpg, name, None)
        if fn is None:
            continue
        try:
            if fn(dpg.mvMouseButton_Right):
                return True
        except Exception:
            continue
    return False


def axis_limits(tag: str, fallback: tuple[float, float]) -> tuple[float, float]:
    try:
        lim = dpg.get_axis_limits(tag)
        if lim is not None and len(lim) >= 2:
            return float(lim[0]), float(lim[1])
    except Exception:
        pass
    return float(fallback[0]), float(fallback[1])


def plot_mouse_xy(
    plot_tag: str,
    x_axis_tag: str,
    y_axis_tag: str,
    *,
    x_fallback: tuple[float, float] = (0.0, 10.0),
    y_fallback: tuple[float, float] = (0.0, 16.0),
) -> tuple[tuple[float, float] | None, str]:
    """用视口/控件矩形映射到轴坐标。

    get_plot_mouse_pos() 只在 ImPlot 当前 plot 上下文里有效；
    全局右键回调里常返回 (0,0)，不能当命中坐标。
    """
    native = None
    try:
        pos = dpg.get_plot_mouse_pos()
        if pos is not None and len(pos) >= 2:
            native = (float(pos[0]), float(pos[1]))
    except Exception:
        native = None
    hovered = False
    try:
        hovered = bool(dpg.is_item_hovered(plot_tag))
    except Exception:
        pass
    xmin, xmax = axis_limits(x_axis_tag, x_fallback)
    ymin, ymax = axis_limits(y_axis_tag, y_fallback)
    mapped = None
    mouse, _rect_detail = mouse_for_item_rect(plot_tag)
    try:
        origin = dpg.get_item_rect_min(plot_tag)
        size = dpg.get_item_rect_size(plot_tag)
    except Exception:
        origin, size = None, None
    if mouse is not None and origin is not None and size is not None:
        w = float(size[0]) or 1.0
        h = float(size[1]) or 1.0
        fx = (mouse[0] - float(origin[0])) / w
        fy = 1.0 - (mouse[1] - float(origin[1])) / h
        mapped = (xmin + fx * (xmax - xmin), ymin + fy * (ymax - ymin))
    chosen = mapped if mapped is not None else native
    detail = (
        f"xy={None if chosen is None else (round(chosen[0], 3), round(chosen[1], 3))} "
        f"via={'mapped' if chosen is mapped else 'native'}\n"
        f"native={native} mapped={mapped} hover={hovered}\n"
        f"axes=x[{xmin:.3f},{xmax:.3f}] y[{ymin:.3f},{ymax:.3f}]"
    )
    return chosen, detail


def diagnose_annotation_hit(
    x_s: float,
    y_mv: float,
    spots: list[tuple[float, float, int]],
    *,
    speed: float,
    gain: float,
    size_mm: float = DEFAULT_ANNOTATION_HEIGHT_MM,
) -> tuple[int | None, str]:
    idx = hit_annotation_index(
        x_s, y_mv, spots, speed=speed, gain=gain, size_mm=size_mm
    )
    half_s = annotation_hit_half_s(speed, size_mm)
    half_mv = annotation_hit_half_mv(gain, size_mm)
    nearest = None
    best_d = None
    for ax, ay, i in spots:
        cx = float(ax)
        cy = annotation_hit_center_y(ay, gain, size_mm)
        dx_s = abs(float(x_s) - cx)
        dy_mv = abs(float(y_mv) - cy)
        dx_mm = dx_s * float(speed)
        dy_mm = dy_mv * float(gain)
        d = dx_mm * dx_mm + dy_mm * dy_mm
        if best_d is None or d < best_d:
            best_d = d
            nearest = (
                f"nearest#{i} spot=({ax:.3f},{ay:.3f}) "
                f"d=({dx_mm:.2f}mm,{dy_mm:.2f}mm) inbox={dx_s <= half_s and dy_mv <= half_mv}"
            )
    box = f"box={size_mm}mm half=({half_s:.4f}s,{half_mv:.4f}mV) spots={len(spots)}"
    if nearest is None:
        return idx, box + " 无候选"
    return idx, f"{box}\n{nearest}"


def report_ann_hit(lines: list[str], *, in_plot: bool = False) -> None:
    global _ann_hit_report_ms, _ann_hit_report_claimed
    msg = "\n".join(str(x) for x in lines)
    if not ANN_HIT_VERIFY:
        return
    print("[ann-hit]", msg)
    now = time.time() * 1000.0
    if now - _ann_hit_report_ms > 80:
        _ann_hit_report_ms = now
        _ann_hit_report_claimed = False
    if not in_plot and _ann_hit_report_claimed:
        return
    if in_plot:
        _ann_hit_report_claimed = True
    try:
        if dpg.does_item_exist(_ANN_HIT_DEBUG_TAG):
            if dpg.does_item_exist(_ANN_HIT_DEBUG_TEXT):
                dpg.set_value(_ANN_HIT_DEBUG_TEXT, msg)
            return

        def _copy_ann_hit() -> None:
            text = ""
            if dpg.does_item_exist(_ANN_HIT_DEBUG_TEXT):
                text = str(dpg.get_value(_ANN_HIT_DEBUG_TEXT) or "")
            dpg.set_clipboard_text(text)

        with dpg.window(
            label="右键标记检测（验证用）",
            tag=_ANN_HIT_DEBUG_TAG,
            width=620,
            height=360,
            pos=(16, 48),
            modal=False,
        ):
            dpg.add_text(
                "在图上对着标记再右键。框内可选中复制，或点「复制全部」。",
                wrap=580,
            )
            dpg.add_button(label="复制全部", callback=_copy_ann_hit)
            dpg.add_input_text(
                tag=_ANN_HIT_DEBUG_TEXT,
                default_value=msg,
                multiline=True,
                readonly=True,
                width=-1,
                height=-1,
            )
    except Exception as exc:
        print("[ann-hit] panel failed:", exc)


def hit_annotation_index(
    x_s: float,
    y_mv: float,
    spots: list[tuple[float, float, int]],
    *,
    speed: float,
    gain: float,
    size_mm: float = DEFAULT_ANNOTATION_HEIGHT_MM,
) -> int | None:
    """碰撞：size_mm × size_mm。点在字底，盒子在字附近，整体比字偏低 3 mm。"""
    half_s = annotation_hit_half_s(speed, size_mm)
    half_mv = annotation_hit_half_mv(gain, size_mm)
    best_i: int | None = None
    best_d = 0.0
    for ax, ay, idx in spots:
        cx = float(ax)
        cy = annotation_hit_center_y(ay, gain, size_mm)
        dx = abs(float(x_s) - cx)
        dy = abs(float(y_mv) - cy)
        if dx > half_s or dy > half_mv:
            continue
        d = (dx / max(half_s, 1e-9)) ** 2 + (dy / max(half_mv, 1e-9)) ** 2
        if best_i is None or d < best_d:
            best_i = int(idx)
            best_d = d
    return best_i





# 计数器
class TotalCounter:
    _name: str
    _debug: bool
    _frameTimeMs: int  # 帧时间毫秒
    _countInput: int
    _lastCountTimeMs: int
    _countPerFrame: float
    _callback: Optional[Callable[[float], None]]

    def __init__(self, name: str,  frameTimeMs: int = 1000):
        self._name = name
        self._debug = False
        self._frameTimeMs = frameTimeMs
        self._countInput = 0
        self._lastCountTimeMs = 0
        self._countPerFrame = 0
        self._callback = None

    def clear(self):
        self._countInput = 0
        self._lastCountTimeMs = 0
        self._countPerFrame = 0

    def setCallback(self, callback: Optional[Callable[[float], None]]):
        self._callback = callback

    def setDebug(self, debug: bool):
        self._debug = debug

    def setFrameTimeSec(self, frameTimeSec: int):
        self._frameTimeMs = frameTimeSec * 1000

    def setFrameTimeMs(self, frameTimeMs: int):
        self._frameTimeMs = frameTimeMs

    def getCountPerFrame(self) -> float:
        return self._countPerFrame

    def countNum(self, num: int):
        now:int = int(time.time() * 1000)
        if self._lastCountTimeMs == 0:
            self._lastCountTimeMs = now

        self._countInput += num
        pastMs = now - self._lastCountTimeMs
        if pastMs > self._frameTimeMs:
            countPerFrame: float = self._countInput / (pastMs / 1000.0)
            self._countPerFrame = countPerFrame
            self._countInput = 0
            self._lastCountTimeMs = now
            if self._callback is not None:
                self._callback(countPerFrame)

class EcgHelper:
    def calculateIII_aVR_aVL_aVF(
            self,
            i: int,
            ii: int,
            baseline: int) -> list[int]:

        """III"[II - I],"aVR"[-(I+ II)/2],"aVL"[I - II/2],"aVF"[II - I/2]"""

        temp_i = i - baseline
        temp_ii = ii - baseline
        calculate: list[int] = [0] * 4
        calculate[0] = int(temp_ii - temp_i + baseline)
        calculate[1] = int(-(temp_i + temp_ii) / 2 + baseline)
        calculate[2] = int(temp_i - (temp_ii / 2) + baseline)
        calculate[3] = int(temp_ii - (temp_i / 2) + baseline)
        return calculate

    def input8output12mv(self, input_uv: list[int]) -> list[float]:
        # print(f"input_uv: {input_uv}")
        if len(input_uv) == 8:
            i = input_uv[0]
            ii = input_uv[1]
            iii_aVR_aVL_aVF = self.calculateIII_aVR_aVL_aVF(i, ii, 0)
            # print(f"iii_aVR_aVL_aVF: {iii_aVR_aVL_aVF}")
            iii = iii_aVR_aVL_aVF[0]
            aVR = iii_aVR_aVL_aVF[1]
            aVL = iii_aVR_aVL_aVF[2]
            aVF = iii_aVR_aVL_aVF[3]
            v1 = input_uv[2]
            v2 = input_uv[3]
            v3 = input_uv[4]
            v4 = input_uv[5]
            v5 = input_uv[6]
            v6 = input_uv[7]
            output_mv = [
                i * 0.001, ii * 0.001, iii * 0.001,
                aVR * 0.001, aVL * 0.001, aVF * 0.001,
                v1 * 0.001, v2 * 0.001, v3 * 0.001,
                v4 * 0.001, v5 * 0.001, v6 * 0.001
            ]
            return output_mv
        elif len(input_uv) == 1:
            return [input_uv[0] * 0.001]
        else:
            # raise ValueError(f"Invalid input length: {len(input_uv)}")
            output_mv = []
            for uv in input_uv:
                mv = uv * 0.001
                output_mv.append(mv)
            return output_mv