"""终端画布：用 QQuickPaintedItem 绘制 ScreenBuffer 和实时提示符。

方案 A（docs/TERMINAL_REWRITE.md 第 17 节）：字符缓冲，只绘制可见视口。
热路径上不用 ListView / HTML。
"""

from __future__ import annotations

import math
import time
import unicodedata

from PySide6.QtCore import Property, QObject, QRect, QRectF, QTimer, Qt, Signal, Slot, QUrl
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath
from PySide6.QtQml import QJSValue
from PySide6.QtQuick import QQuickPaintedItem
from PySide6.QtWidgets import QApplication

from .cell_width import char_cell_width, index_for_cell, text_cell_width, wrap_cell_segments
from .palette import FIND_HIGHLIGHT_BG, FIND_HIGHLIGHT_CURRENT_BG, FIND_HIGHLIGHT_FG


def _modifier_bits(value) -> int:
    if isinstance(value, int):
        return value
    raw = getattr(value, "value", None)
    if isinstance(raw, int):
        return raw
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


class TerminalPaintItem(QQuickPaintedItem):
    """用等宽度量绘制终端历史、实时提示符和草稿。"""

    hostChanged = Signal()
    stickToBottomChanged = Signal()
    firstLineChanged = Signal()
    contentHeightLinesChanged = Signal()
    viewportRowsChanged = Signal()
    draftChanged = Signal()
    cornerRadiusChanged = Signal()
    cornerFillColorChanged = Signal()
    completeSessionActiveChanged = Signal()
    completeRequested = Signal()
    completeCycleRequested = Signal(int)
    completeAcceptRequested = Signal()
    completeDismissRequested = Signal()
    correctionDismissRequested = Signal()
    correctionHintVisibleChanged = Signal()
    inputMethodComposingChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._host: QObject | None = None
        self._complete_active = False
        self._correction_hint_visible = False
        self._first_line = 0
        self._stick = True
        self._draft = ""
        self._cursor_pos = 0
        self._char_w = 8.0
        self._wide_cells = 2.0
        self._line_h = 18.0
        self._rows = 24
        self._cols = 80
        self._wrap_cols = 80
        self._pad_x = 12.0
        self._pad_y = 4.0
        self._connected = False
        self._preedit = ""
        self._caret_on = True
        self._sel_anchor: tuple[int, int] | None = None
        self._sel_head: tuple[int, int] | None = None
        self._selecting = False
        self._click_count = 0
        self._last_click_ts = 0.0
        self._last_click_pos = (0.0, 0.0)
        self._hist_cache: list | None = None
        self._hist_cache_key: tuple | None = None
        self._find_marks_cache: dict | None = None
        self._wrap_rows: list[tuple] | None = None
        self._wrap_key: tuple | None = None
        self._wrap_hist_count = 0
        self._wrap_hist_head: int | None = None
        self._wrap_hist_tail: tuple | None = None
        self._wrap_hist_epoch = -1
        self._wrap_hist_rows: list[tuple] = []
        self._wrap_overlay: list[tuple] = []
        self._line_wrap_cache: dict[
            int,
            tuple[object, str, tuple[int, float, bool], tuple[tuple[int, int], ...]],
        ] = {}
        self.setCursor(Qt.IBeamCursor)
        # 半周期约 530ms；频率低，不在流式热路径上。
        self._caret_timer = QTimer(self)
        self._caret_timer.setInterval(530)
        self._caret_timer.timeout.connect(self._on_caret_blink)

        # 把终端画布裁进圆角井里，底角才能和周围卡片完全对齐。
        self.setOpaquePainting(False)
        self.setFillColor(QColor(0, 0, 0, 0))
        self.setAntialiasing(False)
        self.setRenderTarget(QQuickPaintedItem.FramebufferObject)
        self.setAcceptedMouseButtons(Qt.LeftButton)
        self.setAcceptHoverEvents(True)
        self.setFlag(QQuickPaintedItem.ItemHasContents, True)
        self.setFlag(QQuickPaintedItem.ItemAcceptsInputMethod, True)
        self.setFocus(False)
        self._corner_radius = 0.0
        self._corner_fill = QColor()

        self.widthChanged.connect(self._on_geometry_changed)
        self.heightChanged.connect(self._on_geometry_changed)
        try:
            self.activeFocusChanged.connect(self._on_active_focus_changed)
        except Exception:
            pass

    def _get_host(self) -> QObject | None:
        return self._host

    def _set_host(self, host: QObject | None) -> None:
        if host is self._host:
            return
        self._disconnect_host()
        self._host = host
        self._connect_host()
        self.hostChanged.emit()
        self._recompute_metrics()
        self._stick_scroll()
        self._sync_caret_timer()

    host = Property(QObject, _get_host, _set_host, notify=hostChanged)

    def _get_corner_radius(self) -> float:
        return self._corner_radius

    def _set_corner_radius(self, value: float) -> None:
        radius = max(0.0, float(value))
        if abs(radius - self._corner_radius) < 0.01:
            return
        self._corner_radius = radius
        self.cornerRadiusChanged.emit()
        # 圆角裁切绘制出来的终端井。透明底角后面的像素由父级外壳矩形补上。
        self.update()

    cornerRadius = Property(float, _get_corner_radius, _set_corner_radius, notify=cornerRadiusChanged)

    def _get_corner_fill(self) -> str:
        if not self._corner_fill.isValid() or self._corner_fill.alpha() == 0:
            return ""
        return self._corner_fill.name()

    def _set_corner_fill(self, value: str) -> None:
        color = QColor(str(value or ""))
        if color == self._corner_fill:
            return
        self._corner_fill = color
        self.cornerFillColorChanged.emit()
        self.update()

    cornerFillColor = Property(str, _get_corner_fill, _set_corner_fill, notify=cornerFillColorChanged)

    def _disconnect_host(self) -> None:
        if not self._host or not self._connected:
            self._connected = False
            return
        for name in (
            "displayPlainTextChanged",
            "promptTextChanged",
            "pendingPromptTextChanged",
            "inputLockedChanged",
            "rawInputEnabledChanged",
            "fontPixelSizeChanged",
            "fontFamilyChanged",
            "promptColorChanged",
            "foregroundColorChanged",
            "backgroundColorChanged",
            "selectionBackgroundColorChanged",
            "selectionForegroundColorChanged",
        ):
            sig = getattr(self._host, name, None)
            if sig is None:
                continue
            try:
                sig.disconnect(self._on_host_content)
            except (RuntimeError, TypeError):
                pass
        for name, slot in (
            ("inputTextChanged", self._on_host_input_text),
            ("focusRequested", self._on_focus_requested),
            ("draftDiscardRequested", self._on_draft_discard_requested),
            ("findSelectionChanged", self._on_find_selection),
            ("layoutChanged", self._on_host_layout),
        ):
            sig = getattr(self._host, name, None)
            if sig is None:
                continue
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._connected = False

    def _connect_host(self) -> None:
        if not self._host:
            return
        for name in (
            "displayPlainTextChanged",
            "promptTextChanged",
            "pendingPromptTextChanged",
            "inputLockedChanged",
            "rawInputEnabledChanged",
            "fontPixelSizeChanged",
            "fontFamilyChanged",
            "promptColorChanged",
            "foregroundColorChanged",
            "backgroundColorChanged",
            "selectionBackgroundColorChanged",
            "selectionForegroundColorChanged",
        ):
            sig = getattr(self._host, name, None)
            if sig is not None:
                sig.connect(self._on_host_content)
        for name, slot in (
            ("inputTextChanged", self._on_host_input_text),
            ("focusRequested", self._on_focus_requested),
            ("draftDiscardRequested", self._on_draft_discard_requested),
            ("findSelectionChanged", self._on_find_selection),
            ("layoutChanged", self._on_host_layout),
        ):
            sig = getattr(self._host, name, None)
            if sig is not None:
                sig.connect(slot)
        self._connected = True

    def _on_host_content(self, *_args) -> None:
        if not self._host_is_visible():
            return
        self._invalidate_hist_cache()
        if self._stick:
            self._stick_scroll()
        else:
            self.contentHeightLinesChanged.emit()
        self._sync_caret_timer()
        self.update()

    def _on_host_input_text(self, *_args) -> None:
        if not self._host:
            return
        text = str(getattr(self._host, "inputText", "") or "")
        if text != self._draft:
            self._draft = text
            # 历史 / 宿主驱动的替换：光标跟着新文本走。
            # 本地输入已经维护 _cursor_pos；只在宿主改过文本时才跳。
            self._cursor_pos = len(self._draft)
            self.draftChanged.emit()
        if not self._host_is_visible():
            return
        if self._stick:
            self._stick_scroll()
        self.update()

    def _on_focus_requested(self) -> None:
        self.forceActiveFocus()
        self.update()

    def _on_draft_discard_requested(self) -> None:
        if self._complete_active:
            self.completeDismissRequested.emit()
        if self._draft:
            self._draft = ""
        if self._cursor_pos:
            self._cursor_pos = 0
        if self._preedit:
            self._set_preedit("")
        if self._sel_anchor is not None or self._sel_head is not None:
            self._sel_anchor = None
            self._sel_head = None
        self.draftChanged.emit()
        self.update()

    def _on_find_selection(self) -> None:
        if not self._host:
            return
        # 查询变化不会重写缓冲，历史缓存仍然有效，否则会继续画上一次（常常是空的）标记。
        self._find_marks_cache = None
        if not self._host_is_visible():
            return
        try:
            sel = self._host.findSelection()
        except Exception:
            self.update()
            return
        if not isinstance(sel, dict):
            self.update()
            return
        line = int(sel.get("line", -1))
        if line < 0:
            self.update()
            return
        was_stick = self._stick
        self._stick = False
        if was_stick:
            self.stickToBottomChanged.emit()
        rows = max(1, self._rows)
        visual = self._visual_index_for_logical(line)
        start = int(sel.get("start", 0) or 0)
        cols = self._wrap_width_cols()
        visual += max(0, start // max(1, cols))
        max_first = max(0, self._virtual_line_count() - rows)
        self._first_line = max(0, min(max_first, visual - rows // 3))
        self.firstLineChanged.emit()
        self.update()

    def _on_host_layout(self, *_args) -> None:
        if not self._host_is_visible():
            return
        self._on_geometry_changed()

    def _host_is_visible(self) -> bool:
        if not self._host:
            return False
        return bool(getattr(self._host, "_visible", True))

    def _on_geometry_changed(self) -> None:
        if self._host is not None and not self._host_is_visible():
            return
        self._recompute_metrics()
        if self._stick:
            self._stick_scroll()
        else:
            self.contentHeightLinesChanged.emit()
        self._push_viewport()
        self.update()

    def _get_stick(self) -> bool:
        return self._stick

    def _set_stick(self, value: bool) -> None:
        v = bool(value)
        if v == self._stick:
            return
        self._stick = v
        if v:
            self._stick_scroll()
        self.stickToBottomChanged.emit()
        self.update()

    stickToBottom = Property(bool, _get_stick, _set_stick, notify=stickToBottomChanged)

    def _get_first_line(self) -> int:
        return self._first_line

    def _set_first_line(self, value: int) -> None:
        v = max(0, int(value))
        total = self._virtual_line_count()
        max_first = max(0, total - self._rows)
        v = min(v, max_first)
        if v == self._first_line:
            return
        self._first_line = v
        at_bottom = self._first_line >= max_first
        if at_bottom != self._stick:
            self._stick = at_bottom
            self.stickToBottomChanged.emit()
        self.firstLineChanged.emit()
        self.update()

    firstLine = Property(int, _get_first_line, _set_first_line, notify=firstLineChanged)

    def _get_content_height_lines(self) -> int:
        return self._virtual_line_count()

    contentHeightLines = Property(
        int, _get_content_height_lines, notify=contentHeightLinesChanged
    )

    def _get_viewport_rows(self) -> int:
        return self._rows

    viewportRows = Property(int, _get_viewport_rows, notify=viewportRowsChanged)

    def _get_draft(self) -> str:
        return self._draft

    draft = Property(str, _get_draft, notify=draftChanged)

    def _set_correction_hint_visible(self, visible: bool) -> None:
        if self._correction_hint_visible != bool(visible):
            self._correction_hint_visible = bool(visible)
            self.correctionHintVisibleChanged.emit()

    correctionHintVisible = Property(bool, lambda self: self._correction_hint_visible,
                                     _set_correction_hint_visible, notify=correctionHintVisibleChanged)
    inputMethodComposing = Property(bool, lambda self: bool(self._preedit), notify=inputMethodComposingChanged)

    def _set_preedit(self, text: str) -> None:
        was_composing = bool(self._preedit)
        self._preedit = text
        if was_composing != bool(text):
            self.inputMethodComposingChanged.emit()

    def _get_complete_session_active(self) -> bool:
        return self._complete_active

    def _set_complete_session_active(self, value: bool) -> None:
        active = bool(value)
        if active == self._complete_active:
            return
        self._complete_active = active
        self.completeSessionActiveChanged.emit()

    completeSessionActive = Property(
        bool,
        _get_complete_session_active,
        _set_complete_session_active,
        notify=completeSessionActiveChanged,
    )

    def _engine(self):
        if not self._host:
            return None
        return getattr(self._host, "_engine", None)

    def _buffer(self):
        eng = self._engine()
        return eng.buffer if eng is not None else None

    def _font(self) -> QFont:
        family = "Consolas"
        px = 15
        if self._host:
            family = str(getattr(self._host, "fontFamily", family) or family)
            px = int(getattr(self._host, "fontPixelSize", px) or px)
        font = QFont(family)
        font.setStyleHint(QFont.Monospace)
        font.setFixedPitch(True)
        font.setKerning(False)
        font.setHintingPreference(QFont.PreferVerticalHinting)
        font.setPixelSize(max(9, px))
        # Cascadia Code 连字（`!=`、`->`）会把两格收成一格，连字之后的每一列都会错位。
        try:
            font.setFeature(QFont.Tag("liga"), 0)
            font.setFeature(QFont.Tag("calt"), 0)
        except Exception:
            pass
        return font

    def _sync_cell_metrics(self, metrics: QFontMetrics) -> None:
        old_wide = self._wide_cells
        self._char_w = float(max(1, metrics.horizontalAdvance("M")))
        self._line_h = float(max(1, metrics.lineSpacing()))
        buf = self._buffer()
        if buf is not None and getattr(buf, "alt_screen", False):
            # vim / htop 等 TUI 按 2 格 CJK 单位寻址列。
            self._wide_cells = 2.0
        else:
            # Cascadia/Consolas 的 CJK 回退（雅黑等）大约是 1.6–1.7 个 ASCII 格，不到整 2 格。
            # 强制 2 格会在「字」之间留出空隙。
            wide = float(metrics.horizontalAdvance("中"))
            if self._char_w > 0 and wide > 0:
                self._wide_cells = min(2.0, max(1.0, wide / self._char_w))
            else:
                self._wide_cells = 2.0
        if abs(self._wide_cells - old_wide) > 0.01:
            self._invalidate_wrap_cache()

    def _recompute_metrics(self) -> None:
        font = self._font()
        metrics = QFontMetrics(font)
        self._sync_cell_metrics(metrics)
        avail_w = max(0.0, float(self.width()) - self._pad_x * 2)
        avail_h = max(0.0, float(self.height()) - self._pad_y * 2)
        cols = max(20, int(avail_w // self._char_w) if self._char_w else 20)
        wrap_cols = max(1, int(avail_w // self._char_w) if self._char_w else 1)
        rows = max(1, int(avail_h // self._line_h) if self._line_h else 1)
        rows_changed = rows != self._rows
        wrap_changed = wrap_cols != self._wrap_cols
        self._cols = cols
        self._wrap_cols = wrap_cols
        self._rows = rows
        if wrap_changed:
            self._invalidate_wrap_cache()
        if rows_changed:
            self.viewportRowsChanged.emit()

    def _push_viewport(self) -> None:
        if not self._host:
            return
        w = max(1, int(self.width() - self._pad_x * 2))
        h = max(1, int(self.height() - self._pad_y * 2))
        try:
            self._host.setViewport(w, h)
        except Exception:
            pass

    def _bg_color(self) -> QColor:
        if self._host:
            c = str(getattr(self._host, "backgroundColor", "") or "")
            if c:
                return QColor(c)
        return QColor("#1A1C1C")

    def _fg_color(self) -> QColor:
        if self._host:
            c = str(getattr(self._host, "foregroundColor", "") or "")
            if c:
                return QColor(c)
        return QColor("#cbd5e1")

    def _prompt_color(self) -> QColor:
        if self._host:
            c = str(getattr(self._host, "promptColor", "") or "")
            if c:
                return QColor(c)
        return QColor("#2dd4bf")

    def _selection_bg(self) -> QColor:
        if self._host:
            c = str(getattr(self._host, "selectionBackgroundColor", "") or "")
            if c:
                color = QColor(c)
                if color.isValid():
                    return color
        return QColor("#0d9488")

    def _selection_fg(self) -> QColor:
        if self._host:
            c = str(getattr(self._host, "selectionForegroundColor", "") or "")
            if c:
                color = QColor(c)
                if color.isValid():
                    return color
        return QColor("#061311")

    def _highlight_wash(self, key: str) -> QColor:
        eng = self._engine()
        if eng is not None and key:
            try:
                value = eng.highlight_color(key)
            except Exception:
                value = ""
            color = QColor(str(value or ""))
            if color.isValid():
                return color
        return QColor()

    def _prompt_text(self) -> str:
        if not self._host:
            return ""
        return str(getattr(self._host, "promptText", "") or "")

    def _pending_text(self) -> str:
        if not self._host:
            return ""
        return str(getattr(self._host, "pendingPromptText", "") or "")

    def _input_locked(self) -> bool:
        if not self._host:
            return True
        return bool(getattr(self._host, "inputLocked", True))

    def _raw_input_enabled(self) -> bool:
        if not self._host:
            return False
        return bool(getattr(self._host, "rawInputEnabled", False))

    def _placeholder(self) -> str:
        if not self._host:
            return ""
        return str(getattr(self._host, "placeholderText", "") or "")

    def _invalidate_hist_cache(self) -> None:
        self._hist_cache = None
        self._hist_cache_key = None
        self._find_marks_cache = None

    def _invalidate_wrap_cache(self) -> None:
        self._wrap_rows = None
        self._wrap_key = None
        self._wrap_hist_count = 0
        self._wrap_hist_head = None
        self._wrap_hist_tail = None
        self._wrap_hist_epoch = -1
        self._wrap_hist_rows = []
        self._wrap_overlay = []
        self._line_wrap_cache = {}

    def _invalidate_view_cache(self) -> None:
        self._invalidate_hist_cache()
        self._invalidate_wrap_cache()

    def _history_lines(self) -> list:
        buf = self._buffer()
        if buf is None:
            self._hist_cache = []
            self._hist_cache_key = None
            return []
        last = buf.lines[-1] if buf.lines else None
        first = buf.lines[0] if buf.lines else None
        key = (
            id(buf.lines),
            len(buf.lines),
            id(first) if first is not None else None,
            id(last) if last is not None else None,
            last.plain() if last is not None else "",
            getattr(buf, "row", 0),
            getattr(buf, "col", 0),
            bool(getattr(buf, "alt_screen", False)),
            int(getattr(buf, "epoch", 0)),
        )
        if self._hist_cache is not None and self._hist_cache_key == key:
            return self._hist_cache
        lines = buf.lines
        # 末尾空的写头是实时提示符 / 下一段输出的槽位。
        # 备用屏上的空行要保留——它们是 TUI 画面的一部分。
        if not getattr(buf, "alt_screen", False) and lines and not lines[-1].plain():
            view = lines[:-1]
        else:
            view = lines
        if not view or (len(view) == 1 and not view[0].plain()):
            view = []
        self._hist_cache = view
        self._hist_cache_key = key
        return view

    def _pending_lines(self) -> list[str]:
        pending = self._pending_text()
        if not pending:
            return []
        return pending.split("\n")

    def _has_live_prompt(self) -> bool:
        # 外壳提示符与输入锁无关。循环 / 定时等待时仍要显示 `C:\work>`，
        # 下一次注入才能接在屏幕上已有的前缀后面。只在宿主清掉 promptText
        # （命令回显 / 正在输出）时才隐藏。
        return bool(self._prompt_text())

    def _pty_owns_keyboard(self) -> bool:
        return (
            self._input_locked()
            and self._raw_input_enabled()
            and not self._has_live_prompt()
        )

    def _process_caret_pos(self) -> tuple[int, int] | None:
        buf = self._buffer()
        if buf is None:
            return None
        if not getattr(buf, "cursor_visible", True):
            return None
        row, col = buf.cursor_position()
        hist = self._history_lines()
        if not hist:
            return None
        if 0 <= row < len(hist):
            return row, max(0, col)
        # 末尾空写头已从 hist 里去掉；光标仍要留在最后一行实内容上（python `>>> ` / 命令中途）。
        if row >= len(hist):
            last_len = text_cell_width(hist[-1].plain())
            if col <= 0:
                return len(hist) - 1, last_len
            return len(hist) - 1, min(col, last_len)
        return None

    def _want_process_caret(self) -> bool:
        if self._has_live_prompt():
            return False
        return self._process_caret_pos() is not None

    def _want_caret(self) -> bool:
        # 只在获得焦点时闪烁。锁定的会话失焦后仍画实心进程光标，python/TUI 才不会看起来没有光标。
        if not self.hasActiveFocus():
            return False
        if self._has_live_prompt():
            return True
        return self._want_process_caret()

    def _live_prompt_index(self) -> int:
        if not self._has_live_prompt():
            return -1
        return len(self._history_lines()) + len(self._pending_lines())

    def _wrap_width_cols(self) -> int:
        buf = self._buffer()
        if buf is not None and getattr(buf, "alt_screen", False):
            return max(1, int(getattr(buf, "cols", self._wrap_cols) or self._wrap_cols))
        return max(1, int(self._wrap_cols))

    def _wrap_segments(self, text: str, cols: int) -> list[tuple[int, int]]:
        buf = self._buffer()
        if buf is not None and getattr(buf, "alt_screen", False):
            return wrap_cell_segments(text, cols)
        if abs(self._wide_cells - 2.0) < 0.01:
            return wrap_cell_segments(text, cols)
        if not text:
            return [(0, 0)]
        limit = float(max(1, int(cols)))
        rows: list[tuple[int, int]] = []
        start = 0
        cell = 0.0
        index = 0
        while index < len(text):
            width = self._char_display_cells(text[index])
            if width <= 0:
                index += 1
                continue
            if cell > 0 and cell + width > limit:
                rows.append((start, index))
                start = index
                cell = 0.0
                continue
            cell += width
            index += 1
        rows.append((start, len(text)))
        return rows

    def _hist_wrap_tail(self, hist: list) -> tuple | None:
        if not hist:
            return None
        last = hist[-1]
        return (id(last), len(last.plain()), last.plain()[-1:] if last.plain() else "")

    def _rebuild_hist_wraps(self, hist: list, cols: int) -> list[tuple]:
        rows: list[tuple] = []
        live_cache: dict[
            int,
            tuple[object, str, tuple[int, float, bool], tuple[tuple[int, int], ...]],
        ] = {}
        for i, line in enumerate(hist):
            for start, end in self._cached_line_wraps(line, cols):
                rows.append(("h", i, start, end))
            live_cache[id(line)] = self._line_wrap_cache[id(line)]
        self._line_wrap_cache = live_cache
        return rows

    def _cached_line_wraps(self, line: object, cols: int) -> tuple[tuple[int, int], ...]:
        plain = line.plain()
        key = id(line)
        buf = self._buffer()
        context = (
            int(cols),
            round(float(self._wide_cells), 3),
            bool(getattr(buf, "alt_screen", False)) if buf is not None else False,
        )
        cached = self._line_wrap_cache.get(key)
        if (
            cached is not None
            and cached[0] is line
            and cached[1] == plain
            and cached[2] == context
        ):
            return cached[3]
        segments = tuple(self._wrap_segments(plain, cols))
        self._line_wrap_cache[key] = (line, plain, context, segments)
        return segments

    def _overlay_wraps(self, pending: list[str], has_prompt: bool, live: str, cols: int) -> list[tuple]:
        rows: list[tuple] = []
        for i, text in enumerate(pending):
            for start, end in self._wrap_segments(text, cols):
                rows.append(("p", i, start, end))
        if has_prompt:
            for start, end in self._wrap_segments(live, cols):
                rows.append(("l", 0, start, end))
        return rows

    def _ensure_wrap_rows(self) -> list[tuple]:
        hist = self._history_lines()
        pending = self._pending_lines()
        has_prompt = self._has_live_prompt()
        live = (self._prompt_text() + self._draft) if has_prompt else ""
        cols = self._wrap_width_cols()
        wide = round(float(self._wide_cells), 3)
        overlay_key = (cols, wide, tuple(pending), has_prompt, live)
        hist_n = len(hist)
        tail = self._hist_wrap_tail(hist)
        head = id(hist[0]) if hist else None
        buf = self._buffer()
        epoch = int(getattr(buf, "epoch", 0)) if buf is not None else 0
        cursor_row = int(getattr(buf, "row", 0) or 0) if buf is not None else 0
        # CUP / EL / 缓冲中段重写：更早几行的折行长度可能变了。只有追加式更新才走增量。
        mid_rewrite = hist_n > 0 and cursor_row < hist_n - 1

        if self._wrap_rows is not None and self._wrap_key == overlay_key:
            if (
                hist_n == self._wrap_hist_count
                and tail == self._wrap_hist_tail
                and head == self._wrap_hist_head
                and epoch == self._wrap_hist_epoch
                and not mid_rewrite
            ):
                return self._wrap_rows

        overlay = self._overlay_wraps(pending, has_prompt, live, cols)
        can_append = (
            self._wrap_hist_rows
            and self._wrap_key is not None
            and self._wrap_key[0] == cols
            and self._wrap_key[1] == wide
            and hist_n >= self._wrap_hist_count
            and self._wrap_hist_count > 0
            and head == self._wrap_hist_head
            and epoch == self._wrap_hist_epoch
            and not mid_rewrite
        )
        if can_append:
            # 增量：已完成历史的折行保留，重算最后一行进行中的内容，以及新追加的行。
            keep = max(0, self._wrap_hist_count - 1)
            hist_rows = self._wrap_hist_rows
            while hist_rows and hist_rows[-1][1] >= keep:
                hist_rows.pop()
            for i in range(keep, hist_n):
                for start, end in self._cached_line_wraps(hist[i], cols):
                    hist_rows.append(("h", i, start, end))
        else:
            hist_rows = self._rebuild_hist_wraps(hist, cols)

        self._wrap_hist_rows = hist_rows
        self._wrap_rows = hist_rows + overlay
        self._wrap_overlay = overlay
        self._wrap_key = overlay_key
        self._wrap_hist_count = hist_n
        self._wrap_hist_head = head
        self._wrap_hist_tail = tail
        self._wrap_hist_epoch = epoch
        return self._wrap_rows

    def _virtual_line_count(self) -> int:
        return len(self._ensure_wrap_rows())

    def _logical_index_for_wrap(self, kind: str, src: int) -> int:
        hist_n = len(self._history_lines())
        if kind == "h":
            return src
        if kind == "p":
            return hist_n + src
        return hist_n + len(self._pending_lines())

    def _visual_index_for_logical(self, logical_vline: int) -> int:
        rows = self._ensure_wrap_rows()
        hist_n = len(self._history_lines())
        pending_n = len(self._pending_lines())
        if logical_vline < hist_n:
            kind, src = "h", logical_vline
        elif logical_vline < hist_n + pending_n:
            kind, src = "p", logical_vline - hist_n
        else:
            kind, src = "l", 0
        for i, row in enumerate(rows):
            if row[0] == kind and row[1] == src:
                return i
        return max(0, len(rows) - 1)

    def _stick_scroll(self) -> None:
        total = self._virtual_line_count()
        max_first = max(0, total - self._rows)
        if self._first_line != max_first:
            self._first_line = max_first
            self.firstLineChanged.emit()
        self.contentHeightLinesChanged.emit()

    def _paint_corner_covers(self, painter: QPainter, rect: QRectF) -> None:
        """盖住圆角井外面剩下的方角。"""
        radius = max(0.0, float(self._corner_radius))
        fill = self._corner_fill
        if radius <= 0.5 or not fill.isValid() or fill.alpha() == 0:
            return
        radius = min(radius, rect.width() * 0.5, rect.height() * 0.5)
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill)
        painter.setRenderHint(QPainter.Antialiasing, True)
        # 角上的方块减去井的椭圆。用完整椭圆，避免弧线方向的怪癖让不透明 FBO 角落盖不住。
        corner_curve = QPainterPath()
        corner_curve.addEllipse(
            QRectF(
                x + w - 2.0 * radius,
                y + h - 2.0 * radius,
                2.0 * radius,
                2.0 * radius,
            )
        )

        br = QPainterPath()
        br.addRect(QRectF(x + w - radius, y + h - radius, radius, radius))
        painter.drawPath(br.subtracted(corner_curve))

        corner_curve = QPainterPath()
        corner_curve.addEllipse(
            QRectF(x, y + h - 2.0 * radius, 2.0 * radius, 2.0 * radius)
        )

        bl = QPainterPath()
        bl.addRect(QRectF(x, y + h - radius, radius, radius))
        painter.drawPath(bl.subtracted(corner_curve))
        painter.restore()

    def _rounded_clip_path(self, rect: QRectF) -> QPainterPath:
        """只圆底角——顶边压在标题栏下面。"""
        path = QPainterPath()
        radius = max(0.0, float(self._corner_radius))
        if radius <= 0.5:
            path.addRect(rect)
            return path
        radius = min(radius, rect.width() * 0.5, rect.height() * 0.5)
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        # 顶边保持直角，第一行提示符才不会从圆角井残留的角像素里漏出底板颜色。
        path.moveTo(x, y)
        path.lineTo(x + w, y)
        path.lineTo(x + w, y + h - radius)
        path.arcTo(QRectF(x + w - 2.0 * radius, y + h - 2.0 * radius, 2.0 * radius, 2.0 * radius), 0.0, -90.0)
        path.lineTo(x + radius, y + h)
        path.arcTo(QRectF(x, y + h - 2.0 * radius, 2.0 * radius, 2.0 * radius), 270.0, -90.0)
        path.closeSubpath()
        return path

    def paint(self, painter: QPainter) -> None:
        rect = self.boundingRect()
        bg = self._bg_color()
        painter.setRenderHint(QPainter.Antialiasing, self._corner_radius > 0.5)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        clip_path = self._rounded_clip_path(rect)
        if self._corner_radius > 0.5:
            painter.save()
            painter.setClipPath(clip_path)
        painter.fillRect(rect, bg)

        font = self._font()
        painter.setFont(font)
        metrics = QFontMetrics(font)
        self._sync_cell_metrics(metrics)
        char_w = self._char_w
        line_h = self._line_h

        hist = self._history_lines()
        pending = self._pending_lines()
        has_prompt = self._has_live_prompt()
        prompt = self._prompt_text()
        draft = self._draft
        live = prompt + draft if has_prompt else ""
        wrap_rows = self._ensure_wrap_rows()
        total = len(wrap_rows)

        if total == 0:
            ph = self._placeholder() or "等待终端提示符…"
            c = QColor(self._fg_color())
            c.setAlphaF(0.55)
            painter.setPen(c)
            rect = self.boundingRect().adjusted(24, 0, -24, 0)
            painter.drawText(rect, int(Qt.AlignCenter | Qt.TextWordWrap), ph)
            if self._corner_radius > 0.5:
                painter.restore()
            return

        first = max(0, min(self._first_line, max(0, total - 1)))
        rows = max(1, int((float(self.height()) - self._pad_y * 2) // line_h))
        self._rows = rows

        fg = self._fg_color()
        prompt_c = self._prompt_color()
        y0 = self._pad_y
        x0 = self._pad_x
        if self._find_marks_cache is None:
            find_marks = {}
            eng = self._engine()
            if eng is not None:
                try:
                    find_marks = eng.find_marks()
                except Exception:
                    find_marks = {}
            self._find_marks_cache = find_marks
        else:
            find_marks = self._find_marks_cache

        prompt_len = len(prompt)
        caret_abs = prompt_len + min(self._cursor_pos, len(draft))
        if self._preedit:
            caret_abs = prompt_len + len(draft)

        for row in range(rows):
            idx = first + row
            if idx >= total:
                break
            kind, src, start, end = wrap_rows[idx]
            y = y0 + row * line_h
            baseline = y + metrics.ascent()
            logical = self._logical_index_for_wrap(kind, src)

            if kind == "h":
                line = hist[src]
                self._paint_buffer_line(
                    painter, line, x0, y, baseline, line_h, fg, prompt_c, start, end
                )
                self._paint_selection_span(
                    painter, logical, line.plain(), x0, y, line_h, metrics, start, end
                )
                self._paint_find_marks(
                    painter,
                    find_marks.get(src, []),
                    line.plain(),
                    x0,
                    y,
                    line_h,
                    metrics,
                    start,
                    end,
                )
                show_process_caret = self._want_process_caret() and (
                    self._caret_on or not self.hasActiveFocus()
                )
                if show_process_caret:
                    caret = self._process_caret_pos()
                    line_text = line.plain()
                    row_start_cell = text_cell_width(line_text[:start])
                    row_end_cell = row_start_cell + text_cell_width(line_text[start:end])
                    if caret is not None and caret[0] == src and row_start_cell <= caret[1] <= row_end_cell:
                        caret_idx = self._index_for_logical_col(line_text, caret[1])
                        caret_idx = max(start, min(end, caret_idx))
                        caret_x = x0 + self._advance(metrics, line_text[start:caret_idx], char_w)
                        self._paint_caret_bar(painter, caret_x, y, line_h, fg)
                continue

            if kind == "p":
                text = pending[src]
                piece = text[start:end]
                painter.setPen(prompt_c)
                painter.setFont(font)
                self._paint_text_cells(painter, x0, baseline, piece)
                self._paint_selection_span(
                    painter, logical, text, x0, y, line_h, metrics, start, end
                )
                continue

            piece = live[start:end]
            prompt_cut = max(0, min(len(piece), prompt_len - start))
            if prompt_cut > 0:
                painter.setPen(prompt_c)
                painter.setFont(font)
                self._paint_text_cells(painter, x0, baseline, piece[:prompt_cut])
            if prompt_cut < len(piece):
                painter.setPen(prompt_c)
                painter.setFont(font)
                self._paint_text_cells(
                    painter,
                    x0 + self._advance(metrics, piece[:prompt_cut], char_w),
                    baseline,
                    piece[prompt_cut:],
                )

            preedit = self._preedit
            if preedit and end >= len(live):
                pe_x = x0 + self._advance(metrics, piece, char_w)
                pe_w = self._advance(metrics, preedit, char_w)
                painter.setPen(fg)
                painter.drawText(int(pe_x), int(baseline), preedit)
                painter.drawLine(
                    int(pe_x),
                    int(y + line_h - 2),
                    int(pe_x + pe_w),
                    int(y + line_h - 2),
                )

            if (
                self.hasActiveFocus()
                and self._has_live_prompt()
                and self._caret_on
                and (
                    start <= caret_abs < end
                    or (caret_abs == end and end == len(live))
                )
            ):
                rel = caret_abs - start
                caret_x = x0 + self._advance(metrics, piece[:rel], char_w)
                if preedit and end >= len(live):
                    caret_x = x0 + self._advance(metrics, piece, char_w)
                self._paint_caret_bar(painter, caret_x, y, line_h, fg)
            self._paint_selection_span(
                painter, logical, live, x0, y, line_h, metrics, start, end
            )
        if self._corner_radius > 0.5:
            painter.restore()

    def _char_display_cells(self, ch: str) -> float:
        logical = char_cell_width(ch)
        if logical <= 1:
            return float(max(0, logical))
        # 表情 / 符号的回退字体需要完整的两格槽位。用「中」量出的较窄 CJK 进距
        # 在 Windows 上会裁掉例如 🔁。
        if unicodedata.category(ch) == "So":
            return float(logical)
        return float(self._wide_cells)

    def _display_cells_count(self, text: str) -> float:
        return sum(self._char_display_cells(ch) for ch in text)

    def _advance(self, metrics: QFontMetrics | None, text: str, char_w: float | None = None) -> float:
        # ASCII 留在等宽网格上，`ls` 的列才能对齐。
        # CJK 用回退字形进距（见 _wide_cells），不用补成 2 格的槽位，否则看起来像加了字距。
        if not text:
            return 0.0
        cell = self._char_w if char_w is None else char_w
        return float(self._display_cells_count(text)) * cell

    def _index_for_logical_col(self, text: str, target_col: int) -> int:
        if target_col <= 0 or not text:
            return 0
        cell = 0
        for index, ch in enumerate(text):
            if cell >= target_col:
                return index
            cell += max(0, char_cell_width(ch))
        return len(text)

    def _index_for_display_x(self, text: str, rel_x: float) -> int:
        if rel_x <= 0 or not text:
            return 0
        cell = max(1.0, self._char_w)
        acc = 0.0
        for index, ch in enumerate(text):
            width = self._char_display_cells(ch) * cell
            if rel_x < acc + width * 0.5:
                return index
            acc += width
        return len(text)

    def _paint_text_cells(self, painter: QPainter, x0: float, baseline: float, text: str) -> None:
        """把每个字形钉在终端单元格网格上。

        整串 ``drawText`` 跟着微调后的进距走，会偏离 ``cell_width * char_w``。
        逐字 ``drawText(x, y, ch)`` 仍会让侧承漏进前一格（``t`` 的横杠），
        于是 ``try`` 这种短列会比 ``usb_all.bin`` 看起来左移一格。
        把每个字形裁进自己的格子，各列才共用同一条左边缘。
        """
        if not text:
            return
        cell = float(self._char_w)
        if cell <= 0:
            return
        y = int(round(baseline))
        clip_top = y - int(round(cell * 2.0))
        clip_h = max(1, int(round(cell * 4.0)))
        painter.save()
        cell_x = 0.0
        for ch in text:
            char_cells = self._char_display_cells(ch)
            if char_cells <= 0:
                painter.drawText(int(math.floor(x0 + cell_x * cell)), y, ch)
                continue
            if ch == " " or ch == "\t":
                cell_x += char_cells
                continue
            left = int(math.ceil(x0 + cell_x * cell))
            right = int(math.floor(x0 + (cell_x + char_cells) * cell))
            width = max(1, right - left)
            painter.setClipRect(QRect(left, clip_top, width, clip_h), Qt.ReplaceClip)
            painter.drawText(left, y, ch)
            cell_x += char_cells
        painter.restore()

    def _caret_bar_width(self) -> int:
        # 1px I 形光标贴在格子边上。12% 宽的条看起来像光标和它所属字母之间有一道缝。
        return 1

    def _paint_caret_bar(self, painter: QPainter, x: float, y: float, line_h: float, color: QColor) -> None:
        # 贴在前一格的后沿，光标条才不会和它所属的字母隔开一道缝。
        bar_x = max(0, int(round(x)) - 1)
        painter.fillRect(
            bar_x,
            int(round(y + 1)),
            self._caret_bar_width(),
            max(1, int(line_h - 2)),
            QColor(color.red(), color.green(), color.blue(), 230),
        )

    def _paint_buffer_line(
        self, painter, line, x0, y, baseline, line_h, default_fg, prompt_c,
        start: int = 0, end: int | None = None,
    ) -> None:
        base_font = painter.font()
        if not line.runs:
            return
        col = 0
        text_index = 0
        line_text = line.plain()
        row_start_cells = text_cell_width(line_text[:start])
        limit = len(line_text) if end is None else end
        row_end_cells = text_cell_width(line_text[:limit])
        start = max(0, start)
        styled = False
        for run in line.runs:
            text = run.text
            if not text:
                continue
            run_width = text_cell_width(text)
            run_end = col + run_width
            if run_end <= row_start_cells:
                col = run_end
                text_index += len(text)
                continue
            if col >= row_end_cells:
                break
            slice_start = index_for_cell(text, max(0, row_start_cells - col))
            slice_end = index_for_cell(text, max(0, row_end_cells - col))
            piece = text[slice_start:slice_end]
            piece_abs = text_index + slice_start
            col = run_end
            text_index += len(text)
            if not piece:
                continue
            color = default_fg
            if run.fg:
                color = QColor(run.fg)
            elif line.is_prompt or line.is_user_input:
                color = prompt_c
            # 提示符 / 命令回显只靠颜色区分。整行 is_prompt 加粗会让已提交文本比
            # 实时草稿更重，还会打乱等宽列对齐。
            need_style = bool(run.italic) or bool(run.underline)
            if need_style:
                f = QFont(base_font)
                f.setItalic(bool(run.italic))
                f.setUnderline(bool(run.underline))
                painter.setFont(f)
                styled = True
            elif styled:
                painter.setFont(base_font)
                styled = False
            # 列原点相对这一折行。不要累加 drawText 进距——一行很长、没有样式的 `ls`
            # 和下一行被高亮拆开的片段必须共用同一个 x。
            cell_x = x0 + self._advance(None, line_text[start:piece_abs])
            w = self._advance(None, piece)
            wash = QColor()
            if run.highlight:
                wash = self._highlight_wash(run.highlight)
            if run.bg:
                wash = QColor(run.bg)
            if wash.isValid():
                painter.fillRect(int(round(cell_x)), int(round(y)), max(1, int(round(w))), int(line_h), wash)
                if wash.lightnessF() >= 0.55:
                    color = QColor("#111827")
                elif run.highlight and not run.fg:
                    color = QColor("#f8fafc")
            painter.setPen(color)
            self._paint_text_cells(painter, cell_x, baseline, piece)
        if styled:
            painter.setFont(base_font)

    def _paint_find_marks(
        self, painter, marks, text: str, x0, y, line_h, metrics,
        row_start: int = 0, row_end: int | None = None,
    ) -> None:
        if not marks or not text:
            return
        row_end = len(text) if row_end is None else row_end
        for start, length, current in marks:
            if length <= 0:
                continue
            end = min(len(text), start + length)
            start = max(0, min(len(text), start))
            vis_start = max(start, row_start)
            vis_end = min(end, row_end)
            if vis_end <= vis_start:
                continue
            x1 = x0 + self._advance(metrics, text[row_start:vis_start])
            x2 = x0 + self._advance(metrics, text[row_start:vis_end])
            bg = QColor(FIND_HIGHLIGHT_CURRENT_BG if current else FIND_HIGHLIGHT_BG)
            if current:
                bg.setAlpha(235)
            else:
                bg.setAlpha(170)
            painter.fillRect(int(round(x1)), int(round(y)), max(2, int(round(x2 - x1))), int(line_h), bg)
            painter.setPen(QColor(FIND_HIGHLIGHT_FG))
            self._paint_text_cells(painter, x1, y + metrics.ascent(), text[vis_start:vis_end])

    def _paint_selection_span(
        self, painter, vline: int, text: str, x0, y, line_h, metrics,
        row_start: int = 0, row_end: int | None = None,
    ) -> None:
        span = self._selection_on_line(vline, len(text))
        if span is None:
            return
        start, end = span
        row_end = len(text) if row_end is None else row_end
        if end <= start and not text:
            start, end = 0, 1
        vis_start = max(start, row_start)
        vis_end = min(end, row_end)
        if vis_end < vis_start:
            return
        if vis_end == vis_start and not (end > start or not text):
            return
        x1 = x0 + self._advance(metrics, text[row_start:vis_start]) if text else x0
        if text and vis_end <= len(text):
            x2 = x0 + self._advance(metrics, text[row_start:vis_end])
        elif text:
            x2 = x0 + self._advance(metrics, text[row_start:]) + self._char_w
        else:
            x2 = x1 + self._char_w
        if vis_end == vis_start:
            x2 = x1 + self._char_w
        bg = self._selection_bg()
        bg.setAlpha(150)
        painter.fillRect(int(x1), int(y), max(1, int(x2 - x1)), int(line_h), bg)

    def _line_text_at(self, vline: int) -> str:
        hist = self._history_lines()
        pending = self._pending_lines()
        if vline < 0:
            return ""
        if vline < len(hist):
            return hist[vline].plain()
        p_idx = vline - len(hist)
        if p_idx < len(pending):
            return pending[p_idx]
        if self._has_live_prompt() and vline == len(hist) + len(pending):
            return self._prompt_text() + self._draft
        return ""

    def _pos_from_point(self, x: float, y: float) -> tuple[int, int]:
        line_h = max(1.0, self._line_h)
        row = int((y - self._pad_y) // line_h)
        visual = max(0, self._first_line + row)
        wrap_rows = self._ensure_wrap_rows()
        if not wrap_rows:
            return 0, 0
        visual = min(visual, len(wrap_rows) - 1)
        kind, src, start, end = wrap_rows[visual]
        logical = self._logical_index_for_wrap(kind, src)
        text = self._line_text_at(logical)
        piece = text[start:end]
        rel_x = max(0.0, x - self._pad_x)
        col = start + self._index_for_display_x(piece, rel_x)
        return logical, col

    def _ordered_selection(self) -> tuple[tuple[int, int], tuple[int, int]] | None:
        if self._sel_anchor is None or self._sel_head is None:
            return None
        a, b = self._sel_anchor, self._sel_head
        if a == b:
            return None
        if a[0] < b[0] or (a[0] == b[0] and a[1] <= b[1]):
            return a, b
        return b, a

    def _has_selection(self) -> bool:
        return self._ordered_selection() is not None

    def _clear_selection(self) -> None:
        if self._sel_anchor is None and self._sel_head is None:
            return
        self._sel_anchor = None
        self._sel_head = None
        self.update()

    def _selection_on_line(self, vline: int, length: int) -> tuple[int, int] | None:
        ordered = self._ordered_selection()
        if ordered is None:
            return None
        (sl, sc), (el, ec) = ordered
        if vline < sl or vline > el:
            return None
        start = sc if vline == sl else 0
        end = ec if vline == el else max(length, 1)
        start = max(0, min(length, start))
        end = max(start, min(length, end)) if length else end
        return start, end

    def _line_is_soft_wrapped(self, vline: int) -> bool:
        """这一行是否在列宽处折到下一行（下一行是它的延续）。"""
        hist = self._history_lines()
        if 0 <= vline < len(hist):
            return bool(getattr(hist[vline], "soft_wrapped", False))
        return False

    def _selected_text(self) -> str:
        ordered = self._ordered_selection()
        if ordered is None:
            return ""
        (sl, sc), (el, ec) = ordered
        parts: list[str] = []
        soft_wrapped: list[bool] = []
        for vline in range(sl, el + 1):
            text = self._line_text_at(vline)
            if vline == sl and vline == el:
                parts.append(text[sc:ec])
            elif vline == sl:
                parts.append(text[sc:])
            elif vline == el:
                parts.append(text[:ec])
            else:
                parts.append(text)
            soft_wrapped.append(self._line_is_soft_wrapped(vline))
        # 软折行是显示层的换行，不是命令里的换行；复制时直接接上。
        # 否则一条超过 120 列的命令复制出来会在折行处多一个 \n，
        # 粘回去就被当成两条命令。
        result: list[str] = []
        for index, part in enumerate(parts):
            if index > 0 and not soft_wrapped[index - 1]:
                result.append("\n")
            result.append(part)
        return "".join(result)

    def _copy_selection(self) -> bool:
        text = self._selected_text()
        if not text:
            return False
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return False
        clipboard.setText(text)
        return True

    def _word_bounds(self, text: str, col: int) -> tuple[int, int]:
        if not text:
            return 0, 0
        col = max(0, min(len(text), col))
        if col == len(text):
            col = max(0, col - 1)
        start = col
        end = col
        while start > 0 and (text[start - 1].isalnum() or text[start - 1] in ("_", "-", ".")):
            start -= 1
        while end < len(text) and (text[end].isalnum() or text[end] in ("_", "-", ".")):
            end += 1
        if start == end:
            return col, min(len(text), col + 1)
        return start, end

    def mousePressEvent(self, event) -> None:
        self.forceActiveFocus()
        self._kick_caret()
        pos = event.position() if hasattr(event, "position") else event.pos()
        x, y = float(pos.x()), float(pos.y())
        now = time.monotonic()
        dist = abs(x - self._last_click_pos[0]) + abs(y - self._last_click_pos[1])
        if now - self._last_click_ts < 0.4 and dist < 8:
            self._click_count += 1
        else:
            self._click_count = 1
        self._last_click_ts = now
        self._last_click_pos = (x, y)

        if self._complete_active:
            self.completeDismissRequested.emit()

        vline, col = self._pos_from_point(x, y)
        text = self._line_text_at(vline)
        live_idx = self._live_prompt_index()
        if live_idx >= 0 and vline == live_idx and not self._input_locked():
            prompt_len = len(self._prompt_text())
            self._cursor_pos = max(0, min(len(self._draft), col - prompt_len))
        if self._click_count >= 3:
            self._sel_anchor = (vline, 0)
            self._sel_head = (vline, len(text))
            self._selecting = False
        elif self._click_count == 2:
            start, end = self._word_bounds(text, col)
            self._sel_anchor = (vline, start)
            self._sel_head = (vline, end)
            self._selecting = False
        else:
            self._sel_anchor = (vline, col)
            self._sel_head = (vline, col)
            self._selecting = True
        self._kick_caret()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._selecting and self._sel_anchor is not None:
            pos = event.position() if hasattr(event, "position") else event.pos()
            self._sel_head = self._pos_from_point(float(pos.x()), float(pos.y()))
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._selecting:
            pos = event.position() if hasattr(event, "position") else event.pos()
            self._sel_head = self._pos_from_point(float(pos.x()), float(pos.y()))
            self._selecting = False
            if self._sel_anchor == self._sel_head:
                self._clear_selection()
            else:
                self.update()
        event.accept()

    def dragEnterEvent(self, event) -> None:
        if self._can_accept_drop(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if self._can_accept_drop(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        paths = self._paths_from_drop_event(event)
        if paths:
            self.insertDroppedPaths(paths)
            event.acceptProposedAction()
            self.forceActiveFocus()
            return
        event.ignore()

    def _can_accept_drop(self, event) -> bool:
        if self._input_locked():
            return False
        mime = event.mimeData() if event is not None else None
        if mime is None:
            return False
        return bool(mime.hasUrls() or mime.hasText())

    def _paths_from_drop_event(self, event) -> list[str]:
        mime = event.mimeData() if event is not None else None
        if mime is None:
            return []
        paths: list[str] = []
        if mime.hasUrls():
            for url in mime.urls():
                if isinstance(url, QUrl):
                    local = url.toLocalFile()
                    if local:
                        paths.append(local)
                        continue
                    paths.append(url.toString())
                else:
                    paths.append(str(url))
        if not paths and mime.hasText():
            raw = str(mime.text() or "").replace("\r\n", "\n")
            for line in raw.split("\n"):
                line = line.strip()
                if line:
                    paths.append(line)
        return [p for p in (self._normalize_dropped_path(p) for p in paths) if p]

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if event.modifiers() & Qt.ControlModifier:
            if self._host:
                if delta > 0:
                    self._host.adjustFontSize(1)
                elif delta < 0:
                    self._host.adjustFontSize(-1)
            event.accept()
            return
        buf = self._buffer()
        if buf is not None and getattr(buf, "alt_screen", False) and self._input_locked():
            # 全屏 TUI 自己管视口；滚轮当历史滚会把画面撕开。
            event.accept()
            return
        steps = 0
        if delta > 0:
            steps = -max(1, delta // 40)
        elif delta < 0:
            steps = max(1, (-delta) // 40)
        if steps:
            total = self._virtual_line_count()
            max_first = max(0, total - self._rows)
            new_first = max(0, min(max_first, self._first_line + steps))
            at_bottom = new_first >= max_first
            if at_bottom != self._stick:
                self._stick = at_bottom
                self.stickToBottomChanged.emit()
            if new_first != self._first_line:
                self._first_line = new_first
                self.firstLineChanged.emit()
            self.update()
        event.accept()

    def keyPressEvent(self, event) -> None:
        if not self._host:
            super().keyPressEvent(event)
            return

        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        text = event.text() or ""

        # 查找是工作台快捷键，不是 PTY 按键。这里吃掉 Ctrl+F / F3 会吞掉
        # Window ApplicationShortcut，查找栏就打不开。
        if ctrl and key == Qt.Key_F:
            event.ignore()
            return
        if key == Qt.Key_F3:
            event.ignore()
            return

        if ctrl and key == Qt.Key_C:
            if self._has_selection():
                self._copy_selection()
            else:
                # interrupt 把 Ctrl+C 送进当前会话。
                self._host.interrupt()
            event.accept()
            return
        if ctrl and key == Qt.Key_Insert:
            if self._has_selection():
                self._copy_selection()
            event.accept()
            return
        if ctrl and key == Qt.Key_A:
            if self._pty_owns_keyboard():
                self._host.sendRawInput("\x01")
                self._kick_caret()
            else:
                total = self._virtual_line_count()
                if total > 0:
                    last = self._line_text_at(total - 1)
                    self._sel_anchor = (0, 0)
                    self._sel_head = (total - 1, len(last))
                    self.update()
            event.accept()
            return
        if ctrl and key == Qt.Key_L:
            if self._pty_owns_keyboard():
                self._host.sendRawInput("\x0c")
                self._kick_caret()
            elif self._host and hasattr(self._host, "clear_terminal"):
                self._host.clear_terminal(preserve_prompt=not self._input_locked())
            event.accept()
            return
        if ctrl and key in (Qt.Key_Equal, Qt.Key_Plus):
            self._host.adjustFontSize(1)
            event.accept()
            return
        if ctrl and key == Qt.Key_Minus:
            self._host.adjustFontSize(-1)
            event.accept()
            return
        if ctrl and key == Qt.Key_0:
            self._host.resetFontSize()
            event.accept()
            return
        if ctrl and key == Qt.Key_V:
            if self._pty_owns_keyboard():
                self._paste_raw_to_process()
            elif not self._input_locked():
                self._paste_at_cursor()
            event.accept()
            return
        if key == Qt.Key_Insert and (mods & Qt.ShiftModifier):
            if self._pty_owns_keyboard():
                self._paste_raw_to_process()
            elif not self._input_locked():
                self._paste_at_cursor()
            event.accept()
            return

        if self._input_locked():
            if self._pty_owns_keyboard():
                raw = self._raw_sequence(event, self._app_cursor_keys())
                if raw:
                    self._host.sendRawInput(raw)
                    self._kick_caret()
            event.accept()
            return

        if self._complete_active:
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self.completeAcceptRequested.emit()
                event.accept()
                return
            if key == Qt.Key_Up:
                self.completeCycleRequested.emit(-1)
                event.accept()
                return
            if key == Qt.Key_Down:
                self.completeCycleRequested.emit(1)
                event.accept()
                return
            if key == Qt.Key_Tab:
                direction = -1 if bool(mods & Qt.ShiftModifier) else 1
                self.completeCycleRequested.emit(direction)
                event.accept()
                return
            if key == Qt.Key_Escape:
                self.completeDismissRequested.emit()
                event.accept()
                return

        if key in (Qt.Key_Return, Qt.Key_Enter):
            if self._correction_hint_visible:
                self.correctionDismissRequested.emit()
            self._host.setInputText(self._draft)
            self._host.submitInput(self._draft)
            self._draft = ""
            self._cursor_pos = 0
            self._set_preedit("")
            self.draftChanged.emit()
            if not self._stick:
                self._stick = True
                self.stickToBottomChanged.emit()
                self._stick_scroll()
            self.update()
            event.accept()
            return

        if key == Qt.Key_Up:
            self._host.setInputText(self._draft)
            self._host.historyPrevious(self._draft)
            # 历史会替换实时提示符，而用户可能正在看更早的输出。回到底部实时行，
            # 新前缀和命令才能马上看见。
            self.scrollToEnd()
            event.accept()
            return

        if key == Qt.Key_Down:
            self._host.historyNext()
            self.scrollToEnd()
            event.accept()
            return

        if key == Qt.Key_Backspace:
            if self._delete_draft_selection():
                event.accept()
                return
            if self._cursor_pos > 0:
                self._draft = (
                    self._draft[: self._cursor_pos - 1] + self._draft[self._cursor_pos :]
                )
                self._cursor_pos -= 1
                self.draftChanged.emit()
                self._kick_caret()
            event.accept()
            return

        if key == Qt.Key_Delete:
            if self._delete_draft_selection():
                event.accept()
                return
            if self._cursor_pos < len(self._draft):
                self._draft = (
                    self._draft[: self._cursor_pos] + self._draft[self._cursor_pos + 1 :]
                )
                self.draftChanged.emit()
                self.update()
            event.accept()
            return

        if key == Qt.Key_Escape:
            if self._correction_hint_visible:
                self.correctionDismissRequested.emit()
                event.accept()
                return
            if self._has_selection():
                self._clear_selection()
                event.accept()
                return

        if key == Qt.Key_Left:
            self._cursor_pos = max(0, self._cursor_pos - 1)
            self._kick_caret()
            event.accept()
            return

        if key == Qt.Key_Right:
            self._cursor_pos = min(len(self._draft), self._cursor_pos + 1)
            self._kick_caret()
            event.accept()
            return

        if key == Qt.Key_Home:
            self._cursor_pos = 0
            self._kick_caret()
            event.accept()
            return

        if key == Qt.Key_End:
            self._cursor_pos = len(self._draft)
            self._kick_caret()
            event.accept()
            return

        if key == Qt.Key_PageUp:
            self._scroll_by_pages(-1)
            event.accept()
            return

        if key == Qt.Key_PageDown:
            self._scroll_by_pages(1)
            event.accept()
            return

        if key == Qt.Key_Tab:
            if not ctrl and (self._draft or "").strip() and self._has_live_prompt():
                self.completeRequested.emit()
            event.accept()
            return

        if text and text >= " " and not ctrl:
            self._insert_text(text)
            event.accept()
            return

        event.accept()

    def _insert_text(self, text: str) -> None:
        if not text:
            return
        self._delete_draft_selection(keep_caret=True)
        self._draft = (
            self._draft[: self._cursor_pos] + text + self._draft[self._cursor_pos :]
        )
        self._cursor_pos += len(text)
        self.draftChanged.emit()
        if self._stick:
            self._stick_scroll()
        self._kick_caret()

    def _draft_selection_span(self) -> tuple[int, int] | None:
        if self._input_locked():
            return None
        live = self._live_prompt_index()
        if live < 0:
            return None
        span = self._selection_on_line(live, len(self._prompt_text()) + len(self._draft))
        if span is None:
            return None
        prompt_len = len(self._prompt_text())
        start = max(0, span[0] - prompt_len)
        end = max(start, span[1] - prompt_len)
        start = min(len(self._draft), start)
        end = min(len(self._draft), end)
        if end <= start:
            return None
        return start, end

    def _delete_draft_selection(self, *, keep_caret: bool = False) -> bool:
        span = self._draft_selection_span()
        if span is None:
            return False
        start, end = span
        self._draft = self._draft[:start] + self._draft[end:]
        self._cursor_pos = start
        self._clear_selection()
        self.draftChanged.emit()
        if not keep_caret:
            self._kick_caret()
        return True

    def _scroll_by_pages(self, direction: int) -> None:
        step = max(1, self._rows - 1) * (1 if direction > 0 else -1)
        total = self._virtual_line_count()
        max_first = max(0, total - self._rows)
        new_first = max(0, min(max_first, self._first_line + step))
        at_bottom = new_first >= max_first
        if at_bottom != self._stick:
            self._stick = at_bottom
            self.stickToBottomChanged.emit()
        if new_first != self._first_line:
            self._first_line = new_first
            self.firstLineChanged.emit()
        self.update()

    def _paste_raw_to_process(self) -> None:
        if not self._host:
            return
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return
        raw = clipboard.text() or ""
        if not raw:
            return
        self._host.sendRawInput(raw.replace("\r\n", "\n").replace("\n", "\r"))

    def _paste_at_cursor(self) -> None:
        if self._input_locked() or not self._host:
            return
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return
        raw = clipboard.text() or ""
        normalized = raw.replace("\r\n", "\n").replace("\r", "\n")
        if not normalized:
            return
        try:
            commands = self._host._commands_from_pasted_text(normalized)
        except Exception:
            commands = None
        if commands:
            self._host.pasteInput(normalized)
            return
        if "\n" in normalized:
            self._host.pasteInput(normalized)
            return
        self._insert_text(normalized)
        try:
            self._host.setInputText(self._draft)
        except Exception:
            pass

    def _app_cursor_keys(self) -> bool:
        buf = self._buffer()
        return bool(buf is not None and getattr(buf, "app_cursor_keys", False))

    @staticmethod
    def _raw_sequence(event, app_cursor_keys: bool = False) -> str:
        key = event.key()
        mods = _modifier_bits(event.modifiers())
        ctrl = _modifier_bits(Qt.ControlModifier)
        alt = _modifier_bits(Qt.AltModifier)
        meta = _modifier_bits(Qt.MetaModifier)
        if mods & (ctrl | alt | meta):
            if mods & ctrl and not (mods & (alt | meta)):
                if Qt.Key_A <= key <= Qt.Key_Z:
                    return chr(key - Qt.Key_A + 1)
            return ""
        if app_cursor_keys:
            app_map = {
                Qt.Key_Up: "\x1bOA",
                Qt.Key_Down: "\x1bOB",
                Qt.Key_Right: "\x1bOC",
                Qt.Key_Left: "\x1bOD",
                Qt.Key_Home: "\x1bOH",
                Qt.Key_End: "\x1bOF",
            }
            if key in app_map:
                return app_map[key]
        mapping = {
            Qt.Key_Return: "\r",
            Qt.Key_Enter: "\r",
            Qt.Key_Backspace: "\x7f",
            Qt.Key_Tab: "\t",
            Qt.Key_Escape: "\x1b",
            Qt.Key_Up: "\x1b[A",
            Qt.Key_Down: "\x1b[B",
            Qt.Key_Right: "\x1b[C",
            Qt.Key_Left: "\x1b[D",
            Qt.Key_Home: "\x1b[H",
            Qt.Key_End: "\x1b[F",
            Qt.Key_Insert: "\x1b[2~",
            Qt.Key_Delete: "\x1b[3~",
            Qt.Key_PageUp: "\x1b[5~",
            Qt.Key_PageDown: "\x1b[6~",
        }
        if key in mapping:
            return mapping[key]
        text = event.text() or ""
        if text and text >= " ":
            return text
        return ""

    def _on_caret_blink(self) -> None:
        if not self._want_caret():
            self._caret_on = False
            self._caret_timer.stop()
            self.update()
            return
        self._caret_on = not self._caret_on
        self.update()

    def _on_active_focus_changed(self) -> None:
        self._sync_caret_timer()

    def _kick_caret(self) -> None:
        """输入或获得焦点后立刻显示光标（看起来还活着）。"""
        self._caret_on = True
        if self._want_caret():
            self._caret_timer.start()  # 重新开始闪烁相位
        self.update()

    def _sync_caret_timer(self) -> None:
        if self._want_caret():
            self._caret_on = True
            if not self._caret_timer.isActive():
                self._caret_timer.start()
            self.update()
        else:
            if self._caret_timer.isActive():
                self._caret_timer.stop()
            self._caret_on = False
            self.update()

    def inputMethodQuery(self, query):  # noqa: N802
        """对外声明可编辑，系统输入法（中文等）才能挂上来。"""
        if query == Qt.InputMethodQuery.ImEnabled:
            return bool(self.hasActiveFocus())
        if query == Qt.InputMethodQuery.ImCursorRectangle:
            font = self._font()
            metrics = QFontMetrics(font)
            line_h = float(max(1, metrics.lineSpacing()))
            wrap_rows = self._ensure_wrap_rows()
            visual = 0
            caret_x = self._pad_x
            if self._has_live_prompt():
                prompt = self._prompt_text()
                draft = self._draft
                live = prompt + draft
                caret_abs = len(prompt) + min(self._cursor_pos, len(draft))
                if self._preedit:
                    caret_abs = len(prompt) + len(draft)
                cols = self._wrap_width_cols()
                rel = caret_abs
                for i, (kind, _src, start, end) in enumerate(wrap_rows):
                    if kind != "l":
                        continue
                    if start <= caret_abs < end or (caret_abs == end and end == len(live)):
                        visual = i
                        rel = caret_abs - start
                        break
                else:
                    if wrap_rows:
                        visual = len(wrap_rows) - 1
                        rel = caret_abs % max(1, cols)
                piece_start = max(0, caret_abs - rel)
                caret_x = self._pad_x + self._advance(metrics, live[piece_start:caret_abs])
            else:
                caret = self._process_caret_pos()
                if caret is not None:
                    src, col = caret
                    hist = self._history_lines()
                    text = hist[src].plain() if 0 <= src < len(hist) else ""
                    for i, (kind, row_src, start, end) in enumerate(wrap_rows):
                        row_start_cell = text_cell_width(text[:start])
                        row_end_cell = row_start_cell + text_cell_width(text[start:end])
                        if kind == "h" and row_src == src and row_start_cell <= col <= row_end_cell:
                            visual = i
                            caret_idx = self._index_for_logical_col(text, col)
                            caret_idx = max(start, min(end, caret_idx))
                            caret_x = self._pad_x + self._advance(metrics, text[start:caret_idx])
                            break
            rows = max(1, self._rows)
            first = self._first_line
            row = visual - first if wrap_rows else rows - 1
            row = max(0, min(rows - 1, row))
            y = self._pad_y + row * line_h
            return QRectF(caret_x, y, max(1.0, self._char_w), line_h)
        if query == Qt.InputMethodQuery.ImCursorPosition:
            return int(self._cursor_pos)
        if query == Qt.InputMethodQuery.ImSurroundingText:
            return str(self._draft)
        if query == Qt.InputMethodQuery.ImCurrentSelection:
            return ""
        if query == Qt.InputMethodQuery.ImAnchorPosition:
            return int(self._cursor_pos)
        if query == Qt.InputMethodQuery.ImHints:
            return Qt.InputMethodHint.ImhNoAutoUppercase | Qt.InputMethodHint.ImhNoPredictiveText
        return super().inputMethodQuery(query)

    def inputMethodEvent(self, event) -> None:  # noqa: N802
        if self._input_locked():
            commit = event.commitString() or ""
            if commit and self._host and self._pty_owns_keyboard():
                self._host.sendRawInput(commit)
                self._kick_caret()
            event.accept()
            return
        commit = event.commitString() or ""
        preedit = event.preeditString() or ""
        if commit:
            # replacementStart 相对光标（Qt 文档）。
            try:
                start = int(event.replacementStart())
                length = int(event.replacementLength())
            except Exception:
                start, length = 0, 0
            if length > 0:
                abs_start = max(0, self._cursor_pos + start)
                abs_end = min(len(self._draft), abs_start + length)
                self._draft = self._draft[:abs_start] + self._draft[abs_end:]
                self._cursor_pos = abs_start
            self._insert_text(commit)
            self._set_preedit("")
            self._kick_caret()
        else:
            if preedit != self._preedit:
                self._set_preedit(preedit)
                self._kick_caret()
        event.accept()

    @Slot(result="QVariant")
    def caretAnchor(self):
        """条目坐标系里的光标矩形——Tab 补全弹层的锚点。"""
        rect = self.inputMethodQuery(Qt.InputMethodQuery.ImCursorRectangle)
        if isinstance(rect, QRectF):
            return {
                "x": float(rect.x()),
                "y": float(rect.y()),
                "width": float(max(1.0, rect.width())),
                "height": float(max(1.0, rect.height())),
            }
        if isinstance(rect, QRect):
            return {
                "x": float(rect.x()),
                "y": float(rect.y()),
                "width": float(max(1, rect.width())),
                "height": float(max(1, rect.height())),
            }
        return {"x": float(self._pad_x), "y": float(self._pad_y), "width": 1.0, "height": 18.0}

    @Slot()
    def focusTerminal(self) -> None:  # noqa: N802
        self.forceActiveFocus()
        self._kick_caret()

    @Slot()
    def scrollToEnd(self) -> None:  # noqa: N802
        if not self._stick:
            self._stick = True
            self.stickToBottomChanged.emit()
        self._stick_scroll()
        self.update()

    @Slot("QVariant")
    def insertDroppedPaths(self, urls) -> None:  # noqa: N802
        if self._input_locked() or not self._host:
            return
        paths: list[str] = []
        helper = getattr(self._host, "_shell_path_text", None)
        for value in self._coerce_drop_values(urls):
            path = self._normalize_dropped_path(value)
            if not path:
                continue
            paths.append(helper(path) if callable(helper) else path)
        if not paths:
            return
        text = " ".join(paths)
        if self._draft and self._cursor_pos > 0 and not self._draft[self._cursor_pos - 1].isspace():
            text = " " + text
        if self._cursor_pos < len(self._draft) and not self._draft[self._cursor_pos].isspace():
            text = text + " "
        self._insert_text(text)
        try:
            self._host.setInputText(self._draft)
        except Exception:
            pass

    @classmethod
    def _coerce_drop_values(cls, urls) -> list:
        if urls is None:
            return []
        if isinstance(urls, QUrl):
            return [urls]
        if isinstance(urls, str):
            return [urls] if urls.strip() else []
        if isinstance(urls, QJSValue):
            if urls.isUndefined() or urls.isNull():
                return []
            variant = urls.toVariant()
            if variant is not None and not isinstance(variant, QJSValue):
                coerced = cls._coerce_drop_values(variant)
                if coerced:
                    return coerced
            if urls.isArray():
                length = int(urls.property("length").toInt())
                return [urls.property(i) for i in range(length)]
            if urls.isString():
                text = str(urls.toString() or "").strip()
                return [text] if text else []
            text = str(urls.toString() or "").strip()
            return [text] if text else []
        if isinstance(urls, (list, tuple)):
            values: list = []
            for item in urls:
                values.extend(cls._coerce_drop_values(item))
            return values
        try:
            return [item for item in list(urls)]
        except TypeError:
            text = str(urls).strip()
            return [text] if text else []

    @staticmethod
    def _normalize_dropped_path(value) -> str:
        if isinstance(value, QUrl):
            local = value.toLocalFile()
            path = local or value.toString()
        else:
            if isinstance(value, QJSValue):
                variant = value.toVariant()
                if isinstance(variant, QUrl) or (
                    variant is not None and not isinstance(variant, QJSValue)
                    and str(variant) not in {"", "undefined", "null"}
                ):
                    return TerminalPaintItem._normalize_dropped_path(variant)
                value = value.toString()
            path = str(value or "").strip().strip('"')
            if not path:
                return ""
            if path.lower().startswith("file:"):
                local = QUrl(path).toLocalFile()
                path = local or path
        path = str(path or "").strip().strip('"')
        if not path:
            return ""
        if path.lower().startswith("file:"):
            if path.startswith("file:///"):
                path = path[8:]
            elif path.startswith("file://"):
                path = path[7:]
            if "%" in path:
                try:
                    from urllib.parse import unquote

                    path = unquote(path)
                except Exception:
                    pass
        if len(path) >= 2 and path[1] == ":":
            path = path.replace("/", "\\")
        return path

