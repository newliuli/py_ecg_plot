"""左侧标记列表：可切换原始 / 扩展。原始只读，扩展带底部编辑条。"""

from __future__ import annotations

from typing import Callable

import dearpygui.dearpygui as dpg

from data_source import (
    ANN_LAYER_EXTENDED,
    ANN_LAYER_ORIGINAL,
    DataAnnotation,
    DataSource,
)
from ecg_helper import COLOR_EDIT_SELECTED, seconds_to_hmss_str
from i18n import tr

_PANEL_W = 308
_COLLAPSED_W = 28
_ARROW_COLLAPSE = "<"
_ARROW_EXPAND = ">"
_ROW_POOL = 80
_ROW_H_FALLBACK = 22
_EDIT_HOST_H = 100
# 横向 group 里 width=-1 不会按剩余宽度展开，文字列必须用正宽度
_CHECK_SLOT = 28
_LAYER_ITEMS = [tr("dialog.117"), tr("dialog.118")]
_FILTER_ALL = tr("dialog.137")


class EcgAnnListView:
    def __init__(self, tag_prefix: str = "ann_list"):
        self._prefix = tag_prefix
        self._data: DataSource | None = None
        self._all_items: list[DataAnnotation] = []
        self._items: list[DataAnnotation] = []
        self._src_indices: list[int] = []
        self._filter_sym: str = _FILTER_ALL
        self._layer = ANN_LAYER_ORIGINAL
        self._selected: int | None = None  # 相对完整列表的下标
        self._first = 0
        self._collapsed = True
        self._format_time: Callable[[int], str] | None = None
        self._on_select: Callable[[int | None], None] | None = None
        self._on_visibility: Callable[[], None] | None = None
        self._on_apply: Callable[[int, str, int], None] | None = None
        self._on_layer_change: Callable[[str], None] | None = None
        self._row_tags: list[str] = []
        self._row_group_tags: list[str] = []
        self._row_chk_tags: list[str] = []
        self._chk_syncing = False
        self._label_w = -1
        self._visible_rows = 18
        self._body_h = 0
        self._scroll_syncing = False
        self._wheel_handler = None
        self._sel_theme = None
        self._idle_theme = None

    def set_on_select(self, callback: Callable[[int | None], None] | None) -> None:
        self._on_select = callback

    def set_on_visibility(self, callback: Callable[[], None] | None) -> None:
        self._on_visibility = callback

    def set_on_apply(self, callback: Callable[[int, str, int], None] | None) -> None:
        self._on_apply = callback

    def set_on_layer_change(self, callback: Callable[[str], None] | None) -> None:
        self._on_layer_change = callback

    def get_selected(self) -> int | None:
        return self._selected

    def get_layer(self) -> str:
        return self._layer

    def get_items(self) -> list[DataAnnotation]:
        """当前层完整标记列表（未过滤）；下标与选中/回调一致。"""
        return list(self._all_items)

    def get_visible_items(self) -> list[DataAnnotation]:
        """当前过滤后的可见列表。"""
        return list(self._items)

    def is_extended(self) -> bool:
        return self._layer == ANN_LAYER_EXTENDED

    def is_collapsed(self) -> bool:
        return self._collapsed

    def panel_tag(self) -> str:
        return f"{self._prefix}_panel"

    def build(self) -> None:
        p = self._prefix
        self._build_themes()
        with dpg.child_window(
            tag=self.panel_tag(),
            width=_COLLAPSED_W,
            height=-1,
            border=True,
            no_scrollbar=True,
        ):
            with dpg.group(horizontal=True, tag=f"{p}_toolbar"):
                dpg.add_button(
                    label=_ARROW_EXPAND,
                    tag=f"{p}_toggle",
                    width=22,
                    callback=lambda: self.set_collapsed(not self._collapsed),
                )
                dpg.add_radio_button(
                    items=_LAYER_ITEMS,
                    tag=f"{p}_layer",
                    default_value=tr("dialog.117"),
                    horizontal=True,
                    callback=self._on_layer_widget,
                    show=False,
                )
            with dpg.group(horizontal=True, tag=f"{p}_filter_row", show=False):
                dpg.add_text(tr("ann_list.001"))
                dpg.add_combo(
                    items=[_FILTER_ALL],
                    tag=f"{p}_filter",
                    default_value=_FILTER_ALL,
                    width=88,
                    callback=self._on_filter_widget,
                )
                dpg.add_text(tr("ann_list.002"), tag=f"{p}_count")
            with dpg.child_window(
                tag=f"{p}_edit_host",
                width=-1,
                height=0,
                border=False,
                no_scrollbar=True,
                show=False,
            ):
                dpg.add_separator()
                dpg.add_text(tr("ann_list.003"), tag=f"{p}_edit_title")
                with dpg.group(horizontal=True):
                    dpg.add_text(tr("ann_list.004"))
                    dpg.add_input_text(tag=f"{p}_sym", width=48, default_value="")
                    dpg.add_text(tr("ann_list.005"))
                    dpg.add_input_int(tag=f"{p}_ms", width=90, default_value=0, step=1)
                with dpg.group(horizontal=True):
                    dpg.add_button(label=tr("clean.020"), width=56, callback=lambda: self._apply())
                    dpg.add_button(label=tr("common.cancel"), width=56, callback=lambda: self._fill_editor())
            with dpg.group(horizontal=True, tag=f"{p}_header", show=False):
                dpg.add_checkbox(
                    tag=f"{p}_header_chk",
                    label="",
                    default_value=True,
                    callback=self._on_header_check,
                )
                dpg.add_text(tr("ann_list.006"))
            with dpg.child_window(
                tag=f"{p}_body",
                width=-1,
                height=-1,
                border=False,
                no_scrollbar=True,
                show=False,
            ):
                with dpg.group(horizontal=True):
                    self._add_rows_window(p)
                    dpg.add_slider_int(
                        tag=f"{p}_scroll",
                        default_value=0,
                        min_value=0,
                        max_value=1,
                        vertical=True,
                        height=-1,
                        width=16,
                        callback=self._on_scroll,
                        format="",
                    )
        self._bind_wheel()
        self.set_collapsed(True)

    def _add_rows_window(self, p: str) -> None:
        kwargs = {
            "tag": f"{p}_rows",
            "width": -20,
            "height": -1,
            "border": False,
            "no_scrollbar": True,
        }
        try:
            kwargs["no_scroll_with_mouse"] = True
            with dpg.child_window(**kwargs):
                self._fill_row_slots(p)
        except TypeError:
            kwargs.pop("no_scroll_with_mouse", None)
            with dpg.child_window(**kwargs):
                self._fill_row_slots(p)

    def _fill_row_slots(self, p: str) -> None:
        self._row_tags = []
        self._row_group_tags = []
        self._row_chk_tags = []
        for i in range(_ROW_POOL):
            group = f"{p}_row_g_{i}"
            chk = f"{p}_row_chk_{i}"
            tag = f"{p}_row_{i}"
            with dpg.group(horizontal=True, tag=group):
                dpg.add_checkbox(
                    tag=chk,
                    label="",
                    default_value=True,
                    callback=self._on_row_check,
                    user_data=i,
                )
                dpg.add_selectable(
                    label=" ",
                    tag=tag,
                    width=max(48, _PANEL_W - _CHECK_SLOT - 48),
                    callback=self._on_row_click,
                    user_data=i,
                )
            self._row_group_tags.append(group)
            self._row_chk_tags.append(chk)
            self._row_tags.append(tag)

    def _bind_wheel(self) -> None:
        tag = f"{self._prefix}_wheel"
        if dpg.does_item_exist(tag):
            dpg.delete_item(tag)
        with dpg.handler_registry(tag=tag):
            dpg.add_mouse_wheel_handler(callback=self._on_wheel)
        self._wheel_handler = tag

    def _list_hovered(self) -> bool:
        p = self._prefix
        for key in ("body", "rows", "scroll", "header", "count", "filter", "filter_row"):
            tag = f"{p}_{key}"
            if dpg.does_item_exist(tag) and dpg.is_item_hovered(tag):
                return True
        return dpg.does_item_exist(self.panel_tag()) and dpg.is_item_hovered(
            self.panel_tag()
        )

    def _on_wheel(self, sender=None, app_data=None) -> None:
        if self._collapsed or not self._list_hovered():
            return
        p = self._prefix
        if dpg.does_item_exist(f"{p}_scroll") and dpg.is_item_hovered(f"{p}_scroll"):
            return
        delta = 0
        if isinstance(app_data, (int, float)):
            delta = int(app_data)
        elif isinstance(app_data, (list, tuple)) and app_data:
            delta = int(app_data[0])
        if delta == 0:
            return
        self._first -= delta
        self._clamp_first()
        self.refresh()

    def tick(self) -> None:
        if self._collapsed:
            return
        old_vis = self._visible_rows
        old_h = self._body_h
        self._sync_fill()
        if self._visible_rows != old_vis or self._body_h != old_h:
            self.refresh()

    def bind(
        self,
        data: DataSource | None,
        *,
        format_time: Callable[[int], str] | None = None,
    ) -> None:
        self._data = data
        self._format_time = format_time
        self._reload_items()
        self._selected = None
        self._clamp_first()
        self._sync_layer_widget()
        self._layout_list(wait_frame=True)
        self.refresh()

    def set_layer(self, layer: str, *, wait_frame: bool = True) -> None:
        want = (
            ANN_LAYER_EXTENDED
            if (layer or "") == ANN_LAYER_EXTENDED
            else ANN_LAYER_ORIGINAL
        )
        changed = want != self._layer
        self._layer = want
        if changed:
            self._selected = None
            self._first = 0
            self._filter_sym = _FILTER_ALL
            self._reload_items()
        self._sync_layer_widget()
        # 鼠标回调里 split_frame 会卡死主循环，图上点选必须 wait_frame=False
        self._layout_list(wait_frame=wait_frame)
        self.refresh()
        if changed and self._on_layer_change is not None:
            self._on_layer_change(self._layer)

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        p = self._prefix
        show_main = not self._collapsed
        for key in ("layer", "filter_row", "header", "body"):
            tag = f"{p}_{key}"
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, show=show_main)
        if dpg.does_item_exist(f"{p}_toggle"):
            dpg.configure_item(
                f"{p}_toggle",
                label=_ARROW_EXPAND if self._collapsed else _ARROW_COLLAPSE,
            )
        if dpg.does_item_exist(f"{p}_edit_host"):
            dpg.configure_item(
                f"{p}_edit_host",
                show=show_main and self.is_extended(),
                height=_EDIT_HOST_H if (show_main and self.is_extended()) else 0,
            )
        if dpg.does_item_exist(self.panel_tag()):
            dpg.configure_item(
                self.panel_tag(),
                width=_COLLAPSED_W if self._collapsed else _PANEL_W,
            )
        self._layout_list(wait_frame=True)
        if not self._collapsed:
            self.refresh()

    def set_selected(self, index: int | None, *, scroll: bool = True) -> None:
        if index is None or index < 0 or index >= len(self._all_items):
            self._selected = None
        else:
            self._selected = int(index)
            # 图上选中了当前过滤外的项 → 切回全部以便滚到可见
            if self._selected not in self._src_indices and self._filter_sym != _FILTER_ALL:
                self._filter_sym = _FILTER_ALL
                self._apply_filter()
                self._sync_filter_widget()
            if scroll:
                self._scroll_selected_into_view()
        self.refresh()

    def refresh(self) -> None:
        self._sync_fill()
        p = self._prefix
        n = len(self._items)
        total = len(self._all_items)
        kind = tr("dialog.088") if self.is_extended() else tr("common.original")
        if dpg.does_item_exist(f"{p}_count"):
            if self._filter_sym != _FILTER_ALL and n != total:
                dpg.set_value(f"{p}_count", f"{kind}  {n}/{total}")
            else:
                dpg.set_value(f"{p}_count", tr("ann_list.007").format(kind, n))
        vis = max(1, self._visible_rows)
        max_first = max(0, n - vis)
        self._first = min(max(0, self._first), max_first)
        if dpg.does_item_exist(f"{p}_scroll"):
            dpg.configure_item(
                f"{p}_scroll",
                max_value=max(1, max_first),
                enabled=max_first > 0,
            )
            slider = self._slider_from_first(self._first, max_first)
            if int(dpg.get_value(f"{p}_scroll") or 0) != slider:
                self._scroll_syncing = True
                try:
                    dpg.set_value(f"{p}_scroll", slider)
                finally:
                    self._scroll_syncing = False
        if dpg.does_item_exist(f"{p}_header_chk"):
            dpg.configure_item(f"{p}_header_chk", show=True)
            self._sync_header_check()
        for i, tag in enumerate(self._row_tags):
            group = self._row_group_tags[i] if i < len(self._row_group_tags) else ""
            chk = self._row_chk_tags[i] if i < len(self._row_chk_tags) else ""
            host = group if group and dpg.does_item_exist(group) else tag
            if not dpg.does_item_exist(tag):
                continue
            if i >= vis:
                dpg.configure_item(host, show=False)
                continue
            dpg.configure_item(host, show=True)
            idx = self._first + i
            if idx >= n:
                dpg.set_value(tag, False)
                dpg.configure_item(tag, label=" ", enabled=False)
                if chk and dpg.does_item_exist(chk):
                    dpg.configure_item(chk, show=False)
                if self._idle_theme:
                    dpg.bind_item_theme(tag, self._idle_theme)
                continue
            src = self._src_indices[idx]
            ann = self._items[idx]
            t_ms = ann.get_annotation_time_start_ms()
            label = f"{src + 1:<4d} {self._fmt_time(t_ms):<13s} {ann.get_annotation_name()}"
            selected = self._selected == src
            dpg.configure_item(tag, label=label, enabled=True)
            dpg.set_value(tag, selected)
            if chk and dpg.does_item_exist(chk):
                dpg.configure_item(chk, show=True)
                self._chk_syncing = True
                try:
                    dpg.set_value(chk, ann.is_plot_visible())
                finally:
                    self._chk_syncing = False
            theme = self._sel_theme if selected and self._sel_theme else self._idle_theme
            if theme:
                dpg.bind_item_theme(tag, theme)
        self._fill_editor()

    def _reload_items(self) -> None:
        data = self._data
        if data is None:
            self._all_items = []
        elif self._layer == ANN_LAYER_EXTENDED:
            self._all_items = data.get_edit_items()
        else:
            self._all_items = data.get_original_items()
        self._rebuild_filter_combo()
        self._apply_filter()

    @staticmethod
    def _collect_symbols(items: list[DataAnnotation]) -> list[str]:
        """当前列表中出现过的标记符号（去重，供下拉）。"""
        seen: set[str] = set()
        out: list[str] = []
        for ann in items:
            name = str(ann.get_annotation_name() or "").strip()
            if not name or name in seen:
                continue
            seen.add(name)
            out.append(name)
        out.sort(key=lambda s: (len(s) > 1, s.upper(), s))
        return out

    def _apply_filter(self) -> None:
        sym = self._filter_sym
        if not sym or sym == _FILTER_ALL:
            self._items = list(self._all_items)
            self._src_indices = list(range(len(self._all_items)))
        else:
            self._items = []
            self._src_indices = []
            for i, ann in enumerate(self._all_items):
                name = str(ann.get_annotation_name() or "")
                # 精确匹配符号；单字符时也匹配名称中包含该字符的项
                if name == sym or (len(sym) == 1 and sym in name):
                    self._items.append(ann)
                    self._src_indices.append(i)
        self._first = 0
        self._clamp_first()

    def _rebuild_filter_combo(self) -> None:
        p = self._prefix
        tag = f"{p}_filter"
        if not dpg.does_item_exist(tag):
            return
        symbols = self._collect_symbols(self._all_items)
        items = [_FILTER_ALL, *symbols]
        if self._filter_sym not in items:
            self._filter_sym = _FILTER_ALL
        dpg.configure_item(tag, items=items)
        dpg.set_value(tag, self._filter_sym)

    def _sync_filter_widget(self) -> None:
        tag = f"{self._prefix}_filter"
        if not dpg.does_item_exist(tag):
            return
        if dpg.get_value(tag) != self._filter_sym:
            dpg.set_value(tag, self._filter_sym)

    def _on_filter_widget(self, sender=None, app_data=None) -> None:
        raw = str(
            app_data
            if app_data is not None
            else dpg.get_value(f"{self._prefix}_filter") or ""
        )
        sym = raw.strip() or _FILTER_ALL
        if sym == self._filter_sym:
            return
        self._filter_sym = sym
        self._apply_filter()
        if self._selected is not None and self._selected not in self._src_indices:
            self._selected = None
        self.refresh()

    def _layer_label(self) -> str:
        return tr("dialog.118") if self.is_extended() else tr("dialog.117")

    def _sync_layer_widget(self) -> None:
        tag = f"{self._prefix}_layer"
        if not dpg.does_item_exist(tag):
            return
        label = self._layer_label()
        if dpg.get_value(tag) != label:
            dpg.set_value(tag, label)

    def _layout_list(self, *, wait_frame: bool = False) -> None:
        p = self._prefix
        if self._collapsed:
            return
        if not dpg.does_item_exist(self.panel_tag()):
            return
        show_edit = self.is_extended()
        if dpg.does_item_exist(f"{p}_edit_host"):
            dpg.configure_item(
                f"{p}_edit_host",
                show=show_edit,
                height=_EDIT_HOST_H if show_edit else 0,
            )
        if dpg.does_item_exist(f"{p}_body"):
            dpg.configure_item(f"{p}_body", height=-1)
        if wait_frame:
            try:
                if dpg.is_dearpygui_running():
                    dpg.split_frame()
            except Exception:
                pass
        self._sync_fill()

    def _sync_fill(self) -> None:
        p = self._prefix
        if self._collapsed or not dpg.does_item_exist(f"{p}_body"):
            return
        try:
            size = dpg.get_item_rect_size(f"{p}_body")
        except Exception:
            return
        if not size or int(size[1]) <= 1:
            return
        h = int(size[1])
        self._body_h = h
        if dpg.does_item_exist(f"{p}_rows"):
            dpg.configure_item(f"{p}_rows", height=h)
        if dpg.does_item_exist(f"{p}_scroll"):
            dpg.configure_item(f"{p}_scroll", height=h)
        self._sync_label_width()
        self._apply_visible_rows(h)

    def _sync_label_width(self) -> None:
        """文字列用正宽度。横向 group 中 width=-1 会变成 0，行里就只剩勾选框。"""
        tag = f"{self._prefix}_rows"
        avail = 0
        if dpg.does_item_exist(tag):
            try:
                avail = int(dpg.get_item_rect_size(tag)[0])
            except Exception:
                avail = 0
        if avail < 80:
            avail = _PANEL_W - 40
        width = avail - (_CHECK_SLOT + 8)
        width = max(48, width)
        if width == self._label_w:
            return
        self._label_w = width
        for row_tag in self._row_tags:
            if dpg.does_item_exist(row_tag):
                dpg.configure_item(row_tag, width=width)

    def _apply_visible_rows(self, body_h: int) -> None:
        row_h = _ROW_H_FALLBACK
        measure = (
            self._row_group_tags[0]
            if self._row_group_tags and dpg.does_item_exist(self._row_group_tags[0])
            else (self._row_tags[0] if self._row_tags else "")
        )
        if measure and dpg.does_item_exist(measure):
            try:
                size = dpg.get_item_rect_size(measure)
            except Exception:
                size = None
            if size and int(size[1]) > 8:
                row_h = max(16, int(size[1]))
        vis = max(1, min(len(self._row_tags), int(body_h) // row_h))
        self._visible_rows = vis
        hosts = self._row_group_tags or self._row_tags
        for i, tag in enumerate(hosts):
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, show=(i < vis))
        self._clamp_first()

    def _parse_layer(self, raw) -> str:
        if isinstance(raw, int) and 0 <= raw < len(_LAYER_ITEMS):
            label = _LAYER_ITEMS[raw]
        else:
            label = str(raw or "")
            if label not in _LAYER_ITEMS:
                if label.startswith(tr("dialog.088")):
                    label = tr("dialog.118")
                else:
                    label = tr("dialog.117")
        if label.startswith(tr("dialog.088")):
            return ANN_LAYER_EXTENDED
        return ANN_LAYER_ORIGINAL

    def _on_layer_widget(self, sender=None, app_data=None) -> None:
        self.set_layer(self._parse_layer(app_data))

    def _fmt_time(self, t_ms: int) -> str:
        if self._format_time is not None:
            return self._format_time(t_ms)
        return seconds_to_hmss_str(t_ms / 1000.0, True)

    def _clamp_first(self) -> None:
        max_first = max(0, len(self._items) - self._visible_rows)
        if self._first > max_first:
            self._first = max_first
        if self._first < 0:
            self._first = 0

    def _max_first(self) -> int:
        return max(0, len(self._items) - max(1, self._visible_rows))

    @staticmethod
    def _slider_from_first(first: int, max_first: int) -> int:
        if max_first <= 0:
            return 0
        return max_first - int(first)

    def _first_from_slider(self, value: int) -> int:
        max_first = self._max_first()
        if max_first <= 0:
            return 0
        return max_first - int(value)

    def _scroll_selected_into_view(self) -> None:
        if self._selected is None:
            return
        try:
            filt_i = self._src_indices.index(self._selected)
        except ValueError:
            return
        if filt_i < self._first:
            self._first = filt_i
        elif filt_i >= self._first + self._visible_rows:
            self._first = filt_i - self._visible_rows + 1
        self._clamp_first()

    def _on_scroll(self, sender=None, app_data=None) -> None:
        if self._scroll_syncing:
            return
        self._first = self._first_from_slider(int(app_data or 0))
        self._clamp_first()
        self.refresh()

    def _on_row_check(self, sender=None, app_data=None, user_data=None) -> None:
        if self._chk_syncing:
            return
        row = int(user_data or 0)
        idx = self._first + row
        if idx < 0 or idx >= len(self._items):
            return
        self._items[idx].set_plot_visible(bool(app_data))
        self._sync_header_check()
        if self._on_visibility is not None:
            self._on_visibility()

    def _sync_header_check(self) -> None:
        tag = f"{self._prefix}_header_chk"
        if not dpg.does_item_exist(tag):
            return
        all_on = bool(self._items) and all(ann.is_plot_visible() for ann in self._items)
        self._chk_syncing = True
        try:
            dpg.set_value(tag, all_on)
        finally:
            self._chk_syncing = False

    def _on_header_check(self, sender=None, app_data=None, user_data=None) -> None:
        if self._chk_syncing:
            return
        visible = bool(app_data)
        if self._items and all(ann.is_plot_visible() == visible for ann in self._items):
            return
        for ann in self._items:
            ann.set_plot_visible(visible)
        self.refresh()
        if self._on_visibility is not None:
            self._on_visibility()

    def _on_row_click(self, sender, app_data, user_data) -> None:
        row = int(user_data)
        idx = self._first + row
        if idx < 0 or idx >= len(self._items):
            return
        src = self._src_indices[idx]
        # 扩展标记：再点已选中的行则取消选中
        if self.is_extended() and self._selected == src:
            self.set_selected(None, scroll=False)
            if self._on_select is not None:
                self._on_select(None)
            return
        self._selected = src
        self.refresh()
        if self._on_select is not None:
            self._on_select(src)

    def _fill_editor(self) -> None:
        if not self.is_extended():
            return
        p = self._prefix
        if self._selected is None or self._selected >= len(self._all_items):
            if dpg.does_item_exist(f"{p}_sym"):
                dpg.set_value(f"{p}_sym", "")
            if dpg.does_item_exist(f"{p}_ms"):
                dpg.set_value(f"{p}_ms", 0)
            return
        ann = self._all_items[self._selected]
        if dpg.does_item_exist(f"{p}_sym"):
            dpg.set_value(f"{p}_sym", ann.get_annotation_name())
        if dpg.does_item_exist(f"{p}_ms"):
            dpg.set_value(f"{p}_ms", int(ann.get_annotation_time_start_ms()))

    def _apply(self) -> None:
        if not self.is_extended():
            return
        if self._selected is None or self._on_apply is None:
            return
        p = self._prefix
        name = str(dpg.get_value(f"{p}_sym") or "").strip()
        if not name:
            return
        try:
            time_ms = int(dpg.get_value(f"{p}_ms"))
        except (TypeError, ValueError):
            return
        self._on_apply(self._selected, name, time_ms)

    def _build_themes(self) -> None:
        with dpg.theme() as sel:
            with dpg.theme_component(dpg.mvSelectable):
                dpg.add_theme_color(dpg.mvThemeCol_Header, (180, 220, 250, 255))
                dpg.add_theme_color(dpg.mvThemeCol_HeaderHovered, (160, 210, 245, 255))
                dpg.add_theme_color(dpg.mvThemeCol_HeaderActive, (140, 200, 240, 255))
                dpg.add_theme_color(dpg.mvThemeCol_Text, COLOR_EDIT_SELECTED)
        with dpg.theme() as idle:
            with dpg.theme_component(dpg.mvSelectable):
                dpg.add_theme_color(dpg.mvThemeCol_Header, (0, 0, 0, 0))
        self._sel_theme = sel
        self._idle_theme = idle
