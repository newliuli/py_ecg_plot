from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Callable, Optional

import dearpygui.dearpygui as dpg
from i18n import tr


CONFIG_FILE = Path(__file__).with_name("screen_config.json")
MM_PER_INCH = 25.4
MEASURE_RECT_WIDTH_MM = 50.0
MEASURE_RECT_HEIGHT_MM = 20.0
MEASURE_GRID_STEP_MM = 5.0
SCALE_PERCENT_OPTIONS = list(range(100, 301, 25))
SCALE_OPTIONS = [f"{percent}%" for percent in SCALE_PERCENT_OPTIONS]


def scale_value_to_label(value: float) -> str:
    percent = round(float(value) * 100)
    nearest_percent = min(SCALE_PERCENT_OPTIONS, key=lambda option: abs(option - percent))
    return f"{nearest_percent}%"


def scale_label_to_value(label: str) -> float:
    percent_text = str(label).replace("%", "").strip()
    return float(percent_text) / 100.0


def get_edid_monitor_names() -> list[str]:
    if os.name != "nt":
        return []

    try:
        from screen_info_print import collect_windows_registry_edid
    except Exception:
        return []

    names = []
    for item in collect_windows_registry_edid():
        name = str(item.get("edid_monitor_name", "")).strip()
        if name and name not in names:
            names.append(name)
    return names


def create_default_config() -> dict[str, Any]:
    return {
        "version": 1,
        "active_config_index": 0,
        "configs": [
            {
                "config_name": "default",
                "monitor_model": "default",
                "physical_resolution": {
                    "width": 1920,
                    "height": 1080,
                },
                "diagonal_size_inch": 24.0,
                "scale": {
                    "x": 1.0,
                    "y": 1.0,
                },
                "dpi": {
                    "x": 96,
                    "y": 96,
                },
            }
        ],
    }


def normalize_config(config: dict[str, Any]) -> dict[str, Any]:
    config.setdefault("config_name", "new config")
    config.setdefault("monitor_model", "")
    config.setdefault("physical_resolution", {})
    config["physical_resolution"].setdefault("width", 1920)
    config["physical_resolution"].setdefault("height", 1080)
    config.setdefault("diagonal_size_inch", 24.0)
    config.setdefault("scale", {})
    config["scale"].setdefault("x", 1.0)
    config["scale"].setdefault("y", 1.0)
    config.setdefault("dpi", {})
    config["dpi"].setdefault("x", 96)
    config["dpi"].setdefault("y", 96)
    return config


class ScreenConfigSettingApp:
    def __init__(self, config_file: Path = CONFIG_FILE):
        self.config_file = config_file
        self.data: dict[str, Any] = create_default_config()
        self.current_index = 0
        self._chinese_font = None

        self.config_combo_tag = "screen_config_combo"
        self.status_text_tag = "screen_config_status"
        self.config_name_tag = "screen_config_name"
        self.monitor_model_tag = "screen_config_monitor_model"
        self.resolution_width_tag = "screen_config_resolution_width"
        self.resolution_height_tag = "screen_config_resolution_height"
        self.diagonal_size_tag = "screen_config_diagonal_size"
        self.scale_tag = "screen_config_scale"
        self.dpi_x_tag = "screen_config_dpi_x"
        self.dpi_y_tag = "screen_config_dpi_y"
        self.raw_json_tag = "screen_config_raw_json"
        self.edid_names_dialog_tag = "screen_config_edid_names_dialog"
        self.edid_names_text_tag = "screen_config_edid_names_text"
        self.measure_drawlist_tag = "screen_config_measure_drawlist"
        self.measure_rect_tag = "screen_config_measure_rect"
        self.measure_width_mm_tag = "screen_config_measure_width_mm"
        self.measure_height_mm_tag = "screen_config_measure_height_mm"
        self.measure_info_tag = "screen_config_measure_info"
        self.measure_grid_tags: list[str] = []
        self.measure_label_tags: list[str] = []
        self.modal_window_tag = "screen_config_setting_modal"
        self._on_closed: Optional[Callable[[], None]] = None
        self._on_after_save: Optional[Callable[[], None]] = None

    def load_config(self):
        if not self.config_file.exists():
            self.data = create_default_config()
            try:
                idx = int(self.data.get("active_config_index", 0))
            except (TypeError, ValueError):
                idx = 0
            self.current_index = max(0, min(idx, len(self.get_configs()) - 1))
            return

        with self.config_file.open("r", encoding="utf-8") as file:
            loaded_data = json.load(file)

        if not isinstance(loaded_data, dict):
            raise ValueError(tr("screen.001"))

        loaded_data.setdefault("version", 1)
        loaded_data.setdefault("configs", [])
        if not isinstance(loaded_data["configs"], list):
            raise ValueError(tr("screen.002"))

        if not loaded_data["configs"]:
            loaded_data["configs"].append(create_default_config()["configs"][0])

        loaded_data["configs"] = [
            normalize_config(config)
            for config in loaded_data["configs"]
            if isinstance(config, dict)
        ]
        if not loaded_data["configs"]:
            loaded_data["configs"].append(create_default_config()["configs"][0])

        self.data = loaded_data
        self.data.setdefault("active_config_index", 0)
        try:
            idx = int(self.data.get("active_config_index", self.current_index))
        except (TypeError, ValueError):
            idx = 0
        self.current_index = max(0, min(idx, len(self.get_configs()) - 1))

    def save_config(self):
        self.data["active_config_index"] = self.current_index
        self.config_file.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.set_status(tr("screen.003").format(self.config_file))
        try:
            from system_config import record_screen_active_index

            record_screen_active_index(self.current_index)
        except Exception:
            pass

    def get_configs(self) -> list[dict[str, Any]]:
        configs = self.data.get("configs", [])
        if not isinstance(configs, list):
            return []
        return configs

    def get_current_config(self) -> dict[str, Any]:
        configs = self.get_configs()
        if not configs:
            configs.append(create_default_config()["configs"][0])
        self.current_index = max(0, min(self.current_index, len(configs) - 1))
        return normalize_config(configs[self.current_index])

    def get_config_names(self) -> list[str]:
        return [
            str(config.get("config_name", f"config {index + 1}"))
            for index, config in enumerate(self.get_configs())
        ]

    def font_registry(self):
        self._chinese_font = None
        with dpg.font_registry():
            font_paths = [
                "C:/Windows/Fonts/msyh.ttc",
                "C:/Windows/Fonts/simhei.ttf",
                "C:/Windows/Fonts/simsun.ttc",
                "C:/Windows/Fonts/msyh.ttf",
                "C:/Windows/Fonts/simkai.ttf",
            ]

            for font_path in font_paths:
                try:
                    if os.path.exists(font_path):
                        self._chinese_font = dpg.add_font(font_path, 16)
                        dpg.add_font_range_hint(
                            dpg.mvFontRangeHint_Chinese_Full,
                            parent=self._chinese_font,
                        )
                        break
                except Exception:
                    continue

    def _build_editor_ui(self) -> None:
        """在主程序或独立工具中共用的编辑器控件树。"""
        dpg.add_text(tr("screen.004").format(self.config_file))
        dpg.add_spacer(height=6)

        with dpg.group(horizontal=True):
            dpg.add_combo(
                self.get_config_names(),
                label=tr("screen.005"),
                tag=self.config_combo_tag,
                width=300,
                default_value=self.get_config_names()[self.current_index],
                callback=self.on_config_selected,
            )
            dpg.add_button(label=tr("screen.006"), width=70, callback=self.on_add_config)
            dpg.add_button(label=tr("screen.007"), width=70, callback=self.on_delete_config)
            dpg.add_button(label=tr("screen.008"), width=70, callback=self.on_reload_config)

        dpg.add_separator()
        dpg.add_spacer(height=6)

        dpg.add_input_text(label=tr("screen.009"), tag=self.config_name_tag, width=360)
        with dpg.group(horizontal=True):
            dpg.add_input_text(label=tr("screen.010"), tag=self.monitor_model_tag, width=360)
            dpg.add_button(label=tr("screen.011"), width=90, callback=self.on_show_edid_names)

        with dpg.group(horizontal=True):
            dpg.add_input_int(label=tr("screen.012"), tag=self.resolution_width_tag, width=120, min_value=1, min_clamped=True)
            dpg.add_input_int(label=tr("screen.013"), tag=self.resolution_height_tag, width=120, min_value=1, min_clamped=True)

        dpg.add_input_float(
            label=tr("screen.014"),
            tag=self.diagonal_size_tag,
            width=120,
            min_value=1.0,
            min_clamped=True,
            format="%.2f",
        )

        dpg.add_combo(SCALE_OPTIONS, label=tr("screen.015"), tag=self.scale_tag, width=120)

        with dpg.group(horizontal=True):
            dpg.add_input_float(
                label="DPI x",
                tag=self.dpi_x_tag,
                width=120,
                min_value=1.0,
                min_clamped=True,
                format="%.2f",
                callback=self.on_measure_value_changed,
            )
            dpg.add_input_float(
                label="DPI y",
                tag=self.dpi_y_tag,
                width=120,
                min_value=1.0,
                min_clamped=True,
                format="%.2f",
                callback=self.on_measure_value_changed,
            )
            dpg.add_button(label=tr("screen.016"), width=90, callback=self.on_calculate_dpi)

        dpg.add_spacer(height=8)
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("screen.017"), width=130, callback=self.on_apply_current_config)
            dpg.add_button(label=tr("screen.018"), width=100, callback=self.on_save_config)

        dpg.add_text("", tag=self.status_text_tag)
        dpg.add_separator()
        dpg.add_text(tr("screen.019"))
        with dpg.group(horizontal=True):
            dpg.add_input_float(
                label=tr("screen.020"),
                tag=self.measure_width_mm_tag,
                width=120,
                default_value=MEASURE_RECT_WIDTH_MM,
                min_value=0.1,
                min_clamped=True,
                format="%.2f",
                callback=self.on_measure_value_changed,
            )
            dpg.add_input_float(
                label=tr("screen.021"),
                tag=self.measure_height_mm_tag,
                width=120,
                default_value=MEASURE_RECT_HEIGHT_MM,
                min_value=0.1,
                min_clamped=True,
                format="%.2f",
                callback=self.on_measure_value_changed,
            )
            dpg.add_button(label=tr("screen.022"), width=90, callback=self.on_refresh_measure_grid)
        dpg.add_drawlist(width=760, height=180, tag=self.measure_drawlist_tag)
        dpg.add_text("", tag=self.measure_info_tag)
        dpg.add_separator()
        dpg.add_text(tr("screen.023"))
        dpg.add_input_text(tag=self.raw_json_tag, width=760, height=130, multiline=True, readonly=True)

    def show_modal(
        self,
        on_closed: Optional[Callable[[], None]] = None,
        on_after_save: Optional[Callable[[], None]] = None,
    ) -> None:
        """在已有 Dear PyGui 上下文中弹出模态显示器配置窗口（供 ECG 主程序调用）。"""
        self._on_closed = on_closed
        self._on_after_save = on_after_save
        self.load_config()
        if dpg.does_item_exist(self.modal_window_tag):
            dpg.delete_item(self.modal_window_tag)

        vw = dpg.get_viewport_client_width()
        vh = dpg.get_viewport_client_height()
        win_w = min(820, max(400, vw - 40))
        win_h = min(620, max(400, vh - 40))
        pos_x = max(0, (vw - win_w) // 2)
        pos_y = max(0, (vh - win_h) // 2)

        with dpg.window(
            tag=self.modal_window_tag,
            label=tr("screen.024"),
            modal=True,
            width=win_w,
            height=win_h,
            pos=[pos_x, pos_y],
            no_resize=False,
        ):
            self._build_editor_ui()
            dpg.add_separator()
            dpg.add_button(label=tr("common.close"), width=100, callback=self._close_modal)

        self.update_editor_from_current_config()
        dpg.show_item(self.modal_window_tag)

    def _close_modal(self, sender=None, app_data=None, user_data=None) -> None:
        if dpg.does_item_exist(self.modal_window_tag):
            dpg.delete_item(self.modal_window_tag)
        cb = self._on_closed
        self._on_closed = None
        self._on_after_save = None
        if cb is not None:
            cb()

    def run(self):
        self.load_config()

        dpg.create_context()
        self.font_registry()
        dpg.create_viewport(title="Screen Config Setting", width=820, height=620)

        with dpg.window(tag="screen_config_setting_window", label=tr("screen.024"), width=820, height=620):
            self._build_editor_ui()

        dpg.setup_dearpygui()
        dpg.set_primary_window("screen_config_setting_window", True)
        if self._chinese_font:
            dpg.bind_font(self._chinese_font)
        self.update_editor_from_current_config()
        dpg.show_viewport()
        dpg.start_dearpygui()
        dpg.destroy_context()

    def set_status(self, message: str):
        if dpg.does_item_exist(self.status_text_tag):
            dpg.set_value(self.status_text_tag, message)

    def refresh_combo(self):
        names = self.get_config_names()
        if not names:
            return

        self.current_index = max(0, min(self.current_index, len(names) - 1))
        dpg.configure_item(
            self.config_combo_tag,
            items=names,
            default_value=names[self.current_index],
        )

    def update_editor_from_current_config(self):
        config = self.get_current_config()
        dpg.set_value(self.config_name_tag, str(config["config_name"]))
        dpg.set_value(self.monitor_model_tag, str(config["monitor_model"]))
        dpg.set_value(self.resolution_width_tag, int(config["physical_resolution"]["width"]))
        dpg.set_value(self.resolution_height_tag, int(config["physical_resolution"]["height"]))
        dpg.set_value(self.diagonal_size_tag, float(config["diagonal_size_inch"]))
        dpg.set_value(self.scale_tag, scale_value_to_label(float(config["scale"]["x"])))
        dpg.set_value(self.dpi_x_tag, float(config["dpi"]["x"]))
        dpg.set_value(self.dpi_y_tag, float(config["dpi"]["y"]))
        self.draw_measure_preview()
        self.update_json_preview()

    def update_json_preview(self):
        if not dpg.does_item_exist(self.raw_json_tag):
            return

        config = self.get_current_config()
        dpg.set_value(
            self.raw_json_tag,
            json.dumps(config, ensure_ascii=False, indent=2),
        )

    def draw_measure_preview(self):
        if not dpg.does_item_exist(self.measure_drawlist_tag):
            return

        for item_tag in [self.measure_rect_tag, *self.measure_grid_tags, *self.measure_label_tags]:
            if dpg.does_item_exist(item_tag):
                dpg.delete_item(item_tag)
        self.measure_grid_tags.clear()
        self.measure_label_tags.clear()

        dpi_x = float(dpg.get_value(self.dpi_x_tag))
        dpi_y = float(dpg.get_value(self.dpi_y_tag))
        rect_width = MEASURE_RECT_WIDTH_MM * dpi_x / MM_PER_INCH
        rect_height = MEASURE_RECT_HEIGHT_MM * dpi_y / MM_PER_INCH
        grid_step_x = MEASURE_GRID_STEP_MM * dpi_x / MM_PER_INCH
        grid_step_y = MEASURE_GRID_STEP_MM * dpi_y / MM_PER_INCH

        margin = 24.0
        left = margin
        top = margin
        right = left + rect_width
        bottom = top + rect_height
        drawlist_width = int(max(760, right + 140))
        drawlist_height = int(max(180, bottom + 70))
        dpg.configure_item(self.measure_drawlist_tag, width=drawlist_width, height=drawlist_height)

        dpg.draw_rectangle(
            [left, top],
            [right, bottom],
            tag=self.measure_rect_tag,
            parent=self.measure_drawlist_tag,
            color=(255, 0, 0, 255),
            fill=(160, 160, 160, 255),
            thickness=1.0,
        )

        self.draw_measure_grid(left, top, right, bottom, grid_step_x, grid_step_y)
        self.draw_measure_label([left, bottom + 8], tr("screen.025"))
        self.draw_measure_label([right + 8, top], tr("screen.026"))

        measured_width = float(dpg.get_value(self.measure_width_mm_tag))
        measured_height = float(dpg.get_value(self.measure_height_mm_tag))
        width_error = measured_width - MEASURE_RECT_WIDTH_MM
        height_error = measured_height - MEASURE_RECT_HEIGHT_MM
        dpg.set_value(
            self.measure_info_tag,
            (
                tr("screen.027").format(dpi_x, dpi_y, rect_width, rect_height, width_error, height_error)
            ),
        )

    def draw_measure_grid(self, left: float, top: float, right: float, bottom: float, step_x: float, step_y: float):
        grid_color = (255, 255, 255, 255)
        index = 1
        x = left + step_x
        while x < right:
            tag = f"screen_config_measure_grid_v_{index}"
            dpg.draw_line(
                [x, top],
                [x, bottom],
                tag=tag,
                parent=self.measure_drawlist_tag,
                color=grid_color,
                thickness=1.0,
            )
            self.measure_grid_tags.append(tag)
            index += 1
            x += step_x

        index = 1
        y = top + step_y
        while y < bottom:
            tag = f"screen_config_measure_grid_h_{index}"
            dpg.draw_line(
                [left, y],
                [right, y],
                tag=tag,
                parent=self.measure_drawlist_tag,
                color=grid_color,
                thickness=1.0,
            )
            self.measure_grid_tags.append(tag)
            index += 1
            y += step_y

    def draw_measure_label(self, pos: list[float], text: str):
        tag = f"screen_config_measure_label_{len(self.measure_label_tags) + 1}"
        dpg.draw_text(
            pos,
            text,
            tag=tag,
            parent=self.measure_drawlist_tag,
            color=(0, 0, 0, 255),
            size=16,
        )
        self.measure_label_tags.append(tag)

    def on_measure_value_changed(self, sender=None, app_data=None, user_data=None):
        self.draw_measure_preview()

    def on_refresh_measure_grid(self, sender=None, app_data=None, user_data=None):
        current_dpi_x = float(dpg.get_value(self.dpi_x_tag))
        current_dpi_y = float(dpg.get_value(self.dpi_y_tag))
        measured_width = float(dpg.get_value(self.measure_width_mm_tag))
        measured_height = float(dpg.get_value(self.measure_height_mm_tag))
        physical_width = int(dpg.get_value(self.resolution_width_tag))
        physical_height = int(dpg.get_value(self.resolution_height_tag))
        scale = scale_label_to_value(str(dpg.get_value(self.scale_tag)))

        if (
            current_dpi_x <= 0
            or current_dpi_y <= 0
            or measured_width <= 0
            or measured_height <= 0
            or physical_width <= 0
            or physical_height <= 0
            or scale <= 0
        ):
            self.set_status(tr("screen.028"))
            return

        current_rect_pixels_width = MEASURE_RECT_WIDTH_MM * current_dpi_x / MM_PER_INCH
        current_rect_pixels_height = MEASURE_RECT_HEIGHT_MM * current_dpi_y / MM_PER_INCH
        new_dpi_x = current_rect_pixels_width / measured_width * MM_PER_INCH
        new_dpi_y = current_rect_pixels_height / measured_height * MM_PER_INCH
        physical_dpi_x = new_dpi_x * scale
        physical_dpi_y = new_dpi_y * scale
        physical_width_inch = physical_width / physical_dpi_x
        physical_height_inch = physical_height / physical_dpi_y
        diagonal_size_inch = math.sqrt(
            physical_width_inch * physical_width_inch
            + physical_height_inch * physical_height_inch
        )

        dpg.set_value(self.dpi_x_tag, new_dpi_x)
        dpg.set_value(self.dpi_y_tag, new_dpi_y)
        dpg.set_value(self.diagonal_size_tag, diagonal_size_inch)
        self.update_current_config_from_editor()
        self.draw_measure_preview()
        self.update_json_preview()
        self.set_status(
            tr("screen.029").format(new_dpi_x, new_dpi_y, diagonal_size_inch)
        )

    def update_current_config_from_editor(self):
        config = self.get_current_config()
        config["config_name"] = str(dpg.get_value(self.config_name_tag)).strip() or "unnamed"
        config["monitor_model"] = str(dpg.get_value(self.monitor_model_tag)).strip()
        config["physical_resolution"]["width"] = int(dpg.get_value(self.resolution_width_tag))
        config["physical_resolution"]["height"] = int(dpg.get_value(self.resolution_height_tag))
        config["diagonal_size_inch"] = float(dpg.get_value(self.diagonal_size_tag))
        scale_value = scale_label_to_value(str(dpg.get_value(self.scale_tag)))
        config["scale"]["x"] = scale_value
        config["scale"]["y"] = scale_value
        config["dpi"]["x"] = float(dpg.get_value(self.dpi_x_tag))
        config["dpi"]["y"] = float(dpg.get_value(self.dpi_y_tag))

    def on_config_selected(self, sender=None, app_data=None, user_data=None):
        selected_name = str(app_data)
        for index, name in enumerate(self.get_config_names()):
            if name == selected_name:
                self.current_index = index
                break
        self.data["active_config_index"] = self.current_index
        self.update_editor_from_current_config()
        self.set_status(tr("screen.030").format(selected_name))
        try:
            from system_config import record_screen_active_index

            record_screen_active_index(self.current_index)
        except Exception:
            pass

    def on_apply_current_config(self, sender=None, app_data=None, user_data=None):
        self.update_current_config_from_editor()
        self.refresh_combo()
        self.draw_measure_preview()
        self.update_json_preview()
        self.set_status(tr("screen.031"))

    def on_save_config(self, sender=None, app_data=None, user_data=None):
        self.update_current_config_from_editor()
        self.refresh_combo()
        self.update_json_preview()
        self.save_config()
        if self._on_after_save is not None:
            self._on_after_save()

    def on_calculate_dpi(self, sender=None, app_data=None, user_data=None):
        width = int(dpg.get_value(self.resolution_width_tag))
        height = int(dpg.get_value(self.resolution_height_tag))
        diagonal_size_inch = float(dpg.get_value(self.diagonal_size_tag))
        scale = scale_label_to_value(str(dpg.get_value(self.scale_tag)))

        if width <= 0 or height <= 0 or diagonal_size_inch <= 0 or scale <= 0:
            self.set_status(tr("screen.032"))
            return

        physical_dpi = math.sqrt(width * width + height * height) / diagonal_size_inch
        logical_dpi = physical_dpi / scale
        dpg.set_value(self.dpi_x_tag, logical_dpi)
        dpg.set_value(self.dpi_y_tag, logical_dpi)
        self.update_current_config_from_editor()
        self.draw_measure_preview()
        self.update_json_preview()
        self.set_status(
            tr("screen.033").format(logical_dpi, physical_dpi, scale)
        )

    def on_show_edid_names(self, sender=None, app_data=None, user_data=None):
        if dpg.does_item_exist(self.edid_names_dialog_tag):
            dpg.delete_item(self.edid_names_dialog_tag)

        names = get_edid_monitor_names()
        text = "\n".join(names) if names else tr("screen.034")
        viewport_width = dpg.get_viewport_client_width()
        viewport_height = dpg.get_viewport_client_height()
        window_width = 420
        window_height = 260
        pos_x = max((viewport_width - window_width) // 2, 0)
        pos_y = max((viewport_height - window_height) // 2, 0)

        with dpg.window(
            label=tr("screen.035"),
            tag=self.edid_names_dialog_tag,
            modal=True,
            width=window_width,
            height=window_height,
            pos=[pos_x, pos_y],
            no_collapse=True,
        ):
            dpg.add_text(tr("screen.036"))
            dpg.add_input_text(
                tag=self.edid_names_text_tag,
                width=380,
                height=140,
                multiline=True,
                readonly=True,
                default_value=text,
            )
            dpg.add_button(
                label=tr("common.close"),
                width=80,
                callback=lambda: dpg.delete_item(self.edid_names_dialog_tag),
            )

    def on_reload_config(self, sender=None, app_data=None, user_data=None):
        self.load_config()
        self.refresh_combo()
        self.update_editor_from_current_config()
        self.set_status(tr("screen.037"))

    def on_add_config(self, sender=None, app_data=None, user_data=None):
        self.update_current_config_from_editor()
        new_config = json.loads(json.dumps(self.get_current_config(), ensure_ascii=False))
        new_config["config_name"] = self.make_unique_config_name("new config")
        self.get_configs().append(new_config)
        self.current_index = len(self.get_configs()) - 1
        self.refresh_combo()
        self.update_editor_from_current_config()
        self.set_status(tr("screen.038"))

    def on_delete_config(self, sender=None, app_data=None, user_data=None):
        configs = self.get_configs()
        if len(configs) <= 1:
            self.set_status(tr("screen.039"))
            return

        deleted_name = configs[self.current_index].get("config_name", "")
        configs.pop(self.current_index)
        self.current_index = max(0, self.current_index - 1)
        self.refresh_combo()
        self.update_editor_from_current_config()
        self.set_status(tr("screen.040").format(deleted_name))

    def make_unique_config_name(self, base_name: str) -> str:
        existing_names = set(self.get_config_names())
        if base_name not in existing_names:
            return base_name

        index = 2
        while f"{base_name} {index}" in existing_names:
            index += 1
        return f"{base_name} {index}"


def load_screen_dpi_from_file(
    config_file: Path | None = None,
    *,
    config_index: int | None = None,
) -> tuple[int, int]:
    """从 screen_config.json 读取 DPI；默认使用文件中保存的 active_config_index 对应项。"""
    path = config_file or CONFIG_FILE
    app = ScreenConfigSettingApp(path)
    app.load_config()
    if config_index is None:
        idx = app.current_index
    else:
        idx = max(0, min(int(config_index), len(app.get_configs()) - 1))
    app.current_index = idx
    cfg = app.get_current_config()
    dx = int(round(float(cfg["dpi"]["x"])))
    dy = int(round(float(cfg["dpi"]["y"])))
    return max(1, dx), max(1, dy)


if __name__ == "__main__":
    ScreenConfigSettingApp().run()
