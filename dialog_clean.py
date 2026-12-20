"""预处理参数对话框（P1 Kit + P2 NeuroKit2）与计算等待框。"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

import dearpygui.dearpygui as dpg

from ecg_clean import (
    OVERVIEW_CLEAN,
    PRESET_DEFAULT,
    PRESET_DIAGNOSTIC,
    PRESET_MONITORING,
    CleanParams,
    list_ecg_preset_labels,
    list_ppg_preset_labels,
    list_resp_preset_labels,
    preset_label_from_id,
    preset_spec_text,
)
from ecg_filter_kit import clamp_band, max_filter_hz
from neurokit2_helper import is_neurokit2_available
from i18n import tr

CLEAN_PARAM_DIALOG_TAG = "dialog_clean_params"
_CLEAN_OVERVIEW_TAG = "dialog_clean_overview_radio"
_CLEAN_ECG_COMBO = "dialog_clean_ecg_preset"
_CLEAN_RESP_COMBO = "dialog_clean_resp_preset"
_CLEAN_PPG_COMBO = "dialog_clean_ppg_preset"
_CLEAN_HINT_TAG = "dialog_clean_avail_hint"
_CLEAN_PRESET_LABEL_TAG = "dialog_clean_current_preset"
_CLEAN_NOTCH_TAG = "dialog_clean_notch"
_CLEAN_BASE_TAG = "dialog_clean_baseline"
_CLEAN_LOW_TAG = "dialog_clean_low"
_CLEAN_HIGH_TAG = "dialog_clean_high"
_CLEAN_ORDER_TAG = "dialog_clean_order"
_CLEAN_CUSTOM_NOTCH_TAG = "dialog_clean_custom_notch"
_CLEAN_HAMPEL_TAG = "dialog_clean_hampel"
_CLEAN_NABIAN_HR_TAG = "dialog_clean_nabian_hr"

CLEAN_WAIT_DIALOG_TAG = "dialog_clean_wait"
CLEAN_WAIT_MSG_TAG = "dialog_clean_wait_msg"
CLEAN_WAIT_DETAIL_TAG = "dialog_clean_wait_detail"
_CLEAN_WAIT_SPINNER = ("|", "/", "-", "\\")
_clean_compute_job: dict[str, Any] | None = None


def _preset_lines(sample_rate: int | None) -> list[str]:
    lines = [
        tr("clean.001"),
    ]
    order = (PRESET_DIAGNOSTIC, PRESET_MONITORING, PRESET_DEFAULT)
    for pid in order:
        spec = preset_spec_text(pid)
        lines.append(
            tr("clean.002").format(spec["name"], spec["band"], spec["order"], spec["notch"])
        )
        if sample_rate and int(sample_rate) > 0 and spec.get("low") is not None:
            lo, hi = clamp_band(float(spec["low"]), float(spec["high"]), int(sample_rate))
            lim = max_filter_hz(int(sample_rate))
            if abs(hi - float(spec["high"])) > 1e-6:
                lines.append(
                    tr("clean.003").format(int(sample_rate), hi, lim / 0.99)
                )
    lines.append(tr("clean.004"))
    lines.append(tr("clean.005"))
    lines.append(tr("clean.006"))
    return lines


def show_clean_params_dialog(
    params: CleanParams,
    on_apply: Callable[[CleanParams], None],
    *,
    sample_rate: int | None = None,
    current_preset_label: str | None = None,
    session: Any | None = None,
    on_overview: Callable[..., None] | None = None,
    on_ecg_preset: Callable[..., None] | None = None,
    on_resp_preset: Callable[..., None] | None = None,
    on_ppg_preset: Callable[..., None] | None = None,
) -> None:
    if dpg.does_item_exist(CLEAN_PARAM_DIALOG_TAG):
        dpg.delete_item(CLEAN_PARAM_DIALOG_TAG)

    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w = 560
    dlg_h = min(700, max(520, vh - 40))
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)
    show_toolbar = session is not None
    if show_toolbar and current_preset_label is None:
        current_preset_label = preset_label_from_id(session.ecg_preset_id)
    overview_value = (
        tr("plot.014")
        if show_toolbar and session.overview == OVERVIEW_CLEAN
        else tr("common.original")
    )
    ecg_enabled = True if not show_toolbar else bool(session.is_filter_available())
    nk_presets = True if not show_toolbar else bool(session.is_nk_available())
    hint = ""
    if show_toolbar:
        hints: list[str] = []
        if not session.is_kit_available():
            hints.append(tr("plot.016"))
        if not session.is_nk_available():
            hints.append(tr("plot.017"))
        hint = f"（{'；'.join(hints)}）" if hints else ""

    notch_items = ["50", "60", tr("clean.007")]
    if params.notch_freq >= 55:
        notch_default = "60"
    elif params.notch_freq > 0:
        notch_default = "50"
    else:
        notch_default = tr("clean.007")

    def _close() -> None:
        if dpg.does_item_exist(CLEAN_PARAM_DIALOG_TAG):
            dpg.delete_item(CLEAN_PARAM_DIALOG_TAG)

    def _on_ok() -> None:
        notch_label = str(dpg.get_value(_CLEAN_NOTCH_TAG) or "50")
        if notch_label == tr("clean.007"):
            notch_freq = 0.0
        else:
            try:
                notch_freq = float(notch_label)
            except ValueError:
                notch_freq = 50.0
        try:
            baseline = float(dpg.get_value(_CLEAN_BASE_TAG))
        except (TypeError, ValueError):
            baseline = 0.5
        try:
            low = float(dpg.get_value(_CLEAN_LOW_TAG))
        except (TypeError, ValueError):
            low = 0.5
        try:
            high = float(dpg.get_value(_CLEAN_HIGH_TAG))
        except (TypeError, ValueError):
            high = 40.0
        try:
            order = int(dpg.get_value(_CLEAN_ORDER_TAG))
        except (TypeError, ValueError):
            order = 4
        custom_notch = bool(dpg.get_value(_CLEAN_CUSTOM_NOTCH_TAG))
        try:
            hampel = float(dpg.get_value(_CLEAN_HAMPEL_TAG))
        except (TypeError, ValueError):
            hampel = 3.0
        try:
            nabian_hr = float(dpg.get_value(_CLEAN_NABIAN_HR_TAG))
        except (TypeError, ValueError):
            nabian_hr = 75.0
        new_params = CleanParams(
            notch_freq=notch_freq if notch_freq > 0 else 50.0,
            baseline_cutoff=max(0.01, baseline),
            custom_low=max(0.01, low),
            custom_high=max(low + 0.01, high),
            custom_order=max(1, min(order, 8)),
            custom_notch=custom_notch if notch_label != tr("clean.007") else False,
            notch_quality=params.notch_quality,
            hampel_threshold=max(0.1, hampel),
            nabian_heart_rate=max(30.0, min(nabian_hr, 220.0)),
        )
        if notch_label == tr("clean.007"):
            new_params.notch_freq = 0.0
            new_params.custom_notch = False
        _close()
        on_apply(new_params)

    with dpg.window(
        tag=CLEAN_PARAM_DIALOG_TAG,
        label=tr("clean.008"),
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        on_close=_close,
    ):
        if show_toolbar:
            dpg.add_text(tr("plot.013"))
            dpg.add_radio_button(
                items=[tr("common.original"), tr("plot.014")],
                tag=_CLEAN_OVERVIEW_TAG,
                default_value=overview_value,
                horizontal=True,
                callback=on_overview,
            )
            dpg.add_spacer(height=4)
            with dpg.group(horizontal=True):
                dpg.add_text("ECG")
                dpg.add_combo(
                    items=list_ecg_preset_labels(),
                    tag=_CLEAN_ECG_COMBO,
                    default_value=preset_label_from_id(session.ecg_preset_id),
                    width=220,
                    enabled=ecg_enabled,
                    callback=on_ecg_preset,
                )
            with dpg.group(horizontal=True):
                dpg.add_text("RESP")
                dpg.add_combo(
                    items=list_resp_preset_labels(),
                    tag=_CLEAN_RESP_COMBO,
                    default_value=preset_label_from_id(session.resp_preset_id),
                    width=180,
                    enabled=nk_presets,
                    callback=on_resp_preset,
                )
                dpg.add_text("PPG")
                dpg.add_combo(
                    items=list_ppg_preset_labels(),
                    tag=_CLEAN_PPG_COMBO,
                    default_value=preset_label_from_id(session.ppg_preset_id),
                    width=180,
                    enabled=nk_presets,
                    callback=on_ppg_preset,
                )
            if hint:
                dpg.add_text(hint, tag=_CLEAN_HINT_TAG, color=(180, 140, 100, 255))
            else:
                dpg.add_text("", tag=_CLEAN_HINT_TAG)
            dpg.add_separator()
            dpg.add_spacer(height=4)

        if current_preset_label:
            dpg.add_text(
                tr("clean.009").format(current_preset_label),
                tag=_CLEAN_PRESET_LABEL_TAG,
            )
            dpg.add_spacer(height=4)

        dpg.add_text(tr("clean.010"), color=(200, 200, 120, 255))
        with dpg.child_window(width=dlg_w - 36, height=110, border=True):
            for line in _preset_lines(sample_rate):
                dpg.add_text(line, wrap=dlg_w - 56)

        dpg.add_spacer(height=8)
        dpg.add_text(tr("clean.011"))
        dpg.add_combo(
            notch_items,
            tag=_CLEAN_NOTCH_TAG,
            default_value=notch_default,
            width=120,
        )
        dpg.add_spacer(height=6)
        dpg.add_text(tr("clean.012"))
        dpg.add_input_float(
            tag=_CLEAN_BASE_TAG,
            default_value=float(params.baseline_cutoff),
            width=120,
            format="%.2f",
        )
        dpg.add_spacer(height=6)
        dpg.add_text(tr("clean.013"))
        with dpg.group(horizontal=True):
            dpg.add_text(tr("clean.014"))
            dpg.add_input_float(
                tag=_CLEAN_LOW_TAG,
                default_value=float(params.custom_low),
                width=80,
                format="%.2f",
            )
            dpg.add_text(tr("clean.015"))
            dpg.add_input_float(
                tag=_CLEAN_HIGH_TAG,
                default_value=float(params.custom_high),
                width=80,
                format="%.2f",
            )
            dpg.add_text(tr("clean.016"))
            dpg.add_input_int(
                tag=_CLEAN_ORDER_TAG,
                default_value=int(params.custom_order),
                width=90,
            )
        dpg.add_checkbox(
            label=tr("clean.017"),
            tag=_CLEAN_CUSTOM_NOTCH_TAG,
            default_value=bool(params.custom_notch) and params.notch_freq > 0,
        )

        dpg.add_spacer(height=10)
        dpg.add_text(tr("clean.018"), color=(200, 200, 120, 255))
        nk_ok = is_neurokit2_available()
        if not nk_ok:
            dpg.add_text(
                tr("clean.019"),
                color=(180, 140, 100, 255),
            )
        with dpg.group(horizontal=True):
            dpg.add_text("Hampel threshold")
            dpg.add_input_float(
                tag=_CLEAN_HAMPEL_TAG,
                default_value=float(params.hampel_threshold),
                width=90,
                format="%.2f",
                enabled=nk_ok,
            )
            dpg.add_text("Nabian HR")
            dpg.add_input_float(
                tag=_CLEAN_NABIAN_HR_TAG,
                default_value=float(params.nabian_heart_rate),
                width=90,
                format="%.0f",
                enabled=nk_ok,
            )

        dpg.add_spacer(height=12)
        with dpg.group(horizontal=True):
            dpg.add_button(label=tr("clean.020"), width=80, callback=lambda: _on_ok())
            dpg.add_button(label=tr("common.cancel"), width=80, callback=lambda: _close())


def close_clean_wait_dialog() -> None:
    if dpg.does_item_exist(CLEAN_WAIT_DIALOG_TAG):
        dpg.delete_item(CLEAN_WAIT_DIALOG_TAG)


def show_clean_wait_dialog(
    *,
    title: str = tr("plot.005"),
    message: str = tr("clean.021"),
) -> None:
    close_clean_wait_dialog()
    vw = dpg.get_viewport_client_width() or 800
    vh = dpg.get_viewport_client_height() or 600
    dlg_w, dlg_h = 360, 140
    pos_x = max(0, (vw - dlg_w) // 2)
    pos_y = max(0, (vh - dlg_h) // 2)
    with dpg.window(
        tag=CLEAN_WAIT_DIALOG_TAG,
        label=title,
        modal=True,
        width=dlg_w,
        height=dlg_h,
        pos=[pos_x, pos_y],
        no_collapse=True,
        no_close=True,
        no_resize=True,
        no_move=False,
    ):
        dpg.add_spacer(height=8)
        dpg.add_text(message, tag=CLEAN_WAIT_MSG_TAG, wrap=dlg_w - 40)
        dpg.add_spacer(height=6)
        dpg.add_text(tr("clean.022"), tag=CLEAN_WAIT_DETAIL_TAG, wrap=dlg_w - 40)


def is_clean_compute_busy() -> bool:
    job = _clean_compute_job
    return bool(job is not None and not job.get("done"))


def tick_clean_compute_job() -> None:
    """主循环每帧：刷新滚动动画；完成后关闭对话框并回调。"""
    global _clean_compute_job
    job = _clean_compute_job
    if job is None:
        return
    job["tick"] = int(job.get("tick") or 0) + 1
    spin = _CLEAN_WAIT_SPINNER[job["tick"] % len(_CLEAN_WAIT_SPINNER)]
    elapsed = max(0, int(time.time() - float(job.get("t0") or time.time())))
    detail = str(job.get("detail") or "")
    if dpg.does_item_exist(CLEAN_WAIT_DETAIL_TAG):
        base = detail if detail else tr("clean.023")
        dpg.set_value(
            CLEAN_WAIT_DETAIL_TAG,
            tr("clean.024").format(base, elapsed, spin),
        )
    if not job.get("done"):
        return
    _clean_compute_job = None
    close_clean_wait_dialog()
    on_done = job.get("on_done")
    if callable(on_done):
        try:
            on_done()
        except Exception as exc:  # noqa: BLE001
            print(f"clean compute on_done: {exc}")


def begin_clean_compute_job(
    *,
    on_work: Callable[[Callable[[int, int, str], None]], None],
    on_done: Callable[[], None],
    title: str = tr("plot.005"),
    message: str = tr("clean.021"),
) -> None:
    """弹出等待框，后台执行 on_work(progress_cb)，完成后关框并 on_done。"""
    global _clean_compute_job
    # 新任务覆盖旧任务标记（旧线程结果丢弃）
    gen = int((_clean_compute_job or {}).get("gen") or 0) + 1
    job: dict[str, Any] = {
        "gen": gen,
        "tick": 0,
        "t0": time.time(),
        "done": False,
        "detail": "",
        "on_done": on_done,
    }
    _clean_compute_job = job
    show_clean_wait_dialog(title=title, message=message)

    def _progress(index: int, total: int, name: str) -> None:
        if _clean_compute_job is not job:
            return
        if total <= 0:
            job["detail"] = str(name or "")
            return
        # index 为 0-based 当前项；完成时可能传 total
        cur = min(max(index + 1, 1), total) if index < total else total
        job["detail"] = f"{name}（{cur}/{total}）"

    def _worker() -> None:
        try:
            on_work(_progress)
        except Exception as exc:  # noqa: BLE001
            print(f"clean compute work: {exc}")
            job["detail"] = tr("clean.025").format(exc)
        finally:
            if _clean_compute_job is job:
                job["done"] = True

    threading.Thread(target=_worker, daemon=True).start()


CLEAN_GUIDE_DIALOG_TAG = "dialog_clean_user_guide"  # 兼容旧引用；现已改为浏览器打开
_CLEAN_GUIDE_MD_NAME = "user_guide_clean.md"


def _resolve_clean_guide_path() -> Path:
    """优先相对本模块；其次当前工作目录。"""
    here = Path(__file__).resolve().parent / _CLEAN_GUIDE_MD_NAME
    if here.is_file():
        return here
    cwd = Path.cwd() / _CLEAN_GUIDE_MD_NAME
    return cwd


def _markdown_to_html(md_text: str, *, title: str) -> str:
    """Markdown → 完整 HTML 页；优先用 markdown 库，否则纯文本兜底。"""
    body: str
    try:
        import markdown as md_lib

        body = md_lib.markdown(
            md_text,
            extensions=[
                "tables",
                "fenced_code",
                "nl2br",
                "sane_lists",
            ],
        )
    except Exception:
        import html as html_mod

        escaped = html_mod.escape(md_text)
        body = f"<pre style='white-space:pre-wrap;font-family:inherit'>{escaped}</pre>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{title}</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{
    font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
    line-height: 1.55;
    max-width: 920px;
    margin: 24px auto;
    padding: 0 20px 48px;
  }}
  h1, h2, h3 {{ line-height: 1.25; }}
  h1 {{ border-bottom: 1px solid #ccc; padding-bottom: 0.3em; }}
  h2 {{ margin-top: 1.6em; border-bottom: 1px solid #ddd; padding-bottom: 0.2em; }}
  table {{ border-collapse: collapse; width: 100%; margin: 1em 0; font-size: 0.95em; }}
  th, td {{ border: 1px solid #8884; padding: 6px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #8882; }}
  code, pre {{ font-family: Consolas, "Courier New", monospace; }}
  pre {{ background: #8881; padding: 12px; overflow-x: auto; border-radius: 6px; }}
  code {{ background: #8882; padding: 1px 4px; border-radius: 3px; }}
  pre code {{ background: transparent; padding: 0; }}
  blockquote {{
    margin: 0.8em 0; padding: 0.2em 0.8em; border-left: 4px solid #8886;
    color: #666; background: #8881;
  }}
  a {{ color: #1a5fb4; }}
  hr {{ border: none; border-top: 1px solid #ccc; margin: 1.5em 0; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def open_clean_user_guide_in_browser() -> None:
    """将 user_guide_clean.md 转为 HTML，用系统默认浏览器打开。"""
    import tempfile
    import webbrowser

    path = _resolve_clean_guide_path()
    try:
        md_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        from dialog import show_dialog

        show_dialog(
            tr("common.tip"),
            tr("clean.026").format(path, exc),
        )
        return

    title = tr("plot.087")
    html = _markdown_to_html(md_text, title=title)
    try:
        tmp = tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix="_clean_guide.html",
            prefix="ecg_plot_",
            delete=False,
        )
        with tmp:
            tmp.write(html)
            out_path = Path(tmp.name)
        opened = webbrowser.open(out_path.resolve().as_uri())
        if not opened:
            from dialog import show_dialog

            show_dialog(tr("common.tip"), tr("clean.027").format(out_path))
    except Exception as exc:  # noqa: BLE001
        from dialog import show_dialog

        show_dialog(tr("common.tip"), tr("clean.028").format(exc))


def show_clean_user_guide_dialog() -> None:
    """兼容旧名：改为仅在浏览器中打开。"""
    open_clean_user_guide_in_browser()
