"""行模型终端的 ANSI/VT 解析器。

处理 SGR 颜色、CR/LF/BS/TAB、未完成的 ESC 暂存、去掉 OSC 和字符集，
以及 CUP/EL/ED 和备用屏幕（1047/1049）。
"""

from __future__ import annotations

from dataclasses import dataclass

from .buffer import ScreenBuffer, TextRun
from .palette import ANSI_BASE_COLORS, ANSI_BRIGHT_COLORS


def _ansi_256_to_hex(index: int) -> str:
    """xterm 256 色索引转 #rrggbb。

    0-15 走基础色/亮色调色板；16-231 是 6×6×6 色立方（每通道 6 档）；
    232-255 是 24 级灰阶（8 + n*10）。越界索引直接夹到合法范围。
    """
    index = max(0, min(255, int(index)))
    if index < 8:
        return ANSI_BASE_COLORS[index]
    if index < 16:
        return ANSI_BRIGHT_COLORS[index - 8]
    if index < 232:
        value = index - 16
        r = value // 36
        g = (value % 36) // 6
        b = value % 6
        levels = (0, 95, 135, 175, 215, 255)
        return f"#{levels[r]:02x}{levels[g]:02x}{levels[b]:02x}"
    gray = 8 + (index - 232) * 10
    gray = max(0, min(255, gray))
    return f"#{gray:02x}{gray:02x}{gray:02x}"


@dataclass
class AnsiStyle:
    """当前生效的文本样式：前景/背景色 + 粗体、斜体、下划线、反显。"""

    foreground: str | None = None
    background: str | None = None
    bold: bool = False
    italic: bool = False
    underline: bool = False
    inverse: bool = False

    def reset(self) -> None:
        """把样式恢复成默认（SGR 0）。"""
        self.foreground = None
        self.background = None
        self.bold = False
        self.italic = False
        self.underline = False
        self.inverse = False

    def is_plain(self) -> bool:
        """没有任何样式时为真，用来决定写 run 时要不要带 ANSI 标记。"""
        return not any(
            (
                self.foreground is not None,
                self.background is not None,
                self.bold,
                self.italic,
                self.underline,
                self.inverse,
            )
        )

    def to_run(self, text: str) -> TextRun:
        """把当前样式落成一个 TextRun；反显就是前景背景互换后输出。"""
        fg = self.foreground
        bg = self.background
        if self.inverse:
            fg, bg = bg, fg
        return TextRun(
            text=text,
            fg=fg,
            bg=bg,
            bold=self.bold,
            italic=self.italic,
            underline=self.underline,
        )


class AnsiParser:
    """把原始 PTY 文本送进 ScreenBuffer。"""

    def __init__(self, buffer: ScreenBuffer) -> None:
        """绑定目标缓冲区；_pending 用来存跨批次没拼完整的转义序列。"""
        self.buffer = buffer
        self.style = AnsiStyle()
        self._pending = ""
        self.cols = 120
        self.rows = 24
        self._responses: list[str] = []

    def reset(self) -> None:
        """清样式、丢弃半截序列和待回写应答（RIS 或重连时调）。"""
        self.style.reset()
        self._pending = ""
        self._responses.clear()

    def take_responses(self) -> list[str]:
        """取走挂着待回写的查询应答（DSR/DA），取完即清空。"""
        responses = self._responses
        self._responses = []
        return responses

    def set_cols(self, cols: int) -> None:
        """只改列数的便捷入口，行数保持不变。"""
        self.set_size(cols, self.rows)

    def set_size(self, cols: int, rows: int) -> None:
        """改终端尺寸并同步给缓冲区（窗口缩放走这里），宽高至少为 1。"""
        self.cols = max(1, int(cols))
        self.rows = max(1, int(rows))
        self.buffer.set_size(self.cols, self.rows)

    def feed(self, text: str) -> tuple[int, int]:
        """喂一段原始输出，返回本次受影响的行区间 (first, last)。

        处理顺序：转义序列（没收全的存进 _pending 等下一批）→ CR/LF/BS/TAB
        → 丢掉 BEL 等控制字符 → 其余连续可打印文本攒成一个 TextRun 交给缓冲区。
        返回区间是为了让 UI 只重画变化的行；切换备用屏幕时直接放大到整屏。
        """
        if not text and not self._pending:
            return -1, -1

        data = self._pending + (text or "")
        self._pending = ""
        if not data:
            return -1, -1

        start_count = self.buffer.line_count
        first = max(0, min(self.buffer.cursor_line_index(), start_count - 1))
        last = first
        was_alt = self.buffer.alt_screen

        # 记录本次改到了哪些行：first/last 收窄成变化区间，供 UI 局部重画。
        def _touch() -> None:
            nonlocal first, last
            idx = self.buffer.cursor_line_index()
            first = min(first, idx)
            last = max(last, idx, self.buffer.line_count - 1)
            if self.buffer.alt_screen != was_alt:
                first = 0
                last = max(0, self.buffer.line_count - 1)

        i = 0
        n = len(data)
        while i < n:
            ch = data[i]
            if ch == "\x1b":
                # ESC 序列：自己解析不出来说明这一批数据被切断了，剩下的存起来等下一批。
                end, kind, payload, final = self._consume_escape(data, i)
                if end is None:
                    self._pending = data[i:]
                    break
                if kind == "csi":
                    self._handle_csi(payload, final)
                elif kind == "decsc":
                    self.buffer.save_cursor()
                elif kind == "decrc":
                    self.buffer.restore_cursor()
                elif kind == "ris":
                    self.reset()
                    self.buffer.clear()
                elif kind == "ri":
                    self.buffer.reverse_index()
                elif kind == "ind":
                    self.buffer.index_down()
                elif kind == "nel":
                    self.buffer.newline()
                i = end
                _touch()
                continue

            if ch == "\r":
                self.buffer.carriage_return()
                _touch()
                i += 1
                continue
            if ch == "\n":
                self.buffer.newline()
                _touch()
                i += 1
                continue
            if ch == "\b":
                self.buffer.backspace()
                _touch()
                i += 1
                continue
            if ch == "\t":
                # TAB 按 8 列对齐补空格，和常见终端表现一致。
                col = self.buffer.col
                spaces = 8 - (col % 8)
                if spaces <= 0:
                    spaces = 8
                run = self.style.to_run(" " * spaces)
                self.buffer.write_run(run, mark_ansi=not self.style.is_plain())
                _touch()
                i += 1
                continue
            if ch == "\x07":
                i += 1
                continue
            if ord(ch) < 32 and ch not in ("\n", "\r", "\t", "\b"):
                i += 1
                continue

            # 连续可打印字符攒成一整段再写，减少 TextRun 数量（adb 输出动辄上万字符）。
            j = i + 1
            while j < n:
                c = data[j]
                if c in ("\x1b", "\r", "\n", "\b", "\t", "\x07") or ord(c) < 32:
                    break
                j += 1
            segment = data[i:j]
            if segment:
                run = self.style.to_run(segment)
                self.buffer.write_run(run, mark_ansi=not self.style.is_plain())
                _touch()
            i = j

        return first, max(first, last)

    def _consume_escape(self, text: str, start: int) -> tuple[int | None, str, str, str]:
        """从 start 处的 ESC 开始解析一个完整转义序列。

        返回 (结束下标, 类型, payload, 结束字符)；数据不够时返回
        (None, "incomplete", ...)，由 feed 把半截内容存进 _pending 等下一批。
        类型：csi / osc / charset / decsc / decrc / ris / ri / ind / nel / escape。
        """
        if start + 1 >= len(text):
            return None, "incomplete", "", ""

        leader = text[start + 1]
        if leader in ("(", ")", "*", "+", "-", ".", "/"):
            if start + 2 >= len(text):
                return None, "incomplete", "", ""
            return start + 3, "charset", text[start + 2], ""

        if leader == "7":
            return start + 2, "decsc", "", ""
        if leader == "8":
            return start + 2, "decrc", "", ""
        if leader == "c":
            return start + 2, "ris", "", ""
        if leader == "M":
            return start + 2, "ri", "", ""
        if leader == "D":
            return start + 2, "ind", "", ""
        if leader == "E":
            return start + 2, "nel", "", ""
        if leader == "[":
            position = start + 2
            while position < len(text):
                final_char = text[position]
                if "@" <= final_char <= "~":
                    return position + 1, "csi", text[start + 2 : position], final_char
                position += 1
            return None, "incomplete", "", ""

        if leader == "]":
            position = start + 2
            while position < len(text):
                char = text[position]
                if char == "\x07":
                    return position + 1, "osc", "", ""
                if char == "\x1b":
                    if position + 1 >= len(text):
                        return None, "incomplete", "", ""
                    if text[position + 1] == "\\":
                        return position + 2, "osc", "", ""
                position += 1
            return None, "incomplete", "", ""

        return min(len(text), start + 2), "escape", leader, ""

    @staticmethod
    def _csi_params(payload: str) -> list[int]:
        """把 CSI 参数串拆成整数列表：`?` 前缀先剥掉，空段算 0，解析不了的段也按 0。

        宁可少认一个参数，也不要让整条终端输出流断掉。
        """
        body = payload[1:] if payload.startswith("?") else payload
        if not body:
            return []
        values: list[int] = []
        for part in body.split(";"):
            if not part:
                values.append(0)
                continue
            try:
                values.append(int(part))
            except ValueError:
                values.append(0)
        return values

    def _handle_csi(self, payload: str, final: str) -> None:
        """按结束字符分发 CSI 序列（`ESC[<params><final>`）。

        m 交给 SGR；`?h` / `?l` 走私有模式；其余覆盖光标移动（H/f/A/B/C/D/e/G/d）、
        擦除（K/J）、滚动区域（r）、插删行列（L/M/@/P/X/S/T）、存/取光标（s/u），
        以及 DSR/DA 这类需要回写的查询（n/c），结果写进 _responses 由上层取走。
        不认识的最终字符直接忽略 —— 真实输出里的怪序列很多，不能因此中断解析。
        """
        if final == "m":
            self._apply_sgr(payload)
            return
        params = self._csi_params(payload)
        private = payload.startswith("?")
        if final == "h" and private:
            self._set_private_mode(params, True)
            return
        if final == "l" and private:
            self._set_private_mode(params, False)
            return
        if final in ("H", "f"):
            row = (params[0] if params else 1) or 1
            col = (params[1] if len(params) > 1 else 1) or 1
            self.buffer.move_cursor(row - 1, col - 1)
            return
        if final == "A":
            self.buffer.move_cursor_relative(rows=-(params[0] or 1 if params else 1))
            return
        if final == "B":
            self.buffer.move_cursor_relative(rows=(params[0] or 1 if params else 1))
            return
        if final in ("C", "a"):
            self.buffer.move_cursor_relative(cols=(params[0] or 1 if params else 1))
            return
        if final == "D":
            self.buffer.move_cursor_relative(cols=-(params[0] or 1 if params else 1))
            return
        if final == "e":
            self.buffer.move_cursor_relative(rows=(params[0] or 1 if params else 1))
            return
        if final == "G":
            col = (params[0] if params else 1) or 1
            row, _ = self.buffer.cursor_screen_position()
            self.buffer.move_cursor_screen(row, col - 1)
            return
        if final == "d":
            row = (params[0] if params else 1) or 1
            _, col = self.buffer.cursor_screen_position()
            self.buffer.move_cursor_screen(row - 1, col)
            return
        if final == "K":
            self.buffer.erase_in_line(params[0] if params else 0)
            return
        if final == "J":
            self.buffer.erase_in_display(params[0] if params else 0)
            return
        if final == "s":
            self.buffer.save_cursor()
            return
        if final == "u":
            self.buffer.restore_cursor()
            return
        if final == "r":
            top = (params[0] if params else 1) or 1
            bottom = (params[1] if len(params) > 1 else self.rows) or self.rows
            self.buffer.set_scroll_region(top - 1, bottom - 1)
            return
        if final == "L":
            self.buffer.insert_lines(params[0] or 1 if params else 1)
            return
        if final == "M":
            self.buffer.delete_lines(params[0] or 1 if params else 1)
            return
        if final == "@":
            self.buffer.insert_chars(params[0] or 1 if params else 1)
            return
        if final == "P":
            self.buffer.delete_chars(params[0] or 1 if params else 1)
            return
        if final == "X":
            self.buffer.erase_chars(params[0] or 1 if params else 1)
            return
        if final == "E":
            count = params[0] or 1 if params else 1
            self.buffer.move_cursor_relative(rows=count)
            row, _ = self.buffer.cursor_screen_position()
            self.buffer.move_cursor_screen(row, 0)
            return
        if final == "F":
            count = params[0] or 1 if params else 1
            self.buffer.move_cursor_relative(rows=-count)
            row, _ = self.buffer.cursor_screen_position()
            self.buffer.move_cursor_screen(row, 0)
            return
        if final == "S":
            self.buffer.scroll_up(params[0] or 1 if params else 1)
            return
        if final == "T":
            self.buffer.scroll_down(params[0] or 1 if params else 1)
            return
        if final == "n":
            code = params[0] if params else 0
            if code == 6:
                row, col = self.buffer.cursor_screen_position()
                self._responses.append(f"\x1b[{row + 1};{col + 1}R")
            elif code == 5:
                self._responses.append("\x1b[0n")
            return
        if final == "c":
            self._responses.append("\x1b[?1;0c")
            return
        return

    def _set_private_mode(self, params: list[int], enabled: bool) -> None:
        """处理 `ESC[?...h` / `ESC[?...l` 私有模式开关。

        25 光标显隐、7 自动换行、1 应用光标键、1048 存/取光标；
        47/1047 进备用屏幕且离开时保留内容，1049 进备用屏幕会清屏（vim、less 走这条）。
        """
        for mode in params:
            if mode == 25:
                self.buffer.cursor_visible = enabled
            elif mode == 7:
                self.buffer.auto_wrap = enabled
            elif mode == 1:
                self.buffer.app_cursor_keys = enabled
            elif mode == 1048:
                if enabled:
                    self.buffer.save_cursor()
                else:
                    self.buffer.restore_cursor()
            elif mode in (47, 1047):
                if enabled:
                    self.buffer.enter_alt_screen(clear=mode == 1047, keep_on_leave=True)
                else:
                    self.buffer.leave_alt_screen()
            elif mode == 1049:
                if enabled:
                    self.buffer.enter_alt_screen(clear=True, keep_on_leave=False)
                else:
                    self.buffer.leave_alt_screen()

    def _apply_sgr(self, payload: str) -> None:
        """应用 SGR（`ESC[...m`）参数，把样式写进 self.style。

        0 复位；1/22 粗体；3/23 斜体；4/24 下划线；7/27 反显；
        30-37 / 90-97 前景，40-47 / 100-107 背景，39 / 49 回默认色；
        38/48 后面跟 5;n（256 色）或 2;r;g;b（真彩）。空 payload 等价于 0。
        参数里有解析不了的值就整串放弃，避免只套上半套样式。
        """
        if not payload:
            self.style.reset()
            return

        values: list[int] = []
        for part in payload.split(";"):
            if not part:
                values.append(0)
                continue
            try:
                values.append(int(part))
            except ValueError:
                return

        if not values:
            values = [0]

        index = 0
        while index < len(values):
            code = values[index]
            if code == 0:
                self.style.reset()
            elif code == 1:
                self.style.bold = True
            elif code == 22:
                self.style.bold = False
            elif code == 3:
                self.style.italic = True
            elif code == 23:
                self.style.italic = False
            elif code == 4:
                self.style.underline = True
            elif code == 24:
                self.style.underline = False
            elif code == 7:
                self.style.inverse = True
            elif code == 27:
                self.style.inverse = False
            elif 30 <= code <= 37:
                self.style.foreground = ANSI_BASE_COLORS[code - 30]
            elif code == 39:
                self.style.foreground = None
            elif 40 <= code <= 47:
                self.style.background = ANSI_BASE_COLORS[code - 40]
            elif code == 49:
                self.style.background = None
            elif 90 <= code <= 97:
                self.style.foreground = ANSI_BRIGHT_COLORS[code - 90]
            elif 100 <= code <= 107:
                self.style.background = ANSI_BRIGHT_COLORS[code - 100]
            elif code in (38, 48):
                target = "foreground" if code == 38 else "background"
                if index + 1 >= len(values):
                    index += 1
                    continue
                mode = values[index + 1]
                if mode == 5 and index + 2 < len(values):
                    color = _ansi_256_to_hex(values[index + 2])
                    setattr(self.style, target, color)
                    index += 3
                    continue
                if mode == 2 and index + 4 < len(values):
                    red = max(0, min(255, values[index + 2]))
                    green = max(0, min(255, values[index + 3]))
                    blue = max(0, min(255, values[index + 4]))
                    setattr(self.style, target, f"#{red:02x}{green:02x}{blue:02x}")
                    index += 5
                    continue
                index += 2
                continue
            index += 1
