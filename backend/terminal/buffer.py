"""按行组织的终端屏幕缓冲（文本段 + CR 覆盖）。"""

from __future__ import annotations

from dataclasses import dataclass, field

from .cell_width import index_at_cell, take_cells, text_cell_width
from .palette import MAX_LINES


@dataclass(slots=True)
class TextRun:
    text: str
    fg: str | None = None
    bg: str | None = None
    bold: bool = False
    italic: bool = False
    underline: bool = False
    highlight: str | None = None


@dataclass
class TerminalLine:
    runs: list[TextRun] = field(default_factory=list)
    is_prompt: bool = False
    is_user_input: bool = False
    has_ansi: bool = False
    soft_wrapped: bool = False
    _plain: str | None = field(default=None, repr=False, compare=False)

    def plain(self) -> str:
        value = self._plain
        if value is None:
            value = "".join(r.text for r in self.runs)
            self._plain = value
        return value

    def _invalidate_plain(self) -> None:
        self._plain = None

    def clear(self) -> None:
        self.runs.clear()
        self.is_prompt = False
        self.is_user_input = False
        self.has_ansi = False
        self.soft_wrapped = False
        self._plain = ""

    def append_run(self, run: TextRun) -> None:
        if not run.text:
            return
        if self.runs:
            last = self.runs[-1]
            if (
                last.fg == run.fg
                and last.bg == run.bg
                and last.bold == run.bold
                and last.italic == run.italic
                and last.underline == run.underline
                and last.highlight == run.highlight
            ):
                last.text += run.text
                if self._plain is not None:
                    self._plain += run.text
                return
        self.runs.append(
            TextRun(
                text=run.text,
                fg=run.fg,
                bg=run.bg,
                bold=run.bold,
                italic=run.italic,
                underline=run.underline,
                highlight=run.highlight,
            )
        )
        if self._plain is not None:
            self._plain += run.text

    def overwrite_from(self, col: int, run: TextRun) -> None:
        """从 col 起覆盖；写过的段后面的尾巴保留（CR 语义）。"""
        plain = self.plain()
        if col < 0:
            col = 0
        new_runs: list[TextRun] = []
        remaining = col
        for old in self.runs:
            if remaining <= 0:
                break
            take = index_at_cell(old.text, remaining)
            if take > 0:
                prefix = old.text[:take]
                new_runs.append(
                    TextRun(
                        text=prefix,
                        fg=old.fg,
                        bg=old.bg,
                        bold=old.bold,
                        italic=old.italic,
                        underline=old.underline,
                        highlight=old.highlight,
                    )
                )
                remaining -= text_cell_width(prefix)
            else:
                break
        if run.text:
            new_runs.append(
                TextRun(
                    text=run.text,
                    fg=run.fg,
                    bg=run.bg,
                    bold=run.bold,
                    italic=run.italic,
                    underline=run.underline,
                    highlight=run.highlight,
                )
            )
        # 保留覆盖区之后的字符（真正的终端 CR）。
        end_col = col + text_cell_width(run.text or "")
        plain_width = text_cell_width(plain)
        if end_col < plain_width:
            tail = plain[index_at_cell(plain, end_col):]
            if tail:
                # 尽量保留覆盖过这段尾巴的最后一个原始文本段的样式。
                style = self.runs[-1] if self.runs else run
                new_runs.append(
                    TextRun(
                        text=tail,
                        fg=style.fg,
                        bg=style.bg,
                        bold=style.bold,
                        italic=style.italic,
                        underline=style.underline,
                        highlight=style.highlight,
                    )
                )
        self.runs = [r for r in new_runs if r.text]
        self._invalidate_plain()

    def truncate_from(self, col: int) -> None:
        if col <= 0:
            self.runs = []
            self._plain = ""
            return
        plain = self.plain()
        if col >= text_cell_width(plain):
            return
        new_runs: list[TextRun] = []
        remaining = col
        for old in self.runs:
            if remaining <= 0:
                break
            take = index_at_cell(old.text, remaining)
            if take > 0:
                prefix = old.text[:take]
                new_runs.append(
                    TextRun(
                        text=prefix,
                        fg=old.fg,
                        bg=old.bg,
                        bold=old.bold,
                        italic=old.italic,
                        underline=old.underline,
                        highlight=old.highlight,
                    )
                )
                remaining -= text_cell_width(prefix)
            else:
                break
        self.runs = [r for r in new_runs if r.text]
        self._invalidate_plain()

    def erase_columns(self, start: int, end: int) -> None:
        """清空 [start, end)，并保留 end 之后的尾巴。"""
        plain = self.plain()
        start = max(0, start)
        end = max(start, end)
        if start >= text_cell_width(plain):
            return
        end = min(end, text_cell_width(plain))
        spaces = " " * (end - start)
        self.overwrite_from(start, TextRun(spaces))

    def apply_keyword_highlights(self, spans: list[tuple[int, int, str]]) -> None:
        """把高亮键盖到已有文本段上。区间为 (start, end, key)。"""
        if not spans or not self.runs:
            return
        plain = self.plain()
        if not plain:
            return
        overlay: list[tuple[int, int, str]] = [
            (max(0, s), min(len(plain), e), k) for s, e, k in spans if e > s
        ]
        if not overlay:
            return
        new_runs: list[TextRun] = []
        col = 0
        for run in self.runs:
            text = run.text
            if not text:
                continue
            run_end = col + len(text)
            cursor = col
            while cursor < run_end:
                next_cut = run_end
                active: str | None = None
                for start, end, key in overlay:
                    if start <= cursor < end:
                        active = key
                        next_cut = min(next_cut, end)
                    elif cursor < start < next_cut:
                        next_cut = start
                piece = text[cursor - col : next_cut - col]
                if piece:
                    new_runs.append(
                        TextRun(
                            text=piece,
                            fg=run.fg,
                            bg=run.bg,
                            bold=run.bold,
                            italic=run.italic,
                            underline=run.underline,
                            highlight=active,
                        )
                    )
                cursor = next_cut
            col = run_end
        self.runs = [r for r in new_runs if r.text]
        # 高亮覆盖不改变字符。
        self._plain = plain


class ScreenBuffer:
    def __init__(self, max_lines: int = MAX_LINES, cols: int = 120, rows: int = 24) -> None:
        self.max_lines = max(100, int(max_lines))
        self.cols = max(1, int(cols))
        self.rows = max(1, int(rows))
        self.lines: list[TerminalLine] = [TerminalLine()]
        self.col: int = 0
        self.row: int = 0
        self.saved_col: int = 0
        self.saved_row: int = 0
        self.alt_screen: bool = False
        self.cursor_visible: bool = True
        self.auto_wrap: bool = True
        self.app_cursor_keys: bool = False
        self.full_refresh: bool = False
        self.epoch: int = 0
        self.scroll_top: int = 0
        self.scroll_bottom: int | None = None
        self._primary_lines: list[TerminalLine] | None = None
        self._primary_col: int = 0
        self._primary_row: int = 0
        self._alt_lines: list[TerminalLine] | None = None
        self._alt_col: int = 0
        self._alt_row: int = 0
        self._alt_keep: bool = False

    @property
    def line_count(self) -> int:
        return len(self.lines)

    def current(self) -> TerminalLine:
        self._ensure_row(self.row)
        return self.lines[self.row]

    def set_size(self, cols: int, rows: int) -> None:
        new_cols = max(1, int(cols))
        new_rows = max(1, int(rows))
        old_cols = self.cols
        if (
            not self.alt_screen
            and new_cols != old_cols
            and (len(self.lines) > 1 or (self.lines and self.lines[0].plain()))
        ):
            self._reflow_primary(new_cols, old_cols)
        self.cols = new_cols
        self.rows = new_rows
        self.col = min(self.col, max(0, self.cols - 1))
        if self.scroll_bottom is not None and self.scroll_bottom >= self.rows:
            self.scroll_bottom = self.rows - 1
        if self.scroll_top >= self.rows:
            self.scroll_top = 0
            self.scroll_bottom = None
        if self.alt_screen:
            self._fit_alt_rows()
            self.full_refresh = True
        self.row = min(self.row, max(0, len(self.lines) - 1))

    def _blank_screen(self, rows: int | None = None) -> list[TerminalLine]:
        count = max(1, int(rows or self.rows))
        return [TerminalLine() for _ in range(count)]

    def _fit_alt_rows(self) -> None:
        if len(self.lines) < self.rows:
            self.lines.extend(self._blank_screen(self.rows - len(self.lines)))
        elif len(self.lines) > self.rows:
            self.lines = self.lines[: self.rows]
        self.row = min(self.row, max(0, len(self.lines) - 1))

    def _ensure_row(self, row: int) -> None:
        row = max(0, int(row))
        while len(self.lines) <= row:
            self.lines.append(TerminalLine())

    @staticmethod
    def _copy_run(run: TextRun) -> TextRun:
        return TextRun(
            text=run.text,
            fg=run.fg,
            bg=run.bg,
            bold=run.bold,
            italic=run.italic,
            underline=run.underline,
            highlight=run.highlight,
        )

    def _is_soft_wrap_line(self, index: int) -> bool:
        """这一行因列宽折行而延续到下一行时为 True。"""
        if index < 0 or index >= len(self.lines) - 1:
            return False
        return bool(self.lines[index].soft_wrapped)

    def _wrap_line_to_cols(self, line: TerminalLine, cols: int) -> list[TerminalLine]:
        """把一条逻辑行拆到 `cols` 个单元格上，并标记软折行。"""
        plain = line.plain()
        if text_cell_width(plain) <= cols:
            line.soft_wrapped = False
            return [line]
        pending = [self._copy_run(run) for run in line.runs if run.text]
        out: list[TerminalLine] = []
        first = True
        while pending:
            piece_line = TerminalLine(
                is_prompt=bool(line.is_prompt) and first,
                is_user_input=bool(line.is_user_input) and first,
                has_ansi=bool(line.has_ansi),
            )
            room = cols
            while pending and room > 0:
                run = pending[0]
                chunk, rest, width = take_cells(run.text, room)
                if not chunk:
                    break
                piece_line.append_run(
                    TextRun(
                        text=chunk,
                        fg=run.fg,
                        bg=run.bg,
                        bold=run.bold,
                        italic=run.italic,
                        underline=run.underline,
                        highlight=run.highlight,
                    )
                )
                room -= width
                if rest:
                    pending[0] = TextRun(
                        text=rest,
                        fg=run.fg,
                        bg=run.bg,
                        bold=run.bold,
                        italic=run.italic,
                        underline=run.underline,
                        highlight=run.highlight,
                    )
                else:
                    pending.pop(0)
            if pending:
                piece_line.soft_wrapped = True
            out.append(piece_line)
            first = False
        return out or [TerminalLine()]

    def _reflow_primary(self, new_cols: int, _old_cols: int) -> None:
        """把按列折开的行拼回去，再按新宽度折行。"""
        if not self.lines:
            return
        cursor_para = 0
        cursor_cell = 0
        paragraphs: list[TerminalLine] = []
        index = 0
        n = len(self.lines)
        while index < n:
            start = index
            para = TerminalLine(
                is_prompt=self.lines[index].is_prompt,
                is_user_input=self.lines[index].is_user_input,
                has_ansi=self.lines[index].has_ansi,
            )
            while True:
                line = self.lines[index]
                for run in line.runs:
                    if run.text:
                        para.append_run(self._copy_run(run))
                para.has_ansi = para.has_ansi or line.has_ansi
                para.is_prompt = para.is_prompt or line.is_prompt
                para.is_user_input = para.is_user_input or line.is_user_input
                if not self._is_soft_wrap_line(index):
                    break
                index += 1
            if start <= self.row <= index:
                cell = 0
                for j in range(start, self.row):
                    cell += text_cell_width(self.lines[j].plain())
                cursor_para = len(paragraphs)
                cursor_cell = cell + self.col
            paragraphs.append(para)
            index += 1

        rebuilt: list[TerminalLine] = []
        new_row = 0
        new_col = 0
        for para_index, para in enumerate(paragraphs):
            pieces = self._wrap_line_to_cols(para, new_cols)
            if para_index == cursor_para:
                remaining = cursor_cell
                placed = False
                for offset, piece in enumerate(pieces):
                    width = text_cell_width(piece.plain())
                    if remaining <= width:
                        new_row = len(rebuilt) + offset
                        new_col = remaining
                        placed = True
                        break
                    remaining -= width
                if not placed:
                    new_row = len(rebuilt) + max(0, len(pieces) - 1)
                    new_col = remaining if pieces else 0
            rebuilt.extend(pieces)

        self.lines = rebuilt or [TerminalLine()]
        self.row = min(max(0, new_row), len(self.lines) - 1)
        self.col = max(0, new_col)
        self.full_refresh = True
        self.epoch += 1

    def cursor_line_index(self) -> int:
        return max(0, min(self.row, max(0, len(self.lines) - 1)))

    def cursor_position(self) -> tuple[int, int]:
        return self.cursor_line_index(), max(0, self.col)

    def origin_row(self) -> int:
        """后备存储里可寻址视口的顶行。"""
        if self.alt_screen:
            return 0
        if len(self.lines) <= self.rows:
            return 0
        return len(self.lines) - self.rows

    def cursor_screen_position(self) -> tuple[int, int]:
        """可见 rows × cols 网格里的 0 基光标。"""
        return max(0, self.cursor_line_index() - self.origin_row()), max(0, self.col)

    def _scroll_bottom_row(self) -> int:
        if self.scroll_bottom is None:
            return self.rows - 1
        return max(self.scroll_top, min(self.scroll_bottom, self.rows - 1))

    def _abs_scroll_bounds(self) -> tuple[int, int]:
        origin = self.origin_row()
        top = origin + max(0, self.scroll_top)
        bot = origin + self._scroll_bottom_row()
        self._ensure_row(bot)
        return top, bot

    def _uses_scroll_region(self) -> bool:
        return self.alt_screen or self.scroll_top > 0 or self.scroll_bottom is not None

    def set_scroll_region(self, top: int, bottom: int) -> None:
        top = max(0, int(top))
        bottom = max(top, int(bottom))
        if top == 0 and bottom >= self.rows - 1:
            self.scroll_top = 0
            self.scroll_bottom = None
        else:
            self.scroll_top = min(top, self.rows - 1)
            self.scroll_bottom = min(bottom, self.rows - 1)
        self.move_cursor_screen(0, 0)

    def clear(self) -> None:
        self.lines = [TerminalLine()]
        self.col = 0
        self.row = 0
        self.saved_col = 0
        self.saved_row = 0
        self.alt_screen = False
        self.cursor_visible = True
        self.auto_wrap = True
        self.app_cursor_keys = False
        self.full_refresh = True
        self.epoch += 1
        self.scroll_top = 0
        self.scroll_bottom = None
        self._primary_lines = None
        self._primary_col = 0
        self._primary_row = 0
        self._alt_lines = None
        self._alt_col = 0
        self._alt_row = 0
        self._alt_keep = False

    def enter_alt_screen(self, *, clear: bool = True, keep_on_leave: bool = True) -> None:
        if not self.alt_screen:
            self._primary_lines = self.lines
            self._primary_col = self.col
            self._primary_row = self.row
            self.alt_screen = True
            if self._alt_lines is not None and not clear:
                self.lines = self._alt_lines
                self.col = self._alt_col
                self.row = min(self._alt_row, max(0, len(self.lines) - 1))
                self._fit_alt_rows()
            else:
                self.lines = self._blank_screen(self.rows)
                self.col = 0
                self.row = 0
        elif clear:
            self.lines = self._blank_screen(self.rows)
            self.col = 0
            self.row = 0
        self._alt_keep = keep_on_leave
        self.scroll_top = 0
        self.scroll_bottom = None
        self.full_refresh = True
        self.epoch += 1

    def leave_alt_screen(self) -> None:
        if not self.alt_screen:
            return
        if self._alt_keep:
            self._alt_lines = self.lines
            self._alt_col = self.col
            self._alt_row = self.row
        else:
            self._alt_lines = None
        self.lines = self._primary_lines or [TerminalLine()]
        self.col = self._primary_col
        self.row = min(self._primary_row, max(0, len(self.lines) - 1))
        self._primary_lines = None
        self.alt_screen = False
        self.scroll_top = 0
        self.scroll_bottom = None
        self.full_refresh = True
        self.epoch += 1
        if not self.lines:
            self.lines = [TerminalLine()]
            self.row = 0
            self.col = 0

    def ensure_room(self) -> int:
        if self.alt_screen:
            if len(self.lines) > self.rows:
                overflow = len(self.lines) - self.rows
                del self.lines[:overflow]
                self.row = max(0, self.row - overflow)
                return overflow
            return 0
        overflow = len(self.lines) - self.max_lines
        if overflow <= 0:
            return 0
        del self.lines[:overflow]
        self.row = max(0, self.row - overflow)
        return overflow

    def _scroll_region_up(self, count: int = 1) -> None:
        count = max(1, int(count))
        top, bot = self._abs_scroll_bounds()
        drop = min(count, bot - top + 1)
        if drop <= 0:
            return
        del self.lines[top : top + drop]
        insert_at = bot - drop + 1
        for offset, blank in enumerate(self._blank_screen(drop)):
            self.lines.insert(insert_at + offset, blank)
        if top <= self.row <= bot:
            self.row = max(top, self.row - drop)
        self.full_refresh = True
        self.epoch += 1

    def _scroll_region_down(self, count: int = 1) -> None:
        count = max(1, int(count))
        top, bot = self._abs_scroll_bounds()
        drop = min(count, bot - top + 1)
        if drop <= 0:
            return
        del self.lines[bot - drop + 1 : bot + 1]
        for offset, blank in enumerate(self._blank_screen(drop)):
            self.lines.insert(top + offset, blank)
        if top <= self.row <= bot:
            self.row = min(bot, self.row + drop)
        self.full_refresh = True
        self.epoch += 1

    def scroll_up(self, count: int = 1) -> None:
        self._scroll_region_up(count)

    def scroll_down(self, count: int = 1) -> None:
        self._scroll_region_down(count)

    def insert_lines(self, count: int = 1) -> None:
        count = max(1, int(count))
        top, bot = self._abs_scroll_bounds()
        if self.row < top or self.row > bot:
            return
        drop = min(count, bot - self.row + 1)
        if drop <= 0:
            return
        del self.lines[bot - drop + 1 : bot + 1]
        for offset, blank in enumerate(self._blank_screen(drop)):
            self.lines.insert(self.row + offset, blank)
        self.full_refresh = True
        self.epoch += 1

    def delete_lines(self, count: int = 1) -> None:
        count = max(1, int(count))
        top, bot = self._abs_scroll_bounds()
        if self.row < top or self.row > bot:
            return
        drop = min(count, bot - self.row + 1)
        if drop <= 0:
            return
        del self.lines[self.row : self.row + drop]
        insert_at = bot - drop + 1
        for offset, blank in enumerate(self._blank_screen(drop)):
            self.lines.insert(insert_at + offset, blank)
        self.full_refresh = True
        self.epoch += 1

    def _scroll_up(self, count: int = 1) -> None:
        count = max(1, int(count))
        if self._uses_scroll_region():
            self._scroll_region_up(count)
            return
        for _ in range(count):
            self.lines.append(TerminalLine())
        self.row = len(self.lines) - 1
        self.ensure_room()

    def index_down(self) -> None:
        """IND：下移一行；已经在区域底行则滚动。"""
        origin = self.origin_row()
        bottom = origin + self._scroll_bottom_row()
        if self.row < bottom:
            self.row += 1
            self._ensure_row(self.row)
            return
        self._scroll_region_up(1)
        self.row = bottom

    def reverse_index(self) -> None:
        """RI：上移一行；已经在区域顶行则滚动。"""
        origin = self.origin_row()
        top = origin + max(0, self.scroll_top)
        if self.row > top:
            self.row -= 1
            return
        self._scroll_region_down(1)
        self.row = top

    def newline(self) -> None:
        if self._uses_scroll_region():
            origin = self.origin_row()
            bottom = origin + self._scroll_bottom_row()
            if self.row < bottom:
                self.row += 1
                self._ensure_row(self.row)
            else:
                self._scroll_region_up(1)
                self.row = bottom
            self.col = 0
            return
        if self.row >= len(self.lines) - 1:
            self.lines.append(TerminalLine())
            self.row = len(self.lines) - 1
        else:
            self.row += 1
        self.col = 0

    def carriage_return(self) -> None:
        self.col = 0

    def backspace(self) -> None:
        if self.col <= 0:
            return
        line = self.current()
        plain = line.plain()
        if not plain:
            self.col = 0
            return
        delete_end = index_at_cell(plain, self.col)
        if delete_end <= 0:
            self.col = 0
            return
        delete_start = delete_end - 1
        new_col = text_cell_width(plain[:delete_start])
        new_plain = plain[:delete_start] + plain[delete_end:]
        style = line.runs[-1] if line.runs else TextRun("")
        line.runs = (
            [
                TextRun(
                    text=new_plain,
                    fg=style.fg,
                    bg=style.bg,
                    bold=style.bold,
                    italic=style.italic,
                    underline=style.underline,
                    highlight=style.highlight,
                )
            ]
            if new_plain
            else []
        )
        line._plain = new_plain
        self.col = new_col

    def move_cursor(self, row: int, col: int) -> None:
        """绝对移动。row/col 是 0 基屏幕坐标。"""
        self.move_cursor_screen(row, col)

    def move_cursor_screen(self, row: int, col: int) -> None:
        row = max(0, min(int(row), self.rows - 1))
        col = max(0, min(int(col), self.cols - 1))
        abs_row = self.origin_row() + row
        self._ensure_row(abs_row)
        self.row = abs_row
        self.col = col

    def move_cursor_relative(self, *, rows: int = 0, cols: int = 0) -> None:
        screen_row, screen_col = self.cursor_screen_position()
        self.move_cursor_screen(screen_row + int(rows), screen_col + int(cols))

    def save_cursor(self) -> None:
        self.saved_row, self.saved_col = self.cursor_screen_position()

    def restore_cursor(self) -> None:
        self.move_cursor_screen(self.saved_row, self.saved_col)

    def insert_chars(self, count: int = 1) -> None:
        count = max(1, int(count))
        line = self.current()
        plain = line.plain()
        if self.col >= text_cell_width(plain):
            return
        index = index_at_cell(plain, self.col)
        inserted = plain[:index] + (" " * count) + plain[index:]
        inserted, _rest, _width = take_cells(inserted, self.cols)
        style = line.runs[-1] if line.runs else TextRun("")
        line.runs = (
            [
                TextRun(
                    text=inserted,
                    fg=style.fg,
                    bg=style.bg,
                    bold=style.bold,
                    italic=style.italic,
                    underline=style.underline,
                    highlight=style.highlight,
                )
            ]
            if inserted
            else []
        )
        line._plain = inserted

    def delete_chars(self, count: int = 1) -> None:
        count = max(1, int(count))
        line = self.current()
        plain = line.plain()
        if self.col >= text_cell_width(plain):
            return
        start = index_at_cell(plain, self.col)
        end = index_at_cell(plain, self.col + count)
        kept = plain[:start] + plain[end:]
        style = line.runs[-1] if line.runs else TextRun("")
        line.runs = (
            [
                TextRun(
                    text=kept,
                    fg=style.fg,
                    bg=style.bg,
                    bold=style.bold,
                    italic=style.italic,
                    underline=style.underline,
                    highlight=style.highlight,
                )
            ]
            if kept
            else []
        )
        line._plain = kept

    def erase_chars(self, count: int = 1) -> None:
        """ECH：清空 [col, col+count)，不把尾巴往左拉。"""
        count = max(1, int(count))
        line = self.current()
        end = min(self.cols, self.col + count)
        line.erase_columns(self.col, end)

    def erase_in_line(self, mode: int = 0) -> None:
        line = self.current()
        plain = line.plain()
        plain_width = text_cell_width(plain)
        if mode == 1:
            line.erase_columns(0, min(plain_width, self.col + 1))
        elif mode == 2:
            line.clear()
        else:
            if self.col >= plain_width:
                return
            line.truncate_from(self.col)

    def erase_in_display(self, mode: int = 0) -> None:
        origin = self.origin_row()
        end = origin + self.rows
        self._ensure_row(end - 1)
        if mode == 1:
            for idx in range(origin, self.row):
                self.lines[idx].clear()
            self.erase_in_line(1)
        elif mode == 2 or mode == 3:
            for idx in range(origin, min(end, len(self.lines))):
                self.lines[idx].clear()
            if self.alt_screen:
                self.row = min(self.row, self.rows - 1)
            # 光标留在原地（xterm ED 2 不回原点）。
            self.col = min(self.col, max(0, self.cols - 1))
            self.full_refresh = True
        else:
            self.erase_in_line(0)
            for idx in range(self.row + 1, min(end, len(self.lines))):
                self.lines[idx].clear()

    def write_run(self, run: TextRun, *, mark_ansi: bool = False) -> None:
        if not run.text:
            return
        remaining = run.text
        while remaining:
            if self.auto_wrap and self.col >= self.cols:
                if not self.alt_screen:
                    self.current().soft_wrapped = True
                self.newline()
            elif not self.auto_wrap and self.col >= self.cols:
                self.col = max(0, self.cols - 1)
            line = self.current()
            if mark_ansi:
                line.has_ansi = True
            room = max(1, self.cols - self.col)
            piece, next_remaining, piece_width = take_cells(remaining, room)
            if not piece:
                if self.auto_wrap and self.col > 0:
                    if not self.alt_screen:
                        line.soft_wrapped = True
                    self.newline()
                    continue
                piece = remaining[0]
                next_remaining = remaining[1:]
                piece_width = min(room, max(1, text_cell_width(piece)))
            remaining = next_remaining
            chunk = TextRun(
                text=piece,
                fg=run.fg,
                bg=run.bg,
                bold=run.bold,
                italic=run.italic,
                underline=run.underline,
                highlight=run.highlight,
            )
            plain = line.plain()
            plain_width = text_cell_width(plain)
            if self.col >= plain_width:
                if self.col > plain_width:
                    pad = " " * (self.col - plain_width)
                    line.append_run(TextRun(text=pad, fg=run.fg, bg=run.bg, bold=run.bold))
                line.append_run(chunk)
            else:
                line.overwrite_from(self.col, chunk)
            self.col += piece_width
            if remaining:
                if not self.auto_wrap:
                    self.col = min(self.col, max(0, self.cols - 1))
                    break
                # 长写入造成的列折行，不是真正的 CR/LF。画布比 PTY
                # 折行宽度更宽时，再把这些行拼回去。
                if not self.alt_screen:
                    line.soft_wrapped = True
                self.newline()

    def write_prompt(self, text: str, color: str) -> None:
        if not text:
            return
        self.row = max(0, len(self.lines) - 1)
        line = self.current()
        line.is_prompt = True
        # 只着色。这里加粗会让回显命令比实时草稿更宽，
        # 列和光标就对不齐了。
        self.write_run(TextRun(text=text, fg=color, bold=False))

    def write_user_command(self, text: str, color: str | None = None) -> None:
        if not text:
            return
        self.row = max(0, len(self.lines) - 1)
        line = self.current()
        line.is_user_input = True
        self.write_run(TextRun(text=text, fg=color))

    def recolor_theme_runs(
        self,
        *,
        new_prompt: str,
        new_fg: str,
        previous_prompt: str,
        previous_fg: str,
        extra_command_colors: tuple[str, ...] = (),
        extra_fg_colors: tuple[str, ...] = (),
    ) -> int:
        """浅色/深色方案切换后，重染提示符/命令文本段。

        已提交的命令把十六进制色烘进了文本段。切换外观时若不重染，
        新画布上会留下浅色主题的石板墨色（或反过来）。ANSI 输出不动。
        """
        command_keys = {
            str(previous_prompt or ""),
            str(previous_fg or ""),
            *extra_command_colors,
        }
        command_keys.discard("")
        fg_keys = {str(previous_fg or ""), *extra_fg_colors}
        fg_keys.discard("")
        new_prompt = str(new_prompt or "")
        new_fg = str(new_fg or "")
        changed = 0
        seen: list[list[TerminalLine]] = []
        for group in (self.lines, self._alt_lines, self._primary_lines):
            if not group:
                continue
            if any(group is other for other in seen):
                continue
            seen.append(group)
            for line in group:
                for run in line.runs:
                    fg = str(run.fg or "")
                    if not fg:
                        continue
                    if line.is_prompt or line.is_user_input:
                        if fg in command_keys and fg != new_prompt:
                            run.fg = new_prompt
                            changed += 1
                    elif fg in fg_keys and fg != new_fg:
                        run.fg = new_fg
                        changed += 1
        return changed

    def plain_text(self) -> str:
        if not self.lines:
            return ""
        return "\n".join(ln.plain() for ln in self.lines)

    def needs_leading_newline_before_prompt(self) -> bool:
        if not self.lines:
            return False
        return bool(self.lines[-1].plain())

    def trim_trailing_blank_lines(self, max_blanks: int = 1) -> int:
        """写头之前最多保留 *max_blanks* 条已完成的空行。

        最后一行是进行中的写头。PTY 回显残留 + CMD 自己的输出后空行
        + 提示前缀 CR/LF 多出来的空行，否则会在循环轮次之间堆成多行空隙。
        """
        if not self.lines:
            return 0
        if self.lines[-1].plain():
            return 0
        empty_tail = 0
        for line in reversed(self.lines):
            if line.plain():
                break
            empty_tail += 1
        keep = max(1, int(max_blanks) + 1)
        extra = empty_tail - keep
        if extra <= 0:
            return 0
        del self.lines[-1 - extra : -1]
        self.row = len(self.lines) - 1
        self.col = 0
        return extra
