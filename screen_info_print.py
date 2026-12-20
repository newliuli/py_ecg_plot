from __future__ import annotations

import ctypes
import importlib
import json
import os
import platform
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from screen_helper import get_screen_monitors


REPORT_FILE_NAME = "screen_info_report.txt"


def section_text(title: str) -> str:
    return "\n".join((
        "",
        "=" * 80,
        title,
        "=" * 80,
    ))


def json_text(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def collect_screen_helper_info() -> list[dict[str, Any]]:
    return [asdict(monitor) for monitor in get_screen_monitors()]


def collect_screeninfo_info() -> list[dict[str, Any]]:
    try:
        screeninfo = importlib.import_module("screeninfo")
    except Exception as exc:
        return [{"error": f"screeninfo 不可用: {exc}"}]

    result = []
    for index, monitor in enumerate(screeninfo.get_monitors()):
        info = {
            "index": index,
            "repr": repr(monitor),
        }
        for attr in (
            "name",
            "x",
            "y",
            "width",
            "height",
            "width_mm",
            "height_mm",
            "is_primary",
        ):
            info[attr] = getattr(monitor, attr, None)
        result.append(info)
    return result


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


def collect_windows_registry_edid() -> list[dict[str, Any]]:
    if os.name != "nt":
        return []

    try:
        import winreg
    except Exception as exc:
        return [{"error": f"winreg 不可用: {exc}"}]

    result = []
    base_path = r"SYSTEM\CurrentControlSet\Enum\DISPLAY"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path) as display_key:
            vendor_index = 0
            while True:
                try:
                    vendor_key_name = winreg.EnumKey(display_key, vendor_index)
                except OSError:
                    break

                vendor_path = f"{base_path}\\{vendor_key_name}"
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, vendor_path) as vendor_key:
                        instance_index = 0
                        while True:
                            try:
                                instance_key_name = winreg.EnumKey(vendor_key, instance_index)
                            except OSError:
                                break

                            device_parameters_path = (
                                f"{vendor_path}\\{instance_key_name}\\Device Parameters"
                            )
                            item: dict[str, Any] = {
                                "vendor_product_id": vendor_key_name,
                                "instance_id": instance_key_name,
                                "registry_path": device_parameters_path,
                                "edid_monitor_name": "",
                                "edid_serial_number": "",
                                "edid_size": 0,
                                "edid_hex_prefix": "",
                            }

                            try:
                                with winreg.OpenKey(
                                    winreg.HKEY_LOCAL_MACHINE,
                                    device_parameters_path,
                                ) as params_key:
                                    edid, _ = winreg.QueryValueEx(params_key, "EDID")
                                if isinstance(edid, bytes):
                                    item["edid_monitor_name"] = parse_monitor_name_from_edid(edid)
                                    item["edid_serial_number"] = parse_monitor_serial_from_edid(edid)
                                    item["edid_size"] = len(edid)
                                    item["edid_hex_prefix"] = edid[:32].hex(" ")
                            except Exception as exc:
                                item["error"] = str(exc)

                            result.append(item)
                            instance_index += 1
                except Exception as exc:
                    result.append({
                        "vendor_product_id": vendor_key_name,
                        "error": str(exc),
                    })

                vendor_index += 1
    except Exception as exc:
        return [{"error": f"读取 DISPLAY 注册表失败: {exc}"}]

    return result


def collect_windows_display_devices() -> list[dict[str, Any]]:
    if os.name != "nt":
        return []

    from ctypes import wintypes

    user32 = ctypes.windll.user32

    class DisplayDevice(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("DeviceName", wintypes.WCHAR * 32),
            ("DeviceString", wintypes.WCHAR * 128),
            ("StateFlags", wintypes.DWORD),
            ("DeviceID", wintypes.WCHAR * 128),
            ("DeviceKey", wintypes.WCHAR * 128),
        ]

    def enum_display_device(device_name: str | None, index: int) -> dict[str, Any] | None:
        display_device = DisplayDevice()
        display_device.cb = ctypes.sizeof(DisplayDevice)
        if not user32.EnumDisplayDevicesW(device_name, index, ctypes.byref(display_device), 0):
            return None

        return {
            "DeviceName": display_device.DeviceName,
            "DeviceString": display_device.DeviceString,
            "StateFlags": int(display_device.StateFlags),
            "DeviceID": display_device.DeviceID,
            "DeviceKey": display_device.DeviceKey,
        }

    adapters = []
    adapter_index = 0
    while True:
        adapter = enum_display_device(None, adapter_index)
        if adapter is None:
            break

        monitors = []
        monitor_index = 0
        while True:
            monitor = enum_display_device(adapter["DeviceName"], monitor_index)
            if monitor is None:
                break
            monitors.append(monitor)
            monitor_index += 1

        adapter["monitors"] = monitors
        adapters.append(adapter)
        adapter_index += 1

    return adapters


def collect_windows_display_monitors() -> list[dict[str, Any]]:
    if os.name != "nt":
        return []

    from ctypes import wintypes

    user32 = ctypes.windll.user32
    shcore = getattr(ctypes.windll, "shcore", None)
    result = []
    enum_current_settings = -1

    class MonitorInfoEx(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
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

    monitor_enum_proc = ctypes.WINFUNCTYPE(
        ctypes.c_int,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    def rect_to_dict(rect) -> dict[str, int]:
        return {
            "left": rect.left,
            "top": rect.top,
            "right": rect.right,
            "bottom": rect.bottom,
            "width": rect.right - rect.left,
            "height": rect.bottom - rect.top,
        }

    def get_display_settings(device_name: str) -> dict[str, Any]:
        dev_mode = DevModeW()
        dev_mode.dmSize = ctypes.sizeof(DevModeW)
        try:
            ok = user32.EnumDisplaySettingsW(device_name, enum_current_settings, ctypes.byref(dev_mode))
        except Exception as exc:
            return {"error": str(exc)}

        if not ok:
            return {"error": "EnumDisplaySettingsW failed"}

        return {
            "device_name": dev_mode.dmDeviceName,
            "position": {
                "x": int(dev_mode.dmPosition.x),
                "y": int(dev_mode.dmPosition.y),
            },
            "physical_pixels": {
                "width": int(dev_mode.dmPelsWidth),
                "height": int(dev_mode.dmPelsHeight),
            },
            "bits_per_pixel": int(dev_mode.dmBitsPerPel),
            "frequency_hz": int(dev_mode.dmDisplayFrequency),
            "orientation": int(dev_mode.dmDisplayOrientation),
            "log_pixels": int(dev_mode.dmLogPixels),
        }

    def get_dpi_for_monitor(hmonitor, dpi_type: int) -> dict[str, Any]:
        if shcore is None:
            return {"error": "shcore 不可用"}

        dpi_x = ctypes.c_uint()
        dpi_y = ctypes.c_uint()
        try:
            hr = shcore.GetDpiForMonitor(hmonitor, dpi_type, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
        except Exception as exc:
            return {"error": str(exc)}

        return {
            "hr": int(hr),
            "dpi_x": int(dpi_x.value),
            "dpi_y": int(dpi_y.value),
            "scale_x": dpi_x.value / 96.0 if dpi_x.value else None,
            "scale_y": dpi_y.value / 96.0 if dpi_y.value else None,
        }

    def get_all_dpi_for_monitor(hmonitor) -> dict[str, Any]:
        return {
            "effective": get_dpi_for_monitor(hmonitor, 0),
            "angular": get_dpi_for_monitor(hmonitor, 1),
            "raw": get_dpi_for_monitor(hmonitor, 2),
        }

    def get_pixel_info(device_name: str, monitor_rect: dict[str, int]) -> dict[str, Any]:
        display_settings = get_display_settings(device_name)
        physical_pixels = display_settings.get("physical_pixels", {})
        logical_pixels = {
            "width": monitor_rect["width"],
            "height": monitor_rect["height"],
        }
        scale = None
        if isinstance(physical_pixels, dict):
            physical_width = physical_pixels.get("width")
            physical_height = physical_pixels.get("height")
            if physical_width and physical_height and logical_pixels["width"] and logical_pixels["height"]:
                scale = {
                    "x": physical_width / logical_pixels["width"],
                    "y": physical_height / logical_pixels["height"],
                }

        return {
            "logical_pixels": logical_pixels,
            "physical_pixels": physical_pixels,
            "physical_to_logical_scale": scale,
            "display_settings": display_settings,
        }

    def callback(hmonitor, hdc, rect, lparam):
        info = MonitorInfoEx()
        info.cbSize = ctypes.sizeof(MonitorInfoEx)
        item: dict[str, Any] = {
            "hmonitor": int(hmonitor),
            "callback_rect": rect_to_dict(rect.contents),
        }

        if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            monitor_rect = rect_to_dict(info.rcMonitor)
            item.update({
                "device_name": info.szDevice,
                "monitor_rect": monitor_rect,
                "work_rect": rect_to_dict(info.rcWork),
                "flags": int(info.dwFlags),
                "is_primary": bool(info.dwFlags & 1),
                "pixel_info": get_pixel_info(info.szDevice, monitor_rect),
                "dpi": get_all_dpi_for_monitor(hmonitor),
            })
        else:
            item["error"] = "GetMonitorInfoW failed"

        result.append(item)
        return 1

    user32.EnumDisplayMonitors(None, None, monitor_enum_proc(callback), 0)
    return result


def build_report_text() -> str:
    parts = [
        section_text("系统信息"),
        json_text({
            "platform": platform.platform(),
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "python": sys.version,
            "os.name": os.name,
        }),
        section_text("screen_helper 统一显示器信息"),
        json_text(collect_screen_helper_info()),
        section_text("screeninfo 原始信息"),
        json_text(collect_screeninfo_info()),
    ]

    if os.name == "nt":
        parts.extend((
            section_text("Windows EnumDisplayMonitors"),
            json_text(collect_windows_display_monitors()),
            section_text("Windows EnumDisplayDevices"),
            json_text(collect_windows_display_devices()),
            section_text("Windows 注册表 EDID"),
            json_text(collect_windows_registry_edid()),
        ))

    return "\n".join(parts) + "\n"


def main():
    report_text = build_report_text()
    report_path = Path(__file__).with_name(REPORT_FILE_NAME)
    report_path.write_text(report_text, encoding="utf-8")
    print(report_text)
    print(f"已保存到: {report_path}")


if __name__ == "__main__":
    main()
