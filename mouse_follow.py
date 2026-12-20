"""
EcgPlot 横向滚动：鼠标左键拖动跟随。

用 drag 的 app_data[1]=dx（相对按下点累计像素）换算时间偏移，
保证鼠标移动距离与波形滚动距离 1:1（同 plot 像素）。
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Protocol

import dearpygui.dearpygui as dpg


class EcgPlotScrollTarget(Protocol):
    """MouseFollow 所需的 EcgPlot 最小接口。"""

    def get_plot_tag(self) -> str: ...
    def get_x_axis_tag(self) -> str: ...
    def get_seconds(self) -> float: ...
    def move_to_ms(self, move_to_ms: int) -> tuple[bool, int, int]: ...
    def set_drag_resampling(self, dragging: bool) -> None: ...
    def mark_drag_waves_dirty(self) -> None: ...

    _offset_ms: int
    _width: int


def _mouse_button(app_data: Any) -> int:
    """兼容 down=[button, seconds] / release=button / drag=[button, dx, dy]。"""
    if isinstance(app_data, (list, tuple)):
        return int(app_data[0])
    return int(app_data)


class MouseFollowHorizontal:
    """
    绑定到一个 EcgPlot：左键在 plot 上按下后横向拖动，滚动数据窗口。

    - 按下（仅首次）：记录 _offset_ms 与 plot 宽/窗长（固定换算比例）
    - 拖动：app_data = [button, dx, dy]，dx 为相对按下点的累计像素
      new_offset = anchor ± dx * window_ms / plot_w  → 1:1 像素跟手
    - 松开：结束拖动

    注意：mouse_down_handler 在按住期间每帧都会触发，不能每帧重置锚点。
    """

    def __init__(
        self,
        plot: EcgPlotScrollTarget,
        *,
        button: int = dpg.mvMouseButton_Left,
        invert: bool = True,
        threshold: float = 0.0,
        handler_tag: Optional[str] = None,
        on_scroll: Optional[Callable[[int, int], None]] = None,
        should_ignore: Optional[Callable[[], bool]] = None,
    ):
        """
        Args:
            plot: EcgPlot 实例（或兼容协议对象）
            button: 拖动按键，默认左键
            invert: True = 右拖看更早（纸质心电图习惯）；False 则相反
            threshold: 拖动像素阈值，0 表示一动即跟
            handler_tag: handler_registry 的 tag；默认 `{plot_tag}_mouse_follow`
            on_scroll: 可选回调 (start_ms, end_ms)，每次滚动成功后调用
        """
        self._plot = plot
        self._button = button
        self._invert = invert
        self._threshold = threshold
        self._handler_tag = handler_tag or f"{plot.get_plot_tag()}_mouse_follow"
        self._on_scroll = on_scroll
        self._should_ignore = should_ignore

        self._dragging = False
        self._anchor_offset_ms = 0
        # 按下瞬间冻结，避免拖动中 width/seconds 变化导致比例漂移
        self._drag_plot_w = 1.0
        self._drag_window_ms = 1.0
        self._last_applied_offset_ms: Optional[int] = None

    @property
    def handler_tag(self) -> str:
        return self._handler_tag

    @property
    def is_dragging(self) -> bool:
        return self._dragging

    def bind(self) -> None:
        """注册全局鼠标 down/drag/release handler（可重复调用，已存在则跳过）。"""
        if dpg.does_item_exist(self._handler_tag):
            return
        with dpg.handler_registry(tag=self._handler_tag):
            dpg.add_mouse_down_handler(
                button=self._button,
                callback=self._on_mouse_down,
            )
            dpg.add_mouse_drag_handler(
                button=self._button,
                threshold=self._threshold,
                callback=self._on_mouse_drag,
            )
            dpg.add_mouse_release_handler(
                button=self._button,
                callback=self._on_mouse_release,
            )

    def unbind(self) -> None:
        """删除 handler registry。"""
        self._dragging = False
        if dpg.does_item_exist(self._handler_tag):
            dpg.delete_item(self._handler_tag)

    def _is_plot_hovered(self) -> bool:
        plot_tag = self._plot.get_plot_tag()
        if not dpg.does_item_exist(plot_tag):
            return False
        return bool(dpg.is_item_hovered(plot_tag))

    def _resolve_plot_width(self) -> float:
        plot_w = float(self._plot._width or 0)
        if plot_w <= 0:
            plot_tag = self._plot.get_plot_tag()
            if dpg.does_item_exist(plot_tag):
                sz = dpg.get_item_rect_size(plot_tag)
                if sz and sz[0]:
                    plot_w = float(sz[0])
        return plot_w if plot_w > 0 else 1.0

    def _pixel_to_ms(self, dx_px: float) -> float:
        """用按下时冻结的 plot 宽与窗长，保证 1px 鼠标 = 1px 波形。"""
        return dx_px * self._drag_window_ms / self._drag_plot_w

    def _on_mouse_down(self, sender, app_data, user_data=None) -> None:
        if _mouse_button(app_data) != self._button:
            return
        # mouse_down 在按住期间每帧都会回调，只在首次进入拖动时记锚点
        if self._dragging:
            return
        if not self._is_plot_hovered():
            return
        if self._should_ignore is not None and self._should_ignore():
            return

        self._dragging = True
        self._anchor_offset_ms = int(self._plot._offset_ms)
        self._last_applied_offset_ms = self._anchor_offset_ms
        self._drag_plot_w = self._resolve_plot_width()
        self._drag_window_ms = max(float(self._plot.get_seconds()) * 1000.0, 1.0)
        self._plot.set_drag_resampling(True)

    def _on_mouse_drag(self, sender, app_data, user_data=None) -> None:
        if not self._dragging:
            return
        if not isinstance(app_data, (list, tuple)) or len(app_data) < 3:
            return
        if int(app_data[0]) != self._button:
            return

        # app_data = [button, dx, dy]：相对按下点的累计像素位移（鼠标不动则 dx 不变）
        dx_px = float(app_data[1])
        delta_ms = self._pixel_to_ms(dx_px)
        if self._invert:
            new_offset = int(round(self._anchor_offset_ms - delta_ms))
        else:
            new_offset = int(round(self._anchor_offset_ms + delta_ms))

        # 偏移未变则跳过，避免无意义重绘
        if new_offset == self._last_applied_offset_ms:
            return

        ok, start_ms, end_ms = self._plot.move_to_ms(new_offset)
        if not ok:
            return
        self._last_applied_offset_ms = int(self._plot._offset_ms)
        # 只改 offset + 打脏标记；重绘放到主循环 _update（避免在 render 回调里算波形）
        self._plot.mark_drag_waves_dirty()
        if self._on_scroll is not None:
            self._on_scroll(start_ms, end_ms)

    def _on_mouse_release(self, sender, app_data, user_data=None) -> None:
        if _mouse_button(app_data) != self._button:
            return
        if not self._dragging:
            return
        self._dragging = False
        self._last_applied_offset_ms = None
        # 松开后切回高质量重采样并强制刷新一帧
        self._plot.set_drag_resampling(False)


# 别名，便于按文件名理解
MouseFollow = MouseFollowHorizontal
