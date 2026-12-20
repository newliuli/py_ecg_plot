"""监护仪波形与界面颜色设置对话框。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

import dearpygui.dearpygui as dpg

from ecg_helper import (
    BASIC_COLORS,
    COLOR_BACKGROUD,
    COLOR_ECG,
    COLOR_GRID,
    COLOR_HR,
    COLOR_PACE,
    COLOR_PLETH,
    COLOR_PULSE,
    COLOR_RESP,
    COLOR_SPO2,
)
from theme_config import (
    PRESET_DARK,
    PRESET_LIGHT,
    get_theme_colors,
    load_document,
    save_document,
    set_theme_colors,
)
from i18n import tr



THEME_DIALOG_TAG = "monitor_theme_color_dialog"
THEME_PRESET_COMBO_TAG = "monitor_theme_preset_combo"

_TAG_GRID = "theme_color_edit_grid"
_TAG_BACKGROUND = "theme_color_edit_background"
_TAG_ECG = "theme_color_edit_ecg"
_TAG_RESP = "theme_color_edit_resp"
_TAG_PLETH = "theme_color_edit_pleth"
_TAG_SPO2 = "theme_color_edit_spo2"
_TAG_HR = "theme_color_edit_hr"
_TAG_PULSE = "theme_color_edit_pulse"
_TAG_PACE = "theme_color_edit_pace"

_PRESET_LABELS = (tr("theme.001"), tr("theme.002"))
_PRESET_LABEL_TO_KEY = {tr("theme.001"): PRESET_LIGHT, tr("theme.002"): PRESET_DARK}
_PRESET_KEY_TO_LABEL = {PRESET_LIGHT: tr("theme.001"), PRESET_DARK: tr("theme.002")}


@dataclass
class MonitorThemeColors:
    """对话框收集的一套颜色，RGBA 0–255。"""

    grid: tuple[int, int, int, int]
    background: tuple[int, int, int, int]
    ecg: tuple[int, int, int, int]
    resp: tuple[int, int, int, int]
    pleth: tuple[int, int, int, int]
    spo2: tuple[int, int, int, int]
    hr: tuple[int, int, int, int]
    pulse: tuple[int, int, int, int]
    pace: tuple[int, int, int, int]


def default_monitor_theme_colors() -> MonitorThemeColors:
    return MonitorThemeColors(
        grid=COLOR_GRID,
        background=COLOR_BACKGROUD,
        ecg=COLOR_ECG,
        resp=COLOR_RESP,
        pleth=COLOR_PLETH,
        spo2=COLOR_SPO2,
        hr=COLOR_HR,
        pulse=COLOR_PULSE,
        pace=COLOR_PACE,
    )


def _dict_to_monitor(d: dict) -> MonitorThemeColors:
    def t(key: str, fb: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        v = d.get(key, fb)
        if isinstance(v, (list, tuple)) and len(v) >= 3:
            a = int(v[3]) if len(v) > 3 else 255
            return (int(v[0]), int(v[1]), int(v[2]), a)
        return fb

    fb = default_monitor_theme_colors()
    return MonitorThemeColors(
        grid=t("grid", fb.grid),
        background=t("background", fb.background),
        ecg=t("ecg", fb.ecg),
        resp=t("resp", fb.resp),
        pleth=t("pleth", fb.pleth),
        spo2=t("spo2", fb.spo2),
        hr=t("hr", fb.hr),
        pulse=t("pulse", fb.pulse),
        pace=t("pace", fb.pace),
    )


def _monitor_to_dict(c: MonitorThemeColors) -> dict[str, list[int]]:
    return {
        "grid": list(c.grid),
        "background": list(c.background),
        "ecg": list(c.ecg),
        "resp": list(c.resp),
        "pleth": list(c.pleth),
        "spo2": list(c.spo2),
        "hr": list(c.hr),
        "pulse": list(c.pulse),
        "pace": list(c.pace),
    }


def load_active_monitor_theme_colors() -> MonitorThemeColors:
    """按 system_config 当前主题方案，从 theme_config.json 读取颜色。"""
    try:
        from system_config import get_theme_active

        key = get_theme_active()
    except Exception:
        key = PRESET_LIGHT
    doc = load_document()
    if key not in (PRESET_LIGHT, PRESET_DARK):
        key = PRESET_LIGHT
    return _dict_to_monitor(get_theme_colors(doc, key))


def _norm_rgba(v) -> tuple[int, int, int, int]:
    if v is None:
        return (255, 255, 255, 255)
    t = tuple(int(x) for x in v)
    if len(t) == 3:
        return (t[0], t[1], t[2], 255)
    if len(t) >= 4:
        return (t[0], t[1], t[2], t[3])
    return (255, 255, 255, 255)


def collect_monitor_theme_from_dialog() -> MonitorThemeColors:
    return MonitorThemeColors(
        grid=_norm_rgba(dpg.get_value(_TAG_GRID)),
        background=_norm_rgba(dpg.get_value(_TAG_BACKGROUND)),
        ecg=_norm_rgba(dpg.get_value(_TAG_ECG)),
        resp=_norm_rgba(dpg.get_value(_TAG_RESP)),
        pleth=_norm_rgba(dpg.get_value(_TAG_PLETH)),
        spo2=_norm_rgba(dpg.get_value(_TAG_SPO2)),
        hr=_norm_rgba(dpg.get_value(_TAG_HR)),
        pulse=_norm_rgba(dpg.get_value(_TAG_PULSE)),
        pace=_norm_rgba(dpg.get_value(_TAG_PACE)),
    )


def _push_colors_to_ui(c: MonitorThemeColors) -> None:
    dpg.set_value(_TAG_GRID, list(c.grid))
    dpg.set_value(_TAG_BACKGROUND, list(c.background))
    dpg.set_value(_TAG_ECG, list(c.ecg))
    dpg.set_value(_TAG_RESP, list(c.resp))
    dpg.set_value(_TAG_PLETH, list(c.pleth))
    dpg.set_value(_TAG_SPO2, list(c.spo2))
    dpg.set_value(_TAG_HR, list(c.hr))
    dpg.set_value(_TAG_PULSE, list(c.pulse))
    dpg.set_value(_TAG_PACE, list(c.pace))


def _close_dialog() -> None:
    if dpg.does_item_exist(THEME_DIALOG_TAG):
        dpg.delete_item(THEME_DIALOG_TAG)


def _add_color_row(label: str, tag: str, default_rgba: tuple[int, int, int, int]) -> None:
    with dpg.group(horizontal=True):
        with dpg.child_window(
            border=False,
            width=168,
            height=36,
            no_scrollbar=True,
            horizontal_scrollbar=False,
        ):
            dpg.add_text(label)
        dpg.add_color_edit(
            tag=tag,
            default_value=list(default_rgba),
            width=200,
            no_inputs=False,
            alpha_bar=True,
        )


def show_monitor_theme_dialog(
    on_apply: Callable[[MonitorThemeColors], None],
    initial: Optional[MonitorThemeColors] = None,
    *,
    persist: bool = True,
) -> None:
    """弹出模态对话框；默认从 theme_config.json 初始化，确定时可写回 JSON。

    persist=False 时不写入文件（仅回调 on_apply）。
    """
    if dpg.does_item_exist(THEME_DIALOG_TAG):
        dpg.delete_item(THEME_DIALOG_TAG)

    doc = load_document()
    try:
        from system_config import get_theme_active

        active_key = get_theme_active()
    except Exception:
        active_key = doc.get("active_theme", PRESET_LIGHT)
    if active_key not in (PRESET_LIGHT, PRESET_DARK):
        active_key = PRESET_LIGHT

    if initial is not None:
        c = initial
    else:
        c = _dict_to_monitor(get_theme_colors(doc, active_key))

    vw = dpg.get_viewport_client_width()
    vh = dpg.get_viewport_client_height()
    dlg_w, dlg_h = 420, 580
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)

    def preset_key_from_ui() -> str:
        label = dpg.get_value(THEME_PRESET_COMBO_TAG)
        return _PRESET_LABEL_TO_KEY.get(str(label), PRESET_LIGHT)

    def on_preset_changed(sender, app_data) -> None:
        key = _PRESET_LABEL_TO_KEY.get(str(app_data), PRESET_LIGHT)
        mc = _dict_to_monitor(get_theme_colors(doc, key))
        _push_colors_to_ui(mc)

    def on_ok() -> None:
        nonlocal doc
        key = preset_key_from_ui()
        colors = collect_monitor_theme_from_dialog()
        if persist:
            doc = set_theme_colors(doc, key, _monitor_to_dict(colors))
            doc["active_theme"] = key
            save_document(doc)
            try:
                from system_config import record_theme_active

                record_theme_active(key)
            except Exception:
                pass
        on_apply(colors)
        _close_dialog()

    def on_cancel() -> None:
        _close_dialog()

    default_combo_label = _PRESET_KEY_TO_LABEL.get(active_key, tr("theme.001"))

    with dpg.window(
        tag=THEME_DIALOG_TAG,
        label=tr("theme.003"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_resize=True,
    ):
        dpg.add_text(tr("theme.004"), wrap=dlg_w - 24)
        dpg.add_separator()
        dpg.add_text(tr("theme.005"))
        dpg.add_combo(
            tag=THEME_PRESET_COMBO_TAG,
            items=list(_PRESET_LABELS),
            default_value=default_combo_label,
            width=dlg_w - 40,
            callback=on_preset_changed,
        )
        dpg.add_separator()
        _add_color_row(tr("theme.006"), _TAG_GRID, c.grid)
        _add_color_row(tr("theme.007"), _TAG_BACKGROUND, c.background)
        _add_color_row(tr("theme.008"), _TAG_ECG, c.ecg)
        _add_color_row(tr("theme.009"), _TAG_RESP, c.resp)
        _add_color_row(tr("theme.010"), _TAG_PLETH, c.pleth)
        _add_color_row("SpO2", _TAG_SPO2, c.spo2)
        _add_color_row(tr("theme.011"), _TAG_HR, c.hr)
        _add_color_row(tr("theme.012"), _TAG_PULSE, c.pulse)
        _add_color_row(tr("theme.013"), _TAG_PACE, c.pace)
        dpg.add_spacer(height=8)
        with dpg.group(horizontal=True):
            dpg.add_spacer(width=dlg_w - 200)
            dpg.add_button(label=tr("common.cancel"), width=80, callback=on_cancel)
            dpg.add_button(label=tr("common.ok"), width=80, callback=on_ok)

    dpg.show_item(THEME_DIALOG_TAG)
