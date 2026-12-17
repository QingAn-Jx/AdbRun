"""面向 QML 的 TerminalHost——行模型引擎，没有隐藏的 QTextDocument。"""

from __future__ import annotations

import time

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QFont, QFontInfo, QFontMetrics
from PySide6.QtWidgets import QApplication

from .engine import STREAM_MAX_CHARS_PER_FLUSH, TerminalEngine
from .line_model import TerminalLineModel
from .palette import DEFAULT_FONT_SIZE, HIGH_VOLUME_COMMAND_TOKENS, TERMINAL_FONT_CANDIDATES, TERMINAL_COLOR_SCHEMES

# 对齐 ConPTY 的 120 列下限。侧栏打开时画出的画布可能只有约 40–80 列；
# 把缓冲缩到这个宽度会把历史硬折行，之后收起侧栏也无法重排这些行。
MIN_BUFFER_COLUMNS = 120
STREAM_RATE_WINDOW_SECONDS = 1.0
STREAM_RATE_MIN_SAMPLE_SECONDS = 0.20
STREAM_HIGH_VOLUME_CHARS_PER_SECOND = 120_000
STREAM_HIGH_VOLUME_QUEUE_CHARS = 48 * 1024


def resolve_terminal_font_family() -> str:
    for name in TERMINAL_FONT_CANDIDATES:
        font = QFont(name)
        font.setStyleHint(QFont.Monospace)
        font.setFixedPitch(True)
        info = QFontInfo(font)
        resolved = str(info.family() or "").strip()
        if not resolved:
            continue
        if resolved.casefold() == name.casefold() or name.casefold() in resolved.casefold():
            return resolved
    return "Consolas"


class TerminalHost(QObject):
    """给 QML 用的原生行模型终端桥。"""

    displayHtmlChanged = Signal()
    displayHtmlFrozenChanged = Signal()
    displayHtmlLiveChanged = Signal()
    displayPlainTextChanged = Signal()
    lineModelChanged = Signal()
    inputLockedChanged = Signal()
    rawInputEnabledChanged = Signal()
    inputTextChanged = Signal()
    promptTextChanged = Signal()
    pendingPromptTextChanged = Signal()
    placeholderTextChanged = Signal()
    fontSizeChanged = Signal()
    fontPixelSizeChanged = Signal()
    fontFamilyChanged = Signal()
    promptColorChanged = Signal()
    foregroundColorChanged = Signal()
    backgroundColorChanged = Signal()
    selectionBackgroundColorChanged = Signal()
    selectionForegroundColorChanged = Signal()
    findSelectionChanged = Signal()
    focusRequested = Signal()
    draftDiscardRequested = Signal()
    commandSubmitted = Signal(str)
    commandsPasted = Signal(object)
    interruptRequested = Signal()
    rawInputRequested = Signal(str)
    terminalResponseRequested = Signal(str)
    terminalSizeChanged = Signal(int, int)
    layoutChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._model = TerminalLineModel(self)
        self._engine = TerminalEngine(self._model)
        # 画布直接画 ScreenBuffer；每次刷新都把每行克隆进 ListModel
        # 会占掉一大块流式延迟。
        self._engine.model_sync_enabled = False
        self._engine.on_content_changed = self._on_engine_content
        self._engine.on_terminal_response = self._on_terminal_response

        self._display_plain_text = ""
        self._input_text = ""
        self._prompt_text = ""
        self._pending_prompt_text = ""
        self._placeholder_text = ""
        self._input_locked = True
        self._raw_input_enabled = False
        self._font_size = DEFAULT_FONT_SIZE
        self._font_pixel_size = 15
        self._font_family = resolve_terminal_font_family()
        self._prompt_color = self._engine.prompt_color
        self._foreground_color = self._engine.foreground_color
        self._background_color = self._engine.background_color
        palette = TERMINAL_COLOR_SCHEMES.get(self._engine.scheme_name, TERMINAL_COLOR_SCHEMES["workbench"])
        self._selection_background = palette.get("selection_background", "#0d9488")
        self._selection_foreground = palette.get("selection_foreground", "#061311")
        # 独立宿主默认可见，除非工作台显式隐藏。
        # AppController 每次切页都会更新这个标志。
        self._visible = True
        self._display_dirty_while_hidden = False
        self._last_viewport = (0, 0)
        self._last_prompt_text = ""
        self._pending_prompt_commit_waiting = False
        self._pending_buffer_cols: int | None = None
        self._command_high_volume = False
        self._adaptive_high_volume = False
        self._stream_rate_started_at = time.monotonic()
        self._stream_rate_chars = 0

        self._stream_flush_timer = QTimer(self)
        self._stream_flush_timer.setSingleShot(True)
        self._stream_flush_timer.setInterval(self._engine.flush_interval_ms())
        self._stream_flush_timer.timeout.connect(self._on_stream_flush_timeout)
        self._reflow_timer = QTimer(self)
        self._reflow_timer.setSingleShot(True)
        self._reflow_timer.setInterval(120)
        self._reflow_timer.timeout.connect(self._apply_pending_buffer_size)

        self._sync_font_pixel_size()

    def ensure_terminal(self) -> "TerminalHost":
        return self

    def add_history_entry(self, command: str) -> None:
        self._engine.add_history_entry(command)

    def _shell_path_text(self, path: str) -> str:
        value = str(path or "").strip()
        if not value:
            return ""
        if any(ch.isspace() for ch in value):
            return f'"{value}"'
        return value

    @property
    def terminal(self) -> "TerminalHost":
        return self

    @Property(QObject, notify=lineModelChanged)
    def lineModel(self) -> TerminalLineModel:  # noqa: N802
        return self._model

    @Property(str, notify=displayHtmlChanged)
    def displayHtml(self) -> str:  # noqa: N802
        return ""

    @Property(str, notify=displayHtmlFrozenChanged)
    def displayHtmlFrozen(self) -> str:  # noqa: N802
        return ""

    @Property(str, notify=displayHtmlLiveChanged)
    def displayHtmlLive(self) -> str:  # noqa: N802
        return ""

    @Property(str, notify=displayPlainTextChanged)
    def displayPlainText(self) -> str:  # noqa: N802
        return self._display_plain_text

    @Property(bool, notify=inputLockedChanged)
    def inputLocked(self) -> bool:  # noqa: N802
        return self._input_locked

    @Property(bool, notify=rawInputEnabledChanged)
    def rawInputEnabled(self) -> bool:  # noqa: N802
        return self._raw_input_enabled

    @Property(str, notify=inputTextChanged)
    def inputText(self) -> str:  # noqa: N802
        return self._input_text

    @Property(str, notify=promptTextChanged)
    def promptText(self) -> str:  # noqa: N802
        return self._prompt_text

    @Property(str, notify=pendingPromptTextChanged)
    def pendingPromptText(self) -> str:  # noqa: N802
        return self._pending_prompt_text

    @Property(str, notify=placeholderTextChanged)
    def placeholderText(self) -> str:  # noqa: N802
        return self._placeholder_text

    @Property(int, notify=fontSizeChanged)
    def fontSize(self) -> int:  # noqa: N802
        return self._font_size

    @Property(int, notify=fontPixelSizeChanged)
    def fontPixelSize(self) -> int:  # noqa: N802
        return self._font_pixel_size

    @Property(str, notify=fontFamilyChanged)
    def fontFamily(self) -> str:  # noqa: N802
        return self._font_family

    @Property(str, notify=promptColorChanged)
    def promptColor(self) -> str:  # noqa: N802
        return self._prompt_color

    @Property(str, notify=foregroundColorChanged)
    def foregroundColor(self) -> str:  # noqa: N802
        return self._foreground_color

    @Property(str, notify=backgroundColorChanged)
    def backgroundColor(self) -> str:  # noqa: N802
        return self._background_color

    @Property(str, notify=selectionBackgroundColorChanged)
    def selectionBackgroundColor(self) -> str:  # noqa: N802
        return self._selection_background

    @Property(str, notify=selectionForegroundColorChanged)
    def selectionForegroundColor(self) -> str:  # noqa: N802
        return self._selection_foreground

    @Slot(str)
    def setInputText(self, text: str) -> None:  # noqa: N802
        normalized = str(text or "")
        if normalized == self._input_text:
            return
        self._input_text = normalized
        self.inputTextChanged.emit()

    def discard_input_draft(self) -> None:
        """注入侧栏指令前，丢掉可见的可编辑提示文本。"""
        changed = bool(self._input_text)
        self._input_text = ""
        self.draftDiscardRequested.emit()
        if changed:
            self.inputTextChanged.emit()

    @Slot(str)
    def submitInput(self, text: str = "") -> None:  # noqa: N802
        if self._input_locked or not (self._prompt_text or "").strip():
            return
        command = self._input_text if text == "" else str(text)
        if self._input_text:
            self._input_text = ""
            self.inputTextChanged.emit()

        prompt = self._prompt_text or self._last_prompt_text
        if not command.strip():
            # 空的 CMD 行在进程侧没有效果。在本地提交，
            # 按键连发就不用等 ConPTY 提示符往返。
            self._flush_pending_stream(force_all=True)
            self._commit_pending_prompt_text(publish=True)
            self._engine.echo_command_line(prompt, command)
            return

        self.lock_input()
        self._maybe_set_high_volume(command)
        self.commandSubmitted.emit(command)

        self._flush_pending_stream(force_all=True)
        self._commit_pending_prompt_text(publish=True)
        # 绘制前先丢掉外壳提示，覆盖层和缓冲行才不会叠在一起。
        if self._prompt_text:
            self._prompt_text = ""
            self.promptTextChanged.emit()
        self._engine.echo_command_line(prompt, command)

    def echo_injected_command(self, command: str) -> None:
        """把侧栏 / 循环 / 定时注入画到可见前缀上。

        循环等待时外壳提示仍留在屏幕上。只有触发时才写入
        指令（并把前缀提交进缓冲）。
        """
        prompt = self._prompt_text or self._last_prompt_text
        self.lock_input()
        self._maybe_set_high_volume(command)
        self._flush_pending_stream(force_all=True)
        self._commit_pending_prompt_text(publish=True)
        if self._prompt_text:
            self._prompt_text = ""
            self.promptTextChanged.emit()
        self._engine.echo_command_line(prompt, str(command or ""))

    def echo_replayed_command(self, command: str) -> None:
        """CMD 回放上键历史时，本地补画命令行。

        ConPTY 的回显带绝对光标定位；用户敲键时宿主已经画过自己的行，
        直接渲染会落到错误的行/列。这里按宿主自己的光标位置补画，
        行数也和 CMD 屏幕保持一致。
        """
        text = str(command or "")
        if not text:
            return
        self._flush_pending_stream(force_all=True)
        self._commit_pending_prompt_text(publish=True)
        self._engine.echo_command_line(self._last_prompt_text, text)

    @Slot()
    def interrupt(self) -> None:
        self._flush_pending_stream(force_all=True)
        self.interruptRequested.emit()

    @Slot(str)
    def sendRawInput(self, text: str) -> None:  # noqa: N802
        if text and self._raw_input_enabled:
            self.rawInputRequested.emit(str(text))

    @Slot(bool)
    def setRawInputEnabled(self, enabled: bool) -> None:  # noqa: N802
        value = bool(enabled)
        if value == self._raw_input_enabled:
            return
        self._raw_input_enabled = value
        self.rawInputEnabledChanged.emit()

    @Slot(str)
    def pasteInput(self, text: str) -> None:  # noqa: N802
        if self._input_locked:
            return
        normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
        commands = self._commands_from_pasted_text(normalized)
        if commands:
            self.commandsPasted.emit(commands)
            return
        self.setInputText(self._input_text + normalized)

    @Slot()
    def pasteFromClipboard(self) -> None:  # noqa: N802
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            self.pasteInput(clipboard.text())

    @Slot("QVariant")
    def insertDroppedPaths(self, urls) -> None:  # noqa: N802
        if self._input_locked:
            return
        from .paint_item import TerminalPaintItem

        values = TerminalPaintItem._coerce_drop_values(urls)
        paths: list[str] = []
        for value in values:
            path = TerminalPaintItem._normalize_dropped_path(value)
            if path:
                paths.append(self._shell_path_text(path))
        if paths:
            joined = " ".join(paths)
            current = self._input_text
            if current and not current.endswith(" "):
                joined = f" {joined}"
            self.setInputText(current + joined)

    @Slot(str)
    def historyPrevious(self, draft: str = "") -> None:  # noqa: N802
        value = self._engine.history_previous(str(draft or self._input_text))
        if value is not None:
            self.setInputText(value)

    @Slot()
    def historyNext(self) -> None:  # noqa: N802
        value = self._engine.history_next()
        if value is not None:
            self.setInputText(value)

    @Slot(int, int)
    def setViewport(self, width: int, height: int) -> None:  # noqa: N802
        font = QFont(self._font_family)
        font.setStyleHint(QFont.Monospace)
        font.setFixedPitch(True)
        font.setKerning(False)
        font.setHintingPreference(QFont.PreferVerticalHinting)
        font.setPixelSize(self._font_pixel_size)
        try:
            font.setFeature(QFont.Tag("liga"), 0)
            font.setFeature(QFont.Tag("calt"), 0)
        except Exception:
            pass
        metrics = QFontMetrics(font)
        char_width = max(1, metrics.horizontalAdvance("M"))
        line_height = max(1, metrics.lineSpacing())
        columns = max(20, int(width) // char_width)
        rows = max(5, int(height) // line_height)
        size = (columns, rows)
        if size == self._last_viewport:
            return
        self._last_viewport = size
        current_cols = int(getattr(self._engine.parser, "cols", 0) or 0)
        current_rows = int(getattr(self._engine.parser, "rows", 0) or 0)
        # 绝不要缩小缓冲：窄画布只影响绘制折行。
        # 变宽时把先前的列折行拼回去，收起侧栏才能重排。
        buffer_cols = max(MIN_BUFFER_COLUMNS, current_cols, columns)
        if rows != current_rows:
            self._engine.set_size(max(current_cols, MIN_BUFFER_COLUMNS), rows)
        if buffer_cols != int(getattr(self._engine.parser, "cols", 0) or 0):
            self._pending_buffer_cols = buffer_cols
            self._reflow_timer.start()
        self.terminalSizeChanged.emit(columns, rows)

    def terminal_size(self) -> tuple[int, int]:
        if self._last_viewport != (0, 0):
            return self._last_viewport
        return 80, 24

    @Slot(int)
    def adjustFontSize(self, step: int) -> None:  # noqa: N802
        self._font_size = self._engine.adjust_font_size(int(step))
        self._sync_font_pixel_size()
        self.fontSizeChanged.emit()

    @Slot()
    def resetFontSize(self) -> None:  # noqa: N802
        self._font_size = self._engine.reset_font_size()
        self._sync_font_pixel_size()
        self.fontSizeChanged.emit()

    @Slot()
    def focusTerminal(self) -> None:  # noqa: N802
        self.focus_terminal()

    def focus_terminal(self) -> None:
        self.focusRequested.emit()

    def apply_scheme_for_dark(self, is_dark: bool) -> None:
        self.apply_scheme("workbench" if is_dark else "light")

    def apply_scheme(self, scheme_name: str) -> str:
        applied = self._engine.apply_scheme(scheme_name)
        self._sync_scheme_colors()
        return applied

    @Slot(str)
    def applyChromeWell(self, hex_color: str) -> None:  # noqa: N802
        self.apply_chrome_well(hex_color)

    def apply_chrome_well(self, hex_color: str) -> None:
        """把默认工作台画布钉在壳层炭黑上，不是海军蓝。"""
        color = str(hex_color or "").strip()
        if not color:
            return
        self._engine.set_chrome_well(color)
        self._sync_scheme_colors()

    def apply_highlighting_config(self, config: object | None) -> dict[str, object]:
        result = self._engine.apply_highlighting_config(config)
        self._emit_display_changed()
        return result

    def note_command_volume(self, command: str) -> None:
        lowered = str(command or "").casefold()
        self._command_high_volume = any(token in lowered for token in HIGH_VOLUME_COMMAND_TOKENS)
        self._adaptive_high_volume = False
        self._stream_rate_started_at = time.monotonic()
        self._stream_rate_chars = 0
        self._sync_high_volume_mode()

    def _maybe_set_high_volume(self, command: str) -> None:
        self.note_command_volume(command)

    def current_highlighting_config(self) -> dict[str, object]:
        return self._engine.current_highlighting_config()

    def current_scheme(self) -> str:
        return self._engine.scheme_name

    def available_schemes(self) -> list[tuple[str, str]]:
        return self._engine.available_schemes()

    def set_workspace_visible(self, visible: bool) -> None:
        value = bool(visible)
        if value == self._visible:
            return
        self._visible = value
        if value:
            self._display_dirty_while_hidden = False
            self.displayPlainTextChanged.emit()

    def notify_layout_changed(self) -> None:
        self.layoutChanged.emit()
        if self._pending_buffer_cols is not None:
            self._reflow_timer.start()

    def _apply_pending_buffer_size(self) -> None:
        cols = self._pending_buffer_cols
        self._pending_buffer_cols = None
        if cols is None:
            return
        current_cols = int(getattr(self._engine.parser, "cols", 0) or 0)
        current_rows = int(getattr(self._engine.parser, "rows", 24) or 24)
        if cols != current_cols:
            self._engine.set_size(cols, current_rows)

    def detach(self) -> None:
        self.set_workspace_visible(False)

    def shutdown(self) -> None:
        self._stream_flush_timer.stop()
        self._reflow_timer.stop()
        self._pending_buffer_cols = None
        self._engine.discard_pending()

    def clear_terminal(self, *, preserve_prompt: bool = True) -> None:
        prompt = (self._prompt_text or self._last_prompt_text) if preserve_prompt else ""
        input_text = self._input_text if preserve_prompt else ""
        was_locked = self._input_locked
        self._engine.clear()
        self._input_text = input_text
        self._prompt_text = prompt
        self._pending_prompt_text = ""
        self._pending_prompt_commit_waiting = False
        self._placeholder_text = ""
        self._set_input_locked(was_locked if preserve_prompt else True)
        self.inputTextChanged.emit()
        self.promptTextChanged.emit()
        self.pendingPromptTextChanged.emit()
        self.placeholderTextChanged.emit()
        self._on_engine_content(plain_dirty=True)
        if preserve_prompt and not was_locked and prompt:
            QTimer.singleShot(0, self.focus_terminal)

    def lock_input(self) -> None:
        self._set_input_locked(True)
        QTimer.singleShot(0, self.focus_terminal)

    def _on_terminal_response(self, text: str) -> None:
        # 只在程序占着键盘时回答 DA/DSR。把应答回显进
        # 未锁定的 CMD 提示符会打出乱字符。
        if text and self._input_locked:
            self.terminalResponseRequested.emit(str(text))

    def set_prompt_ready(self) -> None:
        self.setRawInputEnabled(False)
        if not self._prompt_text and self._last_prompt_text:
            self._prompt_text = self._last_prompt_text
            self.promptTextChanged.emit()
        self._set_input_locked(False)
        QTimer.singleShot(0, self.focus_terminal)

    def show_transient_placeholder(self, text: str) -> None:
        value = str(text or "")
        if value != self._placeholder_text:
            self._placeholder_text = value
            self.placeholderTextChanged.emit()

    def restore_default_placeholder(self) -> None:
        self.show_transient_placeholder("")

    def append_text(self, text: str) -> None:
        if text:
            self._queue_stream_text(str(text))

    def show_prompt(self, prompt_text: str) -> None:
        self.setRawInputEnabled(False)
        self._flush_pending_stream(force_all=True)
        self._commit_pending_prompt_text(publish=True)
        self._engine.reset_output_style()
        self._engine.trim_trailing_blank_lines(max_blanks=1)
        if self._engine.needs_prompt_leading_newline():
            self._engine.write_newline()
        value = str(prompt_text or "")
        if value:
            self._last_prompt_text = value
        if value != self._prompt_text:
            self._prompt_text = value
            self.promptTextChanged.emit()
        if self._input_text:
            self._input_text = ""
            self.inputTextChanged.emit()
        if value and self._placeholder_text:
            self._placeholder_text = ""
            self.placeholderTextChanged.emit()
        # 空提示是连接中状态：画布保持锁定。
        # 真正的提示会解锁；循环等待随后立刻再锁上。
        self._set_input_locked(not bool(value))
        self._on_engine_content(plain_dirty=True)

    def set_find_query(self, query: str) -> tuple[int, int]:
        self._flush_pending_stream(force_all=True)
        self._commit_pending_prompt_text(publish=True)
        result = self._engine.set_find_query(str(query or ""))
        self.findSelectionChanged.emit()
        return result

    def find_next_match(self) -> tuple[int, int]:
        self._flush_pending_stream(force_all=True)
        result = self._engine.find_next()
        self.findSelectionChanged.emit()
        return result

    def find_previous_match(self) -> tuple[int, int]:
        self._flush_pending_stream(force_all=True)
        result = self._engine.find_previous()
        self.findSelectionChanged.emit()
        return result

    def clear_find_query(self) -> None:
        self._engine.clear_find()
        self.findSelectionChanged.emit()

    @Slot(result="QVariant")
    def findSelection(self) -> dict:  # noqa: N802
        return self._engine.current_find_selection()

    def _sync_scheme_colors(self) -> None:
        self._prompt_color = self._engine.prompt_color
        self._foreground_color = self._engine.foreground_color
        self._background_color = self._engine.background_color
        palette = TERMINAL_COLOR_SCHEMES.get(self._engine.scheme_name, TERMINAL_COLOR_SCHEMES["workbench"])
        self._selection_background = str(palette.get("selection_background", "#0d9488"))
        self._selection_foreground = str(palette.get("selection_foreground", "#061311"))
        # 始终通知：画布可能在第一次应用之后才挂上，
        # 即使十六进制色没变也需要重绘。
        self.promptColorChanged.emit()
        self.foregroundColorChanged.emit()
        self.backgroundColorChanged.emit()
        self.selectionBackgroundColorChanged.emit()
        self.selectionForegroundColorChanged.emit()

    def _sync_font_pixel_size(self) -> None:
        font = QFont(self._font_family)
        font.setStyleHint(QFont.Monospace)
        font.setFixedPitch(True)
        font.setPointSize(self._font_size)
        info = QFontInfo(font)
        px = max(9, int(info.pixelSize() or 0))
        if px <= 0:
            px = max(9, int(round(float(self._font_size) * 96.0 / 72.0)))
        if px != self._font_pixel_size:
            self._font_pixel_size = px
            self.fontPixelSizeChanged.emit()

    def _on_engine_content(self, *, plain_dirty: bool = True) -> None:
        if not plain_dirty:
            return
        # 廉价的非空标志，给占位符可见性和 QML 跟随滚动用。
        empty = (
            self._engine.buffer.line_count <= 1
            and not self._engine.buffer.current().plain()
        )
        next_plain = "" if empty else "\x01"
        self._display_plain_text = next_plain
        self._emit_display_changed()

    def _emit_display_changed(self) -> None:
        if not self._visible:
            self._display_dirty_while_hidden = True
            return
        self.displayPlainTextChanged.emit()

    def _publish_plain(self) -> None:
        # 只用在清空 / 提示 / 少见路径——整份快照可以。
        plain = self._engine.plain_text()
        if plain != self._display_plain_text:
            self._display_plain_text = plain
            self._emit_display_changed()

    def _set_input_locked(self, locked: bool) -> None:
        value = bool(locked)
        if value == self._input_locked:
            return
        self._input_locked = value
        self.inputLockedChanged.emit()

    def _queue_stream_text(self, text: str) -> None:
        if not text:
            return
        immediate = self._engine.queue_stream(text)
        self._record_stream_volume(len(text))
        if immediate:
            self._flush_pending_stream(force_all=False)
            return
        # 短指令等一个事件循环批次；持续输出会自己切到
        # 下面更慢的大流量节奏。
        if not self._stream_flush_timer.isActive():
            self._stream_flush_timer.start(self._engine.flush_interval_ms())

    def _record_stream_volume(self, char_count: int) -> None:
        now = time.monotonic()
        self._stream_rate_chars += max(0, int(char_count))
        elapsed = max(0.0, now - self._stream_rate_started_at)
        queue_pressure = self._engine.pending_size >= STREAM_HIGH_VOLUME_QUEUE_CHARS
        enough_sample = elapsed >= STREAM_RATE_MIN_SAMPLE_SECONDS
        high_rate = enough_sample and (
            self._stream_rate_chars / max(elapsed, 0.001)
            >= STREAM_HIGH_VOLUME_CHARS_PER_SECOND
        )
        if queue_pressure or high_rate:
            self._adaptive_high_volume = True
            self._sync_high_volume_mode()
        if elapsed >= STREAM_RATE_WINDOW_SECONDS:
            self._adaptive_high_volume = (
                self._stream_rate_chars / max(elapsed, 0.001)
                >= STREAM_HIGH_VOLUME_CHARS_PER_SECOND
            )
            self._stream_rate_started_at = now
            self._stream_rate_chars = 0
            self._sync_high_volume_mode()

    def _sync_high_volume_mode(self) -> None:
        enabled = self._command_high_volume or self._adaptive_high_volume
        if enabled == self._engine.high_volume:
            return
        self._engine.set_high_volume(enabled)
        if self._stream_flush_timer.isActive():
            self._stream_flush_timer.start(self._engine.flush_interval_ms())

    def _on_stream_flush_timeout(self) -> None:
        self._flush_pending_stream(force_all=False)

    def _flush_pending_stream(self, *, force_all: bool = False) -> None:
        self._stream_flush_timer.stop()
        wrote = self._engine.flush_stream(force_all=force_all)
        if wrote:
            if self._pending_prompt_commit_waiting and self._pending_prompt_text:
                self._pending_prompt_text = ""
                self._pending_prompt_commit_waiting = False
                self.pendingPromptTextChanged.emit()
        if self._engine.has_pending:
            next_interval = (
                0
                if force_all or self._engine.pending_size >= STREAM_MAX_CHARS_PER_FLUSH
                else self._engine.flush_interval_ms()
            )
            self._stream_flush_timer.start(next_interval)

    def _commit_pending_prompt_text(self, *, publish: bool = True) -> None:
        if not self._pending_prompt_text:
            return
        if self._pending_prompt_commit_waiting:
            if publish:
                self._pending_prompt_text = ""
                self._pending_prompt_commit_waiting = False
                self.pendingPromptTextChanged.emit()
            return
        pending = self._pending_prompt_text
        self._pending_prompt_text = ""
        self.pendingPromptTextChanged.emit()
        # 空回车的视觉行：写成提示符颜色的普通行。
        for line in pending.split("\n"):
            if self._engine.buffer.current().plain():
                self._engine.write_newline()
            if line:
                self._engine.write_prompt_text(line)
            else:
                self._engine.write_newline()
        self._publish_plain()

    @staticmethod
    def _commands_from_pasted_text(text: str) -> list[str] | None:
        lines = [ln.rstrip() for ln in text.split("\n")]
        while lines and not lines[-1].strip():
            lines.pop()
        if len(lines) <= 1:
            return None
        commands = [ln for ln in lines if ln.strip()]
        return commands if len(commands) > 1 else None
