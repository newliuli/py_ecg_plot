from dataclasses import dataclass
import importlib
import os
from typing import Callable, Optional

import dearpygui.dearpygui as dpg


MM_PER_INCH = 25.4
DEFAULT_TARGET_WIDTH_MM = 50.0
DEFAULT_TARGET_HEIGHT_MM = 20.0
DEFAULT_DPI = 96.0
GRID_STEP_MM = 5.0


@dataclass
class ScreenDpiCalibrationResult:
    width_pixels: int
    height_pixels: int
    measured_width_mm: float
    measured_height_mm: float
    dpi_x: float
    dpi_y: float
    dpi: float


@dataclass
class ScreenMonitorInfo:
    index: int
    name: str
    model: str
    serial_number: str
    x: int
    y: int
    width: int
    height: int
    is_primary: bool = False
    dpi_x: Optional[float] = None
    dpi_y: Optional[float] = None
    physical_width: Optional[int] = None
    physical_height: Optional[int] = None
    effective_dpi_x: Optional[int] = None
    effective_dpi_y: Optional[int] = None
    scale_x: Optional[float] = None
    scale_y: Optional[float] = None


def get_screen_monitors() -> list[ScreenMonitorInfo]:
    monitors = _get_screen_monitors_by_screeninfo()
    if monitors:
        return monitors
    if os.name == "nt":
        return _get_screen_monitors_by_windows_api()
    return []


def get_monitor_at_point(x: float, y: float) -> Optional[ScreenMonitorInfo]:
    monitors = get_screen_monitors()
    if not monitors:
        return None

    for monitor in monitors:
        if monitor.x <= x < monitor.x + monitor.width and monitor.y <= y < monitor.y + monitor.height:
            return monitor

    return min(
        monitors,
        key=lambda monitor: (
            (x - (monitor.x + monitor.width / 2)) ** 2
            + (y - (monitor.y + monitor.height / 2)) ** 2
        ),
    )


def _get_screen_monitors_by_screeninfo() -> list[ScreenMonitorInfo]:
    try:
        screeninfo = importlib.import_module("screeninfo")
    except Exception:
        return []

    monitors = []
    for index, monitor in enumerate(screeninfo.get_monitors()):
        dpi_x = None
        dpi_y = None
        if getattr(monitor, "width_mm", None):
            dpi_x = monitor.width / (monitor.width_mm / MM_PER_INCH)
        if getattr(monitor, "height_mm", None):
            dpi_y = monitor.height / (monitor.height_mm / MM_PER_INCH)

        monitors.append(
            ScreenMonitorInfo(
                index=index,
                name=getattr(monitor, "name", "") or f"Monitor {index + 1}",
                model=getattr(monitor, "name", "") or "",
                serial_number="",
                x=monitor.x,
                y=monitor.y,
                width=monitor.width,
                height=monitor.height,
                is_primary=bool(getattr(monitor, "is_primary", False)),
                dpi_x=dpi_x,
                dpi_y=dpi_y,
            )
        )
    return monitors


def _get_screen_monitors_by_windows_api() -> list[ScreenMonitorInfo]:
    try:
        import ctypes
        import winreg
        from ctypes import wintypes
    except Exception:
        return []

    monitors: list[ScreenMonitorInfo] = []
    user32 = ctypes.windll.user32
    monitorinfof_primary = 1

    class MonitorInfoEx(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    monitor_enum_proc = ctypes.WINFUNCTYPE(
        ctypes.c_int,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    class DisplayDevice(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("DeviceName", wintypes.WCHAR * 32),
            ("DeviceString", wintypes.WCHAR * 128),
            ("StateFlags", wintypes.DWORD),
            ("DeviceID", wintypes.WCHAR * 128),
            ("DeviceKey", wintypes.WCHAR * 128),
        ]

    class PointL(ctypes.Structure):
        _fields_ = [
            ("x", wintypes.LONG),
            ("y", wintypes.LONG),
        ]

    class DevModeW(ctypes.Structure):
        _fields_ = [
            ("dmDeviceName", wintypes.WCHAR * 32),
            ("dmSpecVersion", wintypes.WORD),
            ("dmDriverVersion", wintypes.WORD),
            ("dmSize", wintypes.WORD),
            ("dmDriverExtra", wintypes.WORD),
            ("dmFields", wintypes.DWORD),
            ("dmPosition", PointL),
            ("dmDisplayOrientation", wintypes.DWORD),
            ("dmDisplayFixedOutput", wintypes.DWORD),
            ("dmColor", wintypes.SHORT),
            ("dmDuplex", wintypes.SHORT),
            ("dmYResolution", wintypes.SHORT),
            ("dmTTOption", wintypes.SHORT),
            ("dmCollate", wintypes.SHORT),
            ("dmFormName", wintypes.WCHAR * 32),
            ("dmLogPixels", wintypes.WORD),
            ("dmBitsPerPel", wintypes.DWORD),
            ("dmPelsWidth", wintypes.DWORD),
            ("dmPelsHeight", wintypes.DWORD),
            ("dmDisplayFlags", wintypes.DWORD),
            ("dmDisplayFrequency", wintypes.DWORD),
            ("dmICMMethod", wintypes.DWORD),
            ("dmICMIntent", wintypes.DWORD),
            ("dmMediaType", wintypes.DWORD),
            ("dmDitherType", wintypes.DWORD),
            ("dmReserved1", wintypes.DWORD),
            ("dmReserved2", wintypes.DWORD),
            ("dmPanningWidth", wintypes.DWORD),
            ("dmPanningHeight", wintypes.DWORD),
        ]

    def parse_monitor_name_from_edid(edid: bytes) -> str:
        for offset in range(54, 126, 18):
            descriptor = edid[offset:offset + 18]
            if len(descriptor) < 18:
                continue
            if descriptor[0:4] != b"\x00\x00\x00\xfc":
                continue

            return (
                descriptor[5:18]
                .split(b"\n", 1)[0]
                .replace(b"\x00", b"")
                .decode("ascii", errors="ignore")
                .strip()
            )
        return ""

    def parse_monitor_serial_from_edid(edid: bytes) -> str:
        for offset in range(54, 126, 18):
            descriptor = edid[offset:offset + 18]
            if len(descriptor) < 18:
                continue
            if descriptor[0:4] != b"\x00\x00\x00\xff":
                continue

            serial_text = (
                descriptor[5:18]
                .split(b"\n", 1)[0]
                .replace(b"\x00", b"")
                .decode("ascii", errors="ignore")
                .strip()
            )
            if serial_text:
                return serial_text

        if len(edid) >= 16:
            numeric_serial = int.from_bytes(edid[12:16], byteorder="little", signed=False)
            if numeric_serial not in (0, 0xFFFFFFFF):
                return str(numeric_serial)

        return ""

    def is_generic_monitor_name(name: str) -> bool:
        normalized_name = name.strip().lower()
        return normalized_name in {
            "",
            "generic pnp monitor",
            "generic non-pnp monitor",
            "即插即用监视器",
            "通用即插即用监视器",
        }

    def device_id_to_registry_path(device_id: str) -> str:
        cleaned_device_id = device_id
        if cleaned_device_id.startswith("\\\\?\\"):
            cleaned_device_id = cleaned_device_id[4:]
        if "#{" in cleaned_device_id:
            cleaned_device_id = cleaned_device_id.split("#{", 1)[0]
        cleaned_device_id = cleaned_device_id.replace("#", "\\")
        return f"SYSTEM\\CurrentControlSet\\Enum\\{cleaned_device_id}\\Device Parameters"

    def get_display_hardware_id(device_id: str) -> str:
        cleaned_device_id = device_id
        if cleaned_device_id.startswith("\\\\?\\"):
            cleaned_device_id = cleaned_device_id[4:]
        parts = cleaned_device_id.split("#")
        if len(parts) >= 2 and parts[0].upper() == "DISPLAY":
            return parts[1]
        return ""

    def get_monitor_name_from_edid_registry_path(registry_path: str) -> str:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, registry_path) as key:
                edid, _ = winreg.QueryValueEx(key, "EDID")
            if isinstance(edid, bytes):
                return parse_monitor_name_from_edid(edid)
        except Exception:
            return ""

        return ""

    def get_monitor_serial_from_edid_registry_path(registry_path: str) -> str:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, registry_path) as key:
                edid, _ = winreg.QueryValueEx(key, "EDID")
            if isinstance(edid, bytes):
                return parse_monitor_serial_from_edid(edid)
        except Exception:
            return ""

        return ""

    def find_monitor_name_by_display_hardware_id(display_hardware_id: str) -> str:
        if not display_hardware_id:
            return ""

        base_path = f"SYSTEM\\CurrentControlSet\\Enum\\DISPLAY\\{display_hardware_id}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path) as base_key:
                index = 0
                while True:
                    try:
                        instance_id = winreg.EnumKey(base_key, index)
                    except OSError:
                        break

                    registry_path = f"{base_path}\\{instance_id}\\Device Parameters"
                    monitor_name = get_monitor_name_from_edid_registry_path(registry_path)
                    if monitor_name:
                        return monitor_name

                    index += 1
        except Exception:
            return ""

        return ""

    def find_monitor_serial_by_display_hardware_id(display_hardware_id: str) -> str:
        if not display_hardware_id:
            return ""

        base_path = f"SYSTEM\\CurrentControlSet\\Enum\\DISPLAY\\{display_hardware_id}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path) as base_key:
                index = 0
                while True:
                    try:
                        instance_id = winreg.EnumKey(base_key, index)
                    except OSError:
                        break

                    registry_path = f"{base_path}\\{instance_id}\\Device Parameters"
                    monitor_serial = get_monitor_serial_from_edid_registry_path(registry_path)
                    if monitor_serial:
                        return monitor_serial

                    index += 1
        except Exception:
            return ""

        return ""

    def get_monitor_name_from_registry(device_id: str) -> str:
        if not device_id:
            return ""

        registry_path = device_id_to_registry_path(device_id)
        monitor_name = get_monitor_name_from_edid_registry_path(registry_path)
        if monitor_name:
            return monitor_name

        display_hardware_id = get_display_hardware_id(device_id)
        return find_monitor_name_by_display_hardware_id(display_hardware_id)

    def get_monitor_serial_from_registry(device_id: str) -> str:
        if not device_id:
            return ""

        registry_path = device_id_to_registry_path(device_id)
        monitor_serial = get_monitor_serial_from_edid_registry_path(registry_path)
        if monitor_serial:
            return monitor_serial

        display_hardware_id = get_display_hardware_id(device_id)
        return find_monitor_serial_by_display_hardware_id(display_hardware_id)

    def get_monitor_model_and_serial(device_name: str) -> tuple[str, str]:
        display_device = DisplayDevice()
        display_device.cb = ctypes.sizeof(DisplayDevice)
        if user32.EnumDisplayDevicesW(device_name, 0, ctypes.byref(display_device), 0):
            monitor_serial = get_monitor_serial_from_registry(display_device.DeviceID)
            edid_name = get_monitor_name_from_registry(display_device.DeviceID)
            if edid_name:
                return edid_name, monitor_serial
            device_string = display_device.DeviceString.strip()
            if not is_generic_monitor_name(device_string):
                return device_string, monitor_serial
            return "", monitor_serial
        return "", ""

    def get_physical_pixels(device_name: str) -> tuple[Optional[int], Optional[int]]:
        dev_mode = DevModeW()
        dev_mode.dmSize = ctypes.sizeof(DevModeW)
        try:
            ok = user32.EnumDisplaySettingsW(device_name, -1, ctypes.byref(dev_mode))
        except Exception:
            return None, None

        if not ok:
            return None, None

        return int(dev_mode.dmPelsWidth), int(dev_mode.dmPelsHeight)

    def get_effective_dpi(hmonitor) -> tuple[Optional[int], Optional[int]]:
        shcore = getattr(ctypes.windll, "shcore", None)
        if shcore is None:
            return None, None

        dpi_x = ctypes.c_uint()
        dpi_y = ctypes.c_uint()
        try:
            hr = shcore.GetDpiForMonitor(hmonitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
        except Exception:
            return None, None

        if int(hr) != 0:
            return None, None

        return int(dpi_x.value), int(dpi_y.value)

    def callback(hmonitor, hdc, rect, lparam):
        info = MonitorInfoEx()
        info.cbSize = ctypes.sizeof(MonitorInfoEx)
        if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            monitor_rect = info.rcMonitor
            device_name = info.szDevice or f"Monitor {len(monitors) + 1}"
            monitor_model, monitor_serial = get_monitor_model_and_serial(device_name)
            physical_width, physical_height = get_physical_pixels(device_name)
            logical_width = monitor_rect.right - monitor_rect.left
            logical_height = monitor_rect.bottom - monitor_rect.top
            effective_dpi_x, effective_dpi_y = get_effective_dpi(hmonitor)
            scale_x = physical_width / logical_width if physical_width and logical_width else None
            scale_y = physical_height / logical_height if physical_height and logical_height else None
            monitors.append(
                ScreenMonitorInfo(
                    index=len(monitors),
                    name=device_name,
                    model=monitor_model,
                    serial_number=monitor_serial,
                    x=monitor_rect.left,
                    y=monitor_rect.top,
                    width=logical_width,
                    height=logical_height,
                    is_primary=bool(info.dwFlags & monitorinfof_primary),
                    physical_width=physical_width,
                    physical_height=physical_height,
                    effective_dpi_x=effective_dpi_x,
                    effective_dpi_y=effective_dpi_y,
                    scale_x=scale_x,
                    scale_y=scale_y,
                )
            )
        return 1

    user32.EnumDisplayMonitors(None, None, monitor_enum_proc(callback), 0)
    return monitors


def format_monitor_info(monitor: Optional[ScreenMonitorInfo]) -> str:
    if monitor is None:
        return "当前显示器：无法获取显示器信息"

    primary_text = " 主显示器" if monitor.is_primary else ""
    model_text = f"  型号: {monitor.model}" if os.name == "nt" and monitor.model else ""
    serial_text = (
        f"  序列号: {monitor.serial_number}"
        if os.name == "nt" and monitor.serial_number
        else ""
    )
    dpi_text = ""
    if monitor.dpi_x is not None and monitor.dpi_y is not None:
        dpi_text = f"  dpi: {monitor.dpi_x:.1f} x {monitor.dpi_y:.1f}"

    return (
        f"当前显示器：#{monitor.index + 1} {monitor.name}{primary_text}{model_text}{serial_text}  "
        f"位置: ({monitor.x}, {monitor.y})  "
        f"大小: {monitor.width} x {monitor.height}{dpi_text}"
    )


def calculate_dpi_from_measurement(
    width_pixels: int,
    height_pixels: int,
    measured_width_mm: float,
    measured_height_mm: float,
) -> ScreenDpiCalibrationResult:
    if width_pixels <= 0 or height_pixels <= 0:
        raise ValueError("矩形像素宽高必须大于 0")
    if measured_width_mm <= 0 or measured_height_mm <= 0:
        raise ValueError("实际测量毫米宽高必须大于 0")

    dpi_x = width_pixels / (measured_width_mm / MM_PER_INCH)
    dpi_y = height_pixels / (measured_height_mm / MM_PER_INCH)

    return ScreenDpiCalibrationResult(
        width_pixels=width_pixels,
        height_pixels=height_pixels,
        measured_width_mm=measured_width_mm,
        measured_height_mm=measured_height_mm,
        dpi_x=dpi_x,
        dpi_y=dpi_y,
        dpi=(dpi_x + dpi_y) / 2.0,
    )


class ScreenDpiCalibrationDialog:
    def __init__(
        self,
        tag: str = "screen_dpi_calibration_dialog",
        initial_dpi: float = DEFAULT_DPI,
        on_apply: Optional[Callable[[ScreenDpiCalibrationResult], None]] = None,
    ):
        self.tag = tag
        self.initial_dpi = initial_dpi
        self.on_apply = on_apply

        self.drawlist_tag = f"{tag}_drawlist"
        self.rect_tag = f"{tag}_rect"
        self.width_label_tag = f"{tag}_width_label"
        self.height_label_tag = f"{tag}_height_label"
        self.width_arrow_left_tag = f"{tag}_width_arrow_left"
        self.width_arrow_right_tag = f"{tag}_width_arrow_right"
        self.height_arrow_top_tag = f"{tag}_height_arrow_top"
        self.height_arrow_bottom_tag = f"{tag}_height_arrow_bottom"
        self.width_guide_left_tag = f"{tag}_width_guide_left"
        self.width_guide_right_tag = f"{tag}_width_guide_right"
        self.height_guide_top_tag = f"{tag}_height_guide_top"
        self.height_guide_bottom_tag = f"{tag}_height_guide_bottom"
        self.width_pixels_tag = f"{tag}_width_pixels"
        self.height_pixels_tag = f"{tag}_height_pixels"
        self.measured_width_mm_tag = f"{tag}_measured_width_mm"
        self.measured_height_mm_tag = f"{tag}_measured_height_mm"
        self.result_text_tag = f"{tag}_result_text"
        self.monitor_combo_tag = f"{tag}_monitor_combo"
        self.monitor_info_text_tag = f"{tag}_monitor_info_text"
        self.monitor_note_tag = f"{tag}_monitor_note"
        self.grid_line_tags: list[str] = []
        self.monitors: list[ScreenMonitorInfo] = []
        self.selected_monitor: Optional[ScreenMonitorInfo] = None

        self.drawlist_width = 640
        self.drawlist_height = 320
        self.rect_margin = 30

    def show(self):
        if dpg.does_item_exist(self.tag):
            dpg.delete_item(self.tag)

        self._load_monitors()
        width_pixels = round(DEFAULT_TARGET_WIDTH_MM * self.initial_dpi / MM_PER_INCH)
        height_pixels = round(DEFAULT_TARGET_HEIGHT_MM * self.initial_dpi / MM_PER_INCH)

        viewport_width = dpg.get_viewport_client_width()
        viewport_height = dpg.get_viewport_client_height()
        window_width = 760
        window_height = 720
        pos_x = max((viewport_width - window_width) // 2, 0)
        pos_y = max((viewport_height - window_height) // 2, 0)
        monitor_options = [self._monitor_option_label(monitor) for monitor in self.monitors]
        selected_monitor_label = (
            self._monitor_option_label(self.selected_monitor)
            if self.selected_monitor is not None
            else ""
        )

        with dpg.window(
            label="屏幕 DPI 校准",
            tag=self.tag,
            modal=True,
            width=window_width,
            height=window_height,
            pos=[pos_x, pos_y],
            no_collapse=True,
        ):
            dpg.add_text("用尺子测量下方矩形。如果目标是 50mm x 20mm，可以调整像素宽高直到实测一致。")
            dpg.add_text("也可以保持当前像素宽高，直接输入实际测量到的毫米宽高来反算 DPI。")
            dpg.add_spacer(height=8)
            if monitor_options:
                dpg.add_combo(
                    monitor_options,
                    label="显示器",
                    tag=self.monitor_combo_tag,
                    width=360,
                    default_value=selected_monitor_label,
                    callback=self._on_monitor_changed,
                )
            else:
                dpg.add_text("显示器：未获取到显示器列表", tag=self.monitor_combo_tag)
            dpg.add_text("", tag=self.monitor_info_text_tag, wrap=680)
            dpg.add_input_text(
                label="备注",
                tag=self.monitor_note_tag,
                width=520,
                default_value=self._recommended_monitor_note(self.selected_monitor),
                hint="可填写显示器名称、摆放位置或校准说明",
            )
            dpg.add_spacer(height=8)

            with dpg.group(horizontal=True):
                dpg.add_input_int(
                    label="矩形宽度 像素",
                    tag=self.width_pixels_tag,
                    width=120,
                    default_value=width_pixels,
                    min_value=1,
                    min_clamped=True,
                    callback=self._on_value_changed,
                )
                dpg.add_input_int(
                    label="矩形高度 像素",
                    tag=self.height_pixels_tag,
                    width=120,
                    default_value=height_pixels,
                    min_value=1,
                    min_clamped=True,
                    callback=self._on_value_changed,
                )

            with dpg.group(horizontal=True):
                dpg.add_input_float(
                    label="实测宽度 mm",
                    tag=self.measured_width_mm_tag,
                    width=120,
                    default_value=DEFAULT_TARGET_WIDTH_MM,
                    min_value=0.1,
                    min_clamped=True,
                    format="%.2f",
                    callback=self._on_value_changed,
                )
                dpg.add_input_float(
                    label="实测高度 mm",
                    tag=self.measured_height_mm_tag,
                    width=120,
                    default_value=DEFAULT_TARGET_HEIGHT_MM,
                    min_value=0.1,
                    min_clamped=True,
                    format="%.2f",
                    callback=self._on_value_changed,
                )

            dpg.add_spacer(height=8)
            dpg.add_drawlist(width=self.drawlist_width, height=self.drawlist_height, tag=self.drawlist_tag)
            dpg.add_text("", tag=self.result_text_tag)
            dpg.add_spacer(height=8)

            with dpg.group(horizontal=True):
                dpg.add_button(label="应用", width=80, callback=self._apply)
                dpg.add_button(label="关闭", width=80, callback=self._close)

        self._update_monitor_ui()
        self._update_preview()

    def _load_monitors(self):
        self.monitors = get_screen_monitors()
        self.selected_monitor = None
        if not self.monitors:
            return

        viewport_pos = dpg.get_viewport_pos()
        viewport_center_x = viewport_pos[0] + dpg.get_viewport_width() / 2
        viewport_center_y = viewport_pos[1] + dpg.get_viewport_height() / 2
        current_monitor = get_monitor_at_point(viewport_center_x, viewport_center_y)
        if current_monitor is not None:
            for monitor in self.monitors:
                if self._monitor_key(monitor) == self._monitor_key(current_monitor):
                    self.selected_monitor = monitor
                    return

        self.selected_monitor = self.monitors[0]

    def _monitor_key(self, monitor: ScreenMonitorInfo) -> str:
        return f"{monitor.name}:{monitor.x}:{monitor.y}:{monitor.width}:{monitor.height}"

    def _monitor_option_label(self, monitor: Optional[ScreenMonitorInfo]) -> str:
        if monitor is None:
            return ""

        name = monitor.model or monitor.name or f"Monitor {monitor.index + 1}"
        primary = " 主显示器" if monitor.is_primary else ""
        return f"#{monitor.index + 1} {name}{primary} ({monitor.width}x{monitor.height})"

    def _recommended_monitor_note(self, monitor: Optional[ScreenMonitorInfo]) -> str:
        if monitor is None:
            return ""

        parts = []
        if monitor.model:
            parts.append(monitor.model)
        elif monitor.name:
            parts.append(monitor.name)
        if monitor.serial_number:
            parts.append(f"SN:{monitor.serial_number}")
        return " ".join(parts)

    def _format_monitor_params(self, monitor: Optional[ScreenMonitorInfo]) -> str:
        if monitor is None:
            return "当前显示器参数：未选择显示器"

        physical_text = (
            f"{monitor.physical_width} x {monitor.physical_height}"
            if monitor.physical_width and monitor.physical_height
            else "未知"
        )
        effective_dpi_text = (
            f"{monitor.effective_dpi_x} x {monitor.effective_dpi_y}"
            if monitor.effective_dpi_x and monitor.effective_dpi_y
            else "未知"
        )
        scale_text = (
            f"{monitor.scale_x:.3f} x {monitor.scale_y:.3f}"
            if monitor.scale_x is not None and monitor.scale_y is not None
            else "未知"
        )
        raw_dpi_text = (
            f"{monitor.dpi_x:.1f} x {monitor.dpi_y:.1f}"
            if monitor.dpi_x is not None and monitor.dpi_y is not None
            else "未知"
        )
        model_text = monitor.model or "未知"
        serial_text = monitor.serial_number or "未知"

        return (
            f"当前显示器参数：{monitor.name}\n"
            # f"型号: {model_text}    序列号: {serial_text}\n"
            f"逻辑像素: {monitor.width} x {monitor.height}    "
            # f"物理像素: {physical_text}    缩放: {scale_text}\n"
            f"物理像素: {physical_text}\n"
            # f"有效 DPI: {effective_dpi_text}    物理/EDID DPI: {raw_dpi_text}\n"
            # f"位置: ({monitor.x}, {monitor.y})    "
            f"{'主显示器' if monitor.is_primary else '非主显示器'}"
        )

    def _update_monitor_ui(self):
        if dpg.does_item_exist(self.monitor_info_text_tag):
            dpg.set_value(self.monitor_info_text_tag, self._format_monitor_params(self.selected_monitor))
        if dpg.does_item_exist(self.monitor_note_tag):
            dpg.set_value(self.monitor_note_tag, self._recommended_monitor_note(self.selected_monitor))

    def _on_monitor_changed(self, sender=None, app_data=None, user_data=None):
        selected_label = str(app_data)
        for monitor in self.monitors:
            if self._monitor_option_label(monitor) == selected_label:
                self.selected_monitor = monitor
                break
        self._update_monitor_ui()

    def get_result(self) -> ScreenDpiCalibrationResult:
        return calculate_dpi_from_measurement(
            width_pixels=int(dpg.get_value(self.width_pixels_tag)),
            height_pixels=int(dpg.get_value(self.height_pixels_tag)),
            measured_width_mm=float(dpg.get_value(self.measured_width_mm_tag)),
            measured_height_mm=float(dpg.get_value(self.measured_height_mm_tag)),
        )

    def _on_value_changed(self, sender=None, app_data=None, user_data=None):
        self._update_preview()

    def _update_preview(self):
        if not dpg.does_item_exist(self.drawlist_tag):
            return

        try:
            result = self.get_result()
        except ValueError as exc:
            dpg.set_value(self.result_text_tag, str(exc))
            return

        preview_width = result.width_pixels + self.rect_margin * 2
        preview_height = result.height_pixels + self.rect_margin * 2
        self.drawlist_width = max(640, preview_width)
        self.drawlist_height = max(320, preview_height)
        dpg.configure_item(self.drawlist_tag, width=self.drawlist_width, height=self.drawlist_height)

        for item_tag in (
            self.rect_tag,
            self.width_label_tag,
            self.height_label_tag,
            self.width_arrow_left_tag,
            self.width_arrow_right_tag,
            self.height_arrow_top_tag,
            self.height_arrow_bottom_tag,
            self.width_guide_left_tag,
            self.width_guide_right_tag,
            self.height_guide_top_tag,
            self.height_guide_bottom_tag,
        ):
            if dpg.does_item_exist(item_tag):
                dpg.delete_item(item_tag)
        for item_tag in self.grid_line_tags:
            if dpg.does_item_exist(item_tag):
                dpg.delete_item(item_tag)
        self.grid_line_tags.clear()

        pmin = [float(self.rect_margin), float(self.rect_margin)]
        pmax = [
            float(self.rect_margin + result.width_pixels),
            float(self.rect_margin + result.height_pixels),
        ]
        dpg.draw_rectangle(
            pmin,
            pmax,
            tag=self.rect_tag,
            parent=self.drawlist_tag,
            color=(255, 0, 0, 255),
            fill=(160, 160, 160, 255),
            thickness=1,
        )
        self._draw_grid(result)
        arrow_color = (255, 0, 0, 255)
        width_arrow_y = float(self.rect_margin + result.height_pixels + 24)
        height_arrow_x = float(self.rect_margin + result.width_pixels + 28)
        width_mid_x = float(self.rect_margin + result.width_pixels / 2)
        height_mid_y = float(self.rect_margin + result.height_pixels / 2)

        dpg.draw_arrow(
            [width_mid_x, width_arrow_y],
            [float(self.rect_margin), width_arrow_y],
            tag=self.width_arrow_left_tag,
            parent=self.drawlist_tag,
            color=arrow_color,
            thickness=1.0,
            size=6,
        )
        dpg.draw_arrow(
            [width_mid_x, width_arrow_y],
            [float(self.rect_margin + result.width_pixels), width_arrow_y],
            tag=self.width_arrow_right_tag,
            parent=self.drawlist_tag,
            color=arrow_color,
            thickness=1.0,
            size=6,
        )
        dpg.draw_line(
            [float(self.rect_margin), float(self.rect_margin + result.height_pixels)],
            [float(self.rect_margin), width_arrow_y + 6],
            tag=self.width_guide_left_tag,
            parent=self.drawlist_tag,
            color=arrow_color,
            thickness=1.0,
        )
        dpg.draw_line(
            [float(self.rect_margin + result.width_pixels), float(self.rect_margin + result.height_pixels)],
            [float(self.rect_margin + result.width_pixels), width_arrow_y + 6],
            tag=self.width_guide_right_tag,
            parent=self.drawlist_tag,
            color=arrow_color,
            thickness=1.0,
        )
        dpg.draw_arrow(
            [height_arrow_x, height_mid_y],
            [height_arrow_x, float(self.rect_margin)],
            tag=self.height_arrow_top_tag,
            parent=self.drawlist_tag,
            color=arrow_color,
            thickness=1.0,
            size=6,
        )
        dpg.draw_arrow(
            [height_arrow_x, height_mid_y],
            [height_arrow_x, float(self.rect_margin + result.height_pixels)],
            tag=self.height_arrow_bottom_tag,
            parent=self.drawlist_tag,
            color=arrow_color,
            thickness=1.0,
            size=6,
        )
        dpg.draw_line(
            [float(self.rect_margin + result.width_pixels), float(self.rect_margin)],
            [height_arrow_x + 6, float(self.rect_margin)],
            tag=self.height_guide_top_tag,
            parent=self.drawlist_tag,
            color=arrow_color,
            thickness=1.0,
        )
        dpg.draw_line(
            [float(self.rect_margin + result.width_pixels), float(self.rect_margin + result.height_pixels)],
            [height_arrow_x + 6, float(self.rect_margin + result.height_pixels)],
            tag=self.height_guide_bottom_tag,
            parent=self.drawlist_tag,
            color=arrow_color,
            thickness=1.0,
        )

        text_color = (0, 0, 0, 255)
        label_size = 16.0
        width_label_text = f"{DEFAULT_TARGET_WIDTH_MM:.0f}mm"
        height_label_text = f"{DEFAULT_TARGET_HEIGHT_MM:.0f}mm"
        dpg.draw_text(
            [
                float(self.rect_margin + result.width_pixels / 2 - 24),
                width_arrow_y + 8,
            ],
            width_label_text,
            tag=self.width_label_tag,
            parent=self.drawlist_tag,
            color=text_color,
            size=label_size,
        )
        dpg.draw_text(
            [
                height_arrow_x + 8,
                float(self.rect_margin + result.height_pixels / 2 - 8),
            ],
            height_label_text,
            tag=self.height_label_tag,
            parent=self.drawlist_tag,
            color=text_color,
            size=label_size,
        )

        dpg.set_value(
            self.result_text_tag,
            (
                f"dpi_x: {result.dpi_x:.2f}    "
                f"dpi_y: {result.dpi_y:.2f}    "
                f"平均 dpi: {result.dpi:.2f}"
            ),
        )

    def _draw_grid(self, result: ScreenDpiCalibrationResult):
        if result.measured_width_mm <= 0 or result.measured_height_mm <= 0:
            return

        grid_color = (255, 255, 255, 255)
        left = float(self.rect_margin)
        top = float(self.rect_margin)
        right = float(self.rect_margin + result.width_pixels)
        bottom = float(self.rect_margin + result.height_pixels)
        pixels_per_mm_x = result.width_pixels / result.measured_width_mm
        pixels_per_mm_y = result.height_pixels / result.measured_height_mm
        grid_step_x = GRID_STEP_MM * pixels_per_mm_x
        grid_step_y = GRID_STEP_MM * pixels_per_mm_y

        index = 1
        x = left + grid_step_x
        while x < right:
            tag = f"{self.tag}_grid_v_{index}"
            dpg.draw_line(
                [float(x), top],
                [float(x), bottom],
                tag=tag,
                parent=self.drawlist_tag,
                color=grid_color,
                thickness=1.0,
            )
            self.grid_line_tags.append(tag)
            index += 1
            x += grid_step_x

        index = 1
        y = top + grid_step_y
        while y < bottom:
            tag = f"{self.tag}_grid_h_{index}"
            dpg.draw_line(
                [left, float(y)],
                [right, float(y)],
                tag=tag,
                parent=self.drawlist_tag,
                color=grid_color,
                thickness=1.0,
            )
            self.grid_line_tags.append(tag)
            index += 1
            y += grid_step_y

    def _apply(self, sender=None, app_data=None, user_data=None):
        try:
            result = self.get_result()
        except ValueError as exc:
            dpg.set_value(self.result_text_tag, str(exc))
            return

        self._redraw_target_rectangle_by_dpi(result.dpi_x, result.dpi_y)

        if self.on_apply is not None:
            self.on_apply(result)

    def _redraw_target_rectangle_by_dpi(self, dpi_x: float, dpi_y: float):
        width_pixels = round(DEFAULT_TARGET_WIDTH_MM * dpi_x / MM_PER_INCH)
        height_pixels = round(DEFAULT_TARGET_HEIGHT_MM * dpi_y / MM_PER_INCH)

        dpg.set_value(self.width_pixels_tag, max(width_pixels, 1))
        dpg.set_value(self.height_pixels_tag, max(height_pixels, 1))
        dpg.set_value(self.measured_width_mm_tag, DEFAULT_TARGET_WIDTH_MM)
        dpg.set_value(self.measured_height_mm_tag, DEFAULT_TARGET_HEIGHT_MM)
        self._update_preview()

    def _close(self, sender=None, app_data=None, user_data=None):
        if dpg.does_item_exist(self.tag):
            dpg.delete_item(self.tag)


def show_screen_dpi_calibration_dialog(
    initial_dpi: float = DEFAULT_DPI,
    on_apply: Optional[Callable[[ScreenDpiCalibrationResult], None]] = None,
) -> ScreenDpiCalibrationDialog:
    dialog = ScreenDpiCalibrationDialog(initial_dpi=initial_dpi, on_apply=on_apply)
    dialog.show()
    return dialog





class ScreenHelperDemoApp:
    def __init__(self):
        self._chinese_font = None
        self._current_monitor_key = ""
        self._current_monitor_text_tag = "screen_dpi_current_monitor_text"

    def font_registry(self):
        # 添加中文字体支持
        self._chinese_font = None
        with dpg.font_registry():
            # 尝试加载系统中文字体（按优先级尝试多个字体）
            font_paths = [
                "C:/Windows/Fonts/msyh.ttc",      # 微软雅黑
                "C:/Windows/Fonts/simhei.ttf",    # 黑体
                "C:/Windows/Fonts/simsun.ttc",    # 宋体
                "C:/Windows/Fonts/msyh.ttf",      # 微软雅黑（备用）
                "C:/Windows/Fonts/simkai.ttf",    # 楷体
            ]

            for font_path in font_paths:
                try:
                    if os.path.exists(font_path):
                        self._chinese_font = dpg.add_font(font_path, 16)
                        dpg.add_font_range_hint(
                            dpg.mvFontRangeHint_Chinese_Full,
                            parent=self._chinese_font
                        )
                        print(f"成功加载中文字体: {font_path}")
                        break
                except Exception as e:
                    print(f"加载字体 {font_path} 失败: {e}")
                    continue

            if not self._chinese_font:
                print("警告: 未能加载中文字体，中文可能显示异常")
    def run(self):
        self.run_test_ui()

    def _update_current_monitor(self):
        if not dpg.does_item_exist(self._current_monitor_text_tag):
            return

        viewport_pos = dpg.get_viewport_pos()
        viewport_center_x = viewport_pos[0] + dpg.get_viewport_width() / 2
        viewport_center_y = viewport_pos[1] + dpg.get_viewport_height() / 2
        monitor = get_monitor_at_point(viewport_center_x, viewport_center_y)
        if monitor is None:
            monitor_key = "none"
        else:
            monitor_key = (
                f"{monitor.index}:{monitor.name}:"
                f"{monitor.x}:{monitor.y}:{monitor.width}:{monitor.height}"
            )

        if monitor_key == self._current_monitor_key:
            return

        self._current_monitor_key = monitor_key
        dpg.set_value(self._current_monitor_text_tag, format_monitor_info(monitor))

    def run_test_ui(self):
        result_text_tag = "screen_dpi_test_result_text"

        def on_apply(result: ScreenDpiCalibrationResult):
            dpg.set_value(
                result_text_tag,
                (
                    f"已应用 DPI: {result.dpi:.2f}\n"
                    f"dpi_x: {result.dpi_x:.2f}, dpi_y: {result.dpi_y:.2f}\n"
                    f"矩形像素: {result.width_pixels} x {result.height_pixels}\n"
                    f"实测尺寸: {result.measured_width_mm:.2f}mm x {result.measured_height_mm:.2f}mm"
                ),
            )

        dpg.create_context()
        self.font_registry()
        dpg.create_viewport(title="Screen DPI Calibration Test", width=900, height=700)

        with dpg.window(tag="screen_dpi_test_window", label="Screen Helper 测试", width=900, height=700):
            dpg.add_text("点击按钮打开屏幕 DPI 校准对话框。")
            dpg.add_text("用尺子测量 50mm x 20mm 目标矩形，调整像素或输入实际测量值。")
            dpg.add_spacer(height=8)
            dpg.add_text("当前显示器：检测中...", tag=self._current_monitor_text_tag)
            dpg.add_spacer(height=8)
            dpg.add_button(
                label="打开 DPI 校准对话框",
                width=180,
                callback=lambda: show_screen_dpi_calibration_dialog(
                    initial_dpi=DEFAULT_DPI,
                    on_apply=on_apply,
                ),
            )
            dpg.add_spacer(height=12)
            dpg.add_text("尚未应用校准结果", tag=result_text_tag)

        dpg.set_primary_window("screen_dpi_test_window", True)
        dpg.setup_dearpygui()
                # 绑定中文字体
        if self._chinese_font:
            dpg.bind_font(self._chinese_font)
        dpg.show_viewport()
        # show_screen_dpi_calibration_dialog(initial_dpi=DEFAULT_DPI, on_apply=on_apply)
        while dpg.is_dearpygui_running():
            self._update_current_monitor()
            dpg.render_dearpygui_frame()
        dpg.destroy_context()

if __name__ == "__main__":
    screen_helper_demo_app = ScreenHelperDemoApp()
    screen_helper_demo_app.run()





