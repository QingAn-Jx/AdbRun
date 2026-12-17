"""把终端行暴露给 QML ListView 的 QAbstractListModel。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, Qt, Slot

from .buffer import ScreenBuffer, TerminalLine, TextRun


class TerminalLineModel(QAbstractListModel):
    """一行终端对应一行模型，角色提供纯文本和带样式的片段。"""

    PlainRole = Qt.UserRole + 1
    SpansRole = Qt.UserRole + 2
    IsPromptRole = Qt.UserRole + 3
    IsUserInputRole = Qt.UserRole + 4
    HasAnsiRole = Qt.UserRole + 5
    FindHighlightRole = Qt.UserRole + 6

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._lines: list[TerminalLine] = []
        self._find_marks: dict[int, list[tuple[int, int, bool]]] = {}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._lines)

    def roleNames(self) -> dict[int, QByteArray]:  # noqa: N802
        return {
            self.PlainRole: QByteArray(b"plain"),
            self.SpansRole: QByteArray(b"spans"),
            self.IsPromptRole: QByteArray(b"isPrompt"),
            self.IsUserInputRole: QByteArray(b"isUserInput"),
            self.HasAnsiRole: QByteArray(b"hasAnsi"),
            self.FindHighlightRole: QByteArray(b"findMarks"),
        }

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:  # noqa: N802
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._lines):
            return None
        line = self._lines[row]
        if role in (self.PlainRole, Qt.DisplayRole):
            return line.plain()
        if role == self.SpansRole:
            return self._spans_for_line(line)
        if role == self.IsPromptRole:
            return bool(line.is_prompt)
        if role == self.IsUserInputRole:
            return bool(line.is_user_input)
        if role == self.HasAnsiRole:
            return bool(line.has_ansi)
        if role == self.FindHighlightRole:
            marks = self._find_marks.get(row, [])
            return [
                {"start": s, "length": ln, "current": cur}
                for s, ln, cur in marks
            ]
        return None

    @staticmethod
    def _spans_for_line(line: TerminalLine) -> list[dict[str, Any]]:
        spans: list[dict[str, Any]] = []
        for run in line.runs:
            if not run.text:
                continue
            spans.append(
                {
                    "text": run.text,
                    "fg": run.fg or "",
                    "bg": run.bg or "",
                    "bold": bool(run.bold),
                    "italic": bool(run.italic),
                    "underline": bool(run.underline),
                    "highlight": run.highlight or "",
                }
            )
        return spans

    def sync_from_buffer(
        self,
        buffer: ScreenBuffer,
        *,
        first_changed: int = 0,
        full: bool = False,
        removed_head: int = 0,
    ) -> None:
        if full or not self._lines:
            self.beginResetModel()
            self._lines = [self._clone_line(ln) for ln in buffer.lines]
            self._find_marks.clear()
            self.endResetModel()
            return

        if removed_head > 0:
            remove_count = min(removed_head, len(self._lines))
            if remove_count > 0:
                self.beginRemoveRows(QModelIndex(), 0, remove_count - 1)
                del self._lines[:remove_count]
                if self._find_marks:
                    new_marks: dict[int, list[tuple[int, int, bool]]] = {}
                    for idx, marks in self._find_marks.items():
                        new_idx = idx - remove_count
                        if new_idx >= 0:
                            new_marks[new_idx] = marks
                    self._find_marks = new_marks
                self.endRemoveRows()

        buf_count = buffer.line_count
        model_count = len(self._lines)

        # 快路径：纯追加 N 行新内容（常见的流式输出）。
        # 只更新原来的最后一行（它可能刚写完），然后插入。
        if buf_count >= model_count and first_changed >= max(0, model_count - 1):
            if model_count > 0:
                last_idx = model_count - 1
                # 只复制换行前正在写的那一行。
                self._lines[last_idx] = self._clone_line(buffer.lines[last_idx])
                idx = self.index(last_idx)
                self.dataChanged.emit(
                    idx,
                    idx,
                    [
                        self.PlainRole,
                        self.SpansRole,
                        self.IsPromptRole,
                        self.IsUserInputRole,
                        self.HasAnsiRole,
                    ],
                )
            if buf_count > model_count:
                first_new = model_count
                self.beginInsertRows(QModelIndex(), first_new, buf_count - 1)
                for i in range(first_new, buf_count):
                    self._lines.append(self._clone_line(buffer.lines[i]))
                self.endInsertRows()
            return

        if buf_count > model_count:
            first_new = model_count
            self.beginInsertRows(QModelIndex(), first_new, buf_count - 1)
            for i in range(first_new, buf_count):
                self._lines.append(self._clone_line(buffer.lines[i]))
            self.endInsertRows()

        change_from = max(0, min(first_changed, len(self._lines) - 1)) if self._lines else 0
        end = min(buf_count, len(self._lines))
        if end > 0 and change_from < end:
            # 缩小范围：回车覆盖时只动最后几行
            for i in range(change_from, end):
                self._lines[i] = self._clone_line(buffer.lines[i])
            top = self.index(change_from)
            bottom = self.index(end - 1)
            self.dataChanged.emit(
                top,
                bottom,
                [
                    self.PlainRole,
                    self.SpansRole,
                    self.IsPromptRole,
                    self.IsUserInputRole,
                    self.HasAnsiRole,
                ],
            )

        if buf_count < len(self._lines):
            last = len(self._lines) - 1
            self.beginRemoveRows(QModelIndex(), buf_count, last)
            del self._lines[buf_count:]
            self.endRemoveRows()

    def reset_empty(self) -> None:
        self.beginResetModel()
        self._lines = []
        self._find_marks.clear()
        self.endResetModel()

    def set_find_marks(
        self, marks: dict[int, list[tuple[int, int, bool]]]
    ) -> None:
        old_rows = set(self._find_marks.keys())
        new_rows = set(marks.keys())
        self._find_marks = marks
        for row in old_rows | new_rows:
            if 0 <= row < len(self._lines):
                idx = self.index(row)
                self.dataChanged.emit(idx, idx, [self.FindHighlightRole])

    def clear_find_marks(self) -> None:
        if not self._find_marks:
            return
        rows = list(self._find_marks.keys())
        self._find_marks.clear()
        for row in rows:
            if 0 <= row < len(self._lines):
                idx = self.index(row)
                self.dataChanged.emit(idx, idx, [self.FindHighlightRole])

    @Slot(result=int)
    def lineCount(self) -> int:  # noqa: N802
        return len(self._lines)

    def plain_text(self) -> str:
        if not self._lines:
            return ""
        return "\n".join(ln.plain() for ln in self._lines)

    @staticmethod
    def _clone_line(line: TerminalLine) -> TerminalLine:
        return TerminalLine(
            runs=[
                TextRun(
                    text=r.text,
                    fg=r.fg,
                    bg=r.bg,
                    bold=r.bold,
                    italic=r.italic,
                    underline=r.underline,
                    highlight=r.highlight,
                )
                for r in line.runs
            ],
            is_prompt=line.is_prompt,
            is_user_input=line.is_user_input,
            has_ansi=line.has_ansi,
        )
