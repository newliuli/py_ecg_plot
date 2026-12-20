"""系统设置对话框：编辑 system_config（屏幕配置项、主题方案），并可打开高级子对话框。"""

from __future__ import annotations

from typing import Callable, Optional

import dearpygui.dearpygui as dpg

from system_config import (
    THEME_DARK,
    THEME_LIGHT,
    get_theme_active,
    persist_screen_selection,
    persist_theme_selection,
    get_original_ann_offset_mm,
    read_screen_profile_labels,
    record_language,
    record_original_ann_offset_mm,
)
from i18n import available_languages, get_language, tr

DIALOG_TAG = "dialog_system_config_modal"
COMBO_SCREEN_TAG = "dialog_sys_combo_screen"
COMBO_THEME_TAG = "dialog_sys_combo_theme"
COMBO_LANG_TAG = "dialog_sys_combo_language"
INPUT_ANN_OFFSET_TAG = "dialog_sys_ann_offset"

_THEME_LABELS = (tr("theme.001"), tr("theme.002"))
_THEME_LABEL_TO_KEY = {tr("theme.001"): THEME_LIGHT, tr("theme.002"): THEME_DARK}
_THEME_KEY_TO_LABEL = {THEME_LIGHT: tr("theme.001"), THEME_DARK: tr("theme.002")}


def _language_choices() -> tuple[list[str], dict[str, str], str]:
    """返回 (下拉显示名, 显示名到语言代码, 当前语言的显示名)。"""
    current = get_language()
    items: list[str] = []
    label_to_code: dict[str, str] = {}
    current_label = ""
    for code, label in available_languages():
        shown = label if label not in label_to_code else f"{label} ({code})"
        label_to_code[shown] = code
        items.append(shown)
        if code == current:
            current_label = shown
    if not items:
        items = ["简体中文"]
        label_to_code = {"简体中文": "cn"}
        current_label = "简体中文"
    elif not current_label:
        current_label = items[0]
    return items, label_to_code, current_label


def _close_dialog() -> None:
    if dpg.does_item_exist(DIALOG_TAG):
        dpg.delete_item(DIALOG_TAG)


def show_system_config_dialog(
    on_applied: Optional[Callable[[], None]] = None,
    on_open_screen_calibration: Optional[Callable[[], None]] = None,
    on_open_theme_colors: Optional[Callable[[], None]] = None,
) -> None:
    """模态系统设置：保存当前屏幕配置索引与主题方案到 system_config.json，并同步相关 JSON。"""
    if dpg.does_item_exist(DIALOG_TAG):
        dpg.delete_item(DIALOG_TAG)

    names, sel_idx = read_screen_profile_labels()
    theme_key = get_theme_active()
    if theme_key not in (THEME_LIGHT, THEME_DARK):
        theme_key = THEME_LIGHT
    default_theme_label = _THEME_KEY_TO_LABEL[theme_key]
    lang_items, lang_label_to_code, default_lang_label = _language_choices()

    vw = dpg.get_viewport_client_width()
    vh = dpg.get_viewport_client_height()
    dlg_w = min(480, max(360, vw - 80))
    dlg_h = min(580, max(420, vh - 80))
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)

    def on_ok() -> None:
        try:
            if names:
                sel_name = str(dpg.get_value(COMBO_SCREEN_TAG))
                if sel_name in names:
                    idx = names.index(sel_name)
                else:
                    idx = max(0, min(sel_idx, len(names) - 1))
                persist_screen_selection(idx)
            else:
                persist_screen_selection(0)
            theme_label = str(dpg.get_value(COMBO_THEME_TAG))
            key = _THEME_LABEL_TO_KEY.get(theme_label, THEME_LIGHT)
            persist_theme_selection(key)
            lang_label = str(dpg.get_value(COMBO_LANG_TAG))
            record_language(lang_label_to_code.get(lang_label, "cn"))
            try:
                offset_mm = float(dpg.get_value(INPUT_ANN_OFFSET_TAG))
            except (TypeError, ValueError):
                offset_mm = 0.0
            record_original_ann_offset_mm(offset_mm)
        except OSError as exc:
            from dialog import show_dialog

            show_dialog(tr("common.tip"), tr("system.012").format(exc))
            return
        if on_applied is not None:
            on_applied()
        _close_dialog()

    def on_cancel() -> None:
        _close_dialog()

    with dpg.window(
        tag=DIALOG_TAG,
        label=tr("plot.083"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_resize=True,
    ):
        dpg.add_text(
            tr("system.001"),
            wrap=dlg_w - 24,
        )
        dpg.add_separator()
        dpg.add_text(tr("system.002"))
        if names:
            default_name = names[sel_idx] if sel_idx < len(names) else names[0]
            dpg.add_combo(
                tag=COMBO_SCREEN_TAG,
                items=list(names),
                default_value=default_name,
                width=dlg_w - 40,
            )
        else:
            dpg.add_text(tr("system.003"))

        dpg.add_spacer(height=6)
        dpg.add_text(tr("system.004"))
        dpg.add_combo(
            tag=COMBO_THEME_TAG,
            items=list(_THEME_LABELS),
            default_value=default_theme_label,
            width=dlg_w - 40,
        )
        dpg.add_spacer(height=6)
        dpg.add_text(tr("system.008"))
        dpg.add_combo(
            tag=COMBO_LANG_TAG,
            items=lang_items,
            default_value=default_lang_label,
            width=dlg_w - 40,
        )
        dpg.add_text(tr("system.009"), color=(140, 140, 140, 255))
        dpg.add_spacer(height=6)
        dpg.add_text(tr("system.010"))
        dpg.add_input_float(
            tag=INPUT_ANN_OFFSET_TAG,
            default_value=float(get_original_ann_offset_mm()),
            width=140,
            format="%.1f",
            step=1.0,
        )
        dpg.add_text(tr("system.011"), color=(140, 140, 140, 255))
        dpg.add_separator()
        dpg.add_text(tr("system.005"))
        with dpg.group(horizontal=True):
            if on_open_screen_calibration is not None:
                dpg.add_button(
                    label=tr("system.006"),
                    width=120,
                    callback=lambda: on_open_screen_calibration(),
                )
            if on_open_theme_colors is not None:
                dpg.add_button(
                    label=tr("system.007"),
                    width=120,
                    callback=lambda: on_open_theme_colors(),
                )
        dpg.add_spacer(height=10)
        with dpg.group(horizontal=True):
            dpg.add_spacer(width=max(0, dlg_w - 200))
            dpg.add_button(label=tr("common.cancel"), width=80, callback=on_cancel)
            dpg.add_button(label=tr("common.ok"), width=80, callback=on_ok)

    dpg.show_item(DIALOG_TAG)
