

import time
from turtle import color
from typing import Any, Iterable
import dearpygui.dearpygui as dpg
import numpy as np
import os
from tkinter import filedialog
from tkinter import messagebox
from data_source import ANN_CHANNEL_EDIT, ANN_CHANNEL_RHYTHM, ANN_CHANNEL_WAVE, ANN_EDIT_DISPLAY_NAME, ANN_LAYER_EXTENDED, ANN_LAYER_ORIGINAL, DATA_GROUP_ECG, DATA_GROUP_PPG, DATA_GROUP_RESP, DataAnnotation, DataAnnotationList, DataSource, DataSourceAhaTxt, DataSourceClass, DataSourceEcgFileTxt12bit, DataSourceWfdb, DataWaveList
from ecg_ann_list_view import EcgAnnListView
from wfdb_helper import BIDMC_DIR, MITDB_DIR
from dialog import (
    open_export_ann_dialog_for_data,
    open_export_dialog_for_data,
    open_import_ann_dialog_for_data,
    open_import_wfdb_ann_dialog_for_data,
    schedule_ui_defer,
    show_dialog,
    show_jump_dialog,
    show_open_ecgdatakit_dialog,
    show_open_txt_dialog,
    show_open_wfdb_dialog,
    tick_dialog_jobs,
)
from dialog_clean import (
    begin_clean_compute_job,
    open_clean_user_guide_in_browser,
    show_clean_params_dialog,
)
from dialog_ibi import show_ibi_clean_dialog
from hrvas_helper import (
    IbiCleanParams,
    clean_ibi,
    hrvas_unavailable_reason,
    ibi_from_edit_items,
    is_hrvas_available,
)
from dialog_theme import COLOR_PLETH, MonitorThemeColors, show_monitor_theme_dialog
from dialog_system_config import show_system_config_dialog
from ecg_clean import (
    OVERVIEW_CLEAN,
    OVERVIEW_RAW,
    PRESET_MONITORING,
    PRESET_NK_NEUROKIT,
    PRESET_OFF,
    PRESET_PPG_OFF,
    PRESET_RSP_OFF,
    CleanParams,
    CleanSession,
    is_separator_label,
    list_ecg_preset_labels,
    list_ppg_preset_labels,
    list_resp_preset_labels,
    preset_id_from_label,
    preset_label_from_id,
)

from ecg_helper import BASIC_COLORS, COLOR_BACKGROUD, COLOR_ECG, COLOR_ECG_TAG, COLOR_EDIT_SELECTED, COLOR_EVENT, COLOR_GRID, COLOR_HR, COLOR_PACE, COLOR_PULSE, COLOR_RESP, COLOR_SPO2, COLOR_STAND1MV, DEFAULT_ANNOTATION_HEIGHT_MM, DEFAULT_EDIT_ANN_HEIGHT_MM, DEFAULT_GAIN, DEFAULT_LEAD_HIGH_MM, DEFAULT_SPEED, DEFAULT_TIMELINE_HEIGHT_MM, DEFAULT_TIMELINE_TICK_HEIGHT_MM, DEFAULT_WINDOW_HEIGHT, DEFAULT_WINDOW_WIDTH, STAND1MV_X, STAND1MV_Y, TotalCounter, format_timeline_tick, format_timeline_time, get_dpi, hit_annotation_index, is_right_mouse_app_data, item_contains_mouse, mm_to_pixels, pixels_to_mm, plot_mouse_xy, seconds_to_hms_str, seconds_to_hmss_str
from mouse_follow import MouseFollowHorizontal
from screen_config_setting import ScreenConfigSettingApp, load_screen_dpi_from_file
from i18n import tr




ECG_PLOT_WAVE_LEAD_NAME = ["I","II","III","aVR","aVL","aVF","V1","V2","V3","V4","V5","V6"]

def _beat_ann_color(symbol: str) -> tuple[int, int, int, int]:
    s = (symbol or "").upper()
    if s == "N":
        return (0, 0, 0, 0)
    if s in ("V", "E"):
        return COLOR_HR
    if s == "F":
        return BASIC_COLORS["紫色"]
    if s in ("A", "S", "J"):
        return COLOR_EVENT
    if symbol == "f" or s == "/":
        return COLOR_PACE
    return COLOR_ECG_TAG


def _wave_ann_color(label: str) -> tuple[int, int, int, int]:
    """界点颜色：P 蓝，T/U 绿，QRS 参考点黑，第一遍的 | 灰。"""
    body = (label or "").strip()
    if body and body[-1].isdigit():
        body = body[:-1]
    if body[:1] in ("(", ")"):
        kind = body[1:]
    else:
        kind = body
    if kind == "p":
        return (30, 90, 180, 255)
    if kind in ("t", "u"):
        return (20, 130, 60, 255)
    if kind == "|":
        return (120, 120, 120, 255)
    if kind:
        return (20, 20, 20, 255)
    return COLOR_ECG_TAG


class EcgPlotConfig:
    _dpi_x: int
    _dpi_y: int
    _dpi: int
    _gain: int #单位 mm/mV 5,10,20
    _speed: float #mm/s 12.5,20,50
    _width: int
    _height: int
    _background_color: tuple[int, int, int, int]
    _grid_color: tuple[int, int, int, int]
    _ecg_tag_color: tuple[int, int, int, int]
    _ecg_tag_size: int
    _ecg_wave_color: tuple[int, int, int, int]
    _ecg_wave_thickness: float
    _stand_line_color: tuple[int, int, int, int]
    _stand_line_thickness: int
    _visible: bool
    _ecg_wave_show_tag: bool
    _ecg_wave_show_grid: bool
    _ecg_wave_show_stand_line: bool
    _grid_thickness: int
    _lead_high_mm: int
    _annotation_height_mm: int
    _annotation_channel_font_size: int
    _lead_tag_offset_mv: float
    def __init__(self):
        try:
            from system_config import get_screen_active_index

            idx = get_screen_active_index()
            dpi_x, dpi_y = load_screen_dpi_from_file(config_index=idx)
        except Exception:
            try:
                dpi_x, dpi_y = load_screen_dpi_from_file()
            except Exception:
                dpi = get_dpi()
                dpi_x = dpi_y = dpi
        self._dpi_x = int(dpi_x)
        self._dpi_y = int(dpi_y)
        self._dpi = int((self._dpi_x + self._dpi_y) / 2)
        self._gain = DEFAULT_GAIN
        self._speed = DEFAULT_SPEED
        self._width = DEFAULT_WINDOW_WIDTH
        self._height = DEFAULT_WINDOW_HEIGHT

        self._background_color = COLOR_BACKGROUD
        self._grid_color = COLOR_GRID
        self._grid_thickness = 1
        self._visible = True
        self._ecg_wave_show_tag = True
        self._ecg_wave_show_grid = True
        self._ecg_wave_show_stand_line = True
        self._ecg_tag_color = COLOR_ECG_TAG
        self._ecg_tag_size = 10
        self._ecg_wave_color = COLOR_ECG
        self._ecg_wave_thickness = 1.5
        self._stand_line_color = COLOR_STAND1MV
        self._stand_line_thickness = 1
        self._lead_high_mm = DEFAULT_LEAD_HIGH_MM
        self._annotation_height_mm = DEFAULT_ANNOTATION_HEIGHT_MM
        self._annotation_channel_font_size = mm_to_pixels(DEFAULT_ANNOTATION_HEIGHT_MM, self._dpi)
        self._lead_tag_offset_mv = 1.3
    def get_lead_tag_offset_mv(self) -> float:
        return self._lead_tag_offset_mv
    def get_lead_high_mm(self) -> int:
        return self._lead_high_mm
    def get_dpi_x(self) -> int:
        return self._dpi_x
    def get_dpi_y(self) -> int:
        return self._dpi_y
    def get_dpi(self) -> int:
        return self._dpi
    def get_gain(self) -> float:
        return self._gain
    def get_speed(self) -> float:
        return self._speed
    def get_width(self) -> int:
        return self._width
    def get_height(self) -> int:
        return self._height
    def get_background_color(self) -> tuple[int, int, int, int]:
        return self._background_color
    def get_grid_color(self) -> tuple[int, int, int, int]:
        return self._grid_color
    def get_grid_thickness(self) -> int:
        return self._grid_thickness
    def get_visible(self) -> bool:
        return self._visible
    def get_ecg_wave_show_tag(self) -> bool:
        return self._ecg_wave_show_tag
    def get_ecg_wave_show_grid(self) -> bool:
        return self._ecg_wave_show_grid
    def get_ecg_wave_show_stand_line(self) -> bool:
        return self._ecg_wave_show_stand_line
    def get_ecg_tag_color(self) -> tuple[int, int, int, int]:
        return self._ecg_tag_color
    def get_ecg_tag_size(self) -> int:
        return self._ecg_tag_size
    def get_ecg_wave_color(self) -> tuple[int, int, int, int]:
        return self._ecg_wave_color
    def get_ecg_wave_thickness(self) -> float:
        return self._ecg_wave_thickness
    def get_annotation_height_mm(self) -> int:
        return self._annotation_height_mm
    def get_stand_line_color(self) -> tuple[int, int, int, int]:
        return self._stand_line_color
    def get_stand_line_thickness(self) -> int:
        return self._stand_line_thickness
    def set_dpi_xy(self, dpi_x: int, dpi_y: int) -> None:
        self._dpi_x = max(1, int(dpi_x))
        self._dpi_y = max(1, int(dpi_y))
        self._dpi = self._dpi_x
        self._annotation_channel_font_size = mm_to_pixels(self._annotation_height_mm, self._dpi)

#标记通道，标记位置，显示形式（文字、颜色、粗细），ann名称，显示/隐藏，标记刻度线/填充高度线
class EcgPlotAnnotationChannel:
    """当前窗口内的心拍/节律文字标记（复用固定数量 plot_annotation）。"""

    def __init__(self):
        self.name = ""
        self.kind = "BEAT"
        self.time_start_ms = 0
        self.time_end_ms = 0
        self.color = (0, 0, 0, 255)
        self.thickness = 1
        self.visible = True
        self.ecg_plot_tag = ""
        self.ecg_plot_y_axis_tag = ""
        self.pool_size = 80
        self.tags: list[str] = []
        self.line_tag = ""

    def _item_tag(self, index: int) -> str:
        return f"{self.ecg_plot_tag}_{self.name}_ann_{index}"

    def get_line_tag(self) -> str:
        return f"{self.ecg_plot_tag}_{self.name}_ann_line"

    def reg_dpg_item(self):
        self.unreg_dpg_item()
        self.tags = []
        for i in range(self.pool_size):
            tag = self._item_tag(i)
            dpg.add_plot_annotation(
                label="",
                tag=tag,
                default_value=(0.0, 0.0),
                color=(0, 0, 0, 0),
                show=False,
                parent=self.ecg_plot_tag,
            )
            self.tags.append(tag)
        if self.kind == "RHYTHM" and self.ecg_plot_y_axis_tag:
            self.line_tag = self.get_line_tag()
            if not dpg.does_item_exist(self.line_tag):
                dpg.add_line_series(
                    [],
                    [],
                    tag=self.line_tag,
                    parent=self.ecg_plot_y_axis_tag,
                    show=True,
                )

    def unreg_dpg_item(self):
        for tag in self.tags:
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)
        self.tags = []
        line_tag = self.line_tag or self.get_line_tag()
        if line_tag and dpg.does_item_exist(line_tag):
            dpg.delete_item(line_tag)
        self.line_tag = ""

    def update(
        self,
        items: list[tuple[float, float, str, tuple[int, int, int, int]]],
        line_x: list[float] | None = None,
        line_y: list[float] | None = None,
    ):
        n = len(items)
        for i, tag in enumerate(self.tags):
            if not dpg.does_item_exist(tag):
                continue
            if i < n:
                x, y, label, color = items[i]
                dpg.configure_item(
                    tag,
                    label=label,
                    default_value=(x, y),
                    color=color,
                    show=True,
                )
            else:
                dpg.configure_item(tag, show=False)
        if self.kind == "RHYTHM":
            line_tag = self.line_tag or self.get_line_tag()
            if dpg.does_item_exist(line_tag):
                if line_x and line_y:
                    dpg.set_value(line_tag, [line_x, line_y])
                else:
                    dpg.set_value(line_tag, [[], []])

class EcgBuffer:
    def __init__(self):
        self.name = ""
        self.data_name = ""
        self.sample_rate = 500 #hz
        self.ecg_wave_data:list[float] = []
        self.ecg_wave_start_time_ms = 0
        self.ecg_wave_end_time_ms = 0

class EcgPlotDisplayOption:
    def __init__(self):
        self.name = ""
        self.visible = True
    def get_name(self) -> str:
        return self.name
    def get_visible(self) -> bool:
        return self.visible
    def set_name(self, name: str):
        self.name = name
    def set_visible(self, visible: bool):
        self.visible = visible

class EcgPlotWaveChannel:
        # 添加导联名称
        # 添加标准高线
        # 添加心电图
    speed: float
    gain: float
    dpi_x: int
    dpi_y: int
    wave_color: tuple[int, int, int, int]
    wave_thickness: float
    visible: bool
    tag_color: tuple[int, int, int, int]
    # tag_size: int
    stand_line_color: tuple[int, int, int, int]
    stand_line_thickness: float
    show_name: bool
    show_wave: bool
    show_stand_line: bool
    x_axis_data: list[float]
    y_axis_data: list[float]
    baseline_mv: float
    start_time_ms: int
    end_time_ms: int
    width: int
    height: int
    width_mm: float
    height_mm: float
    baseline_y_mv: float
    ecg_plot_tag: str
    ecg_wave_tag: str
    ecg_wave_stand_line_tag: str
    ecg_wave_name_tag: str
    tag: str
    lead_tag_offset_mv: float
    wave_color_theme_name: str
    theme: EcgPlotChannelTheme|None
    def __init__(self):
        self.name = ""
        self.data_name = "" #from datasource
        self.sample_rate = 500 #hz
        self.speed = 0 #mm/s
        self.gain = 0 #mm/mV
        self.dpi_x = 0 #x轴dpi
        self.dpi_y = 0 #y轴dpi
        self.wave_color = COLOR_ECG
        self.wave_thickness = 1
        self.stand_line_color = COLOR_STAND1MV
        self.stand_line_thickness = 1
        self.visible = True #显示/隐藏 通道
        self.tag_color = (0, 0, 255, 0)    #Alpha=0 无填充背景，则按照dpg.mvPlotCol_InlayText设置的值显示
        # self.tag_size = 10
        self.show_name = True #显示/隐藏 标记 导联名称
        self.show_wave = True #显示/隐藏 波形
        self.show_stand_line = True #显示/隐藏 标准线
        self.x_axis_data = [] #x轴数据
        self.y_axis_data = [] #y轴数据
        self.baseline_mv = 0 #标准线y轴位置
        self.start_time_ms = 0 #开始时间
        self.end_time_ms = 0 #结束时间
        self.width = 0  #单位像素
        self.height = 0  #单位像素
        self.width_mm = 0  #单位毫米
        self.height_mm = 0  #单位毫米
        self.baseline_y_mv = 0 #标准线y轴位置

        self.ecg_plot_tag = ""
        self.ecg_plot_y_axis_tag = ""
        self.lead_tag_offset_mv = 0
        self.wave_color_theme_name = "ECG_theme"
        self.theme = None
    def get_wave_color_theme_name(self) -> str:
        return self.wave_color_theme_name
    def set_wave_color_theme_name(self, wave_color_theme_name: str):
        self.wave_color_theme_name = wave_color_theme_name
    def get_lead_tag_offset_mv(self) -> float:
        return self.lead_tag_offset_mv
    def set_lead_tag_offset_mv(self, lead_tag_offset_mv: float):
        self.lead_tag_offset_mv = lead_tag_offset_mv
    def get_ecg_plot_y_axis_tag(self) -> str:
        return self.ecg_plot_y_axis_tag
    def set_ecg_plot_y_axis_tag(self, ecg_plot_y_axis_tag: str):
        self.ecg_plot_y_axis_tag = ecg_plot_y_axis_tag
    def get_ecg_plot_tag(self) -> str:
        return self.ecg_plot_tag
    def set_ecg_plot_tag(self, ecg_plot_tag: str):
        self.ecg_plot_tag = ecg_plot_tag
    def get_baseline_y_mv(self) -> float:
        return self.baseline_y_mv
    def get_ecg_wave_tag(self) -> str:
        return f"{self.ecg_plot_tag}_{self.name}_wave_channel"
    def get_ecg_wave_stand_line_tag(self) -> str:
        return f"{self.ecg_plot_tag}_{self.name}_wave_channel_stand_line"
    def get_ecg_wave_name_tag(self) -> str:
        return f"{self.ecg_plot_tag}_{self.name}_wave_channel_name"
    def get_tag(self) -> str:
        return f"{self.name}_wave_channel"
    def set_data_name(self, name: str, sample_rate: int):
        self.name = name
        self.sample_rate = sample_rate
    def check_changed(self,gain: float,speed: float,dpi_x: int,dpi_y: int, baseline_mv: float,start_time_ms: int,end_time_ms: int):
        if self.gain != gain:
            return True
        if self.speed != speed:
            return True
        if self.dpi_x != dpi_x:
            return True
        if self.dpi_y != dpi_y:
            return True
        if self.baseline_mv != baseline_mv:
            return True
        if self.start_time_ms != start_time_ms:
            return True
        if self.end_time_ms != end_time_ms:
            return True
        return False
    def set_data_wave(self, data_x: list[float],data_y: list[float], baseline_mv: float,start_time_ms: int,end_time_ms: int):
        self.x_axis_data = data_x
        self.y_axis_data = data_y
        self.baseline_mv = baseline_mv
        self.start_time_ms = start_time_ms
        self.end_time_ms = end_time_ms
    def set_width_height_mm(self, seconds: float, height_mm: float):
        self.width_mm = seconds * self.speed
        self.height_mm = height_mm
        self.width = mm_to_pixels(self.width_mm, self.dpi_x)
        self.height = mm_to_pixels(self.height_mm, self.dpi_y)
    def set_baseline_y_mv(self, baseline_y_mv: float):
        self.baseline_y_mv = baseline_y_mv
    def update_params(self,speed: float, gain: float, dpi_x: int, dpi_y: int):
        self.speed = speed
        self.gain = gain
        self.dpi_x = dpi_x
        self.dpi_y = dpi_y
    def _ensure_dpg_items(self) -> bool:
        """确保 series/annotation 仍在；换数据重建期可能已被删或 alias 失效。"""
        wave_tag = self.get_ecg_wave_tag()
        if wave_tag and dpg.does_item_exist(wave_tag):
            try:
                dpg.is_item_shown(wave_tag)
                return True
            except Exception:
                pass
        if not self.visible:
            return False
        self.reg_dpg_item()
        wave_tag = self.get_ecg_wave_tag()
        if not wave_tag or not dpg.does_item_exist(wave_tag):
            return False
        try:
            dpg.is_item_shown(wave_tag)
            return True
        except Exception:
            return False

    def update(self):
        if not self._ensure_dpg_items():
            return
        wave_tag = self.get_ecg_wave_tag()
        stand_tag = self.get_ecg_wave_stand_line_tag()
        name_tag = self.get_ecg_wave_name_tag()
        if self.visible is not True:
            try:
                if dpg.does_item_exist(wave_tag):
                    dpg.hide_item(wave_tag)
                if stand_tag and dpg.does_item_exist(stand_tag):
                    dpg.hide_item(stand_tag)
                if name_tag and dpg.does_item_exist(name_tag):
                    dpg.hide_item(name_tag)
            except Exception:
                pass
            return
        # 避免每帧 show_item（拖动时很贵）
        try:
            shown = dpg.is_item_shown(wave_tag)
        except Exception:
            return
        if not shown:
            try:
                dpg.show_item(wave_tag)
                if stand_tag and dpg.does_item_exist(stand_tag):
                    dpg.show_item(stand_tag)
                if name_tag and dpg.does_item_exist(name_tag):
                    dpg.show_item(name_tag)
            except Exception:
                return

        #标高线
        stand1mv_x = self._update_plot_stand1mv_x(STAND1MV_X, 25)
        stand1mv_y = STAND1MV_Y

        try:
            if stand_tag and dpg.does_item_exist(stand_tag):
                dpg.set_value(
                    stand_tag,
                    [stand1mv_x, self.set_offset_mv(self.baseline_y_mv, stand1mv_y)])

            #通道名称
            tag_position = self.mm2second(self.second2mm(0.3, 25), self.speed)
            if name_tag and dpg.does_item_exist(name_tag):
                dpg.set_value(
                    name_tag,
                    (tag_position, self.baseline_y_mv + self.lead_tag_offset_mv))
            #波形
            dpg.set_value(wave_tag, [self.x_axis_data, self.y_axis_data])
        except Exception:
            return

    def unreg_dpg_item(self):
        theme = getattr(self, "theme", None)
        if theme is not None:
            try:
                theme.delete_obj()
            except Exception:
                pass
            self.theme = None
        for tag in (
            self.get_ecg_wave_tag(),
            self.get_ecg_wave_stand_line_tag(),
            self.get_ecg_wave_name_tag(),
        ):
            if tag and dpg.does_item_exist(tag):
                try:
                    dpg.delete_item(tag)
                except Exception:
                    pass

    def reg_dpg_item(self):
        self.unreg_dpg_item()
        y_axis = self.get_ecg_plot_y_axis_tag()
        plot_tag = self.get_ecg_plot_tag()
        if not y_axis or not dpg.does_item_exist(y_axis):
            return
        if not plot_tag or not dpg.does_item_exist(plot_tag):
            return
        dpg.add_line_series(
            STAND1MV_X,
            self.set_offset_mv(self.baseline_mv, STAND1MV_Y),
            label=f"1mv_{self.name}",
            tag=self.get_ecg_wave_stand_line_tag(),
            parent=y_axis,
            show=self.show_stand_line)
        dpg.add_line_series(
            [], [],
            label=f"{self.name}",
            tag=self.get_ecg_wave_tag(),
            parent=y_axis,
            show=self.show_wave)
        dpg.add_plot_annotation(
            label=f"{self.name}",
            tag=self.get_ecg_wave_name_tag(),
            # color=self.tag_color,
            color = (0, 0, 255, 0),
            default_value=(0.3, self.baseline_mv),
            show=self.show_name,
            parent=plot_tag)
        theme_obj = EcgPlotChannelTheme(self.name, self.get_ecg_wave_name_tag(), self.get_ecg_wave_tag(), self.get_ecg_wave_stand_line_tag())

        theme_obj.set_theme_name_color_value(self.tag_color)
        theme_obj.set_theme_wave_color_value(self.wave_color)
        theme_obj.set_theme_stand_line_color_value(self.stand_line_color)
        theme_obj.set_theme_wave_thickness(self.wave_thickness)
        theme_obj.set_theme_stand_line_thickness(self.stand_line_thickness)
        theme_obj.bind_theme_all()
        self.theme = theme_obj
    def set_offset_mv(self, offset_mv: float, values: list[float]):
        output = []
        for i in range(len(values)):
            value = offset_mv + values[i]
            output.append(value)
        return output

    def second2mm(self, second: float, speed: float):
        return second * speed

    def mm2second(self, mm: float, speed: float):
        return mm / speed

    def _update_plot_stand1mv_x(self, second_line: list[float], speed: float):
        defvalues_mm = [self.second2mm(s, speed) for s in second_line]
        return [self.mm2second(mm, self.speed) for mm in defvalues_mm]

#帮助计算渲染所需数据，如网格坐标，标记位置，刻度线数据，时间标签位置，波形位置等
class EcgPlotRender:
    _dpi: float
    _gain: float
    _speed: float
    _width: int
    _height: int
    
    def __init__(self):
        self._data = None
        self._dpi = 0
        self._gain = 0
        self._speed = 0
        self._width = 0
        self._height = 0
        pass

    def set_config(self, config: EcgPlotConfig):
        self._dpi = config.get_dpi()
        self._gain = config.get_gain()
        self._speed = config.get_speed()
        self._width = config.get_width()
        self._height = config.get_height()
        self._background_color = config.get_background_color()
        self._grid_color = config.get_grid_color()
        self._grid_thickness = config.get_grid_thickness()
    def set_data(self, data: DataSource|None):
        self._data = data
    def get_data(self) -> DataSource|None:
        return self._data
    def get_wave_list(self) -> list[DataWaveList]:
        if self._data is not None:
            return self._data.get_data_wave_list()
        return []
    def get_annotation_list(self) -> list[DataAnnotationList]:
        if self._data is not None:
            return self._data.get_data_annotation_list()
        return []
    def get_wave_data_x(self, start_ms: int, end_ms: int, sample_rate: int) -> list[float]:
        start_seconds = start_ms / 1000
        end_seconds = end_ms / 1000
        return self.get_wave_data_x_seconds(start_seconds, end_seconds, sample_rate)
    def get_wave_data_x_seconds(self, start_seconds: float, end_seconds: float, sample_rate: int) -> list[float]:
        import numpy
        space_x_seconds:float = float(1.0 / sample_rate)
        
        array = numpy.arange(start_seconds, end_seconds, space_x_seconds)
        # return array.round(4).tolist()
        return array.tolist()

class EcgPlotChannelTheme:
    #需要管理channel相关的theme参数，如颜色，粗细，样式等
    #三个item：1、通道名称 2、通道波形 3、通道标高线
    _theme_key: str
    _theme_name_obj: Any
    _theme_wave_obj: Any
    _theme_stand_line_obj: Any
    _theme_name_color_obj: Any
    _theme_name_color_value: tuple[int, int, int, int]
    _theme_wave_color_obj: Any
    _theme_wave_color_value: tuple[int, int, int, int]
    _theme_wave_thickness: float
    _theme_stand_line_color_obj: Any
    _theme_stand_line_color_value: tuple[int, int, int, int]
    _theme_stand_line_thickness: float

    @staticmethod
    def _make_theme_color_style(
        component_type: int,
        color_target: int,
        color_value: tuple[int, int, int, int],
        *,
        thickness: float | None = None,
    ) -> tuple[Any, Any, Any]:
        """显式 parent，避免在对话框回调等场景下 container 栈错乱。"""
        theme_obj = dpg.add_theme()
        comp = dpg.add_theme_component(component_type, parent=theme_obj)
        color_obj = dpg.add_theme_color(
            color_target,
            color_value,
            category=dpg.mvThemeCat_Plots,
            parent=comp,
        )
        thickness_obj = None
        if thickness is not None:
            thickness_obj = dpg.add_theme_style(
                dpg.mvPlotStyleVar_LineWeight,
                thickness,
                category=dpg.mvThemeCat_Plots,
                parent=comp,
            )
        return theme_obj, color_obj, thickness_obj

    def __init__(self, theme_key: str,name_tag: str,wave_tag: str,stand_line_tag: str):
        self._theme_key = theme_key
        self._name_tag = name_tag
        self._wave_tag = wave_tag
        self._stand_line_tag = stand_line_tag

        self._theme_name_obj = None
        self._theme_wave_obj = None
        self._theme_stand_line_obj = None

        self._theme_name_color_obj = None
        self._theme_wave_color_obj = None
        self._theme_stand_line_color_obj = None
        self._theme_name_color_value = COLOR_ECG_TAG
        self._theme_wave_color_value = COLOR_ECG
        self._theme_stand_line_color_value = COLOR_STAND1MV
        self._theme_wave_thickness = 1
        self._theme_stand_line_thickness = 1
        self._theme_name_font_size = 16
        self._theme_wave_thickness_obj = None
        self._theme_stand_line_thickness_obj = None

        ann_type = getattr(dpg, "mvAnnotation", None) or getattr(
            dpg, "mvPlotAnnotation", dpg.mvAll
        )
        (
            self._theme_name_obj,
            self._theme_name_color_obj,
            _,
        ) = self._make_theme_color_style(
            ann_type,
            dpg.mvPlotCol_InlayText,
            self._theme_name_color_value,
        )
        (
            self._theme_wave_obj,
            self._theme_wave_color_obj,
            self._theme_wave_thickness_obj,
        ) = self._make_theme_color_style(
            dpg.mvLineSeries,
            dpg.mvPlotCol_Line,
            self._theme_wave_color_value,
            thickness=self._theme_wave_thickness,
        )
        (
            self._theme_stand_line_obj,
            self._theme_stand_line_color_obj,
            self._theme_stand_line_thickness_obj,
        ) = self._make_theme_color_style(
            dpg.mvLineSeries,
            dpg.mvPlotCol_Line,
            self._theme_stand_line_color_value,
            thickness=self._theme_stand_line_thickness,
        )
    def get_theme_key(self) -> str:
        return self._theme_key

    def set_theme_name_color_value(self, color_value: tuple[int, int, int, int]):
        self._theme_name_color_value = color_value
        if self._theme_name_color_obj is not None:
            dpg.set_value(self._theme_name_color_obj, color_value)
    def set_theme_wave_color_value(self, color_value: tuple[int, int, int, int]):
        self._theme_wave_color_value = color_value
        if self._theme_wave_color_obj is not None:
            dpg.set_value(self._theme_wave_color_obj, color_value)
    def set_theme_stand_line_color_value(self, color_value: tuple[int, int, int, int]): 
        self._theme_stand_line_color_value = color_value
        if self._theme_stand_line_color_obj is not None:
            dpg.set_value(self._theme_stand_line_color_obj, color_value)
    def set_theme_wave_thickness(self, thickness: float):
        self._theme_wave_thickness = thickness
        if self._theme_wave_thickness_obj is not None:
            dpg.set_value(self._theme_wave_thickness_obj, [thickness])

    def set_theme_stand_line_thickness(self, thickness: float):
        self._theme_stand_line_thickness = thickness
        if self._theme_stand_line_thickness_obj is not None:
            dpg.set_value(self._theme_stand_line_thickness_obj, [thickness])
    def bind_theme_all(self):
        if self._name_tag and dpg.does_item_exist(self._name_tag):
            dpg.bind_item_theme(self._name_tag, self._theme_name_obj)
        if self._wave_tag and dpg.does_item_exist(self._wave_tag):
            dpg.bind_item_theme(self._wave_tag, self._theme_wave_obj)
        if self._stand_line_tag and dpg.does_item_exist(self._stand_line_tag):
            dpg.bind_item_theme(self._stand_line_tag, self._theme_stand_line_obj)
    def _unbind_theme_all(self):
        try:
            if self._name_tag and dpg.does_item_exist(self._name_tag):
                dpg.bind_item_theme(self._name_tag, 0)
            if self._wave_tag and dpg.does_item_exist(self._wave_tag):
                dpg.bind_item_theme(self._wave_tag, 0)
            if self._stand_line_tag and dpg.does_item_exist(self._stand_line_tag):
                dpg.bind_item_theme(self._stand_line_tag, 0)
        except Exception:
            pass
    def delete_obj(self):
        self._unbind_theme_all()
        for obj in (
            self._theme_name_obj,
            self._theme_wave_obj,
            self._theme_stand_line_obj,
        ):
            if obj is not None and dpg.does_item_exist(obj):
                try:
                    dpg.delete_item(obj)
                except Exception:
                    pass
        self._theme_name_obj = None
        self._theme_wave_obj = None
        self._theme_stand_line_obj = None
        self._theme_name_color_obj = None
        self._theme_wave_color_obj = None
        self._theme_stand_line_color_obj = None
        self._theme_wave_thickness_obj = None
        self._theme_stand_line_thickness_obj = None
class EcgPlotColorTheme:
    _theme_key: str
    _theme_obj: Any
    _theme_color_obj: Any
    _theme_color_value: tuple[int, int, int, int]
    def __init__(self, theme_key: str,color_value: tuple[int, int, int, int] =(0, 0, 0, 255)):
        self._theme_key = theme_key
        self._theme_obj = None
        self._theme_color_obj = None
        self._theme_color_value = color_value
        with dpg.theme() as theme_obj:
            with dpg.theme_component(dpg.mvLineSeries):
                color_obj = dpg.add_theme_color(
                    dpg.mvPlotCol_Line, color_value,
                    category=dpg.mvThemeCat_Plots)

        self._theme_obj = theme_obj
        self._theme_color_obj = color_obj
        self._theme_color_value = color_value
    def get_theme_key(self) -> str:
        return self._theme_key
    def get_theme_obj(self) -> Any:
        return self._theme_obj
    def get_theme_color_obj(self) -> Any:
        return self._theme_color_obj
    def get_theme_color_value(self) -> tuple[int, int, int, int]:
        return self._theme_color_value
    def set_theme_color_value(self, color_value: tuple[int, int, int, int]):
        self._theme_color_value = color_value
        dpg.set_value(self.get_theme_color_obj(), color_value)
        # dpg.configure_item(self.get_theme_color_obj(), default_value=color_value)
    def delete_obj(self):
        obj = dpg.get_item_theme(self.get_theme_obj())
        if obj is not None:
            dpg.delete_item(obj)


class EcgPlot:
    KEY_PLOT_BG_THEME = "plot_bg_theme"


    _config: EcgPlotConfig

    _render: EcgPlotRender
    _wave_channel_list: list[EcgPlotWaveChannel]
    _display_option_channel_list: list[EcgPlotDisplayOption]
    _annotation_channel_list: list[EcgPlotAnnotationChannel]
    _start_ms: int  #数据源的开始时间 单位毫秒
    _end_ms: int  #数据源的结束时间 单位毫秒
    _plot_seconds: float  #plot 窗口显示的时长
    _offset_ms: int  #plot 窗口左侧的偏移量 单位毫秒
    _create_ok: bool
    _plot_tag: str
    _datasource_changed: bool
    _width: int
    _height: int
    _dpi_x: int
    _dpi_y: int
    _speed: float
    _gain: float
    _plot_axis_mark_size: int
    _timeline_tag_list: list[str]
    _timeline_tick_tag: str
    _timeline_tick_theme: Any
    _lead_high_mm: int
    _grid_show: bool
    _lead_tag_offset_mv: float
    _theme_wave_color_dict: dict[str, Any]  #channel_name:theme_color_tag
    
    _speed_changed: bool
    _gain_changed: bool
    _ecg_wave_thickness: float
    _stand_line_thickness: float
    _play_direction: int
    def __init__(self, plot_tag: str):
        self._config = EcgPlotConfig()
        self._render = EcgPlotRender()
        self._play_direction = 0
        self._wave_channel_list = []
        self._display_option_channel_list = []
        self._annotation_channel_list = []
        self._edit_name_tag = ""
        self._edit_select_line_tag = ""
        self._edit_click_handler = ""
        self._edit_mode = False
        self._selected_edit_index: int | None = None
        self._on_edit_selected = None
        self._on_original_selected = None
        self._on_channels_changed = None
        self._ann_hit_last_ms = 0.0
        self._create_ok = False
        self._clean_session = CleanSession()
        self._clean_session.set_on_changed(self._on_clean_session_changed)
        self._plot_tag = plot_tag
        self._datasource_changed = False
        self._width = 0
        self._height = 0
        self._dpi_x = self._config.get_dpi_x()
        self._dpi_y = self._config.get_dpi_y()
        self._speed = self._config.get_speed()
        self._gain = self._config.get_gain()
        self._stand_line_color = self._config.get_stand_line_color()
        self._stand_line_thickness = self._config.get_stand_line_thickness()
        self._ecg_wave_color = self._config.get_ecg_wave_color()
        self._ecg_wave_thickness = self._config.get_ecg_wave_thickness()
        self._ecg_tag_color = self._config.get_ecg_tag_color()
        self._ecg_tag_size = self._config.get_ecg_tag_size()
        self._theme_stand_line_thickness = self._stand_line_thickness
        self._lead_high_mm = self._config.get_lead_high_mm()
        self._lead_tag_offset_mv = self._config.get_lead_tag_offset_mv()
        self._plot_axis_mark_size = 16
        self._plot_axis_mark_size = 0

        self._timeline_tag_list = []
        self._timeline_tick_tag = ""
        self._timeline_tick_theme = None
        self._start_ms = 0
        self._end_ms = 0
        self._plot_seconds = 0
        self._offset_ms = 0
        self._theme_wave_color_dict = {}
        self._grid_show = True
        self._speed_changed = False
        self._gain_changed = False
        self._dpi_changed = False
        self._mouse_follow: MouseFollowHorizontal | None = None
        self._drag_fast_resample = False
        self._last_plot_height_px = -1
        # 拖动刷新目标帧率（与播放观感对齐；可 set_drag_refresh_fps 修改）
        self._drag_refresh_fps = 15.0
        self._drag_waves_dirty = False
        self._last_drag_refresh_ms = 0.0
        # 布局宿主扩展：固定窗长 / 标记显隐 / 视口回调
        self._fixed_window_seconds: float | None = None
        self._show_original_annotations = True
        self._show_edit_annotations = True
        self._on_viewport_changed = None
        # RESP, PLETH, ECG, HR, PULSE, RESP, SpO2,
        
        pass
    def get_play_direction(self) -> int:
        return self._play_direction
    def set_play_direction(self, play_direction: int):
        self._play_direction = play_direction
    def _build_theme_color_dict(self):
        theme_wave_color_dict = {}

        theme_wave_color_dict["ECG_theme"] = EcgPlotColorTheme("ECG_theme", COLOR_ECG)
        theme_wave_color_dict["RESP_theme"] = EcgPlotColorTheme("RESP_theme", COLOR_RESP)
        theme_wave_color_dict["PLETH_theme"] = EcgPlotColorTheme("PLETH_theme", COLOR_PLETH)
        theme_wave_color_dict["HR_theme"] = EcgPlotColorTheme("HR_theme", COLOR_HR)
        theme_wave_color_dict["PULSE_theme"] = EcgPlotColorTheme("PULSE_theme", COLOR_PULSE)
        theme_wave_color_dict["SpO2_theme"] = EcgPlotColorTheme("SpO2_theme", COLOR_SPO2)
        theme_wave_color_dict["PACE_theme"] = EcgPlotColorTheme("PACE_theme", COLOR_PACE)
        theme_wave_color_dict["EVENT_theme"] = EcgPlotColorTheme("EVENT_theme", COLOR_EVENT)
        theme_wave_color_dict["STAND1MV_theme"] = EcgPlotColorTheme("STAND1MV_theme", COLOR_STAND1MV)

        self._theme_wave_color_dict = theme_wave_color_dict
    def _destroy_theme_color_dict(self):
        theme_wave_color_dict = self._theme_wave_color_dict
        for theme_key, theme_obj in theme_wave_color_dict.items():
            theme_obj.delete_obj()
        self._theme_wave_color_dict = {}

    def get_theme_wave_color(self, theme_key: str) -> EcgPlotColorTheme|None:
        get_theme = self._theme_wave_color_dict.get(theme_key, None)
        if get_theme is not None:
            print(f"get_theme_wave_color: {theme_key}, {get_theme.get_theme_key()}")
        return get_theme
    def set_theme_wave_color(self, theme_key: str, color: tuple[int, int, int, int]):
        theme_obj = self._theme_wave_color_dict.get(theme_key, None)
        if theme_obj is not None:
            theme_obj.set_theme_color_value(color)
    def move_to_ms(self, move_to_ms: int)->tuple[bool, int, int]:
        start_ms = self._start_ms
        end_ms = self._end_ms
        if start_ms == 0 and end_ms == 0:
            return False, 0, 0
        seconds = self.get_seconds()
        window_ms = max(int(seconds * 1000), 1)
        data_ms = end_ms - start_ms
        if data_ms <= window_ms:
            # 数据填不满画布：钉在起点，波形和时间轴左对齐
            move_to_start_ms = start_ms
            move_to_end_ms = start_ms + window_ms
        else:
            move_to_start_ms = int(move_to_ms)
            if move_to_start_ms < start_ms:
                move_to_start_ms = start_ms
            if move_to_start_ms + window_ms > end_ms:
                move_to_start_ms = end_ms - window_ms
            move_to_end_ms = move_to_start_ms + window_ms
        self._offset_ms = move_to_start_ms
        return True, move_to_start_ms, move_to_end_ms

    def center_on_ms(self, time_ms: int) -> tuple[bool, int, int]:
        win_ms = max(int(self.get_seconds() * 1000), 1)
        return self.move_to_ms(int(time_ms) - win_ms // 2)

    def set_edit_mode(self, enabled: bool) -> None:
        self._edit_mode = bool(enabled)

    def is_edit_mode(self) -> bool:
        return self._edit_mode

    def set_selected_edit_index(self, index: int | None) -> None:
        self._selected_edit_index = None if index is None else int(index)

    def get_selected_edit_index(self) -> int | None:
        return self._selected_edit_index

    def set_on_edit_selected(self, callback) -> None:
        self._on_edit_selected = callback

    def set_on_original_selected(self, callback) -> None:
        self._on_original_selected = callback

    def set_on_channels_changed(self, callback) -> None:
        """波形通道列表重建后回调（用于刷新通道勾选 UI）。"""
        self._on_channels_changed = callback

    def get_clean_session(self) -> CleanSession:
        return self._clean_session

    def set_clean_session(self, session: CleanSession, *, bind_changed: bool = True) -> None:
        """注入共享 CleanSession（布局多栏共用缓存）。

        bind_changed=False 时不改写 session 的 on_changed（由宿主统一广播）。
        """
        if session is not self._clean_session:
            self._clean_session = session
        if bind_changed:
            self._clean_session.set_on_changed(self._on_clean_session_changed)

    def get_offset_ms(self) -> int:
        return int(self._offset_ms)

    def set_fixed_window_seconds(self, seconds: float | None) -> None:
        """None = 按走速/DPI 由窗宽推算秒数；>0 则强制窗口秒数（一般布局改用 DPI，少用此项）。"""
        if seconds is None or float(seconds) <= 0:
            self._fixed_window_seconds = None
        else:
            self._fixed_window_seconds = float(seconds)

    def get_fixed_window_seconds(self) -> float | None:
        return self._fixed_window_seconds

    def set_dpi_xy(self, dpi_x: int, dpi_y: int) -> None:
        """设置绘图 DPI（布局可用横向 DPI 凑目标窗时）。"""
        nx = max(1, int(dpi_x))
        ny = max(1, int(dpi_y))
        if nx == self._dpi_x and ny == self._dpi_y:
            return
        self._dpi_x = nx
        self._dpi_y = ny
        self._config.set_dpi_xy(nx, ny)
        self._dpi_changed = True
        self._last_plot_height_px = -1
        for ch in self._wave_channel_list:
            ch.start_time_ms = -1
        self.mark_drag_waves_dirty()

    def force_layout_refresh(self) -> None:
        """布局改 DPI/窗时/行高后强制重算坐标轴与波形。"""
        self._dpi_changed = True
        self._last_plot_height_px = -1
        for ch in self._wave_channel_list:
            ch.start_time_ms = -1
        self.mark_drag_waves_dirty()

    def set_annotation_visibility(
        self, *, original: bool | None = None, edit: bool | None = None
    ) -> None:
        """控制原始 BEAT/RHYTHM 与扩展 EDIT 标记是否绘制。"""
        if original is not None:
            self._show_original_annotations = bool(original)
        if edit is not None:
            self._show_edit_annotations = bool(edit)
        for ch in self._annotation_channel_list:
            if ch.kind == "EDIT":
                ch.visible = self._show_edit_annotations
            else:
                ch.visible = self._show_original_annotations
        if self._edit_name_tag and dpg.does_item_exist(self._edit_name_tag):
            if not self._show_edit_annotations:
                dpg.configure_item(self._edit_name_tag, show=False)

    def set_on_viewport_changed(self, callback) -> None:
        """拖动滚动成功后回调 (start_ms, end_ms)。"""
        self._on_viewport_changed = callback

    def _emit_viewport_changed(self, start_ms: int, end_ms: int) -> None:
        if self._on_viewport_changed is not None:
            self._on_viewport_changed(int(start_ms), int(end_ms))

    def _on_clean_session_changed(self) -> None:
        data = self.get_data()
        session = self._clean_session
        names: list[str] = [
            ch.name for ch in self._wave_channel_list if getattr(ch, "visible", True)
        ]
        if not names and data is not None:
            names = list(data.get_data_wave_name_list())

        pending = (
            session.list_pending_clean_waves(data, names)
            if data is not None and session.is_active()
            else []
        )
        if not pending:
            self._finish_clean_refresh()
            return

        # 避免切换过快叠多个任务：busy 时仍开新任务（旧结果丢弃）
        label = session.status_text()

        def _work(progress_cb) -> None:
            session.precompute_waves(pending, progress_cb=progress_cb)

        def _done() -> None:
            self._finish_clean_refresh()
            err = session.get_last_error()
            if err and session.is_active():
                show_dialog(tr("plot.004"), err)

        begin_clean_compute_job(
            on_work=_work,
            on_done=_done,
            title=tr("plot.005"),
            message=tr("plot.006").format(label),
        )

    def _finish_clean_refresh(self) -> None:
        for ch in self._wave_channel_list:
            ch.start_time_ms = -1
        self.refresh_waves(force=True)

    def get_channel_display_options(self) -> list[tuple[str, bool]]:
        return [(opt.name, bool(opt.visible)) for opt in self._display_option_channel_list]

    def set_channel_visible(self, name: str, visible: bool, *, refresh: bool = True) -> None:
        name = str(name or "")
        changed = False
        for opt in self._display_option_channel_list:
            if opt.name == name and bool(opt.visible) != bool(visible):
                opt.visible = bool(visible)
                changed = True
        for ch in self._wave_channel_list:
            if ch.name != name:
                continue
            if bool(ch.visible) != bool(visible):
                ch.visible = bool(visible)
                changed = True
            if not ch.visible:
                ch.update()
        if changed:
            for ch in self._wave_channel_list:
                if ch.visible:
                    ch.start_time_ms = -1
            self._last_plot_height_px = -1
            if refresh:
                self.refresh_waves(force=True)

    def apply_channel_visibility(self, visible_names) -> None:
        """按名称集合一次设置可见性，只刷新一次。导联名大小写/别名不敏感。"""
        from data_source import normalize_lead_key

        want = {normalize_lead_key(n) for n in (visible_names or []) if n}
        want.discard("")
        changed = False
        for opt in self._display_option_channel_list:
            vis = normalize_lead_key(opt.name) in want
            if bool(opt.visible) != vis:
                opt.visible = vis
                changed = True
        for ch in self._wave_channel_list:
            vis = normalize_lead_key(ch.name) in want
            if bool(ch.visible) != vis:
                ch.visible = vis
                changed = True
            if not ch.visible:
                ch.update()
            else:
                ch.start_time_ms = -1
        if changed:
            self._last_plot_height_px = -1
            self.refresh_waves(force=True)
        self.force_layout_refresh()

    def set_all_channels_visible(self, visible: bool) -> None:
        visible = bool(visible)
        for opt in self._display_option_channel_list:
            opt.visible = visible
        for ch in self._wave_channel_list:
            ch.visible = visible
            if not visible:
                ch.update()
            else:
                ch.start_time_ms = -1
        self._last_plot_height_px = -1
        self.refresh_waves(force=True)

    def invert_channel_visibility(self) -> None:
        for opt in self._display_option_channel_list:
            opt.visible = not bool(opt.visible)
        by_name = {opt.name: bool(opt.visible) for opt in self._display_option_channel_list}
        for ch in self._wave_channel_list:
            ch.visible = by_name.get(ch.name, ch.visible)
            if not ch.visible:
                ch.update()
            else:
                ch.start_time_ms = -1
        self._last_plot_height_px = -1
        self.refresh_waves(force=True)

    def _ann_draw_ys(self) -> tuple[float, float, float, float]:
        """beat_y, rhythm_y, edit_y, wave_top_mv"""
        from system_config import get_original_ann_offset_mm

        baseline = self._first_wave_baseline_mv()
        channel_span_mv = self._lead_high_mm / max(self.get_gain(), 0.001)
        beat_y = baseline + max(0.5, channel_span_mv * 0.28)
        wave_top_mv = self._mm_to_mv(self._wave_area_height_mm())
        rhythm_y = max(wave_top_mv - 0.35, beat_y + 0.4)
        offset_mv = self._mm_to_mv(get_original_ann_offset_mm())
        beat_y += offset_mv
        rhythm_y += offset_mv
        edit_y = self._mm_to_mv(
            self._wave_area_height_mm() + self._edit_ann_height_mm() * 0.5
        )
        return beat_y, rhythm_y, edit_y, wave_top_mv

    def _ann_zone(self, y_mv: float) -> str | None:
        wave_top = self._mm_to_mv(self._wave_area_height_mm())
        if y_mv >= wave_top - 1e-6:
            return ANN_LAYER_EXTENDED
        if y_mv >= 0:
            return ANN_LAYER_ORIGINAL
        return None

    def _collect_ann_spots(
        self, data: DataSource, layer: str
    ) -> list[tuple[float, float, int]]:
        start_ms, end_ms = self.get_render_range_ms()
        window_s = max(float(self.get_seconds()), 0.001)
        beat_y, rhythm_y, edit_y, _wave_top = self._ann_draw_ys()
        spots: list[tuple[float, float, int]] = []
        if layer == ANN_LAYER_EXTENDED:
            for i, ann in enumerate(data.get_edit_items()):
                if not ann.is_plot_visible():
                    continue
                t = ann.get_annotation_time_start_ms()
                x = (t - start_ms) / 1000.0
                if x < 0 or x > window_s:
                    continue
                spots.append((x, edit_y, i))
            return spots
        rhythm_ids = set()
        rhythm = data.get_data_by_name(ANN_CHANNEL_RHYTHM)
        if isinstance(rhythm, DataAnnotationList):
            rhythm_ids = {id(a) for a in rhythm.get_annotation_list()}
        for i, ann in enumerate(data.get_original_items()):
            if not ann.is_plot_visible():
                continue
            t = ann.get_annotation_time_start_ms()
            x = (t - start_ms) / 1000.0
            if x < 0 or x > window_s:
                continue
            y = rhythm_y if id(ann) in rhythm_ids else beat_y
            spots.append((x, y, i))
        return spots

    def _selected_edit_time_ms(self) -> int | None:
        data = self.get_data()
        if data is None or self._selected_edit_index is None:
            return None
        items = data.get_edit_items()
        idx = self._selected_edit_index
        if idx < 0 or idx >= len(items):
            return None
        return int(items[idx].get_annotation_time_start_ms())

    def _edit_band_bottom_mv(self) -> float:
        return self._mm_to_mv(self._wave_area_height_mm())

    def _plot_mouse_xy(self) -> tuple[float, float] | None:
        xy, _detail = plot_mouse_xy(
            self.get_plot_tag(),
            self.get_x_axis_tag(),
            self.get_y_axis_tag(),
            x_fallback=(0.0, max(self.get_seconds(), 0.001)),
            y_fallback=(0.0, max(self.get_total_mv(), 0.001)),
        )
        return xy

    def _plot_contains_mouse(self) -> bool:
        ok, _detail = item_contains_mouse(self.get_plot_tag())
        return ok

    def _ignore_drag_for_edit(self) -> bool:
        if not self._edit_mode:
            return False
        xy = self._plot_mouse_xy()
        if xy is None:
            return False
        return xy[1] >= self._edit_band_bottom_mv() - 0.05

    def _build_edit_click(self) -> None:
        tag = f"{self.get_plot_tag()}_ann_rclick"
        old_tags = (
            tag,
            f"{self.get_plot_tag()}_ann_dclick",
            f"{self.get_plot_tag()}_edit_click",
        )
        for item in old_tags:
            if dpg.does_item_exist(item):
                dpg.delete_item(item)
        with dpg.handler_registry(tag=tag):
            dpg.add_mouse_click_handler(callback=self._on_any_mouse_click)
        self._edit_click_handler = tag

    def _on_any_mouse_click(self, sender=None, app_data=None) -> None:
        if not is_right_mouse_app_data(app_data):
            return
        self._run_ann_hit()

    def _run_ann_hit(self) -> None:
        now = time.time() * 1000.0
        if self._ann_hit_last_ms and (now - self._ann_hit_last_ms) < 180:
            return
        in_plot, _detail = item_contains_mouse(self.get_plot_tag())
        if not in_plot:
            return
        self._ann_hit_last_ms = now
        xy, _xy_detail = plot_mouse_xy(
            self.get_plot_tag(),
            self.get_x_axis_tag(),
            self.get_y_axis_tag(),
            x_fallback=(0.0, max(self.get_seconds(), 0.001)),
            y_fallback=(0.0, max(self.get_total_mv(), 0.001)),
        )
        if xy is None:
            return
        zone = self._ann_zone(xy[1])
        data = self.get_data()
        if zone is None or data is None:
            return
        idx = hit_annotation_index(
            xy[0],
            xy[1],
            self._collect_ann_spots(data, zone),
            speed=self.get_speed(),
            gain=self.get_gain(),
        )
        if idx is None:
            return
        if zone == ANN_LAYER_EXTENDED:
            # 再右键已选中的扩展标记：取消选中
            if self._selected_edit_index == idx:
                self._selected_edit_index = None
                if self._on_edit_selected is not None:
                    self._on_edit_selected(None)
                return
            self._selected_edit_index = idx
            if self._on_edit_selected is not None:
                self._on_edit_selected(idx)
            return
        self._selected_edit_index = None
        if self._on_original_selected is not None:
            self._on_original_selected(idx)
    def _build_mouse_follow(self):
        """绑定横向拖动跟随（左键拖动滚动波形）。"""
        if self._mouse_follow is not None:
            self._mouse_follow.unbind()
        self._mouse_follow = MouseFollowHorizontal(
            self,
            button=dpg.mvMouseButton_Left,
            invert=True,
            threshold=0.0,
            should_ignore=self._ignore_drag_for_edit,
            on_scroll=self._emit_viewport_changed,
        )
        self._mouse_follow.bind()
        self._build_edit_click()

    def set_drag_refresh_fps(self, fps: float) -> None:
        """设定拖动/滑条滚动时的波形刷新上限（Hz）。"""
        self._drag_refresh_fps = max(float(fps), 1.0)

    def get_drag_refresh_fps(self) -> float:
        return self._drag_refresh_fps

    def mark_drag_waves_dirty(self) -> None:
        """拖动/滑条只改 offset 时调用；由主循环按帧率刷新。"""
        self._drag_waves_dirty = True

    def set_drag_resampling(self, dragging: bool) -> None:
        """拖动中用快速抽点；松开后强制高质量重绘。"""
        dragging = bool(dragging)
        if dragging == self._drag_fast_resample:
            return
        was = self._drag_fast_resample
        self._drag_fast_resample = dragging
        # 拖动时关抗锯齿，显著减轻 GPU/CPU；松开恢复
        # try:
        #     dpg.configure_app(
        #         anti_aliased_lines=not dragging,
        #         anti_aliased_lines_use_tex=not dragging,
        #         anti_aliased_fill=not dragging,
        #     )
        # except Exception:
        #     pass
        if was and not self._drag_fast_resample:
            self._drag_waves_dirty = False
            for ch in self._wave_channel_list:
                ch.start_time_ms = -1  # 迫使 check_changed 为 True
            self.refresh_waves(force=True)

    def refresh_waves(self, *, force: bool = False) -> None:
        """刷新波形。拖动中按 _drag_refresh_fps 节流；force 立即画。"""
        if not self._create_ok:
            return
        now_ms = time.time() * 1000.0
        if self._drag_fast_resample and not force:
            min_interval = 1000.0 / max(self._drag_refresh_fps, 1.0)
            if (now_ms - self._last_drag_refresh_ms) < min_interval:
                # 保持 dirty，等下一帧主循环再试
                self._drag_waves_dirty = True
                return
        self._drag_waves_dirty = False
        self._last_drag_refresh_ms = now_ms
        seconds = self.get_seconds()
        self._plot_seconds = seconds
        render_start_ms = int(self._offset_ms)
        render_end_ms = render_start_ms + int(seconds * 1000)
        self._update_wave_channels(render_start_ms, render_end_ms)
        self._update_annotation_channels(render_start_ms, render_end_ms)
        self._update_timeline_tags(render_start_ms, render_end_ms)

    def _destroy_mouse_follow(self):
        if self._mouse_follow is not None:
            self._mouse_follow.unbind()
            self._mouse_follow = None

    def is_drag_scrolling(self) -> bool:
        return bool(self._mouse_follow and self._mouse_follow.is_dragging)

    def _build_ui(self):
        self._build_ecg_plot()
        self._build_mouse_follow()
        self._create_ok = True
    def _update(self):
        if not self._create_ok:
            return
        if self._datasource_changed:
            prev_start = self._start_ms
            prev_end = self._end_ms
            prev_off = self._offset_ms
            self._build_channels()
            data = self._render.get_data()
            self._start_ms = 0 if data is None else data.get_data_start_time_ms()
            self._end_ms = 0 if data is None else data.get_data_end_time_ms()
            self._plot_seconds = 10
            if data is not None and prev_start == self._start_ms and prev_end == self._end_ms:
                self._offset_ms = prev_off
            else:
                self._offset_ms = self._start_ms
            self._datasource_changed = False
        width, height = dpg.get_item_rect_size(self.get_plot_tag())
        
        if width is None or height is None:
            return
        # self._dpi = get_dpi()
        need_updata_background = False
        if width != self._width or height != self._height:
            need_updata_background = True
            self._width = width
            self._height = height
        if self._gain_changed:
            need_updata_background = True
            self._gain_changed = False
        if self._speed_changed:
            need_updata_background = True
            self._speed_changed = False
        if self._dpi_changed:
            need_updata_background = True
            self._dpi_changed = False
        # 窗时随 DPI 变化：秒数变了必须重画 X 轴，否则波形看起来像没变
        seconds = self.get_seconds()
        if abs(float(seconds) - float(self._plot_seconds)) > 1e-6:
            need_updata_background = True
            self._plot_seconds = seconds
        if need_updata_background:
            self.move_to_ms(self._offset_ms)
            self._updata_background()
            self.refresh_waves(force=True)
        
        seconds = self.get_seconds()
        if seconds != self._plot_seconds:
            self._plot_seconds = seconds
        total_mv = self.get_total_mv()
        # 拖动中：仅在主循环按设定帧率重绘（handler 只打脏标记，不进 render 回调算波形）
        if self._drag_fast_resample:
            if self._drag_waves_dirty:
                self.refresh_waves()
            return
        # _offset_ms 已是窗口左侧绝对毫秒（move_to_ms / 播放均按绝对时间写）
        render_start_ms = int(self._offset_ms)
        render_end_ms = render_start_ms + int(self._plot_seconds * 1000)
        self._update_wave_channels(render_start_ms, render_end_ms)
        self._update_annotation_channels(render_start_ms, render_end_ms)
        self._update_timeline_tags(render_start_ms, render_end_ms)
    def get_render_range_ms(self) -> tuple[int, int]:
        render_start_ms = int(self._offset_ms)
        render_end_ms = render_start_ms + int(self._plot_seconds * 1000)
        return render_start_ms, render_end_ms
    def _destroy(self):
        if self._create_ok:
            self._destroy_mouse_follow()
            for ann_ch in self._annotation_channel_list:
                ann_ch.unreg_dpg_item()
            self._annotation_channel_list = []
            if self._edit_name_tag and dpg.does_item_exist(self._edit_name_tag):
                dpg.delete_item(self._edit_name_tag)
            self._edit_name_tag = ""
            if self._edit_select_line_tag and dpg.does_item_exist(self._edit_select_line_tag):
                dpg.delete_item(self._edit_select_line_tag)
            self._edit_select_line_tag = ""
            if self._edit_click_handler and dpg.does_item_exist(self._edit_click_handler):
                dpg.delete_item(self._edit_click_handler)
            self._edit_click_handler = ""
            self._clear_timeline_tags()
            dpg.delete_item(self.get_plot_tag())

            self._create_ok = False
        pass
    def is_playing(self) -> bool:
        return self._play_direction != 0
    def _update_wave_channels(self, render_start_ms: int, render_end_ms: int):
        wave_channel_list: list[EcgPlotWaveChannel] = self._wave_channel_list
        render = self._render
        data = render.get_data()
        wave_data_y = []
        wave_data_x_buffer: dict[int, list[float]] = {}
        wave_data_baseline_mv = 0
        wave_data_start_ms = render_start_ms
        wave_data_end_ms = render_end_ms
        render_ms = render_end_ms - render_start_ms
        start_ms = 0
        end_ms = start_ms + render_ms
        playing = self.is_playing()
        # print(f"EcgPlot-_update_wave_channels----speed: {self.get_speed()}")
        # print(f"EcgPlot-_update_wave_channels----gain: {self.get_gain()}")
        # print(f"EcgPlot-_update_wave_channels----dpi_x: {self.get_dpi_x()}")
        # print(f"EcgPlot-_update_wave_channels----dpi_y: {self.get_dpi_y()}")
        if wave_channel_list is not None and len(wave_channel_list) > 0:
            for wave_channel in wave_channel_list:
                wave_channel.height_mm = self._lead_high_mm

            # 时间轴叠在图底；顶部另留扩展标记行，不挤 5mm 网格。
            plot_height_mm = self._plot_area_height_mm()
            total_height_mv = self._mm_to_mv(plot_height_mm)
            offset_y_mm = plot_height_mm - self._edit_ann_height_mm()
            total_height_pixels = mm_to_pixels(plot_height_mm, self.get_dpi_y())
            if total_height_pixels != self._last_plot_height_px:
                dpg.configure_item(self.get_plot_tag(), height=total_height_pixels)
                self._last_plot_height_px = total_height_pixels
                self._height = total_height_pixels
                self._update_plot_sticks_y_axis(total_height_mv, self.get_gain())
            use_fast = playing or self._drag_fast_resample
            for wave_channel in wave_channel_list:
                if not wave_channel.visible:
                    wave_channel.update()
                    continue
                baseline_y_mm = offset_y_mm - wave_channel.height_mm / 2
                baseline_y_mv = self._mm_to_mv(baseline_y_mm)
                need_update = wave_channel.check_changed(self.get_gain(), self.get_speed(), self.get_dpi_x(), self.get_dpi_y(), baseline_y_mv, render_start_ms, render_end_ms)
                if not need_update:
                    offset_y_mm -= wave_channel.height_mm
                    continue
                wave_channel.set_baseline_y_mv(baseline_y_mv)
                wave_channel.update_params(self.get_speed(), self.get_gain(), self.get_dpi_x(), self.get_dpi_y())
                if data is not None:
                    sample_rate = wave_channel.sample_rate

                    wave_data_x = wave_data_x_buffer.get(sample_rate, None)
                    if wave_data_x is None:
                        wave_data_x = render.get_wave_data_x(start_ms, end_ms, sample_rate)
                        wave_data_x_buffer[sample_rate] = wave_data_x
                    if data.get_data_by_name(wave_channel.name) is None:
                        wave_channel.set_data_wave(
                            [], [], baseline_y_mv, render_start_ms, render_end_ms
                        )
                        wave_channel.update()
                        offset_y_mm -= wave_channel.height_mm
                        continue
                    wave_data_y = self._clean_session.get_wave(
                        data, wave_channel.name, render_start_ms, render_end_ms
                    )
                    ya = np.asarray(wave_data_y, dtype=np.float64)
                    ya = ya + baseline_y_mv
                    wave_data_y = ya
                    min_len = min(len(wave_data_x), len(wave_data_y))
                    wave_data_x = wave_data_x[:min_len]
                    wave_data_y = wave_data_y[:min_len]
                    if use_fast:
                        wave_data_x, wave_data_y = self.resample_xy_by_plot_width_fast(
                            wave_data_x, wave_data_y, self._width, 1.0)
                    else:
                        wave_data_x, wave_data_y = self.resample_xy_by_plot_width_minmax(
                            wave_data_x, wave_data_y, self._width, 2)
                    wave_channel.set_data_wave(wave_data_x, wave_data_y, baseline_y_mv, render_start_ms, render_end_ms)
                    wave_channel.update()
                else:
                    wave_channel.set_data_wave([], [], baseline_y_mv, render_start_ms, render_end_ms)
                    wave_channel.update()
                offset_y_mm -= wave_channel.height_mm
        pass
    def resample_xy_by_plot_width_minmax(
        self,
        x,
        y,
        plot_width_px: int,
        points_per_pixel: float = 2.0,
    ) -> tuple[list[float], list[float]]:
        """X 按桶边界均匀划分；每桶输出 (x,y) 为 y 极值点。"""
        n = min(len(x), len(y))
        if n == 0 or plot_width_px <= 0:
            return [], []
        n_buckets = max(int(plot_width_px), 1)
        target_max = max(int(plot_width_px * points_per_pixel), 2)
        if n <= target_max:
            return list(x[:n]), list(y[:n])
        xa = np.asarray(x[:n], dtype=np.float64)
        ya = np.asarray(y[:n], dtype=np.float64)
        x_edges = np.linspace(float(xa[0]), float(xa[-1]), n_buckets + 1)
        out_x: list[float] = []
        out_y: list[float] = []
        for b in range(n_buckets):
            x0, x1 = x_edges[b], x_edges[b + 1]
            if b < n_buckets - 1:
                mask = (xa >= x0) & (xa < x1)
            else:
                mask = (xa >= x0) & (xa <= x1)
            if not mask.any():
                continue
            idx = np.where(mask)[0]
            i_min = int(idx[np.argmin(ya[idx])])
            i_max = int(idx[np.argmax(ya[idx])])
            for i in sorted((i_min, i_max)):
                out_x.append(float(xa[i]))
                out_y.append(float(ya[i]))
        return out_x, out_y
    def resample_xy_by_plot_width_fast(
        self,
        x,
        y,
        plot_width_px: int,
        points_per_pixel: float = 2.0,
    ) -> tuple[list[float], list[float]]:
        """拖动/播放用的快速抽点：按等样本桶保留 min/max，避免单纯切片削峰。

        假定 x 近似等间隔（与 arange 生成一致）；比逐桶 mask 的 minmax 更轻，
        又比「每隔 N 点取一个」能保住 QRS 幅度。
        """
        n = min(len(x), len(y))
        if n == 0 or plot_width_px <= 0:
            return [], []
        # 每像素约 2 点（min+max）；桶数 = 像素宽
        n_buckets = max(int(plot_width_px), 1)
        target_max = max(int(plot_width_px * max(float(points_per_pixel), 1.0)), 2)
        if n <= target_max:
            return list(x[:n]), list(np.asarray(y[:n], dtype=np.float64))

        ya = np.asarray(y[:n], dtype=np.float64)
        xa = np.asarray(x[:n], dtype=np.float64)
        # 等长样本桶（O(n) 一次扫描）
        edges = np.linspace(0, n, n_buckets + 1, dtype=np.intp)
        out_x: list[float] = []
        out_y: list[float] = []
        for b in range(n_buckets):
            i0 = int(edges[b])
            i1 = int(edges[b + 1])
            if i1 <= i0:
                continue
            seg = ya[i0:i1]
            j_min = int(np.argmin(seg))
            j_max = int(np.argmax(seg))
            if j_min == j_max:
                i = i0 + j_min
                out_x.append(float(xa[i]))
                out_y.append(float(ya[i]))
                continue
            # 按时间顺序输出极值，避免折线回绕
            if j_min < j_max:
                order = (j_min, j_max)
            else:
                order = (j_max, j_min)
            for j in order:
                i = i0 + j
                out_x.append(float(xa[i]))
                out_y.append(float(ya[i]))
        return out_x, out_y
    def check_wave_data_x_buffer(self, buffer:list[float]):
        import numpy as np
        x = np.asarray(buffer)
        diff = np.diff(x)
        print(f"ecgpagedemo-check_wave_data_x_buffer----diff: {diff}")
        # if np.any(diff <= 0):
        #     return True
        if (diff <= 0).any():
            return True
        return False
    def set_gain(self, gain: float):
        self._gain = gain
        self._gain_changed = True
    def set_speed(self, speed: float):
        self._speed = speed
        self._speed_changed = True
    def set_lead_high_mm(self, lead_high_mm: int):
        if int(lead_high_mm) != int(self._lead_high_mm):
            self._last_plot_height_px = -1
        self._lead_high_mm = lead_high_mm

    def get_dpi_x(self) -> int:
        return self._dpi_x
    def get_dpi_y(self) -> int:
        return self._dpi_y

    def apply_screen_dpi_from_file(self) -> None:
        """从 screen_config.json 按 system_config 中的索引重新加载 DPI。"""
        from system_config import get_screen_active_index

        try:
            idx = get_screen_active_index()
            dpi_x, dpi_y = load_screen_dpi_from_file(config_index=idx)
        except Exception:
            dpi_x, dpi_y = load_screen_dpi_from_file()
        self._dpi_x = dpi_x
        self._dpi_y = dpi_y
        self._config.set_dpi_xy(dpi_x, dpi_y)

    def get_speed(self) -> float:
        return self._speed
    def get_gain(self) -> float:
        return self._gain
    def get_lead_high_mm(self) -> int:
        return self._lead_high_mm

    def get_grid_show(self) -> bool:
        return self._grid_show

    def get_plot_tag(self) -> str:
        return self._plot_tag
    def get_x_axis_tag(self):
        return f"{self.get_plot_tag()}_x_axis"

    def get_y_axis_tag(self):
        return f"{self.get_plot_tag()}_y_axis"
    def set_grid_show(self, grid_show: bool):
        self._grid_show = grid_show
        dpg.configure_item(
            self.get_y_axis_tag(), no_gridlines=not self._grid_show)
        dpg.configure_item(
            self.get_x_axis_tag(), no_gridlines=not self._grid_show)
    def set_data(self, data: DataSource):
        print(f"set_data: {data.get_data_name()}")
        self._clean_session.reset()
        self._render.set_data(data)
        self._datasource_changed = True
    def clear_data(self):
        print("clear_data")
        self._clean_session.reset()
        self._clean_session.set_ecg_preset(PRESET_OFF, notify=False)
        self._clean_session.set_resp_preset(PRESET_RSP_OFF, notify=False)
        self._clean_session.set_ppg_preset(PRESET_PPG_OFF, notify=False)
        self._clean_session.set_overview(OVERVIEW_RAW, notify=False)
        self._render.set_data(None)
        self._datasource_changed = True

    def get_data(self) -> DataSource|None:
        return self._render.get_data()

    def format_abs_time(self, t_ms: float, with_ms: bool = True) -> str:
        data = self.get_data()
        base = data.get_base_datetime() if data is not None else None
        return format_timeline_time(t_ms, base, with_ms)

    def format_tick_time(self, t_ms: float, with_ms: bool = False) -> str:
        data = self.get_data()
        base = data.get_base_datetime() if data is not None else None
        return format_timeline_tick(t_ms, base, with_ms)

    def _build_channels(self):
        self._build_wave_channels()
        self._build_annotation_channels()

        pass

    def _build_ecg_plot(self):
        seconds = 10
        total_mv = 16
        #创建空表格
        with dpg.plot(tag=self.get_plot_tag(), width=-1, height=-1,no_frame=True,no_title=True,no_inputs=True):
            dpg.add_plot_axis(dpg.mvXAxis, label="", tag=self.get_x_axis_tag(),no_tick_labels=True)
            dpg.set_axis_limits(self.get_x_axis_tag(), 0, seconds)
            with dpg.plot_axis(dpg.mvYAxis, label="", tag=self.get_y_axis_tag(),no_tick_labels=True) as y_axis:
                dpg.set_axis_limits(self.get_y_axis_tag(), 0, total_mv)
                # self._update_timeline_tags(0,seconds,total_mv)
                pass
            self._build_theme()
        self._build_timeline_tags()
        pass
    def _build_plot_theme(self):
        with dpg.theme() as plot_bg_theme:
            with dpg.theme_component(dpg.mvPlot):
                dpg.add_theme_color(
                    dpg.mvPlotCol_InlayText,
                    COLOR_ECG_TAG,
                    category=dpg.mvThemeCat_Plots
                )
        pass
    def _build_theme(self):
        with dpg.theme() as plot_bg_theme:
            with dpg.theme_component(dpg.mvPlot):
                dpg.add_theme_color(
                    dpg.mvPlotCol_PlotBg,
                    (255, 255, 255, 255),
                    category=dpg.mvThemeCat_Plots
                )
                # dpg.add_theme_color(
                #     dpg.mvPlotCol_FrameBg,
                #     (255, 255, 255, 255),
                #     category=dpg.mvThemeCat_Plots
                # )
                # dpg.add_theme_color(
                #     dpg.mvPlotCol_PlotBorder,
                #     (255, 255, 255, 255),
                #     category=dpg.mvThemeCat_Plots
                # )
                grid_color_id = dpg.add_theme_color(
                    dpg.mvPlotCol_AxisGrid,
                    COLOR_GRID,
                    category=dpg.mvThemeCat_Plots
                )
                # dpg.add_theme_color(
                #     dpg.mvPlotCol_AxisBg,
                #     (255, 255, 255, 255),
                #     category=dpg.mvThemeCat_Plots
                # )
                dpg.add_theme_style(
                    dpg.mvPlotStyleVar_PlotPadding,
                    0,
                    0,
                    category=dpg.mvThemeCat_Plots
                )
                    # 去掉 plot 边框线
                dpg.add_theme_style(
                    dpg.mvPlotStyleVar_PlotBorderSize,
                    0,
                    category=dpg.mvThemeCat_Plots
                )
                dpg.add_theme_color(
                    dpg.mvPlotCol_InlayText,
                    COLOR_GRID,
                    category=dpg.mvThemeCat_Plots
                )
                # dpg.add_theme_color(
                #     dpg.mvPlotCol_AxisText,
                #     BASIC_COLORS["黑色"],
                #     category=dpg.mvThemeCat_Plots
                # )
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(
                    dpg.mvThemeCol_BorderShadow,
                    (0, 0, 0, 0),
                    category=dpg.mvThemeCat_Core
                )

        dpg.bind_item_theme(self.get_plot_tag(), plot_bg_theme)
        self._build_theme_color_dict()
        
        pass

    def _build_wave_channels(self):
        # 先清空引用，避免重建中途其它路径仍遍历旧 channel（item 已删）
        old_channels = list(self._wave_channel_list or [])
        self._wave_channel_list = []
        for wave_channel in old_channels:
            wave_channel.unreg_dpg_item()
        wave_channel_list: list[EcgPlotWaveChannel] = []
        seonds = 10
        channel_width_mm = seonds * self.get_speed()
        channel_height_mm = self._config.get_lead_high_mm()
        wave_list: list[DataWaveList] = self._render.get_wave_list()
        if wave_list is not None and len(wave_list) > 0:
            for wave_channel_data in wave_list:
                new_wave_channel = EcgPlotWaveChannel()
                new_wave_channel.lead_tag_offset_mv = self._config.get_lead_tag_offset_mv()
                new_wave_channel.ecg_plot_tag = self.get_plot_tag()
                new_wave_channel.ecg_plot_y_axis_tag = self.get_y_axis_tag()
                new_wave_channel.name = wave_channel_data.get_wave_name()
                new_wave_channel.data_name = wave_channel_data.get_data_group()
                new_wave_channel.sample_rate = wave_channel_data.get_wave_sample_rate()
                new_wave_channel.speed = self.get_speed()
                new_wave_channel.gain = self.get_gain()
                new_wave_channel.dpi_x = self.get_dpi_x()
                new_wave_channel.dpi_y = self.get_dpi_y()
                new_wave_channel.wave_color = self._ecg_wave_color
                new_wave_channel.wave_thickness = self._ecg_wave_thickness
                new_wave_channel.stand_line_color = self._stand_line_color
                new_wave_channel.stand_line_thickness = self._stand_line_thickness
                new_wave_channel.tag_color = self._ecg_tag_color
                new_wave_channel.set_width_height_mm(channel_width_mm, channel_height_mm)
                new_wave_channel.reg_dpg_item()

                wave_channel_list.append(new_wave_channel)
        channel_count = len(wave_channel_list)
        row_mv = self._mm_to_mv(channel_height_mm)
        total_height_mv = channel_count * row_mv
        for i in range(channel_count):
            new_wave_channel = wave_channel_list[i]
            new_wave_channel.set_baseline_y_mv(total_height_mv - (i + 0.5) * row_mv)

        self._wave_channel_list = wave_channel_list

        # 根据导联重建显示选项；同名/别名尽量保留上次勾选状态
        from data_source import normalize_lead_key

        prev_vis = {
            normalize_lead_key(opt.name): bool(opt.visible)
            for opt in self._display_option_channel_list
        }
        display_option_list = []
        for wave_channel in wave_channel_list:
            display_option = EcgPlotDisplayOption()
            display_option.name = wave_channel.name
            key = normalize_lead_key(wave_channel.name)
            display_option.visible = prev_vis.get(key, True)
            wave_channel.visible = display_option.visible
            # 隐藏留给后续 refresh/apply，避免重建中途碰半残 DPG item
            display_option_list.append(display_option)
        self._display_option_channel_list = display_option_list
        if self._on_channels_changed is not None:
            schedule_ui_defer(self._on_channels_changed, frames=1)
    def _build_annotation_channels(self):
        for annotation_channel in self._annotation_channel_list:
            annotation_channel.unreg_dpg_item()
        annotation_channel_list: list[EcgPlotAnnotationChannel] = []
        data = self._render.get_data()
        if data is not None:
            for name in data.get_data_annotation_name_list():
                if name.upper() == ANN_CHANNEL_EDIT:
                    continue
                new_ch = EcgPlotAnnotationChannel()
                new_ch.name = name
                if name.upper() == ANN_CHANNEL_RHYTHM:
                    new_ch.kind = "RHYTHM"
                    new_ch.pool_size = 8
                elif name.upper() == ANN_CHANNEL_WAVE:
                    new_ch.kind = "WAVE"
                    new_ch.pool_size = 480
                else:
                    new_ch.kind = "BEAT"
                    new_ch.pool_size = 80
                new_ch.ecg_plot_tag = self.get_plot_tag()
                new_ch.ecg_plot_y_axis_tag = self.get_y_axis_tag()
                new_ch.visible = self._show_original_annotations
                new_ch.reg_dpg_item()
                annotation_channel_list.append(new_ch)
        edit_ch = EcgPlotAnnotationChannel()
        edit_ch.name = ANN_CHANNEL_EDIT
        edit_ch.kind = "EDIT"
        edit_ch.pool_size = 80
        edit_ch.ecg_plot_tag = self.get_plot_tag()
        edit_ch.ecg_plot_y_axis_tag = self.get_y_axis_tag()
        edit_ch.visible = self._show_edit_annotations
        edit_ch.reg_dpg_item()
        annotation_channel_list.append(edit_ch)
        self._annotation_channel_list = annotation_channel_list
        name_tag = f"{self.get_plot_tag()}_edit_name"
        if self._edit_name_tag and self._edit_name_tag != name_tag:
            if dpg.does_item_exist(self._edit_name_tag):
                dpg.delete_item(self._edit_name_tag)
        self._edit_name_tag = name_tag
        if not dpg.does_item_exist(name_tag):
            dpg.add_plot_annotation(
                label=ANN_EDIT_DISPLAY_NAME,
                tag=name_tag,
                default_value=(0.02, 0.0),
                color=COLOR_PACE,
                show=False,
                parent=self.get_plot_tag(),
            )

    def _first_wave_baseline_mv(self) -> float:
        for wave_channel in self._wave_channel_list:
            if wave_channel.visible:
                return float(wave_channel.baseline_y_mv)
        return 0.0

    def _update_annotation_channels(self, render_start_ms: int, render_end_ms: int):
        if not self._annotation_channel_list:
            return
        data = self._render.get_data()
        window_s = max(float(self.get_seconds()), 0.001)
        channel_span_mv = self._lead_high_mm / max(self.get_gain(), 0.001)
        beat_y, rhythm_y, edit_y, _wave_top_mv = self._ann_draw_ys()
        if self._edit_name_tag and dpg.does_item_exist(self._edit_name_tag):
            has_edit = bool(data is not None and data.get_edit_items())
            edit_label = ANN_EDIT_DISPLAY_NAME
            if data is not None:
                edit_label = data.get_edit_display_name()
            dpg.configure_item(
                self._edit_name_tag,
                label=edit_label,
                default_value=(0.02, edit_y),
                color=COLOR_PACE,
                show=has_edit,
            )
        for ch in self._annotation_channel_list:
            if data is None or not ch.visible:
                ch.update([])
                continue
            if ch.kind == "EDIT":
                items = []
                sel_ms = self._selected_edit_time_ms()
                if sel_ms is not None:
                    edit_items = data.get_edit_items()
                    sel_i = self._selected_edit_index
                    if (
                        sel_i is None
                        or sel_i < 0
                        or sel_i >= len(edit_items)
                        or not edit_items[sel_i].is_plot_visible()
                    ):
                        sel_ms = None
                if ANN_CHANNEL_EDIT in data.get_data_annotation_name_list():
                    anns = [
                        ann
                        for ann in data.get_annotation(
                            ANN_CHANNEL_EDIT, render_start_ms, render_end_ms
                        )
                        if ann.is_plot_visible()
                    ]
                    for ann in anns[: ch.pool_size]:
                        t = ann.get_annotation_time_start_ms()
                        x = (t - render_start_ms) / 1000.0
                        if x < 0 or x > window_s:
                            continue
                        label = ann.get_annotation_name()
                        color = (
                            COLOR_EDIT_SELECTED
                            if sel_ms is not None and int(t) == int(sel_ms)
                            else _beat_ann_color(label)
                        )
                        items.append((x, edit_y, label, color))
                ch.update(items)
                self._update_edit_select_line(
                    render_start_ms, window_s, edit_y, sel_ms
                )
                continue
            if ch.kind == "RHYTHM":
                ann_list_obj = data.get_data_by_name(ch.name)
                if not isinstance(ann_list_obj, DataAnnotationList):
                    ch.update([])
                    continue
                prev = ann_list_obj.get_last_at_or_before(render_start_ms)
                in_win = ann_list_obj.get_points_in_range(render_start_ms, render_end_ms)
                starts: list[DataAnnotation] = []
                if prev is not None and prev.get_annotation_time_start_ms() < render_start_ms:
                    starts.append(prev)
                starts.extend(in_win)
                items: list[tuple[float, float, str, tuple[int, int, int, int]]] = []
                line_x: list[float] = []
                line_y: list[float] = []
                shown = 0
                for i, ann in enumerate(starts):
                    t0 = ann.get_annotation_time_start_ms()
                    x0 = max(0.0, (t0 - render_start_ms) / 1000.0)
                    if i + 1 < len(starts):
                        t1 = starts[i + 1].get_annotation_time_start_ms()
                        x1 = (t1 - render_start_ms) / 1000.0
                    else:
                        x1 = window_s
                    x1 = min(window_s, max(0.0, x1))
                    if x0 > window_s or not ann.is_plot_visible():
                        continue
                    if shown >= ch.pool_size:
                        break
                    shown += 1
                    items.append((x0, rhythm_y, ann.get_annotation_name(), COLOR_EVENT))
                    if x1 > x0:
                        if line_x:
                            line_x.append(x0)
                            line_y.append(rhythm_y)
                        line_x.extend([x0, x1])
                        line_y.extend([rhythm_y, rhythm_y])
                ch.update(items, line_x, line_y)
            else:
                anns = [
                    ann
                    for ann in data.get_annotation(ch.name, render_start_ms, render_end_ms)
                    if ann.is_plot_visible()
                ]
                items = []
                mark_y = beat_y
                color_of = _beat_ann_color
                if ch.kind == "WAVE":
                    mark_y = beat_y + max(0.25, channel_span_mv * 0.12)
                    color_of = _wave_ann_color
                for ann in anns[: ch.pool_size]:
                    t = ann.get_annotation_time_start_ms()
                    x = (t - render_start_ms) / 1000.0
                    if x < 0 or x > window_s:
                        continue
                    label = ann.get_annotation_name()
                    items.append((x, mark_y, label, color_of(label)))
                ch.update(items)
        pass
    def _visible_wave_count(self) -> int:
        return sum(1 for ch in self._wave_channel_list if ch.visible)

    def _wave_area_height_mm(self) -> float:
        n = self._visible_wave_count()
        if n <= 0:
            # 全部隐藏时仍留一行高度，避免图区塌掉
            if self._wave_channel_list:
                return float(self._lead_high_mm)
            return 0.0
        return float(n * self._lead_high_mm)

    def _edit_ann_height_mm(self) -> float:
        return float(DEFAULT_EDIT_ANN_HEIGHT_MM)

    def _update_edit_select_line(
        self,
        render_start_ms: int,
        window_s: float,
        edit_y: float,
        sel_ms: int | None,
    ) -> None:
        tag = f"{self.get_plot_tag()}_edit_sel_line"
        y_axis = self.get_y_axis_tag()
        if not dpg.does_item_exist(y_axis):
            return
        if not dpg.does_item_exist(tag):
            dpg.add_line_series([], [], tag=tag, parent=y_axis, show=True)
        self._edit_select_line_tag = tag
        if sel_ms is None:
            dpg.set_value(tag, [[], []])
            return
        x = (int(sel_ms) - render_start_ms) / 1000.0
        if x < 0 or x > window_s:
            dpg.set_value(tag, [[], []])
            return
        dpg.set_value(tag, [[x, x], [0.0, float(edit_y)]])

    def _plot_area_height_mm(self) -> float:
        wave_mm = self._wave_area_height_mm()
        if wave_mm <= 0:
            return 0.0
        return wave_mm + self._edit_ann_height_mm()

    def get_preferred_height_px(self) -> int:
        """按可见导联内容计算的绘图区像素高度（供布局宿主包一层无滚动 child）。"""
        mm = self._plot_area_height_mm()
        if mm <= 0:
            mm = float(self._lead_high_mm) + self._edit_ann_height_mm()
        return max(int(mm_to_pixels(mm, self.get_dpi_y())), 40)

    def apply_preferred_plot_height(self) -> int:
        """把 dpg.plot 高度同步为内容高度，返回像素值。"""
        h = self.get_preferred_height_px()
        tag = self.get_plot_tag()
        if dpg.does_item_exist(tag):
            dpg.configure_item(tag, height=h)
        self._last_plot_height_px = h
        self._height = h
        return h

    def _mm_to_mv(self, mm: float) -> float:
        return float(mm) / max(float(self.get_gain()), 0.001)

    def _physical_mm_to_y_mv(self, mm: float) -> float:
        """物理毫米 → Y 轴数据坐标，与行高同一套 mm/gain，不跟测量像素打架。"""
        return self._mm_to_mv(mm)

    def _timeline_char_width_px(self, ch: str = "0") -> int:
        """测量单个字符像素宽；失败时回退估算。"""
        try:
            size = dpg.get_text_size(ch if ch else "0")
            w = int(size[0]) if size is not None else 0
            if w > 0:
                return w
        except Exception:
            pass
        if ch in (":", ".", " "):
            return 4
        return 8

    def _timeline_text_width_px(self, text: str) -> int:
        """标签实际占用像素宽：优先整串测量，否则按字符分类累加。"""
        if not text:
            return 0
        try:
            size = dpg.get_text_size(text)
            if size is not None and len(size) >= 1 and int(size[0]) > 0:
                return int(size[0])
        except Exception:
            pass
        w_digit = self._timeline_char_width_px("0")
        w_colon = self._timeline_char_width_px(":")
        w_dot = self._timeline_char_width_px(".")
        total = 0
        for ch in text:
            if ch == ":":
                total += w_colon
            elif ch == ".":
                total += w_dot
            elif ch == " ":
                total += max(w_digit // 2, 2)
            else:
                total += w_digit
        return max(total, 1)

    def _timeline_label_width_s(self, text: str) -> float:
        """标签完整显示所需的横向时长（秒）；按实测字宽，不加额外余量。"""
        if not text:
            return 0.0
        width_px = self._timeline_text_width_px(text)
        width_mm = pixels_to_mm(width_px, self.get_dpi_x())
        return width_mm / max(float(self.get_speed()), 0.001)

    def _timeline_label_step_s(self, label_width_s: float) -> int:
        """按标签所需时长，取能完整显示的最小整秒间隔。"""
        for step in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600):
            if step + 1e-6 >= label_width_s:
                return step
        return 3600

    def _update_timeline_tags(self, render_start_ms: int, render_end_ms: int):
        """底部时间轴：每 1 秒一刻度线。

        第一个刻度：仅当文字标签能在窗内完整放下时才绘制（刻度线+文字）；
        其后：刻度线照常画，文字仍按字宽与间距判断是否显示。
        """
        if not self._timeline_tag_list:
            self._build_timeline_tags()
        if not self._timeline_tag_list:
            return
        window_s = max(float(self.get_seconds()), 0.001)
        left_ms = max(int(render_start_ms), int(self._start_ms))
        first_ms = ((int(left_ms) + 999) // 1000) * 1000
        label_y = self._physical_mm_to_y_mv(DEFAULT_TIMELINE_HEIGHT_MM)
        tick_h = self._physical_mm_to_y_mv(DEFAULT_TIMELINE_TICK_HEIGHT_MM)
        canvas_end_ms = left_ms + int(window_s * 1000)
        tick_x: list[float] = []
        tick_y: list[float] = []
        nan = float("nan")
        label_idx = 0
        last_label_right_x = -1e9
        first_tick = True
        t_ms = first_ms
        n = len(self._timeline_tag_list)
        while t_ms <= canvas_end_ms:
            x = (t_ms - left_ms) / 1000.0
            if 0.0 <= x <= window_s:
                text = self.format_tick_time(int(t_ms))
                width_s = self._timeline_label_width_s(text)
                # 标签从刻度处向右展开，需完整落在 [0, window_s]
                label_fits = (x + width_s) <= window_s + 1e-6
                if first_tick:
                    first_tick = False
                    # 首个刻度：空间不够完整显示则整段跳过（线+字）
                    if not label_fits:
                        t_ms += 1000
                        continue
                    draw_tick = True
                    show_label = label_idx < n
                else:
                    draw_tick = True
                    show_label = (
                        label_idx < n
                        and label_fits
                        and x + 1e-6 >= last_label_right_x
                    )
                if draw_tick:
                    if tick_x:
                        tick_x.append(nan)
                        tick_y.append(nan)
                    tick_x.extend([x, x])
                    tick_y.extend([0.0, tick_h])
                if show_label:
                    tag = self._timeline_tag_list[label_idx]
                    label_x = x if x > 1e-6 else min(width_s * 0.02, 0.02)
                    if dpg.does_item_exist(tag):
                        dpg.configure_item(
                            tag,
                            label=text,
                            default_value=(label_x, label_y),
                            color=(0, 0, 0, 0),
                            show=True,
                        )
                    last_label_right_x = x + width_s
                    label_idx += 1
            t_ms += 1000
        for j in range(label_idx, n):
            tag = self._timeline_tag_list[j]
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, show=False)
        tick_tag = self._timeline_tick_tag
        if tick_tag and dpg.does_item_exist(tick_tag):
            dpg.set_value(tick_tag, [tick_x, tick_y] if tick_x else [[], []])
        pass

    def _build_timeline_tags(self):
        self._clear_timeline_tags()
        plot_tag = self.get_plot_tag()
        y_axis_tag = self.get_y_axis_tag()
        if not dpg.does_item_exist(plot_tag):
            return
        tags: list[str] = []
        for i in range(64):
            tag = f"{plot_tag}_timeline_{i}"
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)
            dpg.add_plot_annotation(
                label="",
                tag=tag,
                default_value=(0.0, 0.0),
                color=(0, 0, 0, 0),
                clamped=False,
                show=False,
                parent=plot_tag,
            )
            tags.append(tag)
        self._timeline_tag_list = tags
        tick_tag = f"{plot_tag}_timeline_ticks"
        if dpg.does_item_exist(tick_tag):
            dpg.delete_item(tick_tag)
        if dpg.does_item_exist(y_axis_tag):
            dpg.add_line_series(
                [],
                [],
                tag=tick_tag,
                parent=y_axis_tag,
                show=True,
            )
            with dpg.theme() as tick_theme:
                with dpg.theme_component(dpg.mvLineSeries):
                    dpg.add_theme_color(
                        dpg.mvPlotCol_Line,
                        COLOR_GRID,
                        category=dpg.mvThemeCat_Plots,
                    )
                    dpg.add_theme_style(
                        dpg.mvPlotStyleVar_LineWeight,
                        1.0,
                        category=dpg.mvThemeCat_Plots,
                    )
            dpg.bind_item_theme(tick_tag, tick_theme)
            self._timeline_tick_tag = tick_tag
            self._timeline_tick_theme = tick_theme
        pass

    def _updata_background(self):
        # width: int = self._width
        # height: int = self._height
        # dpi = self.get_dpi()
        speed = self.get_speed()
        gain = self.get_gain()
        # pixels_1mm = mm_to_pixels(1, dpi)
        # print(f"tag: {self.get_plot_tag()}, width: {width}, height: {height}, dpi: {dpi}, pixels_1mm: {pixels_1mm}")
        # width_mm = pixels_to_mm(width-self._plot_axis_mark_size, dpi)
        # height_mm = pixels_to_mm(height-self._plot_axis_mark_size, dpi)
        # print(f"tag: {self.get_plot_tag()}, width_mm: {width_mm:.2f}, height_mm: {height_mm:.2f}, speed: {speed:.2f}, gain: {gain:.2f}")
        # seconds = width_mm / speed
        # total_mv = height_mm / gain
        seconds = self.get_seconds()
        total_mv = self.get_total_mv()
        # print(f"tag: {self.get_plot_tag()}, seconds: {seconds:.2f}, total_mv: {total_mv:.2f}")
        self._update_plot_sticks_y_axis(total_mv,gain)
        self._update_plot_sticks_x_axis(seconds,speed)
        render_start_ms, render_end_ms = self.get_render_range_ms()
        self._update_timeline_tags(render_start_ms, render_end_ms)
        pass
    def get_seconds(self) -> float:
        if self._fixed_window_seconds is not None:
            return float(self._fixed_window_seconds)
        width: int = self._width
        dpi_x = self.get_dpi_x()
        # pixels_1mm = mm_to_pixels(1, dpi_x)
        speed = self.get_speed()
        width_mm = pixels_to_mm(width-self._plot_axis_mark_size, dpi_x)
        seconds = width_mm / speed
        # print(f"tag: {self.get_plot_tag()}, seconds: {seconds:.2f}, width_mm: {width_mm:.2f}, speed: {speed:.2f}")
        return seconds
    def get_total_mv(self) -> float:
        plot_mm = self._plot_area_height_mm()
        if plot_mm > 0:
            return self._mm_to_mv(plot_mm)
        dpi_y = self.get_dpi_y()
        height: int = self._height
        height_mm = pixels_to_mm(height - self._plot_axis_mark_size, dpi_y)
        return height_mm / max(float(self.get_gain()), 0.001)
    def _update_plot_sticks_y_axis(self,total_mv: float,gain: float):
        max_y = total_mv
        min_y = 0

        mvPer5mm = 5 / gain
        label_pairs_y = []
        ticky = min_y
        while ticky <= max_y:
            label_pairs_y.append((f"{ticky:.1f}", float(ticky)))
            # print(f"tick: {tick}")
            ticky += mvPer5mm

        dpg.set_axis_ticks(
            self.get_y_axis_tag(),
            label_pairs=tuple(label_pairs_y))
        dpg.set_axis_limits(self.get_y_axis_tag(), min_y, max_y)
        pass
    def _update_plot_sticks_x_axis(self,seconds: float,speed: float):
        secondsPer5mm = 5 / speed
        label_pairs = []
        tick_start: float = 0
        tick_end: float = seconds
        dpg.set_axis_limits(self.get_x_axis_tag(), tick_start, tick_end)

        tick: float = tick_start
        label_pairs = []
        while tick <= tick_end:
            label_pairs.append((f"{tick:.1f}", float(tick)))
            tick += secondsPer5mm
        dpg.set_axis_ticks(
            self.get_x_axis_tag(),
            label_pairs=tuple(label_pairs))
        pass

    def _clear_timeline_tags(self):
        for timeline_tag in self._timeline_tag_list:
            if dpg.does_item_exist(timeline_tag):
                dpg.delete_item(timeline_tag)
        self._timeline_tag_list = []
        if self._timeline_tick_tag and dpg.does_item_exist(self._timeline_tick_tag):
            dpg.delete_item(self._timeline_tick_tag)
        self._timeline_tick_tag = ""
        self._timeline_tick_theme = None
        pass



if __name__ == "__main__":
    from ecg_plot_demo import run_ecg_plot_demo

    run_ecg_plot_demo()



# 1512*1140
#990，711