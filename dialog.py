from pathlib import Path
from typing import Any, Callable
import threading
import time

import dearpygui.dearpygui as dpg
from tkinter import filedialog

from data_source import (
    ANN_FILE_FORMAT_ATM,
    ANN_FILE_FORMAT_SIMPLE,
    ANN_LAYER_EXTENDED,
    ANN_LAYER_ORIGINAL,
    ANN_TIME_FORMAT_MS,
    ANN_TIME_FORMAT_S,
    ANN_TIME_FORMAT_STR,
    DATA_GROUP_ECG,
    DataSource,
    DataSourceEcgDataKit,
    TXT_KIND_AHA,
    TXT_KIND_SIGNAL,
    WAVE_UNIT_MV,
    WAVE_UNIT_UV,
    analyze_txt_file,
    load_txt_file,
    resolve_wave_data_group,
)
from ecg_helper import seconds_to_hms_str, seconds_to_hmss_str
from wfdb_helper import (
    MITDB_DIR,
    WFDB_ANN_CHOICES,
    annotator_ext_from_menu_label,
    annotator_menu_label,
    get_local_annotators,
    read_record_fs,
)
from wfdb_manager import (
    catalog_access_policies,
    catalog_item_detail,
    catalog_item_label,
    catalog_item_topics,
    catalog_item_url,
    catalog_resource_types,
    download_online_db_catalog,
    filter_online_db_catalog,
    format_file_status,
    get_physionet_annotators,
    directory_ann_exts,
    inspect_local_record,
    is_placeholder_record,
    list_local_records,
    locate_open_record,
    present_ann_exts,
    record_base_path,
    list_online_records,
    load_local_record,
    load_online_db_catalog,
    load_online_record,
    load_last_open_mode,
    load_recent_local_dirs,
    load_recent_online_dbs,
    remember_local_dir,
    remember_online_db,
    remember_open_mode,
)
from i18n import tr

def show_dialog(title: str, message: str, width: int = 250, height: int = 120):
    if dpg.does_item_exist(title):
        dpg.delete_item(title)
    lines = str(message).splitlines() or [""]
    height = max(height, 80 + 22 * len(lines))
    width = max(width, min(560, 48 + 8 * max(len(line) for line in lines)))
    vw = dpg.get_viewport_client_width() or width
    vh = dpg.get_viewport_client_height() or height
    pos = [max(0, (vw - width) // 2), max(0, (vh - height) // 2)]
    with dpg.window(
        label=title,
        modal=True,
        tag=title,
        width=width,
        height=height,
        pos=pos,
    ):
        dpg.add_text(message)
        dpg.add_button(
            label=tr("common.ok"),
            callback=lambda: dpg.delete_item(title)
        )
        dpg.show_item(title)
        dpg.set_item_pos(title, pos)
    return title


FILE_PROPERTIES_TAG = "dialog_file_properties"


def show_file_properties_dialog(rows: list[tuple[str, str]]) -> None:
    """当前文件属性。rows 为 (标签, 内容)。"""
    if dpg.does_item_exist(FILE_PROPERTIES_TAG):
        dpg.delete_item(FILE_PROPERTIES_TAG)
    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = 560
    dlg_h = min(520, max(220, 96 + 28 * max(len(rows), 1)))
    pos = [max(0, (vw - dlg_w) // 2), max(0, (vh - dlg_h) // 2)]
    wrap = dlg_w - 190

    def _close() -> None:
        if dpg.does_item_exist(FILE_PROPERTIES_TAG):
            dpg.delete_item(FILE_PROPERTIES_TAG)

    with dpg.window(
        tag=FILE_PROPERTIES_TAG,
        label=tr("file.001"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=pos,
        no_collapse=True,
        on_close=_close,
    ):
        with dpg.table(
            header_row=False,
            policy=dpg.mvTable_SizingStretchProp,
            borders_innerH=True,
        ):
            dpg.add_table_column(init_width_or_weight=0.32)
            dpg.add_table_column(init_width_or_weight=0.68)
            for label, value in rows:
                with dpg.table_row():
                    dpg.add_text(label)
                    dpg.add_text(str(value), wrap=wrap)
        dpg.add_spacer(height=8)
        dpg.add_button(label=tr("common.ok"), width=80, callback=lambda: _close())
    dpg.set_item_pos(FILE_PROPERTIES_TAG, pos)


ABOUT_DIALOG_TAG = "dialog_about"


# (显示名, 许可证, 用途文案 key)。许可证取自已安装包的元数据；NeuroKit2 为上游 MIT；HRVAS 上游 README 声明 GPLv3。
_ABOUT_REQUIRED = (
    ("Dear PyGui", "MIT", "about.006"),
    ("WFDB", "MIT", "about.007"),
    ("NumPy", "BSD-3-Clause", "about.008"),
    ("pandas", "BSD-3-Clause", "about.009"),
    ("SciPy", "BSD-3-Clause", "about.010"),
    ("ecgdatakit", "Apache-2.0", "about.011"),
    ("Markdown", "BSD-3-Clause", "about.012"),
)
_ABOUT_OPTIONAL = (
    ("NeuroKit2", "MIT", "about.013"),
    ("HRVAS", "GPLv3", "about.014"),
)


def _format_app_date(raw: str) -> str:
    text = str(raw or "").strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def show_about_dialog(app_name: str, app_version: str, app_date: str, app_author: str, app_home: str) -> None:
    """关于：应用名、版本、日期、作者，以及必选/可选依赖库。"""
    if dpg.does_item_exist(ABOUT_DIALOG_TAG):
        dpg.delete_item(ABOUT_DIALOG_TAG)

    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w, dlg_h = 520, 460
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)
    wrap = dlg_w - 48

    def _close() -> None:
        if dpg.does_item_exist(ABOUT_DIALOG_TAG):
            dpg.delete_item(ABOUT_DIALOG_TAG)

    def _dep_lines(rows: tuple[tuple[str, str, str], ...]) -> None:
        for name, license_name, purpose_key in rows:
            license_text = tr(license_name) if license_name.startswith("about.") else license_name
            dpg.add_text(f"{name}    {license_text}    {tr(purpose_key)}", wrap=wrap)

    with dpg.window(
        tag=ABOUT_DIALOG_TAG,
        label=tr("common.about"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=_close,
    ):
        dpg.add_text(str(app_name or "").strip())
        dpg.add_text(tr("about.001").format(app_version))
        dpg.add_text(tr("about.002").format(_format_app_date(app_date)))
        dpg.add_text(tr("about.003").format(app_author))
        dpg.add_text(app_home, wrap=wrap)
        dpg.add_separator()
        dpg.add_text(tr("about.015"))
        with dpg.child_window(height=250, border=False):
            dpg.add_text(tr("about.004"))
            _dep_lines(_ABOUT_REQUIRED)
            dpg.add_spacer(height=8)
            dpg.add_text(tr("about.005"), wrap=wrap)
            _dep_lines(_ABOUT_OPTIONAL)
        dpg.add_button(label=tr("common.ok"), width=80, callback=lambda: _close())


class Toast:
    @staticmethod
    def show_toast(title: str, message: str):
        """显示提示消息（使用模态窗口）"""
        tag = "toast_modal"
        
        # 如果已存在，先删除
        if dpg.does_item_exist(tag):
            dpg.delete_item(tag)
        
        # 获取视口大小
        viewport_width = dpg.get_viewport_client_width()
        viewport_height = dpg.get_viewport_client_height()
        
        # 窗口大小
        window_width = 300
        window_height = 120
        
        # 计算居中位置
        pos_x = (viewport_width - window_width) // 2
        pos_y = (viewport_height - window_height) // 2
        
        def close_toast():
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)
        
        with dpg.window(
            modal=True,
            tag=tag,
            label=title,
            width=window_width,
            height=window_height,
            pos=[pos_x, pos_y],
            no_title_bar=False
        ):
            dpg.add_spacer(height=10)
            dpg.add_text(message, wrap=window_width - 40)
            dpg.add_spacer(height=10)
            with dpg.group(horizontal=True):
                dpg.add_spacer(width=window_width - 100)
                dpg.add_button(label=tr("common.ok"), width=60, callback=close_toast)
        
        print(f"{title}: {message}")  # 同时在控制台输出


JUMP_DIALOG_TAG = "dialog_jump_time"
JUMP_SLIDER_TAG = "dialog_jump_slider"
JUMP_H_TAG = "dialog_jump_h"
JUMP_M_TAG = "dialog_jump_m"
JUMP_S_TAG = "dialog_jump_s"
JUMP_PREVIEW_TAG = "dialog_jump_preview"
JUMP_KEY_HANDLER_TAG = "dialog_jump_key_handlers"


def _ms_to_hms(total_ms: int) -> tuple[int, int, int]:
    total_ms = max(0, int(total_ms))
    h = total_ms // 3_600_000
    m = (total_ms % 3_600_000) // 60_000
    s = (total_ms % 60_000) // 1000
    return h, m, s


def _hms_to_ms(h: int, m: int, s: int) -> int:
    return int(h) * 3_600_000 + int(m) * 60_000 + int(s) * 1000


def show_jump_dialog(
    *,
    current_ms: int,
    start_ms: int,
    end_ms: int,
    format_time: Callable[[int], str],
    on_jump: Callable[[int], None],
) -> None:
    """按当前记录时长选择跳转位置（相对文件起点的毫秒）。"""
    if dpg.does_item_exist(JUMP_DIALOG_TAG):
        dpg.delete_item(JUMP_DIALOG_TAG)
    if dpg.does_item_exist(JUMP_KEY_HANDLER_TAG):
        dpg.delete_item(JUMP_KEY_HANDLER_TAG)

    duration_ms = max(0, int(end_ms) - int(start_ms))
    duration_s = duration_ms // 1000
    rel_current = int(current_ms) - int(start_ms)
    if rel_current < 0:
        rel_current = 0
    if rel_current > duration_ms:
        rel_current = duration_ms
    rel_s = rel_current // 1000
    max_h = max(1, duration_s // 3600)

    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = min(620, max(520, vw - 80))
    dlg_h = 340
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)

    def _clamp_s(sec: int) -> int:
        if sec < 0:
            return 0
        if sec > duration_s:
            return duration_s
        return int(sec)

    def _apply_s(sec: int, *, from_slider: bool) -> None:
        sec = _clamp_s(sec)
        h, m, s = _ms_to_hms(sec * 1000)
        if from_slider:
            if dpg.does_item_exist(JUMP_H_TAG):
                dpg.set_value(JUMP_H_TAG, h)
                dpg.set_value(JUMP_M_TAG, m)
                dpg.set_value(JUMP_S_TAG, s)
        else:
            if dpg.does_item_exist(JUMP_SLIDER_TAG):
                dpg.set_value(JUMP_SLIDER_TAG, sec)
        if dpg.does_item_exist(JUMP_PREVIEW_TAG):
            dpg.set_value(JUMP_PREVIEW_TAG, format_time(int(start_ms) + sec * 1000))

    def on_slider(_, app_data) -> None:
        _apply_s(int(app_data), from_slider=True)

    def on_hms_changed(*_args) -> None:
        rel_ms = _hms_to_ms(
            int(dpg.get_value(JUMP_H_TAG) or 0),
            int(dpg.get_value(JUMP_M_TAG) or 0),
            int(dpg.get_value(JUMP_S_TAG) or 0),
        )
        sec = _clamp_s(rel_ms // 1000)
        _apply_s(sec, from_slider=False)
        if sec * 1000 != rel_ms:
            h, m, s = _ms_to_hms(sec * 1000)
            dpg.set_value(JUMP_H_TAG, h)
            dpg.set_value(JUMP_M_TAG, m)
            dpg.set_value(JUMP_S_TAG, s)

    def _step_by(delta_s: int) -> None:
        rel_ms = _hms_to_ms(
            int(dpg.get_value(JUMP_H_TAG) or 0),
            int(dpg.get_value(JUMP_M_TAG) or 0),
            int(dpg.get_value(JUMP_S_TAG) or 0),
        )
        sec = _clamp_s(rel_ms // 1000 + delta_s)
        h, m, s = _ms_to_hms(sec * 1000)
        dpg.set_value(JUMP_H_TAG, h)
        dpg.set_value(JUMP_M_TAG, m)
        dpg.set_value(JUMP_S_TAG, s)
        _apply_s(sec, from_slider=False)

    def _close_dialog() -> None:
        if dpg.does_item_exist(JUMP_KEY_HANDLER_TAG):
            dpg.delete_item(JUMP_KEY_HANDLER_TAG)
        if dpg.does_item_exist(JUMP_DIALOG_TAG):
            dpg.delete_item(JUMP_DIALOG_TAG)

    def on_ok() -> None:
        sec = _clamp_s(int(dpg.get_value(JUMP_SLIDER_TAG) or 0))
        on_jump(int(start_ms) + sec * 1000)
        _close_dialog()

    def on_cancel() -> None:
        _close_dialog()

    def on_key_press(_, app_data) -> None:
        if not dpg.does_item_exist(JUMP_DIALOG_TAG):
            return
        key = int(app_data)
        if key == dpg.mvKey_Up:
            _step_by(60)
        elif key == dpg.mvKey_Down:
            _step_by(-60)
        elif key == dpg.mvKey_Right:
            _step_by(1)
        elif key == dpg.mvKey_Left:
            _step_by(-1)

    h0, m0, s0 = _ms_to_hms(rel_s * 1000)
    with dpg.window(
        tag=JUMP_DIALOG_TAG,
        label=tr("common.jump"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=on_cancel,
    ):
        dpg.add_text(tr("dialog.001").format(format_time(int(start_ms)), format_time(int(end_ms))))
        dh, dm, ds = _ms_to_hms(duration_s * 1000)
        dpg.add_text(tr("dialog.002").format(dh, dm, ds))
        with dpg.group(horizontal=True):
            dpg.add_text(tr("dialog.003"))
            dpg.add_text(format_time(int(start_ms) + rel_s * 1000), tag=JUMP_PREVIEW_TAG)
        dpg.add_slider_int(
            tag=JUMP_SLIDER_TAG,
            label="",
            min_value=0,
            max_value=max(duration_s, 0),
            default_value=rel_s,
            width=dlg_w - 40,
            callback=on_slider,
        )
        field_w = 64
        btn_w = 30
        colon_w = 18
        with dpg.table(
            header_row=False,
            borders_innerH=False,
            borders_outerH=False,
            borders_innerV=False,
            borders_outerV=False,
            policy=dpg.mvTable_SizingFixedFit,
        ):
            dpg.add_table_column(width_fixed=True, init_width_or_weight=field_w)
            dpg.add_table_column(width_fixed=True, init_width_or_weight=colon_w)
            dpg.add_table_column(width_fixed=True, init_width_or_weight=field_w)
            dpg.add_table_column(width_fixed=True, init_width_or_weight=colon_w)
            dpg.add_table_column(width_fixed=True, init_width_or_weight=field_w)
            with dpg.table_row():
                dpg.add_text(tr("dialog.004"))
                dpg.add_text("")
                dpg.add_text(tr("dialog.005"))
                dpg.add_text("")
                dpg.add_text(tr("dialog.006"))
            with dpg.table_row():
                dpg.add_input_int(
                    tag=JUMP_H_TAG, label="", min_value=0, max_value=max_h,
                    default_value=h0, width=field_w, step=0, step_fast=0,
                    min_clamped=True, max_clamped=True, callback=on_hms_changed,
                )
                dpg.add_text(":")
                dpg.add_input_int(
                    tag=JUMP_M_TAG, label="", min_value=0, max_value=59,
                    default_value=m0, width=field_w, step=0, step_fast=0,
                    min_clamped=True, max_clamped=True, callback=on_hms_changed,
                )
                dpg.add_text(":")
                dpg.add_input_int(
                    tag=JUMP_S_TAG, label="", min_value=0, max_value=59,
                    default_value=s0, width=field_w, step=0, step_fast=0,
                    min_clamped=True, max_clamped=True, callback=on_hms_changed,
                )
            with dpg.table_row():
                with dpg.group(horizontal=True):
                    dpg.add_button(label="-", width=btn_w, callback=lambda: _step_by(-3600))
                    dpg.add_button(label="+", width=btn_w, callback=lambda: _step_by(3600))
                dpg.add_text("")
                with dpg.group(horizontal=True):
                    dpg.add_button(label="-", width=btn_w, callback=lambda: _step_by(-60))
                    dpg.add_button(label="+", width=btn_w, callback=lambda: _step_by(60))
                dpg.add_text("")
                with dpg.group(horizontal=True):
                    dpg.add_button(label="-", width=btn_w, callback=lambda: _step_by(-1))
                    dpg.add_button(label="+", width=btn_w, callback=lambda: _step_by(1))
        dpg.add_text(tr("dialog.007"))
        dpg.add_spacer(height=8)
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("common.jump"), width=80, callback=lambda: on_ok())
            dpg.add_button(label=tr("common.cancel"), width=80, callback=lambda: on_cancel())

    with dpg.handler_registry(tag=JUMP_KEY_HANDLER_TAG):
        dpg.add_key_press_handler(key=dpg.mvKey_Up, callback=on_key_press)
        dpg.add_key_press_handler(key=dpg.mvKey_Down, callback=on_key_press)
        dpg.add_key_press_handler(key=dpg.mvKey_Left, callback=on_key_press)
        dpg.add_key_press_handler(key=dpg.mvKey_Right, callback=on_key_press)


EXPORT_DIALOG_TAG = "dialog_export_csv"
EXPORT_DIR_TAG = "dialog_export_dir"
EXPORT_RECORD_TAG = "dialog_export_record"
EXPORT_SUFFIX_TAG = "dialog_export_suffix"
EXPORT_WAVE_PREVIEW_TAG = "dialog_export_wave_preview"
EXPORT_ANN_PREVIEW_TAG = "dialog_export_ann_preview"
EXPORT_TIME_TAG = "dialog_export_time"
EXPORT_UNIT_TAG = "dialog_export_unit"
EXPORT_HEADER_TAG = "dialog_export_header"
EXPORT_ANN_MODE_TAG = "dialog_export_ann_mode"
EXPORT_ANN_FMT_TAG = "dialog_export_ann_fmt"
EXPORT_ANN_SECTION_TAG = "dialog_export_ann_section"
EXPORT_CH_PREFIX = "dialog_export_ch_"
EXPORT_ANN_COL_TAG = "dialog_export_ann_col"
EXPORT_CLEAN_SUMMARY_TAG = "dialog_export_clean_summary"
EXPORT_ORIG_SR_TAG = "dialog_export_orig_sr"
EXPORT_OUT_SR_TAG = "dialog_export_out_sr"
EXPORT_INVALID_FILL_TAG = "dialog_export_invalid_fill"
EXPORT_RANGE_START_TAG = "dialog_export_range_start"
EXPORT_RANGE_LEN_TAG = "dialog_export_range_len"

EXPORT_WAVE_TOKEN = "signal"
EXPORT_ANN_TOKEN = "ann"

_TIME_COMBO_ITEMS = [tr("dialog.008"), tr("dialog.006"), tr("dialog.009")]
_TIME_LABEL_TO_FMT = {
    tr("dialog.006"): ANN_TIME_FORMAT_S,
    tr("dialog.009"): ANN_TIME_FORMAT_MS,
    tr("dialog.008"): ANN_TIME_FORMAT_STR,
    ANN_TIME_FORMAT_S: ANN_TIME_FORMAT_S,
    ANN_TIME_FORMAT_MS: ANN_TIME_FORMAT_MS,
    ANN_TIME_FORMAT_STR: ANN_TIME_FORMAT_STR,
}
_ANN_COMBO_ITEMS = [tr("dialog.010"), "simple（Time,Ann）"]
_ANN_LABEL_TO_FMT = {
    tr("dialog.010"): ANN_FILE_FORMAT_ATM,
    "simple（Time,Ann）": ANN_FILE_FORMAT_SIMPLE,
    ANN_FILE_FORMAT_ATM: ANN_FILE_FORMAT_ATM,
    ANN_FILE_FORMAT_SIMPLE: ANN_FILE_FORMAT_SIMPLE,
}


def _normalize_export_suffix(value: str | None) -> str:
    suffix = str(value or ".txt").strip()
    if not suffix.startswith("."):
        suffix = "." + suffix
    if suffix.lower() not in (".csv", ".txt"):
        return ".txt"
    return suffix.lower()


def _sanitize_record_name(value: str) -> str:
    name = Path(str(value or "").strip()).stem
    for ch in '\\/:*?"<>|':
        name = name.replace(ch, "")
    return name.strip()


def build_wave_filename(
    record: str,
    suffix: str,
    *,
    clean_token: str = "",
    output_hz: int = 0,
    original_hz: int = 0,
) -> str:
    """记录名[_滤波标记][_新采样率Hz]_signal.后缀"""
    parts = [str(record or "").strip() or "ecg_export"]
    token = str(clean_token or "").strip()
    if token:
        parts.append(token)
    out_hz = int(output_hz or 0)
    orig_hz = int(original_hz or 0)
    if out_hz > 0 and orig_hz > 0 and out_hz != orig_hz:
        parts.append(f"{out_hz}Hz")
    parts.append(EXPORT_WAVE_TOKEN)
    return "_".join(parts) + _normalize_export_suffix(suffix)


def _wave_filename(record: str, suffix: str) -> str:
    return build_wave_filename(record, suffix)


def _ann_filename(record: str, suffix: str) -> str:
    return f"{record}_{EXPORT_ANN_TOKEN}{suffix}"


def _collect_export_info(data: DataSource) -> dict[str, Any]:
    channels = list(data.get_data_wave_name_list() or [])
    rates: list[int] = []
    for wave in data.get_data_wave_list():
        try:
            rates.append(int(wave.get_wave_sample_rate()))
        except Exception:
            pass
    uniq = sorted(set(rates))
    if not uniq:
        rate_text = "—"
        rate_hz = 0
        rate_mixed = False
    elif len(uniq) == 1:
        rate_text = f"{uniq[0]} Hz"
        rate_hz = int(uniq[0])
        rate_mixed = False
    else:
        rate_text = " / ".join(f"{r} Hz" for r in uniq)
        rate_hz = 0
        rate_mixed = True
    dur_s = max(0.0, (data.get_data_end_time_ms() - data.get_data_start_time_ms()) / 1000.0)
    ann_names = list(data.get_data_annotation_name_list() or [])
    ann_n = 0
    for ann_list in data.get_data_annotation_list():
        try:
            ann_n += len(ann_list.get_annotation_list())
        except Exception:
            pass
    if ann_names:
        ann_text = tr("dialog.011").format(', '.join(ann_names), ann_n)
    else:
        ann_text = tr("common.none")
    if channels:
        channel_text = f"{len(channels)}  （{', '.join(channels)}）"
    else:
        channel_text = tr("common.none")
    return {
        "name": data.get_data_name() or "—",
        "class": data.get_data_source_class() or "—",
        "rate": rate_text,
        "rate_hz": rate_hz,
        "rate_mixed": rate_mixed,
        "duration": seconds_to_hmss_str(dur_s, False),
        "channels": channels,
        "channel_text": channel_text,
        "has_annotations": bool(ann_names),
        "ann_text": ann_text,
    }


def parse_export_output_sample_rate(text: str | None, original_hz: int) -> int:
    """输出采样率：空/非法 → 不改，返回原始采样率。"""
    raw = str(text or "").strip()
    if not raw:
        return int(original_hz or 0)
    try:
        val = float(raw)
    except Exception:
        return int(original_hz or 0)
    if not (val > 0) or val != val:  # NaN / <=0
        return int(original_hz or 0)
    return int(round(val))


def parse_export_hms_to_ms(text: str | None) -> tuple[int | None, str]:
    """解析时分秒为毫秒。空 → (None, \"\")；非法 → (None, 错误信息)。

    支持 ``H:MM:SS[.mmm]`` / ``M:SS[.mmm]`` / 纯秒数。
    """
    raw = str(text or "").strip()
    if not raw:
        return None, ""
    s = raw
    if s.startswith("[") and s.endswith("]"):
        s = s[1:-1].strip()
    try:
        if s.count(":") == 2:
            h, m, rest = s.split(":")
            sec = float(rest)
            total = int(h) * 3600 + int(m) * 60 + sec
        elif s.count(":") == 1:
            a, b = s.split(":")
            total = int(a) * 60 + float(b)
        else:
            total = float(s)
    except ValueError:
        return None, tr("dialog.012").format(raw)
    if total != total or total < 0:
        return None, tr("dialog.013").format(raw)
    return int(round(total * 1000.0)), ""


def resolve_export_window_ms(
    *,
    data_start_ms: int,
    data_end_ms: int,
    start_text: str | None,
    length_text: str | None,
) -> tuple[int, int, str]:
    """按相对数据起点的开始时间 / 长度解析导出绝对时间窗。

    长度为空 → 到数据结尾。返回 (win_start_ms, win_end_ms, error)。
    """
    data_start_ms = int(data_start_ms)
    data_end_ms = int(data_end_ms)
    dur_ms = max(0, data_end_ms - data_start_ms)
    if dur_ms <= 0:
        return 0, 0, tr("dialog.014")

    start_ms, err = parse_export_hms_to_ms(start_text)
    if err:
        return 0, 0, err
    if start_ms is None:
        start_ms = 0
    if start_ms >= dur_ms:
        return 0, 0, (
            tr("dialog.015").format(seconds_to_hms_str(max(0, (dur_ms - 1) // 1000)))
        )

    length_ms, err = parse_export_hms_to_ms(length_text)
    if err:
        return 0, 0, err
    if length_ms is None:
        win_end = data_end_ms
    else:
        if length_ms <= 0:
            return 0, 0, tr("dialog.016")
        if start_ms + length_ms > dur_ms:
            remain = dur_ms - start_ms
            return 0, 0, (
                tr("dialog.017").format(seconds_to_hmss_str(remain / 1000.0, False))
            )
        win_end = data_start_ms + start_ms + length_ms

    win_start = data_start_ms + start_ms
    if win_end <= win_start:
        return 0, 0, tr("dialog.018")
    return win_start, win_end, ""


def slice_series_by_window(
    values: list[float],
    *,
    sample_rate: int,
    wave_start_ms: int,
    win_start_ms: int,
    win_end_ms: int,
) -> list[float]:
    """按绝对时间窗切片；输出对应 [win_start, win_end)。"""
    sr = int(sample_rate or 0)
    n = len(values)
    if sr <= 0 or n <= 0:
        return []
    i0 = int(round((int(win_start_ms) - int(wave_start_ms)) * sr / 1000.0))
    i1 = int(round((int(win_end_ms) - int(wave_start_ms)) * sr / 1000.0))
    i0 = max(0, min(i0, n))
    i1 = max(i0, min(i1, n))
    return list(values[i0:i1])


def parse_export_invalid_fill(text: str | None) -> float | None:
    """无效值替代：空 → None（不处理）；合法数字 → 替代值。"""
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        val = float(raw)
    except Exception:
        return None
    if val != val or abs(val) == float("inf"):
        return None
    return float(val)


def apply_invalid_fill_series(
    values: list[float], fill: float | None
) -> list[float]:
    """仅处理 NaN/Inf；fill 为 None 时原样返回。"""
    if fill is None:
        return list(values)
    import math

    out: list[float] = []
    for v in values:
        try:
            fv = float(v)
        except Exception:
            out.append(fill)
            continue
        if math.isnan(fv) or math.isinf(fv):
            out.append(fill)
        else:
            out.append(fv)
    return out


def resample_series_wfdb(
    values: list[float], fs: int, fs_target: int
) -> list[float]:
    """用 wfdb.processing.resample_sig 重采样；fs 相同则原样复制。"""
    if int(fs_target) <= 0 or int(fs) <= 0 or int(fs_target) == int(fs):
        return list(values)
    import numpy as np
    from wfdb.processing import resample_sig

    arr = np.asarray(values, dtype=np.float64)
    # resample_sig 遇 NaN 会插值；导出前若仍有非有限值则报错，由调用方保证
    if not np.isfinite(arr).all():
        raise ValueError(tr("dialog.019"))
    resampled, _ = resample_sig(arr, float(fs), float(fs_target))
    return [float(x) for x in np.asarray(resampled, dtype=np.float64)]


def show_export_dialog(
    data: DataSource,
    on_export: Callable[[dict[str, Any]], None],
    *,
    clean_session: Any | None = None,
) -> None:
    """导出对话框：数据源信息、波形文件、标记文件三部分。"""
    if dpg.does_item_exist(EXPORT_DIALOG_TAG):
        dpg.delete_item(EXPORT_DIALOG_TAG)

    info = _collect_export_info(data)
    channels: list[str] = info["channels"]
    derived_channels = set()
    if hasattr(data, "get_derived_wave_names"):
        derived_channels = set(data.get_derived_wave_names() or set())
    # 有 I、II 时，四个计算导联默认不勾选（含已标记派生，或名称匹配）
    has_i = any(
        DataSource._normalize_lead_key(c) in {"I", "LI", "LEADI", "LEAD_I", "MLI"}
        for c in channels
    )
    has_ii = any(
        DataSource._normalize_lead_key(c) in {"II", "LII", "LEADII", "LEAD_II", "MLII"}
        for c in channels
    )
    if has_i and has_ii:
        for c in channels:
            key = DataSource._normalize_lead_key(c)
            if key in {"III", "AVR", "AVL", "AVF"}:
                derived_channels.add(c)
    has_annotations: bool = info["has_annotations"]
    default_dir, default_stem = export_path_defaults(data)
    default_suffix = ".txt"
    default_ann_file = bool(has_annotations)
    clean_active = bool(
        clean_session is not None and getattr(clean_session, "is_active", lambda: False)()
    )
    clean_summary = tr("common.original")
    clean_token = ""
    if clean_session is not None and hasattr(clean_session, "status_text"):
        clean_summary = str(clean_session.status_text()) or tr("common.original")
    if clean_active and hasattr(clean_session, "filename_token"):
        clean_token = str(clean_session.filename_token() or "")
    # 跟随当前显示：预处理开则导出清洗视图，否则原始（不可在对话框切换）
    use_clean = clean_active

    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = min(680, max(560, vw - 80))
    dlg_h = min(int(vh - 40), 720)
    dlg_h = max(dlg_h, 580)
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)
    field_w = dlg_w - 170
    data_start_ms = int(data.get_data_start_time_ms())
    data_end_ms = int(data.get_data_end_time_ms())
    data_dur_ms = max(0, data_end_ms - data_start_ms)
    dur_hms = seconds_to_hms_str(max(0, data_dur_ms // 1000))

    def _close() -> None:
        if dpg.does_item_exist(EXPORT_DIALOG_TAG):
            dpg.delete_item(EXPORT_DIALOG_TAG)

    def _current_out_sr() -> int:
        orig = int(info.get("rate_hz") or 0)
        if info.get("rate_mixed"):
            return orig
        text = ""
        if dpg.does_item_exist(EXPORT_OUT_SR_TAG):
            text = str(dpg.get_value(EXPORT_OUT_SR_TAG) or "")
        return parse_export_output_sample_rate(text, orig)

    def _current_names() -> tuple[str, str, str]:
        record = _sanitize_record_name(str(dpg.get_value(EXPORT_RECORD_TAG) or default_stem))
        suffix = _normalize_export_suffix(dpg.get_value(EXPORT_SUFFIX_TAG))
        wave_name = build_wave_filename(
            record,
            suffix,
            clean_token=clean_token if use_clean else "",
            output_hz=_current_out_sr(),
            original_hz=int(info.get("rate_hz") or 0),
        )
        return record, wave_name, _ann_filename(record, suffix)

    def _sync_filenames(*_) -> None:
        record, wave_name, ann_name = _current_names()
        if not record:
            wave_name, ann_name = "", ""
        if dpg.does_item_exist(EXPORT_WAVE_PREVIEW_TAG):
            dpg.set_value(EXPORT_WAVE_PREVIEW_TAG, wave_name)
        if dpg.does_item_exist(EXPORT_ANN_PREVIEW_TAG):
            dpg.set_value(EXPORT_ANN_PREVIEW_TAG, ann_name)

    def _ann_file_on() -> bool:
        if not has_annotations:
            return False
        if not dpg.does_item_exist(EXPORT_ANN_MODE_TAG):
            return False
        return bool(dpg.get_value(EXPORT_ANN_MODE_TAG))

    def _sync_ann_options(*_) -> None:
        on = _ann_file_on()
        if dpg.does_item_exist(EXPORT_ANN_SECTION_TAG):
            dpg.configure_item(EXPORT_ANN_SECTION_TAG, show=on)
        if dpg.does_item_exist(EXPORT_ANN_FMT_TAG):
            dpg.configure_item(EXPORT_ANN_FMT_TAG, enabled=on)
        if dpg.does_item_exist(EXPORT_ANN_PREVIEW_TAG):
            dpg.configure_item(EXPORT_ANN_PREVIEW_TAG, enabled=on)

    def _sync_header(*_) -> None:
        unit = str(dpg.get_value(EXPORT_UNIT_TAG) or WAVE_UNIT_MV)
        if unit == WAVE_UNIT_UV:
            dpg.set_value(EXPORT_HEADER_TAG, True)
            dpg.configure_item(EXPORT_HEADER_TAG, enabled=False)
        else:
            dpg.configure_item(EXPORT_HEADER_TAG, enabled=True)

    def _browse_dir() -> None:
        import tkinter as tk

        initial = str(dpg.get_value(EXPORT_DIR_TAG) or default_dir)
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        folder = filedialog.askdirectory(title=tr("dialog.020"), initialdir=initial, parent=root)
        root.destroy()
        if folder:
            dpg.set_value(EXPORT_DIR_TAG, folder)

    def _set_all_ch(on: bool) -> None:
        for i in range(len(channels)):
            tag = f"{EXPORT_CH_PREFIX}{i}"
            if dpg.does_item_exist(tag):
                dpg.set_value(tag, on)
        if has_annotations and dpg.does_item_exist(EXPORT_ANN_COL_TAG):
            dpg.set_value(EXPORT_ANN_COL_TAG, on)

    def _on_ok() -> None:
        folder = str(dpg.get_value(EXPORT_DIR_TAG) or "").strip()
        record, wave_name, ann_name = _current_names()
        if not folder or not record:
            show_dialog(tr("common.tip"), tr("dialog.021"))
            return
        selected: list[str] = []
        for i, name in enumerate(channels):
            tag = f"{EXPORT_CH_PREFIX}{i}"
            if dpg.does_item_exist(tag) and dpg.get_value(tag):
                selected.append(name)
        include_ann_col = bool(
            has_annotations
            and dpg.does_item_exist(EXPORT_ANN_COL_TAG)
            and dpg.get_value(EXPORT_ANN_COL_TAG)
        )
        if not selected:
            show_dialog(tr("common.tip"), tr("dialog.022"))
            return
        sidecar = _ann_file_on()
        time_label = str(dpg.get_value(EXPORT_TIME_TAG) or tr("dialog.008"))
        ann_label = str(dpg.get_value(EXPORT_ANN_FMT_TAG) or ANN_FILE_FORMAT_ATM)
        orig_sr = int(info.get("rate_hz") or 0)
        out_sr = _current_out_sr()
        invalid_fill = parse_export_invalid_fill(
            dpg.get_value(EXPORT_INVALID_FILL_TAG)
            if dpg.does_item_exist(EXPORT_INVALID_FILL_TAG)
            else ""
        )
        start_text = (
            str(dpg.get_value(EXPORT_RANGE_START_TAG) or "")
            if dpg.does_item_exist(EXPORT_RANGE_START_TAG)
            else "00:00:00"
        )
        length_text = (
            str(dpg.get_value(EXPORT_RANGE_LEN_TAG) or "")
            if dpg.does_item_exist(EXPORT_RANGE_LEN_TAG)
            else ""
        )
        win_start_ms, win_end_ms, win_err = resolve_export_window_ms(
            data_start_ms=data_start_ms,
            data_end_ms=data_end_ms,
            start_text=start_text,
            length_text=length_text,
        )
        if win_err:
            show_dialog(tr("common.tip"), win_err)
            return
        options = {
            "path": str(Path(folder) / wave_name),
            "ann_path": str(Path(folder) / ann_name) if sidecar else None,
            "channels": selected,
            "time_format": _TIME_LABEL_TO_FMT.get(time_label, ANN_TIME_FORMAT_STR),
            "unit": str(dpg.get_value(EXPORT_UNIT_TAG) or WAVE_UNIT_MV),
            "write_header": bool(dpg.get_value(EXPORT_HEADER_TAG)),
            "include_ann_column": include_ann_col,
            "write_ann_file": sidecar,
            "ann_format": _ANN_LABEL_TO_FMT.get(ann_label, ANN_FILE_FORMAT_ATM),
            "use_clean": use_clean,
            "clean_session": clean_session if use_clean else None,
            "original_sample_rate": orig_sr,
            "output_sample_rate": out_sr,
            "invalid_fill": invalid_fill,
            "export_start_ms": win_start_ms,
            "export_end_ms": win_end_ms,
        }
        _close()
        on_export(options)

    with dpg.window(
        tag=EXPORT_DIALOG_TAG,
        label=tr("common.export"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=_close,
    ):
        with dpg.collapsing_header(label=tr("dialog.023"), default_open=True):
            dpg.add_text(tr("dialog.024").format(info['name']))
            dpg.add_text(tr("dialog.025").format(info['class'], info['duration']))
            dpg.add_text(tr("dialog.026").format(info['channel_text']))
            dpg.add_text(tr("dialog.027").format(info['ann_text']))
            dpg.add_spacer(height=4)
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.028"))
                dpg.add_input_text(
                    tag=EXPORT_ORIG_SR_TAG,
                    default_value=str(info["rate_hz"] or "") if not info["rate_mixed"] else info["rate"],
                    width=90,
                    enabled=False,
                )
                dpg.add_text("Hz")
                dpg.add_spacer(width=12)
                dpg.add_text(tr("dialog.029"))
                dpg.add_input_text(
                    tag=EXPORT_OUT_SR_TAG,
                    default_value=str(info["rate_hz"] or "") if info["rate_hz"] else "",
                    width=90,
                    hint=tr("dialog.030"),
                    enabled=bool(info["rate_hz"]) and not info["rate_mixed"],
                    callback=lambda *_: _sync_filenames(),
                )
                dpg.add_text("Hz")
            if info["rate_mixed"]:
                dpg.add_text(tr("dialog.031"), wrap=dlg_w - 48)
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.032"))
                dpg.add_input_text(
                    tag=EXPORT_INVALID_FILL_TAG,
                    default_value="",
                    width=120,
                    hint=tr("dialog.033"),
                )
                dpg.add_text(tr("dialog.034"))
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.035"))
                dpg.add_input_text(
                    tag=EXPORT_RANGE_START_TAG,
                    default_value="00:00:00",
                    width=100,
                    hint=tr("dialog.008"),
                )
                dpg.add_text(tr("dialog.036"))
                dpg.add_input_text(
                    tag=EXPORT_RANGE_LEN_TAG,
                    default_value="",
                    width=100,
                    hint=tr("dialog.037"),
                )
                dpg.add_text(tr("dialog.038").format(dur_hms))
            if use_clean:
                dpg.add_spacer(height=4)
                dpg.add_text(tr("dialog.039"))
                dpg.add_text(
                    clean_summary,
                    tag=EXPORT_CLEAN_SUMMARY_TAG,
                    wrap=dlg_w - 48,
                )
            dpg.add_spacer(height=4)
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.040"))
                dpg.add_combo(
                    _TIME_COMBO_ITEMS,
                    tag=EXPORT_TIME_TAG,
                    default_value=tr("dialog.008"),
                    width=100,
                )
                dpg.add_text(tr("dialog.041"))
                dpg.add_combo(
                    [WAVE_UNIT_MV, WAVE_UNIT_UV],
                    tag=EXPORT_UNIT_TAG,
                    default_value=WAVE_UNIT_MV,
                    width=70,
                    callback=lambda *_: _sync_header(),
                )
                dpg.add_checkbox(label=tr("dialog.042"), tag=EXPORT_HEADER_TAG, default_value=True)
            dpg.add_checkbox(
                label=tr("dialog.043"),
                tag=EXPORT_ANN_MODE_TAG,
                default_value=default_ann_file,
                enabled=has_annotations,
                callback=lambda *_: _sync_ann_options(),
            )
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.044"))
                dpg.add_button(label=tr("common.select_all"), width=48, callback=lambda: _set_all_ch(True))
                dpg.add_button(label=tr("common.select_none"), width=56, callback=lambda: _set_all_ch(False))
            n_cells = len(channels) + (1 if has_annotations else 0)
            ch_h = min(120, 28 + 24 * max((n_cells + 3) // 4, 1))
            with dpg.child_window(width=dlg_w - 36, height=ch_h, border=True):
                if not channels:
                    dpg.add_text(tr("dialog.045"))
                else:
                    # 通道 + 可选 Ann，按每行 4 个排布，避免 Ann 单独换行带说明文字
                    cells: list[tuple[str, str, bool]] = [
                        (f"{EXPORT_CH_PREFIX}{i}", name, name not in derived_channels)
                        for i, name in enumerate(channels)
                    ]
                    if has_annotations:
                        cells.append((EXPORT_ANN_COL_TAG, "Ann", False))
                    row_n = 4
                    for r in range(0, len(cells), row_n):
                        with dpg.group(horizontal=True):
                            for tag, label, default_on in cells[r : r + row_n]:
                                dpg.add_checkbox(
                                    label=label,
                                    tag=tag,
                                    default_value=default_on,
                                )

        with dpg.collapsing_header(label=tr("dialog.046"), default_open=True):
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.047"))
                dpg.add_input_text(tag=EXPORT_DIR_TAG, default_value=default_dir, width=field_w - 64)
                dpg.add_button(label=tr("common.browse"), width=56, callback=lambda: _browse_dir())
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.048"))
                dpg.add_input_text(
                    tag=EXPORT_RECORD_TAG,
                    default_value=default_stem,
                    width=180,
                    callback=lambda *_: _sync_filenames(),
                )
                dpg.add_text(tr("dialog.049"))
                dpg.add_combo(
                    [".txt", ".csv"],
                    tag=EXPORT_SUFFIX_TAG,
                    default_value=default_suffix,
                    width=80,
                    callback=lambda *_: _sync_filenames(),
                )
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.050"))
                dpg.add_input_text(
                    tag=EXPORT_WAVE_PREVIEW_TAG,
                    default_value=build_wave_filename(
                        default_stem,
                        default_suffix,
                        clean_token=clean_token if use_clean else "",
                        output_hz=int(info.get("rate_hz") or 0),
                        original_hz=int(info.get("rate_hz") or 0),
                    ),
                    width=field_w,
                    readonly=True,
                )
            dpg.add_text(
                tr("dialog.051"),
                wrap=dlg_w - 48,
            )

        with dpg.collapsing_header(
            label=tr("dialog.052"),
            tag=EXPORT_ANN_SECTION_TAG,
            default_open=True,
            show=default_ann_file,
        ):
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.050"))
                dpg.add_input_text(
                    tag=EXPORT_ANN_PREVIEW_TAG,
                    default_value=_ann_filename(default_stem, default_suffix),
                    width=field_w,
                    readonly=True,
                    enabled=default_ann_file,
                )
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.053"))
                dpg.add_combo(
                    _ANN_COMBO_ITEMS,
                    tag=EXPORT_ANN_FMT_TAG,
                    default_value=_ANN_COMBO_ITEMS[0],
                    width=200,
                    enabled=default_ann_file,
                )
            dpg.add_text(tr("dialog.054"))

        dpg.add_spacer(height=8)
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("common.export"), width=80, callback=lambda: _on_ok())
            dpg.add_button(label=tr("common.cancel"), width=80, callback=lambda: _close())


def export_path_defaults(data: DataSource) -> tuple[str, str]:
    name = (data.get_data_name() or "").strip() or "ecg_export"
    path = Path(name)
    parent = path.parent
    if str(parent) not in (".", "") and parent.exists():
        folder = str(parent.resolve())
    else:
        folder = str(Path.cwd())
    stem = path.stem or "ecg_export"
    return folder, stem


def run_export(data: DataSource, options: dict[str, Any]) -> tuple[bool, str]:
    channel_data = None
    meta_lines: list[str] | None = None
    clean_session = options.get("clean_session")
    selected = list(options.get("channels") or [])
    if options.get("use_clean") and clean_session is not None:
        try:
            channel_data = clean_session.build_export_overrides(
                data, selected or None
            )
            meta_lines = clean_session.metadata_comment_lines()
            names = selected
            if names and hasattr(clean_session, "metadata_dict"):
                md = clean_session.metadata_dict()
                ecg_names = []
                for n in names:
                    w = data.get_data_by_name(n)
                    if w is None:
                        continue
                    stored = getattr(w, "get_data_group", lambda: "")()
                    wname = getattr(w, "get_wave_name", lambda: n)()
                    if resolve_wave_data_group(wname, stored) == DATA_GROUP_ECG:
                        ecg_names.append(n)
                meta_lines = list(meta_lines) + [
                    f"# clean_channels_ecg: {ecg_names}",
                ]
        except Exception as exc:
            return False, tr("dialog.055").format(exc)

    orig_sr = int(options.get("original_sample_rate") or 0)
    if orig_sr <= 0:
        waves = data.get_data_wave_list()
        if waves:
            try:
                orig_sr = int(waves[0].get_wave_sample_rate())
            except Exception:
                orig_sr = 0
    out_sr = parse_export_output_sample_rate(
        str(options.get("output_sample_rate") if options.get("output_sample_rate") is not None else ""),
        orig_sr,
    )
    invalid_fill = options.get("invalid_fill", None)
    if isinstance(invalid_fill, str):
        invalid_fill = parse_export_invalid_fill(invalid_fill)
    elif invalid_fill is not None:
        try:
            fv = float(invalid_fill)
            if fv != fv or abs(fv) == float("inf"):
                invalid_fill = None
            else:
                invalid_fill = fv
        except Exception:
            invalid_fill = None

    data_start_ms = int(data.get_data_start_time_ms())
    data_end_ms = int(data.get_data_end_time_ms())
    win_start_ms = options.get("export_start_ms")
    win_end_ms = options.get("export_end_ms")
    if win_start_ms is None or win_end_ms is None:
        start_text = options.get("export_start_hms")
        length_text = options.get("export_length_hms")
        if start_text is not None or length_text is not None:
            win_start_ms, win_end_ms, win_err = resolve_export_window_ms(
                data_start_ms=data_start_ms,
                data_end_ms=data_end_ms,
                start_text=start_text,
                length_text=length_text,
            )
            if win_err:
                return False, win_err
        else:
            win_start_ms = data_start_ms
            win_end_ms = data_end_ms
    else:
        win_start_ms = int(win_start_ms)
        win_end_ms = int(win_end_ms)
        if win_start_ms < data_start_ms or win_end_ms > data_end_ms or win_end_ms <= win_start_ms:
            return False, tr("dialog.056")

    is_windowed = win_start_ms > data_start_ms or win_end_ms < data_end_ms

    # 组装导出序列：覆盖 / 原始 → 时间窗切片 → 无效值 → 重采样
    need_process = (
        channel_data is not None
        or invalid_fill is not None
        or is_windowed
        or (out_sr > 0 and orig_sr > 0 and out_sr != orig_sr)
    )
    if need_process:
        by_name = {w.get_wave_name(): w for w in data.get_data_wave_list()}
        names = selected or list(by_name.keys())
        prepared: dict[str, list[float]] = {}
        for name in names:
            w = by_name.get(name)
            if w is None:
                continue
            if channel_data and name in channel_data:
                series = list(channel_data[name])
            else:
                series = list(w.get_wave_data())
            series = slice_series_by_window(
                series,
                sample_rate=int(w.get_wave_sample_rate() or orig_sr),
                wave_start_ms=int(w.get_wave_start_time_ms()),
                win_start_ms=win_start_ms,
                win_end_ms=win_end_ms,
            )
            if not series:
                return False, tr("dialog.057")
            series = apply_invalid_fill_series(series, invalid_fill)
            if out_sr > 0 and orig_sr > 0 and out_sr != orig_sr:
                try:
                    series = resample_series_wfdb(series, orig_sr, out_sr)
                except Exception as exc:
                    return False, str(exc)
            prepared[name] = series
        if not prepared:
            return False, tr("dialog.058")
        channel_data = prepared

    if meta_lines is None:
        meta_lines = []
    else:
        meta_lines = list(meta_lines)
    if is_windowed:
        off_s = (win_start_ms - data_start_ms) / 1000.0
        len_s = (win_end_ms - win_start_ms) / 1000.0
        meta_lines.append(
            f"# export_window: start={seconds_to_hms_str(int(off_s))} "
            f"length={seconds_to_hmss_str(len_s, False)} "
            f"# output time from 0"
        )
    if invalid_fill is not None:
        meta_lines.append(f"# invalid_fill: {invalid_fill}  # NaN/Inf only")
    if out_sr > 0 and orig_sr > 0 and out_sr != orig_sr:
        meta_lines.append(
            f"# resample: {orig_sr} -> {out_sr} Hz  # wfdb.processing.resample_sig"
        )
    if not meta_lines:
        meta_lines = None

    try:
        ok = data.export_waveforms_to_csv(
            options["path"],
            time_format=options["time_format"],
            unit=options["unit"],
            write_header=options["write_header"],
            include_ann_column=options["include_ann_column"],
            write_ann_file=options["write_ann_file"],
            ann_format=options["ann_format"],
            channel_names=selected or None,
            ann_path=options.get("ann_path"),
            channel_data=channel_data,
            meta_comment_lines=meta_lines,
            output_sample_rate=out_sr if out_sr > 0 else None,
            time_origin_ms=win_start_ms,
            time_end_ms=win_end_ms,
        )
    except Exception as exc:
        return False, str(exc)
    if not ok:
        return False, tr("dialog.059")
    msg = str(options["path"])
    if options.get("write_ann_file") and options.get("ann_path"):
        msg += "\n" + str(options["ann_path"])
    if options.get("use_clean"):
        msg += tr("dialog.060")
    if is_windowed:
        off_s = (win_start_ms - data_start_ms) / 1000.0
        len_s = (win_end_ms - win_start_ms) / 1000.0
        msg += (
            tr("dialog.061").format(seconds_to_hms_str(int(off_s)), seconds_to_hmss_str(len_s, False))
        )
    if out_sr > 0 and orig_sr > 0 and out_sr != orig_sr:
        msg += tr("dialog.062").format(orig_sr, out_sr)
    if invalid_fill is not None:
        msg += tr("dialog.063").format(invalid_fill)
    return True, msg


def open_export_dialog_for_data(
    data: DataSource | None,
    *,
    clean_session: Any | None = None,
) -> None:
    if data is None:
        show_dialog(tr("common.tip"), tr("common.open_file_first"))
        return

    def _on_export(options: dict[str, Any]) -> None:
        ok, msg = run_export(data, options)
        show_dialog(tr("dialog.064") if ok else tr("dialog.065"), msg)

    show_export_dialog(data, _on_export, clean_session=clean_session)


OPEN_TXT_DIALOG_TAG = "dialog_open_txt"
OPEN_TXT_PATH_TAG = "dialog_open_txt_path"
OPEN_TXT_KIND_TAG = "dialog_open_txt_kind"
OPEN_TXT_INFO_TAG = "dialog_open_txt_info"
OPEN_TXT_SR_TAG = "dialog_open_txt_sr"
OPEN_TXT_SR_NOTE_TAG = "dialog_open_txt_sr_note"
OPEN_TXT_LOAD_TAG = "dialog_open_txt_load"


def show_open_txt_dialog(on_loaded: Callable[[DataSource], None]) -> None:
    """打开 TXT/CSV：选文件与类型 → 分析 → 确认采样率后加载。"""
    if dpg.does_item_exist(OPEN_TXT_DIALOG_TAG):
        dpg.delete_item(OPEN_TXT_DIALOG_TAG)

    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = min(640, max(520, vw - 80))
    dlg_h = min(int(vh - 40), 480)
    dlg_h = max(dlg_h, 420)
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)
    state: dict[str, Any] = {"probe": None}

    def _close() -> None:
        if dpg.does_item_exist(OPEN_TXT_DIALOG_TAG):
            dpg.delete_item(OPEN_TXT_DIALOG_TAG)

    def _kind() -> str:
        raw = str(dpg.get_value(OPEN_TXT_KIND_TAG) or TXT_KIND_SIGNAL)
        if raw.startswith("aha"):
            return TXT_KIND_AHA
        return TXT_KIND_SIGNAL

    def _clear_probe() -> None:
        state["probe"] = None
        if dpg.does_item_exist(OPEN_TXT_INFO_TAG):
            dpg.set_value(OPEN_TXT_INFO_TAG, tr("dialog.066"))
        if dpg.does_item_exist(OPEN_TXT_SR_NOTE_TAG):
            dpg.set_value(OPEN_TXT_SR_NOTE_TAG, "")

    def _browse() -> None:
        import tkinter as tk

        initial = str(dpg.get_value(OPEN_TXT_PATH_TAG) or "")
        init_dir = str(Path(initial).parent) if initial else str(Path.cwd())
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        path = filedialog.askopenfilename(
            title=tr("dialog.067"),
            initialdir=init_dir,
            parent=root,
            filetypes=[
                ("TXT / CSV", "*.txt;*.csv"),
                ("TXT", "*.txt"),
                ("CSV", "*.csv"),
                (tr("dialog.068"), "*.*"),
            ],
        )
        root.destroy()
        if path:
            dpg.set_value(OPEN_TXT_PATH_TAG, path)
            _clear_probe()

    def _on_ok() -> None:
        path = str(dpg.get_value(OPEN_TXT_PATH_TAG) or "").strip()
        if not path:
            show_dialog(tr("common.tip"), tr("dialog.069"))
            return
        probe = analyze_txt_file(path, _kind())
        state["probe"] = probe
        if not probe.get("ok"):
            dpg.set_value(OPEN_TXT_INFO_TAG, tr("dialog.070").format(probe.get('error') or '未知错误'))
            dpg.set_value(OPEN_TXT_SR_NOTE_TAG, "")
            return
        channels = probe.get("channel_names") or []
        ch_text = ", ".join(str(n) for n in channels) if channels else "—"
        time_text = tr("common.none")
        if probe.get("has_time"):
            kind_name = probe.get("time_kind") or ""
            time_text = tr("dialog.071").format(kind_name) if kind_name else tr("common.has")
        info = (
            tr("dialog.072").format(probe.get('kind'), ch_text, '有' if probe.get('has_ann') else '无', time_text, '有' if probe.get('has_header') else '无', probe.get('n_cols'))
        )
        dpg.set_value(OPEN_TXT_INFO_TAG, info)
        note = str(probe.get("sample_rate_note") or "")
        dpg.set_value(OPEN_TXT_SR_NOTE_TAG, note)
        sr = probe.get("sample_rate")
        if sr and int(sr) > 0:
            dpg.set_value(OPEN_TXT_SR_TAG, int(sr))
        if not sr:
            show_dialog(tr("common.tip"), tr("dialog.073"))

    def _on_load() -> None:
        probe = state.get("probe")
        path = str(dpg.get_value(OPEN_TXT_PATH_TAG) or "").strip()
        if not path:
            show_dialog(tr("common.tip"), tr("dialog.069"))
            return
        if not probe or not probe.get("ok"):
            show_dialog(tr("common.tip"), tr("dialog.074"))
            return
        try:
            sr = int(dpg.get_value(OPEN_TXT_SR_TAG) or 0)
        except (TypeError, ValueError):
            sr = 0
        if sr < 1:
            show_dialog(tr("common.tip"), tr("dialog.075"))
            return
        src = load_txt_file(path, str(probe.get("kind") or _kind()), sample_rate=sr)
        if src is None:
            show_dialog(tr("dialog.076"), tr("dialog.077"))
            return
        _close()
        on_loaded(src)

    with dpg.window(
        tag=OPEN_TXT_DIALOG_TAG,
        label=tr("dialog.078"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=_close,
    ):
        dpg.add_text(tr("dialog.079"))
        with dpg.group(horizontal=True):
            dpg.add_input_text(tag=OPEN_TXT_PATH_TAG, default_value="", width=dlg_w - 160)
            dpg.add_button(label=tr("common.browse"), width=56, callback=lambda: _browse())
        dpg.add_text(tr("dialog.080"))
        dpg.add_radio_button(
            items=["aha_txt", "signal_txt"],
            tag=OPEN_TXT_KIND_TAG,
            default_value="signal_txt",
            horizontal=True,
            callback=lambda *_: _clear_probe(),
        )
        dpg.add_text(tr("dialog.081"))
        dpg.add_text(tr("dialog.082"))
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("dialog.083"), width=80, callback=lambda: _on_ok())
        dpg.add_separator()
        dpg.add_text(tr("dialog.084"))
        dpg.add_input_text(
            tag=OPEN_TXT_INFO_TAG,
            default_value=tr("dialog.066"),
            multiline=True,
            readonly=True,
            width=dlg_w - 24,
            height=120,
        )
        with dpg.group(horizontal=True):
            dpg.add_text(tr("dialog.085"))
            dpg.add_input_int(
                tag=OPEN_TXT_SR_TAG,
                default_value=250,
                min_value=1,
                max_value=16000,
                width=100,
            )
            dpg.add_text("Hz")
        dpg.add_text("", tag=OPEN_TXT_SR_NOTE_TAG, wrap=dlg_w - 24)
        dpg.add_spacer(height=8)
        with dpg.group(horizontal=True):
            dpg.add_button(
                label=tr("common.load"),
                tag=OPEN_TXT_LOAD_TAG,
                width=80,
                callback=lambda: _on_load(),
            )
            dpg.add_button(label=tr("common.cancel"), width=80, callback=lambda: _close())


IMPORT_ANN_DIALOG_TAG = "dialog_import_ann"
IMPORT_ANN_PATH_TAG = "dialog_import_ann_path"
IMPORT_ANN_FMT_TAG = "dialog_import_ann_fmt"
IMPORT_ANN_LAYER_TAG = "dialog_import_ann_layer"
IMPORT_ANN_NAME_TAG = "dialog_import_ann_name"


def show_import_ann_dialog(
    data: DataSource,
    on_imported: Callable[[], None],
) -> None:
    """导入标记 txt/csv 到当前已加载的波形。"""
    if dpg.does_item_exist(IMPORT_ANN_DIALOG_TAG):
        dpg.delete_item(IMPORT_ANN_DIALOG_TAG)

    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = min(560, max(460, vw - 120))
    dlg_h = 330
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)

    def _close() -> None:
        if dpg.does_item_exist(IMPORT_ANN_DIALOG_TAG):
            dpg.delete_item(IMPORT_ANN_DIALOG_TAG)

    def _fmt() -> str | None:
        raw = str(dpg.get_value(IMPORT_ANN_FMT_TAG) or tr("common.auto"))
        if raw.startswith("atm"):
            return ANN_FILE_FORMAT_ATM
        if raw.startswith("simple"):
            return ANN_FILE_FORMAT_SIMPLE
        return None

    def _browse() -> None:
        import tkinter as tk

        initial = str(dpg.get_value(IMPORT_ANN_PATH_TAG) or "")
        init_dir = str(Path(initial).parent) if initial else str(Path.cwd())
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        path = filedialog.askopenfilename(
            title=tr("dialog.086"),
            initialdir=init_dir,
            parent=root,
            filetypes=[
                ("TXT / CSV", "*.txt;*.csv"),
                ("TXT", "*.txt"),
                ("CSV", "*.csv"),
                (tr("dialog.068"), "*.*"),
            ],
        )
        root.destroy()
        if path:
            dpg.set_value(IMPORT_ANN_PATH_TAG, path)
            current = str(dpg.get_value(IMPORT_ANN_NAME_TAG) or "").strip()
            if not current:
                dpg.set_value(IMPORT_ANN_NAME_TAG, Path(path).stem)

    def _on_ok() -> None:
        if not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        path = str(dpg.get_value(IMPORT_ANN_PATH_TAG) or "").strip()
        if not path:
            show_dialog(tr("common.tip"), tr("dialog.087"))
            return
        layer_label = str(dpg.get_value(IMPORT_ANN_LAYER_TAG) or "")
        layer = (
            ANN_LAYER_EXTENDED
            if layer_label.startswith(tr("dialog.088"))
            else ANN_LAYER_ORIGINAL
        )
        remark = str(dpg.get_value(IMPORT_ANN_NAME_TAG) or "").strip()
        ok = data.import_annotations_from_file(
            path,
            ann_format=_fmt(),
            layer=layer,
            display_name=remark or None,
        )
        if not ok:
            show_dialog(tr("dialog.089"), tr("dialog.090"))
            return
        _close()
        on_imported()

    with dpg.window(
        tag=IMPORT_ANN_DIALOG_TAG,
        label=tr("dialog.091"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=_close,
    ):
        dpg.add_text(tr("dialog.092"))
        with dpg.group(horizontal=True):
            dpg.add_input_text(tag=IMPORT_ANN_PATH_TAG, default_value="", width=dlg_w - 160)
            dpg.add_button(label=tr("common.browse"), width=56, callback=lambda: _browse())
        with dpg.group(horizontal=True):
            dpg.add_text(tr("dialog.093"))
            dpg.add_input_text(
                tag=IMPORT_ANN_NAME_TAG,
                default_value="",
                hint=tr("dialog.094"),
                width=dlg_w - 140,
            )
        with dpg.group(horizontal=True):
            dpg.add_text(tr("dialog.095"))
            dpg.add_combo(
                [tr("common.auto"), "atm（atr.txt）", "simple（Time,Ann）"],
                tag=IMPORT_ANN_FMT_TAG,
                default_value=tr("common.auto"),
                width=200,
            )
        dpg.add_text(tr("dialog.096"))
        dpg.add_radio_button(
            [
                tr("dialog.097"),
                tr("dialog.098"),
            ],
            tag=IMPORT_ANN_LAYER_TAG,
            default_value=tr("dialog.097"),
        )
        dpg.add_spacer(height=12)
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("common.ok"), width=80, callback=lambda: _on_ok())
            dpg.add_button(label=tr("common.cancel"), width=80, callback=lambda: _close())


def open_import_ann_dialog_for_data(
    data: DataSource | None,
    on_imported: Callable[[], None],
) -> None:
    if data is None or not data.get_data_wave_name_list():
        show_dialog(tr("common.tip"), tr("common.open_wave_first"))
        return
    show_import_ann_dialog(data, on_imported)


IMPORT_WFDB_DIALOG_TAG = "dialog_import_wfdb_ann"
IMPORT_WFDB_DIR_TAG = "dialog_import_wfdb_ann_dir"
IMPORT_WFDB_RECENT_TAG = "dialog_import_wfdb_ann_recent"
IMPORT_WFDB_RECORD_TAG = "dialog_import_wfdb_ann_record"
IMPORT_WFDB_ANN_TAG = "dialog_import_wfdb_ann_ext"
IMPORT_WFDB_LAYER_TAG = "dialog_import_wfdb_ann_layer"
IMPORT_WFDB_STATUS_TAG = "dialog_import_wfdb_ann_status"
_IMPORT_WFDB_ANN_EMPTY = tr("dialog.099")
_IMPORT_WFDB_LAYER_ORIGINAL = tr("dialog.097")
_IMPORT_WFDB_LAYER_EXTENDED = tr("dialog.098")
_IMPORT_WFDB_ANN_PREFER = ("atr", "ii", "i")


def _import_ann_items(exts: list[str]) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    for ext in exts:
        key = str(ext).strip().lstrip(".").lower()
        if not key or key in seen:
            continue
        seen.add(key)
        label = annotator_menu_label(key)
        if label:
            items.append(label)
    return items or [_IMPORT_WFDB_ANN_EMPTY]


def _prefer_ann_item(items: list[str]) -> str:
    for name in _IMPORT_WFDB_ANN_PREFER:
        for item in items:
            if annotator_ext_from_menu_label(item) == name:
                return item
    return items[0]


def show_import_wfdb_ann_dialog(
    data: DataSource,
    on_imported: Callable[[str, int, list[str]], None],
) -> None:
    """扫描本地库目录，选择记录，再单选一种目录里的标注格式。"""
    if dpg.does_item_exist(IMPORT_WFDB_DIALOG_TAG):
        dpg.delete_item(IMPORT_WFDB_DIALOG_TAG)

    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = min(640, max(520, vw - 80))
    dlg_h = min(int(vh - 40), 620)
    dlg_h = max(dlg_h, 520)
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)
    list_w = dlg_w - 36
    initial_dir, initial_record = locate_open_record(data.get_data_name())
    recent_dirs = load_recent_local_dirs()
    if not initial_dir:
        for cand in recent_dirs:
            if cand and Path(cand).is_dir():
                initial_dir = cand
                break

    def _close() -> None:
        if dpg.does_item_exist(IMPORT_WFDB_DIALOG_TAG):
            dpg.delete_item(IMPORT_WFDB_DIALOG_TAG)

    def _wave_fs() -> float:
        waves = data.get_data_wave_list()
        if not waves:
            return 0.0
        return float(waves[0].get_wave_sample_rate() or 0)

    def _set_records(records: list[str], prefer: str = "") -> None:
        items = records if records else [_OPEN_WFDB_PLACEHOLDER]
        dpg.configure_item(IMPORT_WFDB_RECORD_TAG, items=items)
        if prefer and prefer in items:
            dpg.set_value(IMPORT_WFDB_RECORD_TAG, prefer)
        else:
            dpg.set_value(IMPORT_WFDB_RECORD_TAG, items[0])

    def _set_ann_combo(exts: list[str]) -> None:
        items = _import_ann_items(exts)
        current = str(dpg.get_value(IMPORT_WFDB_ANN_TAG) or "")
        dpg.configure_item(IMPORT_WFDB_ANN_TAG, items=items)
        if current in items and current != _IMPORT_WFDB_ANN_EMPTY:
            dpg.set_value(IMPORT_WFDB_ANN_TAG, current)
        else:
            dpg.set_value(IMPORT_WFDB_ANN_TAG, _prefer_ann_item(items))

    def _selected_ext() -> str | None:
        return annotator_ext_from_menu_label(str(dpg.get_value(IMPORT_WFDB_ANN_TAG) or ""))

    def _on_record_select() -> None:
        rec = str(dpg.get_value(IMPORT_WFDB_RECORD_TAG) or "")
        dir_path = str(dpg.get_value(IMPORT_WFDB_DIR_TAG) or "").strip()
        if is_placeholder_record(rec) or not dir_path:
            return
        info = inspect_local_record(dir_path, rec)
        note = f"{rec}：{format_file_status(info)}"
        ext = _selected_ext()
        hits = info.get("ann_hits") or []
        if ext and ext not in hits:
            note += tr("dialog.100").format(ext)
        record_base = str(record_base_path(dir_path, rec))
        ann_fs = read_record_fs(record_base)
        wave_fs = _wave_fs()
        if ann_fs > 0 and wave_fs > 0 and abs(ann_fs - wave_fs) > 1:
            note += tr("dialog.101").format(ann_fs, wave_fs)
        dpg.set_value(IMPORT_WFDB_STATUS_TAG, note)

    def _scan(prefer_record: str = "") -> None:
        dir_path = str(dpg.get_value(IMPORT_WFDB_DIR_TAG) or "").strip()
        try:
            recs, note = list_local_records(dir_path)
        except Exception as exc:
            _set_records([])
            _set_ann_combo([])
            dpg.set_value(IMPORT_WFDB_STATUS_TAG, tr("dialog.102").format(exc))
            show_dialog(tr("common.tip"), str(exc))
            return
        _set_records(recs, prefer_record)
        exts = directory_ann_exts(dir_path)
        _set_ann_combo(exts)
        ann_note = tr("dialog.103").format(len(exts)) if exts else tr("dialog.104")
        dpg.set_value(IMPORT_WFDB_STATUS_TAG, f"{note}{ann_note}")
        _on_record_select()

    def _browse() -> None:
        import tkinter as tk

        initial = str(dpg.get_value(IMPORT_WFDB_DIR_TAG) or "")
        init_dir = initial if initial and Path(initial).is_dir() else str(Path.cwd())
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        path = filedialog.askdirectory(
            title=tr("dialog.105"),
            initialdir=init_dir,
            parent=root,
        )
        root.destroy()
        if path:
            dpg.set_value(IMPORT_WFDB_DIR_TAG, path)
            dpg.set_value(IMPORT_WFDB_STATUS_TAG, tr("dialog.106"))
            _set_records([])
            _set_ann_combo([])

    def _on_recent_pick() -> None:
        path = str(dpg.get_value(IMPORT_WFDB_RECENT_TAG) or "").strip()
        if not path or path == _OPEN_WFDB_RECENT_DIR_EMPTY:
            return
        dpg.set_value(IMPORT_WFDB_DIR_TAG, path)
        if Path(path).is_dir():
            _scan()
        else:
            _set_records([])
            dpg.set_value(IMPORT_WFDB_STATUS_TAG, tr("dialog.107"))

    def _on_ok() -> None:
        if not data.get_data_wave_name_list():
            show_dialog(tr("common.tip"), tr("common.open_wave_first"))
            return
        dir_path = str(dpg.get_value(IMPORT_WFDB_DIR_TAG) or "").strip()
        rec = str(dpg.get_value(IMPORT_WFDB_RECORD_TAG) or "")
        if not dir_path or not Path(dir_path).is_dir():
            show_dialog(tr("common.tip"), tr("dialog.108"))
            return
        if is_placeholder_record(rec):
            show_dialog(tr("common.tip"), tr("dialog.109"))
            return
        ext = _selected_ext()
        if not ext:
            show_dialog(tr("common.tip"), tr("dialog.110"))
            return
        layer_label = str(dpg.get_value(IMPORT_WFDB_LAYER_TAG) or "")
        layer = (
            ANN_LAYER_EXTENDED
            if layer_label.startswith(tr("dialog.088"))
            else ANN_LAYER_ORIGINAL
        )
        record_base = str(record_base_path(dir_path, rec))
        try:
            count = data.import_wfdb_annotations(record_base, [ext], layer=layer)
        except Exception as exc:
            show_dialog(tr("dialog.089"), str(exc))
            return
        remember_local_dir(dir_path)
        _close()
        on_imported(layer, count, [ext])

    with dpg.window(
        tag=IMPORT_WFDB_DIALOG_TAG,
        label=tr("dialog.111"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=_close,
    ):
        dpg.add_text(tr("dialog.112"))
        with dpg.group(horizontal=True):
            dpg.add_input_text(
                tag=IMPORT_WFDB_DIR_TAG,
                default_value=initial_dir,
                width=list_w - 160,
            )
            dpg.add_button(label=tr("common.browse"), width=56, callback=lambda: _browse())
            dpg.add_button(label=tr("common.scan"), width=56, callback=lambda: _scan())
        with dpg.group(horizontal=True):
            dpg.add_text(tr("dialog.113"))
            dpg.add_combo(
                items=recent_dirs or [_OPEN_WFDB_RECENT_DIR_EMPTY],
                tag=IMPORT_WFDB_RECENT_TAG,
                default_value=(
                    initial_dir
                    if initial_dir in recent_dirs
                    else (recent_dirs[0] if recent_dirs else _OPEN_WFDB_RECENT_DIR_EMPTY)
                ),
                width=list_w - 100,
            )
        dpg.add_text(tr("dialog.114"))
        dpg.add_listbox(
            items=[_OPEN_WFDB_PLACEHOLDER],
            tag=IMPORT_WFDB_RECORD_TAG,
            width=list_w,
            num_items=8,
            callback=lambda *_: _on_record_select(),
        )
        with dpg.group(horizontal=True):
            dpg.add_text(tr("dialog.115"))
            dpg.add_combo(
                items=[_IMPORT_WFDB_ANN_EMPTY],
                tag=IMPORT_WFDB_ANN_TAG,
                default_value=_IMPORT_WFDB_ANN_EMPTY,
                width=list_w - 100,
                callback=lambda *_: _on_record_select(),
            )
        dpg.add_text(
            tr("dialog.116"),
            tag=IMPORT_WFDB_STATUS_TAG,
            wrap=list_w,
        )
        dpg.add_text(tr("dialog.096"))
        dpg.add_radio_button(
            [_IMPORT_WFDB_LAYER_ORIGINAL, _IMPORT_WFDB_LAYER_EXTENDED],
            tag=IMPORT_WFDB_LAYER_TAG,
            default_value=_IMPORT_WFDB_LAYER_ORIGINAL,
        )
        dpg.add_spacer(height=8)
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("common.ok"), width=80, callback=lambda: _on_ok())
            dpg.add_button(label=tr("common.cancel"), width=80, callback=lambda: _close())

    dpg.set_item_callback(IMPORT_WFDB_RECENT_TAG, lambda *_: _on_recent_pick())
    if initial_dir and Path(initial_dir).is_dir():
        _scan(initial_record)


def open_import_wfdb_ann_dialog_for_data(
    data: DataSource | None,
    on_imported: Callable[[str, int, list[str]], None],
) -> None:
    if data is None or not data.get_data_wave_name_list():
        show_dialog(tr("common.tip"), tr("common.open_wave_first"))
        return
    show_import_wfdb_ann_dialog(data, on_imported)


EXPORT_ANN_ONLY_DIALOG_TAG = "dialog_export_ann_only"
EXPORT_ANN_ONLY_PATH_TAG = "dialog_export_ann_only_path"
EXPORT_ANN_ONLY_FMT_TAG = "dialog_export_ann_only_fmt"
EXPORT_ANN_ONLY_LAYER_TAG = "dialog_export_ann_only_layer"
EXPORT_ANN_ONLY_HINT_TAG = "dialog_export_ann_only_hint"
EXPORT_ANN_ONLY_EXAMPLE_TAG = "dialog_export_ann_only_example"
EXPORT_ANN_LAYER_ITEMS = [tr("dialog.117"), tr("dialog.118")]
_ANN_FMT_EXAMPLE_ATM = (
    "Time,Sample#,Type,(code),Sub,Chan,Num,Aux\n"
    "[00:00:00.016],8,N,1,0,0,0,\n"
    "[00:00:00.780],390,V,5,0,0,0,\n"
    "[00:00:01.200],600,+,13,0,0,0,(N"
)
_ANN_FMT_EXAMPLE_SIMPLE = (
    "Time,Ann\n"
    "00:00:00.016,N\n"
    "00:00:00.780,V\n"
    "00:00:01.200,(N"
)


def _ann_fmt_example(raw: str) -> str:
    if str(raw or "").lower().startswith("simple"):
        return _ANN_FMT_EXAMPLE_SIMPLE
    return _ANN_FMT_EXAMPLE_ATM


def show_export_ann_dialog(
    data: DataSource,
    *,
    default_layer: str | None = None,
) -> None:
    """只导出标记文件，可选原始或扩展。

    default_layer:
        ``original`` / ``extended`` / ``原始标记`` / ``扩展标记``；缺省按是否有原始标记选择。
    """
    if dpg.does_item_exist(EXPORT_ANN_ONLY_DIALOG_TAG):
        dpg.delete_item(EXPORT_ANN_ONLY_DIALOG_TAG)

    has_orig = data.has_original_annotations()
    folder, stem = export_path_defaults(data)
    layer_pref = str(default_layer or "").strip().lower()
    if layer_pref in ("extended", "edit", tr("dialog.088"), tr("dialog.118")) or layer_pref.startswith(tr("dialog.088")):
        default_layer_label = tr("dialog.118")
    elif layer_pref in ("original", tr("common.original"), tr("dialog.117")) or layer_pref.startswith(tr("common.original")):
        default_layer_label = tr("dialog.117")
    else:
        default_layer_label = tr("dialog.117") if has_orig else tr("dialog.118")
    default_path = str(Path(folder) / f"{stem}_ann.txt")
    if default_layer_label.startswith(tr("dialog.088")):
        default_path = str(Path(folder) / f"{stem}_edit_ann.txt")
    state = {"layer": default_layer_label}

    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = min(560, max(460, vw - 120))
    dlg_h = 430
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)

    def _close() -> None:
        if dpg.does_item_exist(EXPORT_ANN_ONLY_DIALOG_TAG):
            dpg.delete_item(EXPORT_ANN_ONLY_DIALOG_TAG)

    def _set_hint(msg: str) -> None:
        if dpg.does_item_exist(EXPORT_ANN_ONLY_HINT_TAG):
            dpg.set_value(EXPORT_ANN_ONLY_HINT_TAG, msg)

    def _fmt() -> str:
        raw = str(dpg.get_value(EXPORT_ANN_ONLY_FMT_TAG) or "")
        if raw.startswith("simple"):
            return ANN_FILE_FORMAT_SIMPLE
        return ANN_FILE_FORMAT_ATM

    def _sync_fmt_example(sender=None, app_data=None) -> None:
        raw = app_data if app_data is not None else dpg.get_value(EXPORT_ANN_ONLY_FMT_TAG)
        if dpg.does_item_exist(EXPORT_ANN_ONLY_EXAMPLE_TAG):
            dpg.set_value(EXPORT_ANN_ONLY_EXAMPLE_TAG, _ann_fmt_example(str(raw or "")))

    def _on_layer(sender=None, app_data=None) -> None:
        raw = app_data if app_data is not None else dpg.get_value(EXPORT_ANN_ONLY_LAYER_TAG)
        label = state["layer"]
        if isinstance(raw, int) and 0 <= raw < len(EXPORT_ANN_LAYER_ITEMS):
            label = EXPORT_ANN_LAYER_ITEMS[raw]
        else:
            text = str(raw or "")
            if text in EXPORT_ANN_LAYER_ITEMS:
                label = text
            elif text.startswith(tr("dialog.088")):
                label = tr("dialog.118")
            elif text.startswith(tr("common.original")):
                label = tr("dialog.117")
        state["layer"] = label
        _set_hint("")

    def _layer() -> str:
        if str(state["layer"]).startswith(tr("dialog.088")):
            return ANN_LAYER_EXTENDED
        return ANN_LAYER_ORIGINAL

    def _browse() -> None:
        import tkinter as tk

        initial = str(dpg.get_value(EXPORT_ANN_ONLY_PATH_TAG) or default_path)
        init_dir = str(Path(initial).parent) if initial else folder
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        path = filedialog.asksaveasfilename(
            title=tr("dialog.119"),
            initialdir=init_dir,
            initialfile=Path(initial).name,
            parent=root,
            defaultextension=".txt",
            filetypes=[
                ("TXT", "*.txt"),
                ("CSV", "*.csv"),
                (tr("dialog.068"), "*.*"),
            ],
        )
        root.destroy()
        if path:
            dpg.set_value(EXPORT_ANN_ONLY_PATH_TAG, path)

    def _on_ok() -> None:
        path = str(dpg.get_value(EXPORT_ANN_ONLY_PATH_TAG) or "").strip()
        if not path:
            _set_hint(tr("dialog.120"))
            return
        layer = _layer()
        if layer == ANN_LAYER_ORIGINAL and not data.has_original_annotations():
            _set_hint(tr("dialog.121"))
            return
        if layer == ANN_LAYER_EXTENDED and not data.get_edit_items():
            _set_hint(tr("dialog.122"))
            return
        _set_hint("")
        try:
            ok = data.export_annotations_to_csv(
                path,
                ann_format=_fmt(),
                time_format=ANN_TIME_FORMAT_STR,
                layer=layer,
            )
        except Exception as exc:
            _set_hint(str(exc))
            return
        if not ok:
            _set_hint(tr("dialog.123"))
            return
        _close()
        show_dialog(tr("dialog.064"), path)

    with dpg.window(
        tag=EXPORT_ANN_ONLY_DIALOG_TAG,
        label=tr("dialog.124"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=_close,
    ):
        dpg.add_text(tr("dialog.125"))
        with dpg.group(horizontal=True):
            dpg.add_input_text(
                tag=EXPORT_ANN_ONLY_PATH_TAG,
                default_value=default_path,
                width=dlg_w - 160,
            )
            dpg.add_button(label=tr("common.browse"), width=56, callback=lambda: _browse())
        with dpg.group(horizontal=True):
            dpg.add_text(tr("dialog.095"))
            dpg.add_combo(
                ["atm（atr.txt）", "simple（Time,Ann）"],
                tag=EXPORT_ANN_ONLY_FMT_TAG,
                default_value="atm（atr.txt）",
                width=200,
                callback=_sync_fmt_example,
            )
        dpg.add_text(tr("dialog.126"))
        dpg.add_input_text(
            tag=EXPORT_ANN_ONLY_EXAMPLE_TAG,
            default_value=_ANN_FMT_EXAMPLE_ATM,
            multiline=True,
            readonly=True,
            width=-1,
            height=88,
        )
        dpg.add_text(tr("common.export"))
        dpg.add_radio_button(
            items=EXPORT_ANN_LAYER_ITEMS,
            tag=EXPORT_ANN_ONLY_LAYER_TAG,
            default_value=default_layer_label,
            callback=_on_layer,
        )
        dpg.add_text("", tag=EXPORT_ANN_ONLY_HINT_TAG)
        dpg.add_spacer(height=8)
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("common.ok"), width=80, callback=lambda: _on_ok())
            dpg.add_button(label=tr("common.cancel"), width=80, callback=lambda: _close())


def open_export_ann_dialog_for_data(
    data: DataSource | None,
    *,
    default_layer: str | None = None,
) -> None:
    if data is None or not data.get_data_wave_name_list():
        show_dialog(tr("common.tip"), tr("common.open_wave_first"))
        return
    show_export_ann_dialog(data, default_layer=default_layer)


def show_open_ecgdatakit_dialog(on_loaded: Callable[[DataSource], None]) -> None:
    """选文件后用 ECGDataKit 加载（XML / EDF / DICOM / ISHNE 等）。"""
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    path = filedialog.askopenfilename(
        title=tr("dialog.127"),
        initialdir=str(Path.cwd() / "database" / "file_examples"),
        parent=root,
        filetypes=[
            (tr("dialog.128"), "*.xml;*.edf;*.dcm;*.ecg;*.hol;*.scp"),
            ("XML", "*.xml"),
            ("EDF", "*.edf"),
            ("DICOM", "*.dcm"),
            ("ISHNE", "*.ecg;*.hol"),
            ("SCP-ECG", "*.scp"),
            (tr("dialog.068"), "*.*"),
        ],
    )
    root.destroy()
    if not path:
        return
    src = DataSourceEcgDataKit()
    try:
        ok = src.load(path)
    except Exception as exc:
        show_dialog(tr("common.tip"), tr("dialog.129").format(exc))
        return
    if not ok:
        reason = src.get_last_error() or tr("dialog.130")
        show_dialog(tr("common.tip"), tr("dialog.131").format(reason))
        return
    dur_ms = src.get_data_end_time_ms() - src.get_data_start_time_ms()
    if dur_ms < 100:
        show_dialog(
            tr("common.tip"),
            tr("dialog.132").format(dur_ms),
        )
    on_loaded(src)


PN_CATALOG_DIALOG_TAG = "dialog_pn_catalog"
PN_CATALOG_SEARCH_TAG = "dialog_pn_catalog_search"
PN_CATALOG_TYPE_TAG = "dialog_pn_catalog_type"
PN_CATALOG_ACCESS_TAG = "dialog_pn_catalog_access"
PN_CATALOG_LATEST_TAG = "dialog_pn_catalog_latest"
PN_CATALOG_LIST_TAG = "dialog_pn_catalog_list"
PN_CATALOG_DETAIL_TAG = "dialog_pn_catalog_detail"
PN_CATALOG_TOPICS_TAG = "dialog_pn_catalog_topics"
PN_CATALOG_STATUS_TAG = "dialog_pn_catalog_status"
PN_CATALOG_SORT_TAG = "dialog_pn_catalog_sort"
PN_CATALOG_UPDATE_TAG = "dialog_pn_catalog_update"
PN_CATALOG_TYPE_ALL = tr("dialog.133")
PN_CATALOG_ACCESS_ALL = tr("dialog.134")
_PN_CATALOG_EMPTY = tr("dialog.135")


def show_physionet_catalog_dialog(
    on_picked: Callable[[str], None] | None = None,
    *,
    on_dismiss: Callable[[], None] | None = None,
) -> None:
    """按 online_dbs.txt 搜索 / 筛选 PhysioNet 库，可打开网页或选中 slug。"""
    if dpg.does_item_exist(PN_CATALOG_DIALOG_TAG):
        dpg.delete_item(PN_CATALOG_DIALOG_TAG)

    catalog_note = ""
    try:
        catalog = load_online_db_catalog()
    except FileNotFoundError:
        catalog = []
        catalog_note = tr("dialog.136")
    except Exception as exc:
        show_dialog(tr("common.tip"), str(exc))
        if on_dismiss is not None:
            on_dismiss()
        return

    type_items = [PN_CATALOG_TYPE_ALL] + catalog_resource_types(catalog)
    access_items = [PN_CATALOG_ACCESS_ALL] + catalog_access_policies(catalog)
    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = min(760, max(620, vw - 60))
    dlg_h = min(int(vh - 36), 680)
    dlg_h = max(dlg_h, 560)
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)
    list_w = dlg_w - 36
    state: dict[str, Any] = {
        "items": [],
        "by_label": {},
        "slug_desc": False,
        "catalog": catalog,
        "closing": False,
    }

    def _finish(dismiss: bool) -> None:
        if state["closing"]:
            return
        state["closing"] = True
        if dpg.does_item_exist(PN_CATALOG_DIALOG_TAG):
            dpg.delete_item(PN_CATALOG_DIALOG_TAG)
        if dismiss and on_dismiss is not None:
            on_dismiss()

    def _close(sender=None, app_data=None) -> None:
        _finish(dismiss=True)

    def _type_filter() -> str | None:
        raw = str(dpg.get_value(PN_CATALOG_TYPE_TAG) or PN_CATALOG_TYPE_ALL)
        if raw.startswith(tr("dialog.137")):
            return None
        return raw

    def _access_filter() -> str | None:
        raw = str(dpg.get_value(PN_CATALOG_ACCESS_TAG) or PN_CATALOG_ACCESS_ALL)
        if raw.startswith(tr("dialog.137")):
            return None
        return raw

    def _selected_item() -> dict[str, Any] | None:
        label = str(dpg.get_value(PN_CATALOG_LIST_TAG) or "")
        return state["by_label"].get(label)

    def _set_detail_text(detail: str, topics: str) -> None:
        # add_text(wrap=…) 按像素折行；长文在 child_window 内纵向滚动，不横向超出。
        if dpg.does_item_exist(PN_CATALOG_DETAIL_TAG):
            dpg.set_value(PN_CATALOG_DETAIL_TAG, detail)
        if dpg.does_item_exist(PN_CATALOG_TOPICS_TAG):
            dpg.set_value(PN_CATALOG_TOPICS_TAG, topics)

    def _refresh_detail() -> None:
        item = _selected_item()
        if item is None:
            _set_detail_text(tr("dialog.138"), tr("dialog.139"))
            return
        _set_detail_text(catalog_item_detail(item), catalog_item_topics(item))

    def _apply_filter() -> None:
        query = str(dpg.get_value(PN_CATALOG_SEARCH_TAG) or "")
        latest = bool(dpg.get_value(PN_CATALOG_LATEST_TAG))
        catalog_rows = list(state.get("catalog") or [])
        rows = filter_online_db_catalog(
            catalog_rows,
            query=query,
            resource_type=_type_filter(),
            access_policy=_access_filter(),
            latest_only=latest,
            slug_desc=bool(state.get("slug_desc")),
        )
        by_label: dict[str, dict[str, Any]] = {}
        labels: list[str] = []
        for item in rows:
            base = catalog_item_label(item)
            label = base
            n = 2
            while label in by_label:
                label = f"{base} [{n}]"
                n += 1
            by_label[label] = item
            labels.append(label)
        state["items"] = rows
        state["by_label"] = by_label
        items = labels if labels else [_PN_CATALOG_EMPTY]
        dpg.configure_item(PN_CATALOG_LIST_TAG, items=items)
        dpg.set_value(PN_CATALOG_LIST_TAG, items[0])
        dpg.set_value(
            PN_CATALOG_STATUS_TAG,
            tr("dialog.140").format(len(rows), len(catalog_rows)),
        )
        _refresh_detail()

    def _reload_filter_options() -> None:
        catalog_rows = list(state.get("catalog") or [])
        type_opts = [PN_CATALOG_TYPE_ALL] + catalog_resource_types(catalog_rows)
        access_opts = [PN_CATALOG_ACCESS_ALL] + catalog_access_policies(catalog_rows)
        cur_type = str(dpg.get_value(PN_CATALOG_TYPE_TAG) or PN_CATALOG_TYPE_ALL)
        cur_access = str(dpg.get_value(PN_CATALOG_ACCESS_TAG) or PN_CATALOG_ACCESS_ALL)
        dpg.configure_item(PN_CATALOG_TYPE_TAG, items=type_opts)
        dpg.configure_item(PN_CATALOG_ACCESS_TAG, items=access_opts)
        dpg.set_value(
            PN_CATALOG_TYPE_TAG,
            cur_type if cur_type in type_opts else (
                "Database" if "Database" in type_opts else PN_CATALOG_TYPE_ALL
            ),
        )
        dpg.set_value(
            PN_CATALOG_ACCESS_TAG,
            cur_access if cur_access in access_opts else PN_CATALOG_ACCESS_ALL,
        )

    def _update_catalog() -> None:
        dpg.set_value(PN_CATALOG_STATUS_TAG, tr("dialog.141"))
        try:
            dpg.split_frame()
        except Exception:
            pass
        try:
            rows = download_online_db_catalog()
        except Exception as exc:
            dpg.set_value(PN_CATALOG_STATUS_TAG, tr("dialog.142").format(exc))
            show_dialog(tr("common.tip"), tr("dialog.143").format(exc))
            return
        state["catalog"] = rows
        _reload_filter_options()
        _apply_filter()
        show_dialog(tr("common.tip"), tr("dialog.144").format(len(rows)))

    def _open_web() -> None:
        item = _selected_item()
        if item is None:
            show_dialog(tr("common.tip"), tr("dialog.145"))
            return
        url = catalog_item_url(item)
        if not url:
            show_dialog(tr("common.tip"), tr("dialog.146"))
            return
        import webbrowser

        webbrowser.open(url)

    def _use_db() -> None:
        item = _selected_item()
        if item is None:
            show_dialog(tr("common.tip"), tr("dialog.145"))
            return
        slug = str(item.get("slug") or "").strip()
        if not slug:
            show_dialog(tr("common.tip"), tr("dialog.147"))
            return
        if on_picked is None:
            _finish(dismiss=True)
            return
        _finish(dismiss=False)
        on_picked(slug)

    def _toggle_slug_sort() -> None:
        state["slug_desc"] = not bool(state.get("slug_desc"))
        if dpg.does_item_exist(PN_CATALOG_SORT_TAG):
            dpg.configure_item(
                PN_CATALOG_SORT_TAG,
                label=tr("dialog.148") if state["slug_desc"] else tr("dialog.149"),
            )
        _apply_filter()

    with dpg.window(
        tag=PN_CATALOG_DIALOG_TAG,
        label=tr("dialog.150"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=_close,
    ):
        dpg.add_text(tr("dialog.151"))
        dpg.add_input_text(
            tag=PN_CATALOG_SEARCH_TAG,
            default_value="",
            hint=tr("dialog.152"),
            width=list_w,
        )
        with dpg.group(horizontal=True):
            dpg.add_combo(
                items=type_items,
                tag=PN_CATALOG_TYPE_TAG,
                default_value="Database" if "Database" in type_items else PN_CATALOG_TYPE_ALL,
                width=140,
            )
            dpg.add_combo(
                items=access_items,
                tag=PN_CATALOG_ACCESS_TAG,
                default_value=PN_CATALOG_ACCESS_ALL,
                width=160,
            )
            dpg.add_checkbox(
                label=tr("dialog.153"),
                tag=PN_CATALOG_LATEST_TAG,
                default_value=True,
            )
            dpg.add_button(
                label=tr("dialog.149"),
                tag=PN_CATALOG_SORT_TAG,
                width=56,
            )
            dpg.add_button(
                label=tr("dialog.154"),
                tag=PN_CATALOG_UPDATE_TAG,
                width=56,
            )
            dpg.add_text(
                catalog_note or "",
                tag=PN_CATALOG_STATUS_TAG,
            )
        dpg.add_text("slug")
        dpg.add_listbox(
            items=[_PN_CATALOG_EMPTY],
            tag=PN_CATALOG_LIST_TAG,
            width=list_w,
            num_items=10,
        )
        dpg.add_text(tr("dialog.155"))
        with dpg.child_window(
            width=list_w,
            height=150,
            border=True,
            autosize_x=False,
            autosize_y=False,
        ):
            dpg.add_text(
                "",
                tag=PN_CATALOG_DETAIL_TAG,
                wrap=max(40, list_w - 20),
            )
        with dpg.child_window(
            width=list_w,
            height=64,
            border=True,
            autosize_x=False,
            autosize_y=False,
        ):
            dpg.add_text(
                tr("dialog.139"),
                tag=PN_CATALOG_TOPICS_TAG,
                wrap=max(40, list_w - 20),
            )
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("dialog.156"), width=96, callback=lambda: _open_web())
            if on_picked is not None:
                dpg.add_button(label=tr("dialog.157"), width=96, callback=lambda: _use_db())
            dpg.add_button(label=tr("common.close"), width=80, callback=lambda: _finish(True))

    dpg.set_item_callback(PN_CATALOG_SEARCH_TAG, lambda *_: _apply_filter())
    dpg.set_item_callback(PN_CATALOG_TYPE_TAG, lambda *_: _apply_filter())
    dpg.set_item_callback(PN_CATALOG_ACCESS_TAG, lambda *_: _apply_filter())
    dpg.set_item_callback(PN_CATALOG_LATEST_TAG, lambda *_: _apply_filter())
    dpg.set_item_callback(PN_CATALOG_SORT_TAG, lambda *_: _toggle_slug_sort())
    dpg.set_item_callback(PN_CATALOG_UPDATE_TAG, lambda *_: _update_catalog())
    dpg.set_item_callback(PN_CATALOG_LIST_TAG, lambda *_: _refresh_detail())
    _apply_filter()
    if catalog_note and dpg.does_item_exist(PN_CATALOG_STATUS_TAG):
        dpg.set_value(PN_CATALOG_STATUS_TAG, catalog_note)
    dpg.show_item(PN_CATALOG_DIALOG_TAG)
    try:
        dpg.focus_item(PN_CATALOG_DIALOG_TAG)
    except Exception:
        pass


OPEN_WFDB_DIALOG_TAG = "dialog_open_wfdb"
OPEN_WFDB_MODE_TAG = "dialog_open_wfdb_mode"
OPEN_WFDB_ONLINE_GROUP_TAG = "dialog_open_wfdb_online_group"
OPEN_WFDB_LOCAL_GROUP_TAG = "dialog_open_wfdb_local_group"
OPEN_WFDB_DB_TAG = "dialog_open_wfdb_db"
OPEN_WFDB_RECENT_TAG = "dialog_open_wfdb_recent"
OPEN_WFDB_ONLINE_LIST_TAG = "dialog_open_wfdb_online_list"
_OPEN_WFDB_RECENT_EMPTY = tr("dialog.158")
OPEN_WFDB_ONLINE_STATUS_TAG = "dialog_open_wfdb_online_status"
OPEN_WFDB_DIR_TAG = "dialog_open_wfdb_dir"
OPEN_WFDB_RECENT_DIR_TAG = "dialog_open_wfdb_recent_dir"
OPEN_WFDB_LOCAL_LIST_TAG = "dialog_open_wfdb_local_list"
OPEN_WFDB_LOCAL_STATUS_TAG = "dialog_open_wfdb_local_status"
OPEN_WFDB_LOAD_BTN_TAG = "dialog_open_wfdb_load_btn"
OPEN_WFDB_CANCEL_BTN_TAG = "dialog_open_wfdb_cancel_btn"
OPEN_WFDB_ANN_TAG = "dialog_open_wfdb_ann"
_OPEN_WFDB_ANN_AUTO = tr("common.auto")
_OPEN_WFDB_PLACEHOLDER = tr("dialog.159")
_OPEN_WFDB_RECENT_DIR_EMPTY = tr("dialog.160")
_OPEN_WFDB_SPINNER = ("|", "/", "-", "\\")

# 主循环每帧调用；不用 set_frame_callback（同帧会互相覆盖，状态会停住）
_UI_DEFER_JOBS: list[dict[str, Any]] = []
_OPEN_WFDB_LOAD_TICK: Callable[[], None] | None = None


def _wfdb_ann_menu_items(exts: list[str] | None) -> list[str]:
    """标注下拉：自动，加上库里声明的扩展名；还没有列表时给出 QT 常用后缀。"""
    names = [str(ext).strip().lstrip(".") for ext in (exts or []) if str(ext).strip()]
    if not names:
        names = list(WFDB_ANN_CHOICES)
    items = [_OPEN_WFDB_ANN_AUTO]
    seen: set[str] = set()
    for ext in names:
        key = ext.lower()
        if key in seen:
            continue
        seen.add(key)
        label = annotator_menu_label(ext)
        if label and label not in items:
            items.append(label)
    return items


def schedule_ui_defer(callback: Callable[[], None], *, frames: int = 2) -> None:
    """延后若干主循环帧再执行（安全创建窗口/theme）。"""
    _UI_DEFER_JOBS.append(
        {"fn": callback, "frames": max(1, int(frames))}
    )


def tick_dialog_jobs() -> None:
    """由应用主循环每帧调用：刷新在线加载/预处理等待状态，并执行延后任务。"""
    ticker = _OPEN_WFDB_LOAD_TICK
    if ticker is not None:
        try:
            ticker()
        except Exception as exc:
            print(f"tick_dialog_jobs load: {exc}")
    try:
        from dialog_clean import tick_clean_compute_job

        tick_clean_compute_job()
    except Exception as exc:
        print(f"tick_dialog_jobs clean: {exc}")
    if not _UI_DEFER_JOBS:
        return
    remain: list[dict[str, Any]] = []
    for job in _UI_DEFER_JOBS:
        left = int(job.get("frames") or 1) - 1
        if left > 0:
            job["frames"] = left
            remain.append(job)
            continue
        fn = job.get("fn")
        if callable(fn):
            try:
                fn()
            except Exception as exc:
                print(f"tick_dialog_jobs defer: {exc}")
    _UI_DEFER_JOBS[:] = remain


def show_open_wfdb_dialog(
    on_loaded: Callable[[DataSource], None],
    *,
    initial_db: str | None = None,
    initial_dir: str | None = None,
    status_note: str | None = None,
) -> None:
    """打开 WFDB：在线输入库名拉记录列表，或本地扫 RECORDS / .hea+.dat。"""
    if dpg.does_item_exist(OPEN_WFDB_DIALOG_TAG):
        dpg.delete_item(OPEN_WFDB_DIALOG_TAG)

    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = min(640, max(520, vw - 80))
    dlg_h = min(int(vh - 40), 560)
    dlg_h = max(dlg_h, 480)
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)
    list_w = dlg_w - 36
    recent_dbs = load_recent_online_dbs()
    recent_dirs = load_recent_local_dirs()
    last_mode = load_last_open_mode()
    default_mode_label = tr("common.local") if last_mode == "local" else tr("common.online")
    if initial_dir is not None:
        default_dir = initial_dir
    else:
        default_dir = ""
        for cand in recent_dirs:
            if cand and Path(cand).is_dir():
                default_dir = cand
                break
        if not default_dir:
            default_dir = MITDB_DIR if Path(MITDB_DIR).is_dir() else ""
    default_db = (initial_db or "").strip() or (
        recent_dbs[0] if recent_dbs else "mitdb"
    )
    online_status = (status_note or "").strip() or tr("dialog.161")
    load_job: dict[str, Any] = {
        "busy": False,
        "tick": 0,
        "t0": 0.0,
        "db": "",
        "rec": "",
        "result": None,
        "error": None,
        "done": False,
        "finishing": False,
        "poll_gen": 0,
        "cancel": False,
        "ann": "",
    }

    def _selected_ann_ext() -> str | None:
        if not dpg.does_item_exist(OPEN_WFDB_ANN_TAG):
            return None
        return annotator_ext_from_menu_label(str(dpg.get_value(OPEN_WFDB_ANN_TAG) or ""))

    def _set_ann_items(exts: list[str] | None) -> None:
        if not dpg.does_item_exist(OPEN_WFDB_ANN_TAG):
            return
        items = _wfdb_ann_menu_items(exts)
        current = str(dpg.get_value(OPEN_WFDB_ANN_TAG) or "")
        dpg.configure_item(OPEN_WFDB_ANN_TAG, items=items)
        if current in items:
            dpg.set_value(OPEN_WFDB_ANN_TAG, current)
            return
        want = annotator_ext_from_menu_label(current)
        for item in items:
            if annotator_ext_from_menu_label(item) == want:
                dpg.set_value(OPEN_WFDB_ANN_TAG, item)
                return
        dpg.set_value(OPEN_WFDB_ANN_TAG, items[0])

    def _abandon_load(*, status: str | None = None) -> None:
        """放弃当前在线加载任务（不关窗口）。后台线程结果将被丢弃。"""
        global _OPEN_WFDB_LOAD_TICK
        if not load_job["busy"] and not load_job["done"]:
            return
        load_job["cancel"] = True
        load_job["busy"] = False
        load_job["done"] = False
        load_job["finishing"] = False
        load_job["result"] = None
        load_job["error"] = None
        load_job["poll_gen"] = int(load_job["poll_gen"]) + 1
        if _OPEN_WFDB_LOAD_TICK is _tick_load:
            _OPEN_WFDB_LOAD_TICK = None
        _set_load_controls(True)
        if status and dpg.does_item_exist(OPEN_WFDB_ONLINE_STATUS_TAG):
            dpg.set_value(OPEN_WFDB_ONLINE_STATUS_TAG, status)

    def _close(sender=None, app_data=None) -> None:
        """关闭窗口；若正在下载则一并放弃任务。"""
        global _OPEN_WFDB_LOAD_TICK
        if load_job["busy"] or load_job["done"] or load_job["finishing"]:
            load_job["cancel"] = True
            load_job["busy"] = False
            load_job["done"] = False
            load_job["finishing"] = False
            load_job["result"] = None
            load_job["error"] = None
            load_job["poll_gen"] = int(load_job["poll_gen"]) + 1
        if _OPEN_WFDB_LOAD_TICK is _tick_load:
            _OPEN_WFDB_LOAD_TICK = None
        if dpg.does_item_exist(OPEN_WFDB_DIALOG_TAG):
            dpg.delete_item(OPEN_WFDB_DIALOG_TAG)

    def _on_cancel_btn() -> None:
        """取消：下载中只停任务并留在对话框；空闲时关闭对话框。"""
        if load_job["busy"]:
            _abandon_load(status=tr("dialog.162"))
            return
        _close()

    def _set_load_controls(enabled: bool) -> None:
        # enabled=True 表示空闲可点「加载」；关闭按钮始终可用
        if dpg.does_item_exist(OPEN_WFDB_LOAD_BTN_TAG):
            dpg.configure_item(
                OPEN_WFDB_LOAD_BTN_TAG,
                enabled=enabled,
                label=tr("common.load") if enabled else tr("common.loading"),
            )
        if dpg.does_item_exist(OPEN_WFDB_CANCEL_BTN_TAG):
            dpg.configure_item(
                OPEN_WFDB_CANCEL_BTN_TAG,
                enabled=True,
                label=tr("common.cancel") if enabled else tr("dialog.163"),
            )
        if dpg.does_item_exist(OPEN_WFDB_DIALOG_TAG):
            try:
                dpg.configure_item(OPEN_WFDB_DIALOG_TAG, no_close=False)
            except Exception:
                pass

    def _paint_load_status() -> None:
        if not dpg.does_item_exist(OPEN_WFDB_ONLINE_STATUS_TAG):
            return
        spin = _OPEN_WFDB_SPINNER[load_job["tick"] % len(_OPEN_WFDB_SPINNER)]
        elapsed = max(0, int(time.time() - float(load_job["t0"])))
        # 变化部分（秒数、旋转符）放文末，避免中间改宽导致整行抖动
        ann = str(load_job.get("ann") or "")
        ann_bit = f" .{ann}" if ann else ""
        dpg.set_value(
            OPEN_WFDB_ONLINE_STATUS_TAG,
            (
                tr("dialog.164").format(load_job['db'], load_job['rec'], ann_bit, elapsed, spin)
            ),
        )

    def _finish_online_load() -> None:
        if load_job["finishing"]:
            return
        if load_job.get("cancel"):
            return
        if not load_job["busy"] and not load_job["done"]:
            return
        load_job["finishing"] = True
        load_job["busy"] = False
        err = load_job["error"]
        src = load_job["result"]
        db = str(load_job["db"] or "")
        load_job["done"] = False
        load_job["result"] = None
        load_job["error"] = None
        global _OPEN_WFDB_LOAD_TICK
        if _OPEN_WFDB_LOAD_TICK is _tick_load:
            _OPEN_WFDB_LOAD_TICK = None

        def _after_fail(message: str) -> None:
            load_job["finishing"] = False
            if load_job.get("cancel"):
                return
            if dpg.does_item_exist(OPEN_WFDB_DIALOG_TAG):
                _set_load_controls(True)
                if dpg.does_item_exist(OPEN_WFDB_ONLINE_STATUS_TAG):
                    dpg.set_value(OPEN_WFDB_ONLINE_STATUS_TAG, message)
            show_dialog(tr("common.tip"), message)

        def _after_ok() -> None:
            try:
                if load_job.get("cancel"):
                    return
                if db:
                    remember_online_db(db)
                remember_open_mode("online")
                if dpg.does_item_exist(OPEN_WFDB_DIALOG_TAG):
                    dpg.configure_item(OPEN_WFDB_DIALOG_TAG, on_close=lambda: None)
                    dpg.delete_item(OPEN_WFDB_DIALOG_TAG)
                on_loaded(src)
            finally:
                load_job["finishing"] = False

        if err is not None:
            schedule_ui_defer(lambda: _after_fail(tr("dialog.165").format(err)), frames=2)
            return
        if src is None:
            schedule_ui_defer(lambda: _after_fail(tr("dialog.166")), frames=2)
            return
        if dpg.does_item_exist(OPEN_WFDB_DIALOG_TAG):
            dpg.configure_item(OPEN_WFDB_DIALOG_TAG, on_close=lambda: None)
            dpg.delete_item(OPEN_WFDB_DIALOG_TAG)
        schedule_ui_defer(_after_ok, frames=2)

    def _tick_load() -> None:
        if load_job["finishing"] or load_job.get("cancel"):
            return
        if not load_job["busy"]:
            return
        if not dpg.does_item_exist(OPEN_WFDB_DIALOG_TAG):
            load_job["busy"] = False
            load_job["cancel"] = True
            return
        load_job["tick"] = int(load_job["tick"]) + 1
        _paint_load_status()
        if load_job["done"]:
            _finish_online_load()

    def _start_online_load(db: str, rec: str, ann_ext: str | None = None) -> None:
        global _OPEN_WFDB_LOAD_TICK
        load_job["poll_gen"] = int(load_job["poll_gen"]) + 1
        gen = int(load_job["poll_gen"])
        load_job["busy"] = True
        load_job["cancel"] = False
        load_job["finishing"] = False
        load_job["done"] = False
        load_job["result"] = None
        load_job["error"] = None
        load_job["tick"] = 0
        load_job["t0"] = time.time()
        load_job["db"] = db
        load_job["rec"] = rec
        load_job["ann"] = ann_ext or ""
        _OPEN_WFDB_LOAD_TICK = _tick_load
        _set_load_controls(False)
        _paint_load_status()

        def _worker() -> None:
            try:
                result = load_online_record(db, rec, ann_ext=ann_ext)
                err: Exception | None = None
            except Exception as exc:
                result = None
                err = exc
            # 已取消或开启了新一轮加载：丢弃结果
            if load_job.get("cancel") or int(load_job["poll_gen"]) != gen:
                return
            if err is not None:
                load_job["error"] = err
            else:
                load_job["result"] = result
            load_job["done"] = True

        threading.Thread(target=_worker, daemon=True).start()

    def _mode() -> str:
        raw = str(dpg.get_value(OPEN_WFDB_MODE_TAG) or default_mode_label)
        return "local" if raw.startswith(tr("common.local")) else "online"

    def _set_list(tag: str, records: list[str]) -> None:
        items = records if records else [_OPEN_WFDB_PLACEHOLDER]
        dpg.configure_item(tag, items=items)
        dpg.set_value(tag, items[0])

    def _apply_mode() -> None:
        online = _mode() == "online"
        if online:
            dpg.show_item(OPEN_WFDB_ONLINE_GROUP_TAG)
            dpg.hide_item(OPEN_WFDB_LOCAL_GROUP_TAG)
        else:
            dpg.hide_item(OPEN_WFDB_ONLINE_GROUP_TAG)
            dpg.show_item(OPEN_WFDB_LOCAL_GROUP_TAG)

    def _recent_items(names: list[str] | None = None) -> list[str]:
        rows = names if names is not None else load_recent_online_dbs()
        return rows if rows else [_OPEN_WFDB_RECENT_EMPTY]

    def _recent_dir_items(names: list[str] | None = None) -> list[str]:
        rows = names if names is not None else load_recent_local_dirs()
        return rows if rows else [_OPEN_WFDB_RECENT_DIR_EMPTY]

    def _refresh_recent(db_name: str | None = None) -> None:
        names = remember_online_db(db_name) if db_name else load_recent_online_dbs()
        items = _recent_items(names)
        if not dpg.does_item_exist(OPEN_WFDB_RECENT_TAG):
            return
        dpg.configure_item(OPEN_WFDB_RECENT_TAG, items=items)
        current = str(dpg.get_value(OPEN_WFDB_DB_TAG) or "").strip()
        if current and current in items:
            dpg.set_value(OPEN_WFDB_RECENT_TAG, current)
        else:
            dpg.set_value(OPEN_WFDB_RECENT_TAG, items[0])

    def _refresh_recent_dirs(dir_path: str | None = None) -> None:
        names = remember_local_dir(dir_path) if dir_path else load_recent_local_dirs()
        items = _recent_dir_items(names)
        if not dpg.does_item_exist(OPEN_WFDB_RECENT_DIR_TAG):
            return
        dpg.configure_item(OPEN_WFDB_RECENT_DIR_TAG, items=items)
        current = str(dpg.get_value(OPEN_WFDB_DIR_TAG) or "").strip()
        try:
            current_key = str(Path(current).expanduser().resolve()) if current else ""
        except OSError:
            current_key = current
        if current_key and current_key in items:
            dpg.set_value(OPEN_WFDB_RECENT_DIR_TAG, current_key)
        elif current and current in items:
            dpg.set_value(OPEN_WFDB_RECENT_DIR_TAG, current)
        else:
            dpg.set_value(OPEN_WFDB_RECENT_DIR_TAG, items[0])

    def _on_recent_pick() -> None:
        name = str(dpg.get_value(OPEN_WFDB_RECENT_TAG) or "").strip()
        if not name or name == _OPEN_WFDB_RECENT_EMPTY:
            return
        dpg.set_value(OPEN_WFDB_DB_TAG, name)
        _fetch_online()

    def _on_recent_dir_pick() -> None:
        path = str(dpg.get_value(OPEN_WFDB_RECENT_DIR_TAG) or "").strip()
        if not path or path == _OPEN_WFDB_RECENT_DIR_EMPTY:
            return
        dpg.set_value(OPEN_WFDB_DIR_TAG, path)
        if Path(path).is_dir():
            _scan_local()
        else:
            _set_list(OPEN_WFDB_LOCAL_LIST_TAG, [])
            dpg.set_value(OPEN_WFDB_LOCAL_STATUS_TAG, tr("dialog.107"))

    def _fetch_online() -> None:
        db = str(dpg.get_value(OPEN_WFDB_DB_TAG) or "").strip()
        dpg.set_value(OPEN_WFDB_ONLINE_STATUS_TAG, tr("dialog.167"))
        try:
            recs = list_online_records(db)
        except Exception as exc:
            _set_list(OPEN_WFDB_ONLINE_LIST_TAG, [])
            dpg.set_value(OPEN_WFDB_ONLINE_STATUS_TAG, tr("dialog.168").format(exc))
            show_dialog(tr("common.tip"), tr("dialog.169").format(exc))
            return
        _set_list(OPEN_WFDB_ONLINE_LIST_TAG, recs)
        _set_ann_items(get_physionet_annotators(db))
        dpg.set_value(OPEN_WFDB_ONLINE_STATUS_TAG, tr("dialog.170").format(db, len(recs)))

    def _reopen_after_catalog(
        *,
        db_name: str,
        dir_path: str,
        note: str | None = None,
    ) -> None:
        # 等目录窗真正拆掉后再建 modal，避免同帧叠窗失败。
        try:
            dpg.split_frame()
        except Exception:
            pass
        show_open_wfdb_dialog(
            on_loaded,
            initial_db=db_name,
            initial_dir=dir_path,
            status_note=note,
        )

    def _open_catalog() -> None:
        cur_db = str(dpg.get_value(OPEN_WFDB_DB_TAG) or default_db).strip()
        cur_dir = str(dpg.get_value(OPEN_WFDB_DIR_TAG) or default_dir)
        # DearPyGui 叠两个 modal 会拆掉父窗；先关掉本窗，目录结束再重建。
        if dpg.does_item_exist(OPEN_WFDB_DIALOG_TAG):
            dpg.configure_item(OPEN_WFDB_DIALOG_TAG, on_close=lambda: None)
            dpg.delete_item(OPEN_WFDB_DIALOG_TAG)
        try:
            dpg.split_frame()
        except Exception:
            pass

        def _after_pick(slug: str) -> None:
            name = (slug or "").strip() or cur_db
            _reopen_after_catalog(
                db_name=name,
                dir_path=cur_dir,
                note=tr("dialog.171").format(name) if name else None,
            )

        def _after_dismiss() -> None:
            _reopen_after_catalog(db_name=cur_db, dir_path=cur_dir)

        try:
            show_physionet_catalog_dialog(
                _after_pick,
                on_dismiss=_after_dismiss,
            )
        except Exception as exc:
            _reopen_after_catalog(db_name=cur_db, dir_path=cur_dir)
            show_dialog(tr("common.tip"), tr("dialog.172").format(exc))

    def _browse_dir() -> None:
        import tkinter as tk

        initial = str(dpg.get_value(OPEN_WFDB_DIR_TAG) or "")
        init_dir = initial if initial and Path(initial).is_dir() else str(Path.cwd())
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        path = filedialog.askdirectory(
            title=tr("dialog.105"),
            initialdir=init_dir,
            parent=root,
        )
        root.destroy()
        if path:
            dpg.set_value(OPEN_WFDB_DIR_TAG, path)
            dpg.set_value(OPEN_WFDB_LOCAL_STATUS_TAG, tr("dialog.106"))
            _set_list(OPEN_WFDB_LOCAL_LIST_TAG, [])

    def _scan_local() -> None:
        dir_path = str(dpg.get_value(OPEN_WFDB_DIR_TAG) or "").strip()
        try:
            recs, note = list_local_records(dir_path)
        except Exception as exc:
            _set_list(OPEN_WFDB_LOCAL_LIST_TAG, [])
            dpg.set_value(OPEN_WFDB_LOCAL_STATUS_TAG, tr("dialog.102").format(exc))
            show_dialog(tr("common.tip"), str(exc))
            return
        _set_list(OPEN_WFDB_LOCAL_LIST_TAG, recs)
        dpg.set_value(OPEN_WFDB_LOCAL_STATUS_TAG, note)
        _set_ann_items(get_local_annotators(dir_path))
        _on_local_select()

    def _on_local_select() -> None:
        rec = str(dpg.get_value(OPEN_WFDB_LOCAL_LIST_TAG) or "")
        dir_path = str(dpg.get_value(OPEN_WFDB_DIR_TAG) or "").strip()
        if is_placeholder_record(rec) or not dir_path:
            return
        info = inspect_local_record(dir_path, rec)
        hits = present_ann_exts(dir_path, rec)
        if hits:
            _set_ann_items(hits)
        dpg.set_value(
            OPEN_WFDB_LOCAL_STATUS_TAG,
            f"{rec}：{format_file_status(info)}",
        )

    def _on_load() -> None:
        if load_job["busy"]:
            return
        online = _mode() == "online"
        if online:
            db = str(dpg.get_value(OPEN_WFDB_DB_TAG) or "").strip()
            rec = str(dpg.get_value(OPEN_WFDB_ONLINE_LIST_TAG) or "")
            if not db:
                show_dialog(tr("common.tip"), tr("dialog.173"))
                return
            if is_placeholder_record(rec):
                show_dialog(tr("common.tip"), tr("dialog.109"))
                return
            _start_online_load(db, rec, _selected_ann_ext())
            return

        try:
            dir_path = str(dpg.get_value(OPEN_WFDB_DIR_TAG) or "").strip()
            rec = str(dpg.get_value(OPEN_WFDB_LOCAL_LIST_TAG) or "")
            if rec and not is_placeholder_record(rec):
                info = inspect_local_record(dir_path, rec)
                dpg.set_value(
                    OPEN_WFDB_LOCAL_STATUS_TAG,
                    f"{rec}：{format_file_status(info)}",
                )
            src = load_local_record(dir_path, rec, ann_ext=_selected_ann_ext())
        except Exception as exc:
            show_dialog(tr("common.tip"), str(exc))
            return
        remember_local_dir(dir_path)
        remember_open_mode("local")
        _close()
        on_loaded(src)

    with dpg.window(
        tag=OPEN_WFDB_DIALOG_TAG,
        label=tr("dialog.174"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        no_close=False,
        on_close=_close,
    ):
        dpg.add_text(tr("dialog.175"))
        dpg.add_radio_button(
            items=[tr("common.online"), tr("common.local")],
            tag=OPEN_WFDB_MODE_TAG,
            default_value=default_mode_label,
            horizontal=True,
            callback=lambda *_: _apply_mode(),
        )
        with dpg.group(
            tag=OPEN_WFDB_ONLINE_GROUP_TAG,
            show=(default_mode_label == tr("common.online")),
        ):
            dpg.add_text(tr("dialog.176"))
            with dpg.group(horizontal=True):
                dpg.add_input_text(
                    tag=OPEN_WFDB_DB_TAG,
                    default_value=default_db,
                    width=list_w - 188,
                )
                dpg.add_button(
                    label=tr("dialog.177"),
                    width=80,
                    callback=lambda: _open_catalog(),
                )
                dpg.add_button(label=tr("dialog.178"), width=88, callback=lambda: _fetch_online())
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.179"))
                dpg.add_combo(
                    items=_recent_items(recent_dbs),
                    tag=OPEN_WFDB_RECENT_TAG,
                    default_value=(
                        default_db
                        if default_db in recent_dbs
                        else (
                            recent_dbs[0] if recent_dbs else _OPEN_WFDB_RECENT_EMPTY
                        )
                    ),
                    width=list_w - 100,
                )
            dpg.add_text(tr("dialog.114"))
            dpg.add_listbox(
                items=[_OPEN_WFDB_PLACEHOLDER],
                tag=OPEN_WFDB_ONLINE_LIST_TAG,
                width=list_w,
                num_items=9,
            )
            dpg.add_text(online_status, tag=OPEN_WFDB_ONLINE_STATUS_TAG, wrap=list_w)
        with dpg.group(
            tag=OPEN_WFDB_LOCAL_GROUP_TAG,
            show=(default_mode_label == tr("common.local")),
        ):
            dpg.add_text(tr("dialog.112"))
            with dpg.group(horizontal=True):
                dpg.add_input_text(
                    tag=OPEN_WFDB_DIR_TAG,
                    default_value=default_dir,
                    width=list_w - 160,
                )
                dpg.add_button(label=tr("common.browse"), width=56, callback=lambda: _browse_dir())
                dpg.add_button(label=tr("common.scan"), width=56, callback=lambda: _scan_local())
            with dpg.group(horizontal=True):
                dpg.add_text(tr("dialog.113"))
                dpg.add_combo(
                    items=_recent_dir_items(recent_dirs),
                    tag=OPEN_WFDB_RECENT_DIR_TAG,
                    default_value=(
                        default_dir
                        if default_dir in recent_dirs
                        else (
                            recent_dirs[0]
                            if recent_dirs
                            else _OPEN_WFDB_RECENT_DIR_EMPTY
                        )
                    ),
                    width=list_w - 100,
                )
            dpg.add_text(tr("dialog.114"))
            dpg.add_listbox(
                items=[_OPEN_WFDB_PLACEHOLDER],
                tag=OPEN_WFDB_LOCAL_LIST_TAG,
                width=list_w,
                num_items=9,
                callback=lambda *_: _on_local_select(),
            )
            dpg.add_text(
                tr("dialog.180"),
                tag=OPEN_WFDB_LOCAL_STATUS_TAG,
                wrap=list_w,
            )
        dpg.add_spacer(height=4)
        dpg.add_text(tr("dialog.181"))
        dpg.add_combo(
            items=_wfdb_ann_menu_items(None),
            tag=OPEN_WFDB_ANN_TAG,
            default_value=_OPEN_WFDB_ANN_AUTO,
            width=list_w,
        )
        dpg.add_spacer(height=8)
        with dpg.group(horizontal=True):
            dpg.add_button(
                label=tr("common.load"),
                width=80,
                tag=OPEN_WFDB_LOAD_BTN_TAG,
                callback=lambda: _on_load(),
            )
            dpg.add_button(
                label=tr("common.cancel"),
                width=80,
                tag=OPEN_WFDB_CANCEL_BTN_TAG,
                callback=lambda: _on_cancel_btn(),
            )

    dpg.set_item_callback(OPEN_WFDB_RECENT_TAG, lambda *_: _on_recent_pick())
    dpg.set_item_callback(OPEN_WFDB_RECENT_DIR_TAG, lambda *_: _on_recent_dir_pick())
    dpg.set_value(OPEN_WFDB_DB_TAG, default_db)
    _apply_mode()
    dpg.show_item(OPEN_WFDB_DIALOG_TAG)
    try:
        dpg.focus_item(OPEN_WFDB_DIALOG_TAG)
    except Exception:
        pass

