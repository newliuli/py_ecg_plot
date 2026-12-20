# ecg_plot_demo.py
from typing import Iterable
import dearpygui.dearpygui as dpg
import os
import time

#选择打开文件和关闭文件，显示控制功能栏
from tkinter import filedialog, messagebox
from data_source import ANN_LAYER_EXTENDED, ANN_LAYER_ORIGINAL, DATA_GROUP_ECG, DATA_GROUP_PPG, DATA_GROUP_RESP, DataSource, DataSourceAhaTxt, DataSourceClass, DataSourceEcgFileTxt12bit, DataSourceWfdb
from dialog import open_export_ann_dialog_for_data, open_export_dialog_for_data, open_import_ann_dialog_for_data, open_import_wfdb_ann_dialog_for_data, schedule_ui_defer, show_about_dialog, show_dialog, show_file_properties_dialog, show_jump_dialog, show_open_ecgdatakit_dialog, show_open_txt_dialog, show_open_wfdb_dialog, tick_dialog_jobs
from dialog_clean import open_clean_user_guide_in_browser, show_clean_params_dialog
from dialog_ibi import show_ibi_clean_dialog
from dialog_system_config import show_system_config_dialog
from dialog_theme import MonitorThemeColors, show_monitor_theme_dialog
from dpg_app import DpgApp, DpgAppBase
from ecg_ann_list_view import EcgAnnListView
from ecg_clean import OVERVIEW_CLEAN, OVERVIEW_RAW, PRESET_MONITORING, PRESET_NK_NEUROKIT, PRESET_OFF, PRESET_PPG_OFF, PRESET_RSP_OFF, CleanParams, is_separator_label, list_ecg_preset_labels, list_ppg_preset_labels, list_resp_preset_labels, preset_id_from_label, preset_label_from_id
from ecg_helper import TotalCounter, seconds_to_hmss_str
from ecg_plot import EcgPlot
from hrvas_helper import IbiCleanParams, clean_ibi, hrvas_unavailable_reason, ibi_from_edit_items, is_hrvas_available
from i18n import tr
from screen_config_setting import ScreenConfigSettingApp
from wfdb_helper import MITDB_DIR

_CHANNEL_SELECT_DIALOG = "dialog_channel_select"
_CHANNEL_SELECT_HOST = "dialog_channel_select_checks"


class EcgPageDemo(DpgAppBase):
    _ecg_plot: EcgPlot
    
    _ecg_page_tag: str
    _level: int
    _gain: float
    _speed: float
    _lead_high_mm: int
    _grid_show: bool
    _show_data_info:bool
    _show_channel_visibility_bar:bool
    _show_clean_toolbar:bool

    _play_timer: TotalCounter
    _play_timer_start_ms: int
    _play_direction: int
    _play_timer_interval_ms: int
    _play_offset_start_ms: int  #播放偏移起始时间 单位毫秒
    _background_timer: TotalCounter
    def __init__(self,app_name:str,app_version:str,app_date:str,app_author:str=None,app_home:str=None):
        super().__init__(app_name, app_version, app_date, app_author, app_home)
        self._ecg_plot = EcgPlot("ecg_plot")
        self._ecg_page_tag = "ecg_page_demo_window"
        self._play_timer_interval_ms = 25
        self._play_timer = TotalCounter("play_timer", self._play_timer_interval_ms)
        self._play_timer.setCallback(self._update_play_timer)
        self._play_timer_start_ms = 0  #播放开始时间 单位毫秒
        self._play_direction = 0     #0:停止，1:正向播放，-1:反向播放
        self._play_offset_start_ms = 0  #播放开始时的偏移量
        self._background_timer = TotalCounter("background_timer", 1000)
        self._background_timer.setCallback(self._update_background)
        self._level = 0
        self._gain = self._ecg_plot.get_gain()
        self._speed = self._ecg_plot.get_speed()
        self._lead_high_mm = self._ecg_plot.get_lead_high_mm()
        self._grid_show = self._ecg_plot.get_grid_show()
        self._h_scroll_tag = "ecg_h_scrollbar"
        self._h_scroll_syncing = False
        self._h_scroll_last_range: tuple[int, int] | None = None
        self._ann_list = EcgAnnListView("ann_list_ml")
        self._channel_check_tags: dict[str, str] = {}
        self._dialog_channel_check_tags: dict[str, str] = {}
        self._last_ecg_preset_id = PRESET_MONITORING
        self._last_resp_preset_id = PRESET_RSP_OFF
        self._last_ppg_preset_id = PRESET_PPG_OFF
        self._show_data_info = False
        self._show_channel_visibility_bar = False
        self._show_clean_toolbar = False
        pass
    def _build_ui(self):
        self.main_menu()
        self._build_data_info()
        self._build_plot_set_ui()
        self._build_clean_ui()
        self._build_channel_visibility_ui()
        self._build_scroll_button()
        self._build_h_scrollbar()
        with dpg.group(horizontal=True, tag="ecg_page_split"):
            self._ann_list.build()
            with dpg.child_window(
                label=self.get_ecg_page_tag(),
                tag=self.get_ecg_page_tag(),
                width=-1,
                height=-1,
                border=False,
            ):
                self._ecg_plot._build_ui()
        self._ann_list.set_on_select(self._on_ann_select)
        self._ann_list.set_on_visibility(lambda: self._ecg_plot.refresh_waves(force=True))
        self._ann_list.set_on_apply(self._on_ann_apply)
        self._ann_list.set_on_layer_change(self._on_ann_layer)
        self._ecg_plot.set_on_edit_selected(self._on_plot_edit_selected)
        self._ecg_plot.set_on_original_selected(self._on_plot_original_selected)
        self._ecg_plot.set_on_channels_changed(self._rebuild_channel_visibility_ui)
        self._sync_clean_ui()
        pass
    def _build_data_info(self):
        with dpg.group(label=tr("plot.007"), tag="data_info_group", horizontal=True, show=self._show_data_info):
            dpg.add_text(tr("plot.008"), tag="data_info_file_name")
            dpg.add_text("", tag="data_info_file_name_value")
            dpg.add_text("|")
            dpg.add_text(tr("plot.009"), tag="data_info_file_size")
            dpg.add_text("", tag="data_info_file_size_value")
            dpg.add_text("|")
            dpg.add_text(tr("plot.010"), tag="data_info_file_class")
            dpg.add_text("", tag="data_info_file_class_value")
            # dpg.add_text("|")
            # dpg.add_text("数据类型", tag="data_info_file_type")
            # dpg.add_text("", tag="data_info_file_type_value")
            dpg.add_text("|")
            dpg.add_text(tr("plot.011"), tag="data_info_file_seconds")
            dpg.add_text("", tag="data_info_file_seconds_value")
            dpg.add_text("|")
            dpg.add_text(tr("plot.012"), tag="data_info_file_names")
            dpg.add_text("", tag="data_info_file_names_value")
            dpg.add_text("|")
            dpg.add_text(tr("plot.013"), tag="data_info_clean_label")
            dpg.add_text(tr("common.original"), tag="data_info_clean_value")


        pass

    def _build_clean_ui(self) -> None:
        session = self._ecg_plot.get_clean_session()
        with dpg.group(horizontal=True, tag="clean_toolbar", show=self._show_clean_toolbar):
            dpg.add_text(tr("plot.013"))
            dpg.add_radio_button(
                items=[tr("common.original"), tr("plot.014")],
                tag="clean_overview_radio",
                default_value=tr("common.original"),
                horizontal=True,
                callback=self._on_clean_overview,
            )
            dpg.add_text("|")
            dpg.add_text("ECG:")
            dpg.add_combo(
                items=list_ecg_preset_labels(),
                tag="clean_ecg_preset_combo",
                default_value=preset_label_from_id(session.ecg_preset_id),
                width=188,
                callback=self._on_clean_preset,
            )
            dpg.add_text("RESP:")
            dpg.add_combo(
                items=list_resp_preset_labels(),
                tag="clean_resp_preset_combo",
                default_value=preset_label_from_id(session.resp_preset_id),
                width=140,
                callback=self._on_clean_resp_preset,
            )
            dpg.add_text("PPG:")
            dpg.add_combo(
                items=list_ppg_preset_labels(),
                tag="clean_ppg_preset_combo",
                default_value=preset_label_from_id(session.ppg_preset_id),
                width=140,
                callback=self._on_clean_ppg_preset,
            )
            dpg.add_button(
                label=tr("plot.015"),
                width=56,
                tag="clean_params_btn",
                callback=self._on_clean_params,
            )
            dpg.add_text("", tag="clean_avail_hint")

    def _sync_clean_ui(self) -> None:
        session = self._ecg_plot.get_clean_session()
        avail = session.is_filter_available()
        kit_ok = session.is_kit_available()
        nk_ok = session.is_nk_available()
        if dpg.does_item_exist("clean_overview_radio"):
            dpg.set_value(
                "clean_overview_radio",
                tr("plot.014") if session.overview == OVERVIEW_CLEAN else tr("common.original"),
            )
        if dpg.does_item_exist("clean_ecg_preset_combo"):
            dpg.set_value(
                "clean_ecg_preset_combo",
                preset_label_from_id(session.ecg_preset_id),
            )
            dpg.configure_item("clean_ecg_preset_combo", enabled=avail)
        if dpg.does_item_exist("clean_resp_preset_combo"):
            dpg.set_value(
                "clean_resp_preset_combo",
                preset_label_from_id(session.resp_preset_id),
            )
            dpg.configure_item("clean_resp_preset_combo", enabled=nk_ok)
        if dpg.does_item_exist("clean_ppg_preset_combo"):
            dpg.set_value(
                "clean_ppg_preset_combo",
                preset_label_from_id(session.ppg_preset_id),
            )
            dpg.configure_item("clean_ppg_preset_combo", enabled=nk_ok)
        if dpg.does_item_exist("clean_params_btn"):
            dpg.configure_item("clean_params_btn", enabled=avail)
        if dpg.does_item_exist("clean_avail_hint"):
            hints: list[str] = []
            if not kit_ok:
                hints.append(tr("plot.016"))
            if not nk_ok:
                hints.append(tr("plot.017"))
            dpg.set_value(
                "clean_avail_hint",
                f"（{'；'.join(hints)}）" if hints else "",
            )
        if dpg.does_item_exist("dialog_clean_overview_radio"):
            dpg.set_value(
                "dialog_clean_overview_radio",
                tr("plot.014") if session.overview == OVERVIEW_CLEAN else tr("common.original"),
            )
        if dpg.does_item_exist("dialog_clean_ecg_preset"):
            dpg.set_value(
                "dialog_clean_ecg_preset",
                preset_label_from_id(session.ecg_preset_id),
            )
            dpg.configure_item("dialog_clean_ecg_preset", enabled=avail)
        if dpg.does_item_exist("dialog_clean_resp_preset"):
            dpg.set_value(
                "dialog_clean_resp_preset",
                preset_label_from_id(session.resp_preset_id),
            )
            dpg.configure_item("dialog_clean_resp_preset", enabled=nk_ok)
        if dpg.does_item_exist("dialog_clean_ppg_preset"):
            dpg.set_value(
                "dialog_clean_ppg_preset",
                preset_label_from_id(session.ppg_preset_id),
            )
            dpg.configure_item("dialog_clean_ppg_preset", enabled=nk_ok)
        if dpg.does_item_exist("dialog_clean_avail_hint"):
            hints = []
            if not kit_ok:
                hints.append(tr("plot.016"))
            if not nk_ok:
                hints.append(tr("plot.017"))
            dpg.set_value(
                "dialog_clean_avail_hint",
                f"（{'；'.join(hints)}）" if hints else "",
            )
        if dpg.does_item_exist("dialog_clean_current_preset"):
            dpg.set_value(
                "dialog_clean_current_preset",
                tr("clean.009").format(preset_label_from_id(session.ecg_preset_id)),
            )
        if dpg.does_item_exist("data_info_clean_value"):
            dpg.set_value("data_info_clean_value", session.status_text())

    def _on_clean_overview(self, sender=None, app_data=None) -> None:
        session = self._ecg_plot.get_clean_session()
        label = str(app_data or dpg.get_value("clean_overview_radio") or tr("common.original"))
        if label == tr("plot.014"):
            if not session.is_filter_available():
                show_dialog(tr("common.tip"), session.unavailable_reason() or tr("plot.018"))
                self._sync_clean_ui()
                return
            # 若三组全关，恢复上次 ECG 预设（默认监护）
            if not session.has_any_group_preset():
                restore = self._last_ecg_preset_id or PRESET_MONITORING
                if restore == PRESET_OFF:
                    restore = PRESET_MONITORING
                reason = session.reason_for_preset(restore)
                if reason:
                    # Kit 不可用时尝试 NK neurokit
                    if not session.reason_for_preset(PRESET_NK_NEUROKIT):
                        restore = PRESET_NK_NEUROKIT
                    else:
                        show_dialog(tr("common.tip"), reason)
                        self._sync_clean_ui()
                        return
                session.set_ecg_preset(restore, notify=False)
            session.set_overview(OVERVIEW_CLEAN, notify=True)
        else:
            if session.ecg_preset_id != PRESET_OFF:
                self._last_ecg_preset_id = session.ecg_preset_id
            if session.resp_preset_id != PRESET_RSP_OFF:
                self._last_resp_preset_id = session.resp_preset_id
            if session.ppg_preset_id != PRESET_PPG_OFF:
                self._last_ppg_preset_id = session.ppg_preset_id
            session.set_ecg_preset(PRESET_OFF, notify=False)
            session.set_resp_preset(PRESET_RSP_OFF, notify=False)
            session.set_ppg_preset(PRESET_PPG_OFF, notify=False)
            session.set_overview(OVERVIEW_RAW, notify=True)
        self._sync_clean_ui()

    def _on_clean_preset(self, sender=None, app_data=None) -> None:
        session = self._ecg_plot.get_clean_session()
        label = str(app_data or dpg.get_value("clean_ecg_preset_combo") or tr("common.close"))
        if is_separator_label(label):
            self._sync_clean_ui()
            return
        pid = preset_id_from_label(label, group=DATA_GROUP_ECG)
        if pid == PRESET_OFF:
            session.set_ecg_preset(PRESET_OFF, notify=False)
            if not session.has_any_group_preset():
                session.set_overview(OVERVIEW_RAW, notify=True)
            else:
                session.set_overview(OVERVIEW_CLEAN, notify=True)
        else:
            reason = session.reason_for_preset(pid)
            if reason:
                show_dialog(tr("common.tip"), reason)
                self._sync_clean_ui()
                return
            self._last_ecg_preset_id = pid
            session.set_ecg_preset(pid, notify=False)
            session.set_overview(OVERVIEW_CLEAN, notify=True)
        self._sync_clean_ui()

    def _on_clean_resp_preset(self, sender=None, app_data=None) -> None:
        session = self._ecg_plot.get_clean_session()
        label = str(app_data or dpg.get_value("clean_resp_preset_combo") or tr("common.close"))
        pid = preset_id_from_label(label, group=DATA_GROUP_RESP)
        if pid == PRESET_RSP_OFF:
            session.set_resp_preset(PRESET_RSP_OFF, notify=False)
            if not session.has_any_group_preset():
                session.set_overview(OVERVIEW_RAW, notify=True)
            else:
                session.set_overview(OVERVIEW_CLEAN, notify=True)
        else:
            reason = session.reason_for_preset(pid)
            if reason:
                show_dialog(tr("common.tip"), reason)
                self._sync_clean_ui()
                return
            self._last_resp_preset_id = pid
            session.set_resp_preset(pid, notify=False)
            session.set_overview(OVERVIEW_CLEAN, notify=True)
        self._sync_clean_ui()

    def _on_clean_ppg_preset(self, sender=None, app_data=None) -> None:
        session = self._ecg_plot.get_clean_session()
        label = str(app_data or dpg.get_value("clean_ppg_preset_combo") or tr("common.close"))
        pid = preset_id_from_label(label, group=DATA_GROUP_PPG)
        if pid == PRESET_PPG_OFF:
            session.set_ppg_preset(PRESET_PPG_OFF, notify=False)
            if not session.has_any_group_preset():
                session.set_overview(OVERVIEW_RAW, notify=True)
            else:
                session.set_overview(OVERVIEW_CLEAN, notify=True)
        else:
            reason = session.reason_for_preset(pid)
            if reason:
                show_dialog(tr("common.tip"), reason)
                self._sync_clean_ui()
                return
            self._last_ppg_preset_id = pid
            session.set_ppg_preset(pid, notify=False)
            session.set_overview(OVERVIEW_CLEAN, notify=True)
        self._sync_clean_ui()

    def _on_clean_params(self, sender=None, app_data=None) -> None:
        session = self._ecg_plot.get_clean_session()
        if not session.is_filter_available():
            show_dialog(tr("common.tip"), session.unavailable_reason() or tr("plot.018"))
            return

        def _apply(params: CleanParams) -> None:
            session.set_params(params)
            self._sync_clean_ui()

        sample_rate = None
        data = self._ecg_plot.get_data()
        if data is not None:
            waves = data.get_data_wave_list()
            if waves:
                sample_rate = int(waves[0].get_wave_sample_rate())
        show_clean_params_dialog(
            session.params,
            _apply,
            sample_rate=sample_rate,
            current_preset_label=preset_label_from_id(session.ecg_preset_id),
            session=session,
            on_overview=self._on_clean_overview,
            on_ecg_preset=self._on_clean_preset,
            on_resp_preset=self._on_clean_resp_preset,
            on_ppg_preset=self._on_clean_ppg_preset,
        )

    def _on_clean_reset_raw(self, sender=None, app_data=None) -> None:
        if dpg.does_item_exist("clean_overview_radio"):
            dpg.set_value("clean_overview_radio", tr("common.original"))
        self._on_clean_overview(None, tr("common.original"))

    def _on_clean_enable_menu(self, sender=None, app_data=None) -> None:
        if dpg.does_item_exist("clean_overview_radio"):
            dpg.set_value("clean_overview_radio", tr("plot.014"))
        self._on_clean_overview(None, tr("plot.014"))
    def _update_background(self, background_timer: float):
        render_start_ms, render_end_ms = self._ecg_plot.get_render_range_ms()
        time_text = f"{self._ecg_plot.format_abs_time(render_start_ms)} ~ {self._ecg_plot.format_abs_time(render_end_ms)}"
        dpg.set_value("scroll_button_time_text", time_text)
        pass
    def _update_play_timer(self, play_timer: float):
        # print(f"update_play_timer: {play_timer}")
        data_start_ms = self._ecg_plot._start_ms
        data_end_ms = self._ecg_plot._end_ms
        if data_start_ms == 0 and data_end_ms == 0:
            return
        duration_ms = data_end_ms - data_start_ms
        if duration_ms == 0:
            return
        if self._play_direction == 0:
            return
        move_to_ms = 0
        now_ms = int(time.time() * 1000)
        past_ms = now_ms - self._play_timer_start_ms
        start_ms = self._play_offset_start_ms
        offset_ms = self._ecg_plot._offset_ms
        seconds = self._ecg_plot.get_seconds()
        direction = self._play_direction
        # print(f"update_play_timer---offset_ms: {offset_ms}, data_start_ms: {data_start_ms}, seconds: {seconds}, direction: {direction}")
        if direction == 1:
            play_end_ms = data_end_ms - int(seconds * 1000)
            if offset_ms >= play_end_ms:
                self._play_direction = 0
                self._play_offset_start_ms = 0
                self._play_timer_start_ms = 0
                self._ecg_plot.set_play_direction(0)
                return
            move_to_ms = start_ms + past_ms
        elif direction == -1:
            if offset_ms <= data_start_ms:
                self._play_direction = 0
                self._play_offset_start_ms = 0
                self._play_timer_start_ms = 0
                self._ecg_plot.set_play_direction(0)
                return
            move_to_ms = start_ms - past_ms
        move_to_ms_str = seconds_to_hmss_str(move_to_ms/1000)
        offset_ms_str = seconds_to_hmss_str(offset_ms/1000)
        # print(f"update_play_timer---offset_ms_str: {offset_ms_str}, move_to_ms_str: {move_to_ms_str}, past_ms: {past_ms}")
        self._update_scroll_button_time_text(move_to_ms)
        pass
    def _on_dropdown_select_speed(self, sender, app_data):
        print(f"on_dropdown_select_speed: {sender}, {app_data}")
        self._speed = float(app_data)
        self._ecg_plot.set_speed(self._speed)
        pass
    def _on_dropdown_select_gain(self, sender, app_data):
        print(f"on_dropdown_select_gain: {sender}, {app_data}")
        self._gain = float(app_data)
        self._ecg_plot.set_gain(self._gain)
        pass
    def _on_dropdown_select_level(self, sender, app_data):
        print(f"on_dropdown_select_level: {sender}, {app_data}")
        if app_data == tr("plot.019"):
            self._level = -1
        elif app_data == tr("plot.020"):
            self._level = 0
        elif app_data == tr("plot.021"):
            self._level = 1

        if self._level == -1:
            self._gain = 5
            self._speed = 12.5
        elif self._level == 0:
            self._gain = 10
            self._speed = 25
        elif self._level == 1:
            self._gain = 20
            self._speed = 50
        if self.combo_speed is not None:
            dpg.set_value(self.combo_speed, f"{self._speed}")
        if self.combo_gain is not None:
            dpg.set_value(self.combo_gain, f"{self._gain}")
        self._ecg_plot.set_gain(self._gain)
        self._ecg_plot.set_speed(self._speed)
        pass
    def _on_dropdown_select_lead_high(self, sender, app_data):
        print(f"on_dropdown_select_lead_high: {sender}, {app_data}")
        self._lead_high_mm = int(app_data)
        self._ecg_plot.set_lead_high_mm(self._lead_high_mm)
        pass

    def _on_dropdown_select_grid_show(self, sender, app_data):
        print(f"on_dropdown_select_grid_show: {sender}, {app_data}")
        self._grid_show = app_data
        self._ecg_plot.set_grid_show(app_data)
        pass

    def _on_set_start(self, sender, app_data):
        print(f"on_set_start: {sender}, {app_data}")
        self._update_scroll_button_time_text(0)
        pass
    def _on_fast_backward_30(self, sender, app_data):
        print(f"on_fast_backward_30: {sender}, {app_data}")
        start_ms = self._ecg_plot._start_ms
        end_ms = self._ecg_plot._end_ms
        if start_ms == 0 and end_ms == 0:
            return
        duration_ms = end_ms - start_ms
        if duration_ms == 0:
            return
        offset_ms = self._ecg_plot._offset_ms
        distance_ms = int(duration_ms * 0.01)
        move_to_ms = offset_ms - distance_ms
        self._update_scroll_button_time_text(move_to_ms)
        pass
    def _on_fast_backward(self, sender, app_data):
        print(f"on_fast_backward: {sender}, {app_data}")
        offset_ms = self._ecg_plot._offset_ms
        distance_ms = 10000
        move_to_ms = offset_ms - distance_ms
        self._update_scroll_button_time_text(move_to_ms)
        pass
    def _on_backward(self, sender, app_data):
        print(f"on_backward: {sender}, {app_data}")
        offset_ms = self._ecg_plot._offset_ms
        distance_ms = 1000
        move_to_ms = offset_ms - distance_ms
        self._update_scroll_button_time_text(move_to_ms)
        pass
    def _on_forward(self, sender, app_data):
        print(f"on_forward: {sender}, {app_data}")
        offset_ms = self._ecg_plot._offset_ms
        distance_ms = 1000
        move_to_ms = offset_ms + distance_ms
        self._update_scroll_button_time_text(move_to_ms)
        pass
    def _on_fast_forward(self, sender, app_data):
        print(f"on_fast_forward: {sender}, {app_data}")
        offset_ms = self._ecg_plot._offset_ms
        distance_ms = 10000
        move_to_ms = offset_ms + distance_ms
        self._update_scroll_button_time_text(move_to_ms)
        pass
    def _on_fast_forward_30(self, sender, app_data):
        print(f"on_fast_forward_30: {sender}, {app_data}")
        start_ms = self._ecg_plot._start_ms
        end_ms = self._ecg_plot._end_ms
        if start_ms == 0 and end_ms == 0:
            return
        duration_ms = end_ms - start_ms
        if duration_ms == 0:
            return
        offset_ms = self._ecg_plot._offset_ms
        distance_ms = int(duration_ms * 0.01)
        move_to_ms = offset_ms + distance_ms
        self._update_scroll_button_time_text(move_to_ms)
        pass
    def _on_set_end(self, sender, app_data):
        print(f"on_set_end: {sender}, {app_data}")
        start_ms = self._ecg_plot._start_ms
        end_ms = self._ecg_plot._end_ms
        if start_ms == 0 and end_ms == 0:
            return
        seconds = self._ecg_plot.get_seconds()
        move_to_ms:int = end_ms - int(seconds * 1000)
        self._update_scroll_button_time_text(move_to_ms)
        pass
    def _on_jump(self, sender=None, app_data=None):
        start_ms = self._ecg_plot._start_ms
        end_ms = self._ecg_plot._end_ms
        if start_ms == 0 and end_ms == 0:
            show_dialog(tr("common.tip"), tr("common.open_file_first"))
            return
        show_jump_dialog(
            current_ms=int(self._ecg_plot._offset_ms),
            start_ms=int(start_ms),
            end_ms=int(end_ms),
            format_time=lambda t: self._ecg_plot.format_abs_time(t, False),
            on_jump=self._update_scroll_button_time_text,
        )
    def _on_set_play_backward(self, sender, app_data):
        print(f"_on_set_play_backward: {sender}, {app_data}")
        if self._play_direction == -1:
            return
        self._play_direction = -1
        self._play_timer_start_ms = int(time.time() * 1000)
        self._play_offset_start_ms = self._ecg_plot._offset_ms
        self._ecg_plot.set_play_direction(-1)
        pass
    def _on_set_play_forward(self, sender, app_data):
        print(f"_on_set_play_forward: {sender}, {app_data}")
        if self._play_direction == 1:
            return
        self._play_direction = 1
        self._play_timer_start_ms = int(time.time() * 1000)
        self._play_offset_start_ms = self._ecg_plot._offset_ms
        self._ecg_plot.set_play_direction(1)
        pass
    def _on_set_stop(self, sender, app_data):
        print(f"on_set_stop: {sender}, {app_data}")
        self._play_direction = 0
        self._play_offset_start_ms = 0
        self._play_timer_start_ms = 0
        self._ecg_plot.set_play_direction(0)
        pass
    def _update_scroll_button_time_text(self,move_to_ms:int):
        need_update_str, move_to_start_ms, move_to_end_ms = self._ecg_plot.move_to_ms(move_to_ms)
        if not need_update_str:
            return
        # print(f"move_to_start_ms: {move_to_start_ms}, move_to_end_ms: {move_to_end_ms}")
        time_text = f"{self._ecg_plot.format_abs_time(move_to_start_ms)} ~ {self._ecg_plot.format_abs_time(move_to_end_ms)}"
        dpg.set_value("scroll_button_time_text", time_text)
        self._sync_h_scrollbar()
        pass
    def _build_h_scrollbar(self):
        """横向滚动条：表示当前窗口在整段记录中的位置（毫秒）。"""
        dpg.add_slider_int(
            tag=self._h_scroll_tag,
            label="##ecg_h_scrollbar",
            default_value=0,
            min_value=0,
            max_value=1,
            width=-1,
            height=18,
            clamped=True,
            no_input=True,
            format="",
            callback=self._on_h_scrollbar,
        )
        pass
    def _h_scroll_range(self) -> tuple[int, int, int]:
        """返回 (min_offset_ms, max_offset_ms, current_offset_ms)。"""
        start_ms = int(self._ecg_plot._start_ms)
        end_ms = int(self._ecg_plot._end_ms)
        win_ms = max(int(self._ecg_plot.get_seconds() * 1000), 1)
        if end_ms <= start_ms:
            return start_ms, start_ms, start_ms
        max_off = max(end_ms - win_ms, start_ms)
        cur = int(self._ecg_plot._offset_ms)
        if cur < start_ms:
            cur = start_ms
        if cur > max_off:
            cur = max_off
        return start_ms, max_off, cur
    def _sync_h_scrollbar(self):
        if not dpg.does_item_exist(self._h_scroll_tag):
            return
        min_off, max_off, cur = self._h_scroll_range()
        self._h_scroll_syncing = True
        try:
            range_key = (min_off, max_off if max_off > min_off else min_off + 1)
            if self._h_scroll_last_range != range_key:
                dpg.configure_item(
                    self._h_scroll_tag,
                    min_value=range_key[0],
                    max_value=range_key[1],
                    enabled=(max_off > min_off),
                )
                self._h_scroll_last_range = range_key
            if dpg.get_value(self._h_scroll_tag) != cur:
                dpg.set_value(self._h_scroll_tag, cur)
        finally:
            self._h_scroll_syncing = False
    def _on_h_scrollbar(self, sender, app_data):
        if self._h_scroll_syncing:
            return
        self._ecg_plot.set_drag_resampling(True)
        self._update_scroll_button_time_text(int(app_data))
        # 与鼠标拖动一致：只打脏标记，主循环按帧率重绘
        self._ecg_plot.mark_drag_waves_dirty()
    def _update_h_scrollbar_frame(self):
        """每帧：滑条状态与波形拖动收尾；滚动条位置与 offset 同步。"""
        if not dpg.does_item_exist(self._h_scroll_tag):
            return
        slider_active = bool(dpg.is_item_active(self._h_scroll_tag))
        mouse_drag = self._ecg_plot.is_drag_scrolling()
        if slider_active:
            if not self._ecg_plot._drag_fast_resample:
                self._ecg_plot.set_drag_resampling(True)
        elif not mouse_drag and self._ecg_plot._drag_fast_resample:
            self._ecg_plot.set_drag_resampling(False)
        if not slider_active:
            self._sync_h_scrollbar()
    def _build_scroll_button(self):
        with dpg.group(horizontal=True):
            dpg.add_text("00:00:00.000 ~ 00:00:00.000",tag="scroll_button_time_text")
            dpg.add_text("|")
            dpg.add_button(label="|<", callback=self._on_set_start)
            dpg.add_button(label="1%<", callback=self._on_fast_backward_30)
            dpg.add_button(label="10s<", callback=self._on_fast_backward)
            dpg.add_button(label="1s<", callback=self._on_backward)
            dpg.add_button(label="1s>", callback=self._on_forward)
            dpg.add_button(label="10s>", callback=self._on_fast_forward)
            dpg.add_button(label="1%>", callback=self._on_fast_forward_30)
            dpg.add_button(label=">|", callback=self._on_set_end)
            dpg.add_button(label=tr("common.jump"), callback=self._on_jump)
            dpg.add_button(label="<Play", callback=self._on_set_play_backward)
            dpg.add_button(label="Play>", callback=self._on_set_play_forward)
            dpg.add_button(label="Stop", callback=self._on_set_stop)
        pass
    def _build_plot_set_ui(self):
        speed = self._ecg_plot.get_speed()
        gain = self._ecg_plot.get_gain()
        lead_high = self._ecg_plot.get_lead_high_mm()
        grid_show = self._ecg_plot.get_grid_show()
        
        with dpg.group(horizontal=True):
            dpg.add_text(tr("plot.022"), )
            dpg.add_text("0", tag="seconds_text")
            dpg.add_text(" | ",)  # 分隔符
            # dpg.add_text("走速：", color=(128, 128, 128, 255))
            self.combo_speed = dpg.add_combo(
                items=["12.5", "25", "50","100"],
                label="mm/s",
                default_value=f"{speed}",
                width=50,
                callback=self._on_dropdown_select_speed
            )
            dpg.add_text("|", color=(128, 128, 128, 255))  # 分隔符
            # dpg.add_text("增益：", color=(128, 128, 128, 255))
            self.combo_gain = dpg.add_combo(
                items=["5", "10", "20"],
                label="mm/mV",
                default_value=f"{gain}",
                width=50,
                callback=self._on_dropdown_select_gain
            )
            dpg.add_text("|", )  # 分隔符
            # dpg.add_text("缩放：", color=(128, 128, 128, 255))
            self.combo_level = dpg.add_combo(
                items=[tr("plot.019"), tr("plot.020"), tr("plot.021")],
                label="",
                default_value=(
                    tr("plot.020") if self._level == 0
                    else tr("plot.019") if self._level == -1
                    else tr("plot.021")
                ),
                width=50,
                callback=self._on_dropdown_select_level
            )
            dpg.add_text("|", )  # 分隔符
            dpg.add_text(tr("plot.023"), )
            self.combo_lead_high = dpg.add_combo(
                items=["20", "40", "60", "80"],
                label="mm",
                default_value=f"{lead_high}",
                width=50,
                callback=self._on_dropdown_select_lead_high
            )
            dpg.add_text("|", )  # 分隔符

            self.combo_grid_show = dpg.add_checkbox(
                label=tr("plot.024"),
                default_value=grid_show,
                callback=self._on_dropdown_select_grid_show
            )
            dpg.add_text("|", )  # 分隔符
            dpg.add_text("FPS:", )
            dpg.add_text("0", tag="fps_text")
            with dpg.group(horizontal=True, tag="drag_fps_group",show=False):
                dpg.add_text("|", )
                dpg.add_text(tr("plot.025"), )
                self.combo_drag_fps = dpg.add_combo(
                    items=["15", "30", "60", "90", "120"],
                    label="Hz",
                    default_value=f"{int(self._ecg_plot.get_drag_refresh_fps())}",
                    width=50,
                    callback=self._on_dropdown_select_drag_fps,
                )
            # dpg.add_text("|", color=(128, 128, 128, 255))  # 分隔符
            # dpg.add_text("DPI:", color=(128, 128, 128, 255))
            # dpg.add_input_int(
            #     width=80,
            #     # label="DPI",
            #     callback=self.on_input_float,
            #     # format="%.06f",
            #     tag="dpi_input_float",
            #     default_value=self.dpi
            # )

            pass
    def _on_dropdown_select_drag_fps(self, sender, app_data):
        try:
            fps = float(app_data)
        except (TypeError, ValueError):
            return
        self._ecg_plot.set_drag_refresh_fps(fps)

    def _channel_check_tag(self, name: str) -> str:
        safe = "".join(c if c.isalnum() else "_" for c in str(name))
        return f"ecg_ch_vis_{safe}"

    def _build_channel_visibility_ui(self) -> None:
        with dpg.group(horizontal=True, tag="channel_visibility_bar", show=self._show_channel_visibility_bar):
            dpg.add_text(tr("plot.026"))
            dpg.add_button(
                label=tr("common.select_all"),
                width=44,
                callback=lambda: self._on_channel_vis_all(True),
            )
            dpg.add_button(
                label=tr("plot.027"),
                width=44,
                callback=lambda: self._on_channel_vis_invert(),
            )
            dpg.add_text("|")
            with dpg.group(horizontal=True, tag="channel_visibility_checks"):
                dpg.add_text(tr("plot.028"), tag="channel_visibility_empty")

    def _rebuild_channel_visibility_ui(self) -> None:
        host = "channel_visibility_checks"
        if not dpg.does_item_exist(host):
            return
        children = dpg.get_item_children(host, 1) or []
        for child in children:
            if dpg.does_item_exist(child):
                dpg.delete_item(child)
        self._channel_check_tags = {}
        options = self._ecg_plot.get_channel_display_options()
        if not options:
            dpg.add_text(tr("plot.028"), tag="channel_visibility_empty", parent=host)
            return
        for name, visible in options:
            tag = self._channel_check_tag(name)
            # 同名冲突时追加序号
            base = tag
            n = 2
            while dpg.does_item_exist(tag):
                tag = f"{base}_{n}"
                n += 1
            self._channel_check_tags[name] = tag

            def _make_cb(channel_name: str):
                return lambda sender, app_data: self._on_channel_vis_toggle(
                    channel_name, bool(app_data)
                )

            dpg.add_checkbox(
                label=name,
                tag=tag,
                default_value=bool(visible),
                parent=host,
                callback=_make_cb(name),
            )
        if dpg.does_item_exist(_CHANNEL_SELECT_HOST):
            self._fill_channel_select_checks()

    def _on_channel_vis_toggle(self, name: str, visible: bool) -> None:
        self._ecg_plot.set_channel_visible(name, visible)
        tag = self._channel_check_tags.get(name)
        if tag and dpg.does_item_exist(tag):
            dpg.set_value(tag, bool(visible))
        self._sync_channel_select_dialog()

    def _on_channel_vis_all(self, visible: bool) -> None:
        self._ecg_plot.set_all_channels_visible(visible)
        for name, tag in self._channel_check_tags.items():
            if dpg.does_item_exist(tag):
                dpg.set_value(tag, bool(visible))
        self._sync_channel_select_dialog()

    def _on_channel_vis_invert(self) -> None:
        self._ecg_plot.invert_channel_visibility()
        for name, visible in self._ecg_plot.get_channel_display_options():
            tag = self._channel_check_tags.get(name)
            if tag and dpg.does_item_exist(tag):
                dpg.set_value(tag, bool(visible))
        self._sync_channel_select_dialog()

    def _dialog_channel_check_tag(self, name: str) -> str:
        safe = "".join(c if c.isalnum() else "_" for c in str(name))
        return f"dialog_ch_vis_{safe}"

    def _fill_channel_select_checks(self) -> None:
        host = _CHANNEL_SELECT_HOST
        if not dpg.does_item_exist(host):
            return
        for child in dpg.get_item_children(host, 1) or []:
            if dpg.does_item_exist(child):
                dpg.delete_item(child)
        self._dialog_channel_check_tags = {}
        options = self._ecg_plot.get_channel_display_options()
        if not options:
            dpg.add_text(tr("plot.028"), parent=host)
            return

        def _make_cb(channel_name: str):
            return lambda sender, app_data: self._on_channel_vis_toggle(
                channel_name, bool(app_data)
            )

        row_n = 4
        for start in range(0, len(options), row_n):
            with dpg.group(horizontal=True, parent=host):
                for name, visible in options[start : start + row_n]:
                    tag = self._dialog_channel_check_tag(name)
                    base = tag
                    n = 2
                    while dpg.does_item_exist(tag):
                        tag = f"{base}_{n}"
                        n += 1
                    self._dialog_channel_check_tags[name] = tag
                    dpg.add_checkbox(
                        label=name,
                        tag=tag,
                        default_value=bool(visible),
                        callback=_make_cb(name),
                    )

    def _sync_channel_select_dialog(self) -> None:
        if not dpg.does_item_exist(_CHANNEL_SELECT_DIALOG):
            return
        options = self._ecg_plot.get_channel_display_options()
        if len(options) != len(self._dialog_channel_check_tags):
            self._fill_channel_select_checks()
            return
        for name, visible in options:
            tag = self._dialog_channel_check_tags.get(name)
            if tag and dpg.does_item_exist(tag):
                dpg.set_value(tag, bool(visible))

    def open_channel_select_dialog(self, sender=None, app_data=None) -> None:
        data = self._ecg_plot.get_data()
        if data is None or not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        if dpg.does_item_exist(_CHANNEL_SELECT_DIALOG):
            dpg.delete_item(_CHANNEL_SELECT_DIALOG)
        options = self._ecg_plot.get_channel_display_options()
        vw = dpg.get_viewport_client_width() or 800
        vh = dpg.get_viewport_client_height() or 600
        dlg_w = 460
        rows = max((len(options) + 3) // 4, 1)
        dlg_h = min(480, 148 + 28 * rows)
        pos = [max(0, (vw - dlg_w) // 2), max(0, (vh - dlg_h) // 2)]

        def _close() -> None:
            if dpg.does_item_exist(_CHANNEL_SELECT_DIALOG):
                dpg.delete_item(_CHANNEL_SELECT_DIALOG)

        with dpg.window(
            tag=_CHANNEL_SELECT_DIALOG,
            label=tr("plot.088"),
            modal=True,
            width=dlg_w,
            height=dlg_h,
            pos=pos,
            no_collapse=True,
            on_close=_close,
        ):
            with dpg.group(horizontal=True):
                dpg.add_button(
                    label=tr("common.select_all"),
                    width=72,
                    callback=lambda: self._on_channel_vis_all(True),
                )
                dpg.add_button(
                    label=tr("plot.027"),
                    width=72,
                    callback=self._on_channel_vis_invert,
                )
            dpg.add_spacer(height=6)
            with dpg.child_window(
                tag=_CHANNEL_SELECT_HOST,
                width=dlg_w - 36,
                height=max(36, 8 + 28 * rows),
                border=False,
            ):
                pass
            self._fill_channel_select_checks()
            dpg.add_spacer(height=8)
            dpg.add_button(label=tr("common.ok"), width=80, callback=lambda: _close())
        dpg.set_item_pos(_CHANNEL_SELECT_DIALOG, pos)
    def _update(self,window_width: int, window_height: int):
        w, h = dpg.get_item_rect_size(self.get_ecg_page_tag())
        
        if w is None or h is None:
            return
        # self._ecg_plot.set_gain(self._gain)
        # self._ecg_plot.set_speed(self._speed)
        # self._ecg_plot.set_lead_high_mm(self._lead_high_mm)
        # self._ecg_plot.set_grid_show(self._grid_show)
        seconds = self._ecg_plot.get_seconds()
        dpg.set_value("seconds_text", f"{seconds:.1f} s")
        self._play_timer.countNum(1)
        self._background_timer.countNum(1)
        self._ecg_plot._update()
        self._update_h_scrollbar_frame()
        self._ann_list.tick()
        pass
    def _update_fps(self, fps: float):
        dpg.set_value("fps_text", f"{fps:.1f}")
        pass
    def _destroy(self):
        self._ecg_plot._destroy()
        pass
    def get_ecg_page_tag(self) -> str:
        return self._ecg_page_tag
    def open_csv(self):
        # from tkinter import filedialog

        def open_csv_file():
            file_path = filedialog.askopenfilename(
                title=tr("plot.029"),
                filetypes=[(tr("plot.030"), "*.csv")]
            )
            if file_path:
                messagebox.showinfo(tr("common.tip"), tr("plot.031").format(file_path))
            else:
                messagebox.showinfo(tr("common.tip"), tr("plot.032"))

        open_csv_file()

    def open_single_file(self,extension:Iterable[tuple[str, str | list[str] | tuple[str, ...]]] | None = None):
        print("open_single_file")
        
        file_path = filedialog.askopenfilename(
            title=tr("dialog.079"),
            filetypes=extension
        )
        if file_path:
            messagebox.showinfo(tr("common.tip"), tr("plot.031").format(file_path))
        else:
            messagebox.showinfo(tr("common.tip"), tr("plot.032"))
        return file_path

    def open_demo_file(self)->DataSource|None:
        data_source_class = DataSourceClass.ECG_12BIT_TXT
        data_source_class = DataSourceClass.AHA_TXT
        data_source_class = DataSourceClass.WFDB
        # data_source_class = DataSourceClass.WFDB_ONLINE
        if data_source_class == DataSourceClass.ECG_12BIT_TXT:
            return self.open_txt12bit_file("12lead_500hz_12bit.ecg")
        elif data_source_class == DataSourceClass.AHA_TXT:
            file_path = os.path.join("database", "aha_txt", "1001.txt")
            return self.open_aha_txt_file(file_path)
        elif data_source_class == DataSourceClass.WFDB:
            record_name = '100'
            dir_path = MITDB_DIR
            # return self.open_wfdb_file("100", MITDB_DIR)
            # record_name = 'bidmc01'
            # dir_path = BIDMC_DIR
            return self.open_wfdb_file(record_name, dir_path)
        elif data_source_class == DataSourceClass.WFDB_ONLINE:
            record_name = '100'
            pn_dir = "mitdb"
            record_name = 'A0001'
            pn_dir = 'challenge-2020/training/cpsc_2018/g1'
            return self.open_wfdb_from_physionet(record_name, pn_dir)
        else:
            return None
    def open_wfdb_from_physionet(self, record_name: str, pn_dir: str) -> DataSourceWfdb | None:
        print(f"正在解析 WFDB: {pn_dir} / {record_name}")
        data_source = DataSourceWfdb()
        ok = data_source.load_from_physionet(record_name, pn_dir)
        return data_source if ok else None
    def open_wfdb_file(self, record_name: str, dir_path: str = MITDB_DIR) -> DataSourceWfdb | None:
        print(f"正在解析 WFDB: {dir_path} / {record_name}")
        data_source = DataSourceWfdb()
        ok = data_source.load(record_name, dir_path)
        return data_source if ok else None
    def open_aha_txt_file(self,file_path:str)->DataSourceAhaTxt|None:
        print(f"正在解析文件: {file_path}")
        data_source = DataSourceAhaTxt()
        ok = data_source.load(file_path)
        return data_source if ok else None
    def open_txt12bit_file(self,file_path:str)->DataSourceEcgFileTxt12bit|None:
        print(f"正在解析文件: {file_path}")
        data_source = DataSourceEcgFileTxt12bit()
        ok = data_source.load(file_path)
        return data_source if ok else None
    def open_file(self, data_source: DataSource | None = None, app_data=None, user_data=None):
        print("open_file")
        if not isinstance(data_source, DataSource):
            data_source = user_data if isinstance(user_data, DataSource) else None
        if data_source is None:
            data_source = self.open_demo_file()
        if data_source is not None:
            show_dialog(tr("common.tip"), tr("plot.033"))
            self._ecg_plot.set_data(data_source)
            self._update_data_info()
        else:
            show_dialog(tr("common.tip"), tr("plot.034"))
        pass
    def _update_data_info(self):
        data_source = self._ecg_plot.get_data()
        if data_source is not None:
            names = data_source.get_all_data_names()
            names_str = ", ".join(names)
            seconds = (data_source.get_data_end_time_ms() - data_source.get_data_start_time_ms()) / 1000.0
            print(f"ecgpagedemo-_update_data_info----names: {names}")
            print(f"ecgpagedemo-_update_data_info----names_str: {names_str}")
            dpg.set_value("data_info_file_name_value", data_source.get_data_name())
            dpg.set_value("data_info_file_size_value", f"{data_source.get_data_file_size()/1024/1024:.2f}MB")
            dpg.set_value("data_info_file_class_value", data_source.get_data_source_class())
            # dpg.set_value("data_info_file_type_value", data_source.get_data_source_type())
            dpg.set_value("data_info_file_names_value", names_str)
            time_str = seconds_to_hmss_str(seconds)
            dpg.set_value("data_info_file_seconds_value", time_str)
            # dpg.set_value("data_info_file_path_value", data_source.get_data_path())
            self._sync_clean_ui()
        else:
            dpg.set_value("data_info_file_name_value", "")
            dpg.set_value("data_info_file_size_value", "")
            dpg.set_value("data_info_file_class_value", "")
            dpg.set_value("data_info_file_names_value", "")
            dpg.set_value("data_info_file_seconds_value", "")
            self._sync_clean_ui()
        self._bind_ann_list()
        pass

    def _bind_ann_list(self) -> None:
        data = self._ecg_plot.get_data()
        self._ann_list.bind(
            data,
            format_time=lambda t: self._ecg_plot.format_tick_time(int(t), True),
        )
        self._ecg_plot.set_selected_edit_index(None)

    def _on_ann_layer(self, layer: str) -> None:
        if layer != ANN_LAYER_EXTENDED:
            self._ecg_plot.set_selected_edit_index(None)

    def _on_ann_select(self, index: int | None) -> None:
        if index is None:
            self._ecg_plot.set_selected_edit_index(None)
            self._ecg_plot.refresh_waves(force=True)
            return
        items = self._ann_list.get_items()
        if index < 0 or index >= len(items):
            return
        if self._ann_list.is_extended():
            self._ecg_plot.set_selected_edit_index(index)
        else:
            self._ecg_plot.set_selected_edit_index(None)
        t_ms = items[index].get_annotation_time_start_ms()
        ok, start_ms, _end_ms = self._ecg_plot.center_on_ms(t_ms)
        if ok:
            self._update_scroll_button_time_text(start_ms)

    def _on_plot_edit_selected(self, index: int | None) -> None:
        self._ann_list.set_layer(ANN_LAYER_EXTENDED, wait_frame=False)
        self._ann_list.set_selected(index, scroll=index is not None)

    def _on_plot_original_selected(self, index: int) -> None:
        self._ann_list.set_layer(ANN_LAYER_ORIGINAL, wait_frame=False)
        self._ann_list.set_selected(index, scroll=True)

    def _on_ann_apply(self, index: int, name: str, time_ms: int) -> None:
        data = self._ecg_plot.get_data()
        if data is None or not self._ann_list.is_extended():
            return
        new_idx = data.update_edit_annotation(index, name=name, time_ms=time_ms)
        self._bind_ann_list()
        if new_idx >= 0:
            self._ann_list.set_selected(new_idx, scroll=True)
            self._ecg_plot.set_selected_edit_index(new_idx)
            ok, start_ms, _end = self._ecg_plot.center_on_ms(time_ms)
            if ok:
                self._update_scroll_button_time_text(start_ms)
    def exit_app(self):
        print("exit_app")
        self._ecg_plot.clear_data()
        dpg.stop_dearpygui()
        pass
    def about(self):
        show_about_dialog(self._APP_NAME, self._APP_VERSION, self._APP_DATE, self._APP_AUTHOR, self._APP_HOME)

    def open_file_properties(self, sender=None, app_data=None) -> None:
        data = self._ecg_plot.get_data()
        if data is None or not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        seconds = (
            data.get_data_end_time_ms() - data.get_data_start_time_ms()
        ) / 1000.0
        size = int(data.get_data_file_size() or 0)
        if size >= 1024 * 1024:
            size_text = f"{size / 1024 / 1024:.2f} MB"
        elif size >= 1024:
            size_text = f"{size / 1024:.1f} KB"
        else:
            size_text = f"{size} B"
        names = ", ".join(data.get_data_wave_name_list()) or data.get_data_source_type()
        rows: list[tuple[str, str]] = [
            (tr("plot.008"), data.get_data_name()),
            (tr("plot.009"), size_text),
            (tr("plot.010"), data.get_data_source_class()),
            (tr("plot.011"), seconds_to_hmss_str(seconds)),
            (tr("plot.012"), names),
            (tr("file.002"), self._ecg_plot.get_clean_session().status_text()),
        ]
        if data.has_original_annotations():
            parts = [
                f"{name} {tr('file.006').format(n)}"
                for name, n in data.original_annotation_counts()
            ]
            rows.append((tr("file.003"), ", ".join(parts)))
            rows.append((tr("file.007"), data.get_original_ann_source() or tr("common.none")))
        edit_n = len(data.get_edit_items())
        if edit_n:
            rows.append(
                (
                    tr("file.004"),
                    f"{data.get_edit_display_name()} {tr('file.006').format(edit_n)}",
                )
            )
            rows.append((tr("file.008"), data.get_edit_ann_source() or tr("common.none")))
        show_file_properties_dialog(rows)

    def _on_clean_user_guide(self, sender=None, app_data=None) -> None:
        open_clean_user_guide_in_browser()

    def none_callback(self):
        print("none_callback")
        pass
    def set_default_theme(self):
        print("set_default_theme")
        pass
    
    def open_theme_dialog(self):
        
        def apply_theme(c: MonitorThemeColors):
            print(f"apply_theme: {c}")
            pass

        show_monitor_theme_dialog(on_apply=apply_theme)

    def open_screen_config_dialog(self) -> None:
        app = ScreenConfigSettingApp()
        refresh = lambda: self._ecg_plot.apply_screen_dpi_from_file()
        app.show_modal(on_closed=refresh, on_after_save=refresh)

    def _apply_system_settings(self) -> None:
        self._ecg_plot.apply_screen_dpi_from_file()
        self._ecg_plot.refresh_waves(force=True)

    def open_system_settings_dialog(self) -> None:
        show_system_config_dialog(
            on_applied=self._apply_system_settings,
            on_open_screen_calibration=self.open_screen_config_dialog,
            on_open_theme_colors=self.open_theme_dialog,
        )

    def set_dark_theme(self):
        print("set_dark_theme")
        pass
    def set_light_theme(self):
        print("set_light_theme")
        pass
    def close_file(self):
        print("close_file")
        self._ecg_plot.clear_data()
        self._update_data_info()
        pass

    def export_file(self, sender=None, app_data=None):
        open_export_dialog_for_data(
            self._ecg_plot.get_data(),
            clean_session=self._ecg_plot.get_clean_session(),
        )

    def export_ann_file(self, sender=None, app_data=None):
        open_export_ann_dialog_for_data(self._ecg_plot.get_data())

    def export_extended_ann_file(self, sender=None, app_data=None):
        """导出扩展标记（EDIT 行）。"""
        data = self._ecg_plot.get_data()
        if data is None or not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        if not data.get_edit_items():
            show_dialog(tr("common.tip"), tr("plot.035"))
            return
        open_export_ann_dialog_for_data(data, default_layer=ANN_LAYER_EXTENDED)

    def export_ibi_file(self, sender=None, app_data=None):
        """导出扩展标记中的 IBI（不新生成）。"""
        data = self._ecg_plot.get_data()
        if data is None or not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        try:
            preview = data.resolve_ibi_series()
        except Exception as exc:
            show_dialog(tr("common.tip"), str(exc))
            return
        record = (data.get_data_name() or "ecg").strip() or "ecg"
        default_name = f"{record}_ibi.csv"
        path = filedialog.asksaveasfilename(
            title=tr("plot.036"),
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV", "*.csv"), ("IBI", "*.ibi"), (tr("dialog.137"), "*.*")],
        )
        if not path:
            return
        try:
            result = data.export_ibi_to_csv(path)
        except Exception as exc:
            show_dialog(tr("plot.037"), str(exc))
            return
        n = int(result.get("n", 0))
        mean_ibi = float(result["ibi_s"].mean()) if n else 0.0
        show_dialog(
            tr("plot.038"),
            tr("plot.039").format(n, mean_ibi, result['path']),
            width=360,
            height=140,
        )

    def generate_rr_from_annotations(self, sender=None, app_data=None):
        """文件菜单：用已有心拍标记 + wfdb.calc_rr 生成 RR（不过滤）。"""
        data = self._ecg_plot.get_data()
        if data is None:
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        try:
            result = data.compute_rr_from_annotations(rr_units="seconds")
        except Exception as exc:
            show_dialog(tr("plot.040"), str(exc))
            return
        rr = result["rr"]
        time_s = result["time_s"]
        record = (data.get_data_name() or "ecg").strip() or "ecg"
        default_name = f"{record}_rr.csv"
        path = filedialog.asksaveasfilename(
            title=tr("plot.041"),
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV", "*.csv"), (tr("dialog.137"), "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                f.write("Time,IBI\n")
                for t, ibi in zip(time_s, rr):
                    f.write(f"{float(t):.3f},{float(ibi):.3f}\n")
        except OSError as exc:
            show_dialog(tr("plot.042"), str(exc))
            return
        n = len(rr)
        mean_rr = float(rr.mean()) if n else 0.0
        show_dialog(
            tr("plot.043"),
            tr("plot.044").format(result['source'], result['n_beats'], n, mean_rr, path),
            width=360,
            height=140,
        )

    def open_wfdb_dialog(self, sender=None, app_data=None):
        def on_loaded(data: DataSource) -> None:

            self._ecg_plot.set_data(data)
            self._update_data_info()
            # 等通道 theme 建完再弹窗，避免与 DPG 创建重入冲突
            def _ok() -> None:
                show_dialog(tr("common.tip"), tr("plot.033"))
                return None

            schedule_ui_defer(_ok, frames=3)

        show_open_wfdb_dialog(on_loaded)

    def open_txt_dialog(self, sender=None, app_data=None):
        def on_loaded(data: DataSource) -> None:
            self._ecg_plot.set_data(data)
            self._update_data_info()
            show_dialog(tr("common.tip"), tr("plot.033"))

        show_open_txt_dialog(on_loaded)

    def open_ecgdatakit_dialog(self, sender=None, app_data=None):
        def on_loaded(data: DataSource) -> None:
            self._ecg_plot.set_data(data)
            self._update_data_info()
            show_dialog(tr("common.tip"), tr("plot.033"))

        show_open_ecgdatakit_dialog(on_loaded)

    def import_ann_dialog(self, sender=None, app_data=None):
        data = self._ecg_plot.get_data()

        def on_imported() -> None:
            if data is not None:
                self._ecg_plot.set_data(data)
                self._update_data_info()
                show_dialog(tr("common.tip"), tr("plot.045"))
            else:
                show_dialog(tr("common.tip"), tr("plot.046"))

        open_import_ann_dialog_for_data(data, on_imported)

    def import_wfdb_ann_dialog(self, sender=None, app_data=None):
        data = self._ecg_plot.get_data()

        def on_imported(layer: str, count: int, exts: list[str]) -> None:
            if data is None:
                show_dialog(tr("common.tip"), tr("plot.046"))
                return
            extended = layer == ANN_LAYER_EXTENDED
            self._ecg_plot.set_annotation_visibility(original=True, edit=True)
            self._ecg_plot.set_data(data)
            self._update_data_info()
            self._ann_list.set_collapsed(False)
            self._ann_list.set_layer(
                ANN_LAYER_EXTENDED if extended else ANN_LAYER_ORIGINAL
            )
            where = tr("dialog.118") if extended else tr("dialog.117")
            show_dialog(
                tr("common.tip"),
                tr("plot.047").format(count, where, ', '.join(exts)),
            )

        open_import_wfdb_ann_dialog_for_data(data, on_imported)

    def import_ibi_dialog(self, sender=None, app_data=None):
        """导入 IBI/RR CSV，写入扩展标记行显示。"""
        data = self._ecg_plot.get_data()
        if data is None or not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        path = filedialog.askopenfilename(
            title=tr("plot.048"),
            filetypes=[
                ("CSV / IBI", "*.csv;*.ibi;*.txt"),
                (tr("dialog.137"), "*.*"),
            ],
        )
        if not path:
            return
        try:
            n = data.import_ibi_as_edit(path, display_name="IBI")
        except Exception as exc:
            show_dialog(tr("dialog.089"), str(exc))
            return
        self._ecg_plot.set_annotation_visibility(original=True, edit=True)
        self._ecg_plot.set_data(data)
        self._update_data_info()
        self._ann_list.set_collapsed(False)
        self._ann_list.set_layer(ANN_LAYER_EXTENDED)
        show_dialog(tr("common.tip"), tr("plot.049").format(n))

    def open_ibi_clean_dialog(self, sender=None, app_data=None) -> None:
        """处理菜单：IBI 整理（hrvas 检测/替换/去趋势）。"""
        if not is_hrvas_available():
            show_dialog(tr("common.tip"), hrvas_unavailable_reason())
            return
        data = self._ecg_plot.get_data()
        if data is None or not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return

        def _load_series() -> tuple:
            series = ibi_from_edit_items(data.get_edit_items())
            if series is not None:
                return series[0], series[1], tr("plot.050")
            try:
                rr = data.compute_rr_from_annotations(rr_units="seconds")
            except Exception as exc:
                raise ValueError(
                    tr("plot.051").format(exc)
                ) from exc
            return rr["time_s"], rr["rr"], tr("plot.052").format(rr['source'])

        try:
            _t0, _i0, note = _load_series()
        except Exception as exc:
            show_dialog(tr("common.tip"), str(exc))
            return

        def _on_apply(params: IbiCleanParams) -> None:
            try:
                time_s, ibi_s, _ = _load_series()
                result = clean_ibi(time_s, ibi_s, params)
                n = data.apply_ibi_clean_to_edit(result, display_name="IBI")
            except Exception as exc:
                show_dialog(tr("plot.053"), str(exc))
                return
            self._ecg_plot.set_annotation_visibility(original=True, edit=True)
            self._ecg_plot.set_data(data)
            self._update_data_info()
            self._ann_list.set_collapsed(False)
            self._ann_list.set_layer(ANN_LAYER_EXTENDED)
            show_dialog(
                tr("plot.054"),
                tr("plot.055").format(n, result.n_outliers, result.n_removed, result.n_added, '是' if result.detrended else '否'),
                width=360,
                height=140,
            )

        show_ibi_clean_dialog(
            _on_apply,
            defaults=IbiCleanParams(),
            source_note=tr("plot.056").format(note, len(_t0)),
        )

    def edit_original_annotations(self, sender=None, app_data=None) -> None:
        data = self._ecg_plot.get_data()
        if data is None or not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        if not data.has_original_annotations():
            show_dialog(tr("common.tip"), tr("plot.057"))
            return
        n = data.copy_original_to_edit()
        self._ecg_plot.set_data(data)
        self._update_data_info()
        self._ann_list.set_collapsed(False)
        self._ann_list.set_layer(ANN_LAYER_EXTENDED)
        show_dialog(tr("common.tip"), tr("plot.058").format(n))

    def copy_ibi_from_annotations(self, sender=None, app_data=None) -> None:
        """文件菜单：用已加载标记计算 IBI，写入扩展标记显示。"""
        data = self._ecg_plot.get_data()
        if data is None or not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        beats = data.get_beat_items_for_rr()
        if len(beats) < 2:
            show_dialog(tr("common.tip"), tr("plot.059"))
            return
        try:
            result = data.copy_ibi_from_annotations(display_name="IBI")
        except Exception as exc:
            show_dialog(tr("plot.060"), str(exc))
            return
        n = int(result.get("n_written", 0))
        self._ecg_plot.set_annotation_visibility(original=True, edit=True)
        self._ecg_plot.set_data(data)
        self._update_data_info()
        self._ann_list.set_collapsed(False)
        self._ann_list.set_layer(ANN_LAYER_EXTENDED)
        show_dialog(
            tr("plot.061"),
            tr("plot.062").format(result['source'], result['n_beats'], n),
            width=360,
            height=120,
        )

    def clear_extended_annotations(self, sender=None, app_data=None) -> None:
        """文件菜单：清空扩展标记。"""
        data = self._ecg_plot.get_data()
        if data is None or not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        n = len(data.get_edit_items())
        if n == 0:
            show_dialog(tr("common.tip"), tr("dialog.122"))
            return
        cleared = data.clear_edit_annotations()
        self._ecg_plot.set_data(data)
        self._update_data_info()
        self._ann_list.set_layer(ANN_LAYER_EXTENDED)
        show_dialog(tr("common.tip"), tr("plot.063").format(cleared))

    def main_menu(self):
        with dpg.menu_bar(tag="main_menu"):
        #     with dpg.menu(label="  "):
        #         dpg.add_menu_item(label="  ", callback=self.none_callback)
            with dpg.menu(label=tr("common.file")):
                with dpg.menu(label=tr("common.open")):
                    # dpg.add_menu_item(label=tr("plot.064"), callback=self.open_file)
                    dpg.add_menu_item(label=tr("dialog.174"), callback=self.open_wfdb_dialog)
                    dpg.add_menu_item(label=tr("plot.065"), callback=self.open_txt_dialog)
                    dpg.add_menu_item(label=tr("plot.066"), callback=self.open_ecgdatakit_dialog)
                with dpg.menu(label=tr("common.import")):
                    dpg.add_menu_item(label=tr("plot.067"), callback=self.import_ann_dialog)
                    dpg.add_menu_item(label=tr("dialog.111"), callback=self.import_wfdb_ann_dialog)
                    dpg.add_menu_item(label=tr("plot.068"), callback=self.import_ibi_dialog)
                with dpg.menu(label=tr("common.export")):
                    dpg.add_menu_item(label=tr("plot.069"), callback=self.export_file)
                    dpg.add_menu_item(label=tr("plot.070"), callback=self.export_ann_file)
                    dpg.add_menu_item(
                        label=tr("plot.071"),
                        callback=self.export_extended_ann_file,
                    )
                    dpg.add_menu_item(label=tr("plot.072"), callback=self.export_ibi_file)
                    dpg.add_menu_item(
                        label=tr("plot.073"),
                        callback=self.generate_rr_from_annotations,
                    )
                dpg.add_menu_item(label=tr("plot.074"), callback=self.edit_original_annotations)
                dpg.add_menu_item(label=tr("plot.075"), callback=self.copy_ibi_from_annotations)
                dpg.add_menu_item(
                    label=tr("plot.076"),
                    callback=self.clear_extended_annotations,
                )
                dpg.add_menu_item(label=tr("file.001"), callback=self.open_file_properties)
                dpg.add_menu_item(label=tr("common.close"), callback=self.close_file)
            # with dpg.menu(label="主题"):
            #     dpg.add_menu_item(label="默认", callback=self.set_default_theme)
            #     dpg.add_menu_item(label="深色", callback=self.set_dark_theme)
            #     dpg.add_menu_item(label="浅色", callback=self.set_light_theme)
            with dpg.menu(label=tr("plot.077")):
                dpg.add_menu_item(label=tr("plot.078"), callback=self._on_clean_reset_raw)
                dpg.add_menu_item(label=tr("plot.079"), callback=self._on_clean_enable_menu)
                dpg.add_menu_item(label=tr("plot.080"), callback=self._on_clean_params)
                dpg.add_menu_item(label=tr("plot.081"), callback=self.open_ibi_clean_dialog)
            with dpg.menu(label=tr("plot.082")):
                dpg.add_menu_item(label=tr("plot.088"), callback=self.open_channel_select_dialog)
                dpg.add_menu_item(label=tr("plot.083"), callback=self.open_system_settings_dialog)
                dpg.add_menu_item(label=tr("plot.084"), callback=self.open_screen_config_dialog)
                # dpg.add_menu_item(label=tr("plot.085"), callback=self.open_theme_dialog)
            with dpg.menu(label=tr("plot.086")):
                dpg.add_menu_item(
                    label=tr("plot.087"),
                    callback=self._on_clean_user_guide,
                )
                dpg.add_menu_item(label=tr("common.about"), callback=self.about)




APP_AUTHOR = "Liu Chang"
APP_HOME = "https://github.com/newliuli/py_ecg_plot"
APP_VERSION = "0.12.0"
APP_DATE = "20261208"
APP_NAME = "EcgPlotDemo"

def run_ecg_plot_demo():
    ecg_plot_app = DpgApp(EcgPageDemo(APP_NAME, APP_VERSION, APP_DATE, APP_AUTHOR, APP_HOME))
    ecg_plot_app.run()

if __name__ == "__main__":
    run_ecg_plot_demo()
