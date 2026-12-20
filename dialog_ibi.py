"""IBI 整理对话框：hrvas detect / replace / detrend 全参数。"""

from __future__ import annotations

from typing import Callable

import dearpygui.dearpygui as dpg

from hrvas_helper import (
    DETECT_METHOD_ITEMS,
    DETREND_METHOD_ITEMS,
    REPLACE_METHOD_ITEMS,
    IbiCleanParams,
)
from i18n import tr

IBI_CLEAN_DIALOG_TAG = "dialog_ibi_clean"
_IBI_DETECT_M = "dialog_ibi_detect_method"
_IBI_DETECT_LIM = "dialog_ibi_detect_limit"
_IBI_DO_REPLACE = "dialog_ibi_do_replace"
_IBI_REPLACE_M = "dialog_ibi_replace_method"
_IBI_REPLACE_WIN = "dialog_ibi_replace_window"
_IBI_DETREND_M = "dialog_ibi_detrend_method"
_IBI_DETREND_LAMBDA = "dialog_ibi_detrend_lambda"
_IBI_DETREND_POLY = "dialog_ibi_detrend_poly"
_IBI_DETREND_WAV = "dialog_ibi_detrend_wavelet"
_IBI_DETREND_LEV = "dialog_ibi_detrend_wavelet_level"
_IBI_DETREND_FS = "dialog_ibi_detrend_fs"
_IBI_HINT = "dialog_ibi_hint"


def _f(tag: str, default: float) -> float:
    try:
        return float(dpg.get_value(tag))
    except Exception:
        return float(default)


def _i(tag: str, default: int) -> int:
    try:
        return int(dpg.get_value(tag))
    except Exception:
        return int(default)


def show_ibi_clean_dialog(
    on_apply: Callable[[IbiCleanParams], None],
    *,
    defaults: IbiCleanParams | None = None,
    source_note: str = "",
) -> None:
    """显示 IBI 整理参数对话框；确定后回调 ``on_apply(params)``。"""
    if dpg.does_item_exist(IBI_CLEAN_DIALOG_TAG):
        dpg.delete_item(IBI_CLEAN_DIALOG_TAG)

    p = defaults or IbiCleanParams()
    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w, dlg_h = 520, 520
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)

    def _close() -> None:
        if dpg.does_item_exist(IBI_CLEAN_DIALOG_TAG):
            dpg.delete_item(IBI_CLEAN_DIALOG_TAG)

    def _sync_replace_enabled() -> None:
        on = bool(dpg.get_value(_IBI_DO_REPLACE))
        for tag in (_IBI_REPLACE_M, _IBI_REPLACE_WIN):
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, enabled=on)

    def _on_ok() -> None:
        params = IbiCleanParams(
            detect_method=str(dpg.get_value(_IBI_DETECT_M) or p.detect_method),
            detect_limit=_f(_IBI_DETECT_LIM, p.detect_limit),
            do_replace=bool(dpg.get_value(_IBI_DO_REPLACE)),
            replace_method=str(dpg.get_value(_IBI_REPLACE_M) or p.replace_method),
            replace_window_size=max(_i(_IBI_REPLACE_WIN, p.replace_window_size), 1),
            detrend_method=str(dpg.get_value(_IBI_DETREND_M) or p.detrend_method),
            detrend_lambda=_f(_IBI_DETREND_LAMBDA, p.detrend_lambda),
            detrend_poly_order=max(_i(_IBI_DETREND_POLY, p.detrend_poly_order), 1),
            detrend_wavelet=str(dpg.get_value(_IBI_DETREND_WAV) or p.detrend_wavelet),
            detrend_wavelet_level=max(_i(_IBI_DETREND_LEV, p.detrend_wavelet_level), 1),
            detrend_sampling_rate=_f(_IBI_DETREND_FS, p.detrend_sampling_rate),
        )
        _close()
        on_apply(params)

    with dpg.window(
        tag=IBI_CLEAN_DIALOG_TAG,
        label=tr("plot.081"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=_close,
    ):
        if source_note:
            dpg.add_text(source_note, wrap=dlg_w - 40)
            dpg.add_spacer(height=4)
        dpg.add_text(tr("ibi.001"), wrap=dlg_w - 40)
        dpg.add_separator()

        dpg.add_text("1  detect_outliers")
        with dpg.group(horizontal=True):
            dpg.add_text("method")
            dpg.add_combo(
                DETECT_METHOD_ITEMS,
                tag=_IBI_DETECT_M,
                default_value=p.detect_method
                if p.detect_method in DETECT_METHOD_ITEMS
                else DETECT_METHOD_ITEMS[0],
                width=160,
            )
            dpg.add_text("limit")
            dpg.add_input_float(
                tag=_IBI_DETECT_LIM,
                default_value=float(p.detect_limit),
                width=100,
                format="%.4f",
            )
        dpg.add_text(
            tr("ibi.002"),
            wrap=dlg_w - 40,
        )
        dpg.add_spacer(height=6)

        dpg.add_text("2  replace_outliers")
        dpg.add_checkbox(
            label=tr("ibi.003"),
            tag=_IBI_DO_REPLACE,
            default_value=bool(p.do_replace),
            callback=lambda *_: _sync_replace_enabled(),
        )
        with dpg.group(horizontal=True):
            dpg.add_text("method")
            dpg.add_combo(
                REPLACE_METHOD_ITEMS,
                tag=_IBI_REPLACE_M,
                default_value=p.replace_method
                if p.replace_method in REPLACE_METHOD_ITEMS
                else REPLACE_METHOD_ITEMS[0],
                width=160,
            )
            dpg.add_text("window_size")
            dpg.add_input_int(
                tag=_IBI_REPLACE_WIN,
                default_value=int(p.replace_window_size),
                width=80,
            )
        dpg.add_spacer(height=6)

        dpg.add_text(tr("ibi.004"))
        with dpg.group(horizontal=True):
            dpg.add_text("method")
            dpg.add_combo(
                DETREND_METHOD_ITEMS,
                tag=_IBI_DETREND_M,
                default_value=p.detrend_method
                if p.detrend_method in DETREND_METHOD_ITEMS
                else "none",
                width=160,
            )
        with dpg.group(horizontal=True):
            dpg.add_text("lambda")
            dpg.add_input_float(
                tag=_IBI_DETREND_LAMBDA,
                default_value=float(p.detrend_lambda),
                width=100,
                format="%.1f",
            )
            dpg.add_text("poly_order")
            dpg.add_input_int(
                tag=_IBI_DETREND_POLY,
                default_value=int(p.detrend_poly_order),
                width=60,
            )
        with dpg.group(horizontal=True):
            dpg.add_text("wavelet")
            dpg.add_input_text(
                tag=_IBI_DETREND_WAV,
                default_value=str(p.detrend_wavelet),
                width=80,
            )
            dpg.add_text("level")
            dpg.add_input_int(
                tag=_IBI_DETREND_LEV,
                default_value=int(p.detrend_wavelet_level),
                width=60,
            )
            dpg.add_text("fs")
            dpg.add_input_float(
                tag=_IBI_DETREND_FS,
                default_value=float(p.detrend_sampling_rate),
                width=80,
                format="%.2f",
            )
        dpg.add_spacer(height=8)
        dpg.add_text(
            tag=_IBI_HINT,
            default_value=tr("ibi.005"),
            wrap=dlg_w - 40,
        )
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("common.ok"), width=80, callback=lambda: _on_ok())
            dpg.add_button(label=tr("common.cancel"), width=80, callback=lambda: _close())

    _sync_replace_enabled()
