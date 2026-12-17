"""终端引擎：流合并、ANSI 解析、行模型更新。"""

from __future__ import annotations

from collections import deque
from typing import Callable

from .ansi import AnsiParser
from .buffer import ScreenBuffer
from .line_model import TerminalLineModel
from .palette import (
    DEFAULT_FONT_SIZE,
    FONT_SIZE_OPTIONS,
    MAX_LINES,
    PLAIN_ERROR_TOKENS,
    PLAIN_HIGHLIGHT_COLOR_KEYS,
    PLAIN_LINE_COLORS,
    PLAIN_META_PREFIXES,
    PLAIN_SUCCESS_TOKENS,
    PLAIN_WARN_TOKENS,
    TERMINAL_COLOR_SCHEMES,
)


STREAM_FLUSH_INTERVAL_MS = 8
STREAM_MAX_CHARS_PER_FLUSH = 65536
STREAM_MAX_BUFFER_SIZE = 4 * 1024 * 1024
HIGH_VOLUME_FLUSH_MS = 40


def _is_keyword_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


class TerminalEngine:
    """持有 buffer、parser 和 model；不持有 Qt 定时器（调度归宿主）。"""

    def __init__(self, model: TerminalLineModel, max_lines: int = MAX_LINES) -> None:
        self.model = model
        self.buffer = ScreenBuffer(max_lines=max_lines)
        self.parser = AnsiParser(self.buffer)
        self.scheme_name = "workbench"
        self.prompt_color = TERMINAL_COLOR_SCHEMES["workbench"]["command"]
        self.foreground_color = TERMINAL_COLOR_SCHEMES["workbench"]["foreground"]
        self.background_color = TERMINAL_COLOR_SCHEMES["workbench"]["background"]
        self._chrome_well = ""
        self.font_size = DEFAULT_FONT_SIZE
        self.history: list[str] = []
        self.history_index = 0
        self._history_draft = ""
        self._pending_chunks: deque[str] = deque()
        self._pending_size = 0
        self._high_volume = False
        self._highlighting_enabled = True
        self._highlighting_has_rules = True
        self._highlighting_config: dict[str, object] = self.default_highlighting_config()
        self._highlighting_match_cache: dict[str, tuple[str, ...]] = {}
        self._refresh_highlighting_runtime_cache()
        self._find_query = ""
        self._find_matches: list[tuple[int, int, int]] = []
        self._find_matches_truncated = False
        self._find_index = -1
        self.on_content_changed: Callable[[], None] | None = None
        self.on_terminal_response: Callable[[str], None] | None = None
        # 绘制项直接读 ScreenBuffer。流的热路径上跳过 QAbstractListModel
        # 的克隆和信号，除非某个视图绑定了 lineModel。
        self.model_sync_enabled = True

    @staticmethod
    def normalize_scheme(name: str | None) -> str:
        key = str(name or "").strip().lower()
        if key in {"uifry", "uifry_dawn", "uifry_dark"}:
            return "light"
        if key in TERMINAL_COLOR_SCHEMES:
            return key
        return "workbench"

    def apply_scheme(self, scheme_name: str | None) -> str:
        previous_prompt = self.prompt_color
        previous_fg = self.foreground_color
        key = self.normalize_scheme(scheme_name)
        self.scheme_name = key
        palette = TERMINAL_COLOR_SCHEMES[key]
        self.prompt_color = palette["command"]
        self.foreground_color = palette["foreground"]
        self.background_color = palette["background"]
        # 工作台壳色：深色 workbench 和浅色 light 都跟主题走，
        # 否则外观页换了配色，浅色终端还是死白 #ffffff，和卡片糊在一起。
        if key in ("workbench", "light") and self._chrome_well:
            self.background_color = self._chrome_well
        if previous_prompt != self.prompt_color or previous_fg != self.foreground_color:
            extra_command = tuple(
                str(spec.get("command") or "")
                for spec in TERMINAL_COLOR_SCHEMES.values()
            )
            remapped = self.buffer.recolor_theme_runs(
                new_prompt=self.prompt_color,
                new_fg=self.foreground_color,
                previous_prompt=previous_prompt,
                previous_fg=previous_fg,
                extra_command_colors=extra_command,
            )
            if remapped:
                self.buffer.full_refresh = True
                self._sync_model(full=True)
                self._notify(plain_dirty=True)
        return key

    def set_chrome_well(self, hex_color: str) -> None:
        color = str(hex_color or "").strip()
        self._chrome_well = color
        if self.scheme_name in ("workbench", "light") and color:
            self.background_color = color

    def available_schemes(self) -> list[tuple[str, str]]:
        return [(k, v.get("label", k)) for k, v in TERMINAL_COLOR_SCHEMES.items()]

    def adjust_font_size(self, step: int) -> int:
        options = list(FONT_SIZE_OPTIONS)
        current = self.font_size
        try:
            idx = options.index(current)
        except ValueError:
            idx = options.index(DEFAULT_FONT_SIZE)
        idx = max(0, min(len(options) - 1, idx + int(step)))
        self.font_size = options[idx]
        return self.font_size

    def reset_font_size(self) -> int:
        self.font_size = DEFAULT_FONT_SIZE
        return self.font_size

    def set_cols(self, cols: int) -> None:
        self.set_size(max(20, int(cols)), getattr(self.parser, "rows", 24))

    def set_size(self, cols: int, rows: int) -> None:
        before = int(getattr(self.buffer, "epoch", 0) or 0)
        self.parser.set_size(cols, rows)
        if int(getattr(self.buffer, "epoch", 0) or 0) != before:
            if self._find_query:
                self._rebuild_find_matches()
                if self._find_matches:
                    if self._find_index < 0 or self._find_index >= len(self._find_matches):
                        self._find_index = 0
                    self._publish_find_marks()
                else:
                    self._find_index = -1
                    self.model.clear_find_marks()
            self._sync_model(full=True)
            self._notify(plain_dirty=True)

    def queue_stream(self, text: str) -> bool:
        if not text:
            return False
        self._pending_chunks.append(text)
        self._pending_size += len(text)
        if self._pending_size > STREAM_MAX_BUFFER_SIZE:
            while self._pending_chunks and self._pending_size > STREAM_MAX_BUFFER_SIZE:
                dropped = self._pending_chunks.popleft()
                self._pending_size -= len(dropped)
            self._pending_size = max(0, self._pending_size)
        return self._pending_size >= STREAM_MAX_CHARS_PER_FLUSH

    def take_pending(self, *, force_all: bool = False) -> str:
        if not self._pending_chunks:
            return ""
        if force_all or self._pending_size <= STREAM_MAX_CHARS_PER_FLUSH:
            chunks = list(self._pending_chunks)
            self._pending_chunks.clear()
            self._pending_size = 0
            return "".join(chunks)

        collected: list[str] = []
        collected_size = 0
        while self._pending_chunks and collected_size < STREAM_MAX_CHARS_PER_FLUSH:
            chunk = self._pending_chunks.popleft()
            remaining = STREAM_MAX_CHARS_PER_FLUSH - collected_size
            if len(chunk) <= remaining:
                collected.append(chunk)
                collected_size += len(chunk)
                continue
            collected.append(chunk[:remaining])
            self._pending_chunks.appendleft(chunk[remaining:])
            collected_size += remaining
            break
        self._pending_size = max(0, self._pending_size - collected_size)
        text = "".join(collected)
        # 不要切在未完成的 ESC/CSI 中间。解析器虽然会留尾巴，
        # 但序列中途被切开、之后又被丢掉，这段就会丢失。
        hold = self._unfinished_escape_suffix(text)
        if hold and len(hold) < len(text):
            text = text[: -len(hold)]
            self._pending_chunks.appendleft(hold)
            self._pending_size += len(hold)
        return text

    @staticmethod
    def _unfinished_escape_suffix(text: str) -> str:
        esc = text.rfind("\x1b")
        if esc < 0:
            return ""
        tail = text[esc:]
        if len(tail) == 1:
            return tail
        leader = tail[1]
        if leader == "[" and not any("@" <= ch <= "~" for ch in tail[2:]):
            return tail
        if leader == "]" and "\x07" not in tail and "\x1b\\" not in tail:
            return tail
        if leader in ("(", ")", "*", "+", "-", ".", "/") and len(tail) < 3:
            return tail
        return ""

    def discard_pending(self) -> None:
        self._pending_chunks.clear()
        self._pending_size = 0

    @property
    def has_pending(self) -> bool:
        return bool(self._pending_chunks)

    @property
    def pending_size(self) -> int:
        return self._pending_size

    def flush_interval_ms(self) -> int:
        return HIGH_VOLUME_FLUSH_MS if self._high_volume else STREAM_FLUSH_INTERVAL_MS

    @property
    def high_volume(self) -> bool:
        return self._high_volume

    def set_high_volume(self, enabled: bool) -> None:
        self._high_volume = bool(enabled)

    def flush_stream(self, *, force_all: bool = False) -> bool:
        text = self.take_pending(force_all=force_all)
        if not text:
            return False
        self._write_output(text)
        return True

    def append_output(self, text: str) -> None:
        if text:
            self._write_output(text)

    def _write_output(self, text: str) -> None:
        first, last = self.parser.feed(text)
        removed = self.buffer.ensure_room()
        full = bool(self.buffer.full_refresh)
        if full:
            first_changed = 0
            last_changed = max(0, self.buffer.line_count - 1)
            self.buffer.full_refresh = False
        else:
            first_changed = max(0, first - removed) if first >= 0 else 0
            last_changed = max(first_changed, last - removed) if last >= 0 else first_changed
        self._stamp_highlights(first_changed, last_changed)
        self._sync_model(
            first_changed=first_changed,
            full=full,
            removed_head=0 if full else removed,
        )
        self._emit_parser_responses()
        if self._find_query:
            self._update_find_matches(
                first_changed,
                last_changed,
                removed_head=0 if full else removed,
                full=full,
            )
        # 这里不要重建整份纯文本——宿主用廉价的脏标记。
        self._notify(plain_dirty=True)

    def write_prompt_text(self, text: str) -> None:
        if not text:
            return
        self.buffer.write_prompt(text, self.prompt_color)
        removed = self.buffer.ensure_room()
        self._sync_model(
            first_changed=max(0, self.buffer.line_count - 1 - removed),
            removed_head=removed,
        )
        self._notify()

    def write_user_command(self, command: str) -> None:
        if not command:
            return
        self.buffer.write_user_command(command, self.prompt_color)
        removed = self.buffer.ensure_room()
        self._sync_model(
            first_changed=max(0, self.buffer.line_count - 1 - removed),
            removed_head=removed,
        )
        self._notify()

    def write_newline(self) -> None:
        self.buffer.newline()
        removed = self.buffer.ensure_room()
        self._sync_model(
            first_changed=max(0, self.buffer.line_count - 1 - removed),
            removed_head=removed,
        )
        self._notify()

    def echo_command_line(self, prompt: str, command: str) -> None:
        """先画出已提交的提示符和命令，再换行。"""
        # 只有最后一两行变了——first_changed 绝不能是 0（以前会做 O(n) 克隆）。
        start = max(0, self.buffer.line_count - 1)
        if self.buffer.needs_leading_newline_before_prompt():
            if self.buffer.current().plain():
                self.buffer.newline()
        if prompt:
            self.buffer.write_prompt(prompt, self.prompt_color)
        if command:
            self.buffer.write_user_command(command, self.prompt_color)
        self.buffer.newline()
        removed = self.buffer.ensure_room()
        first_changed = max(0, start - removed)
        self._sync_model(
            first_changed=first_changed,
            removed_head=removed,
        )
        self._notify(plain_dirty=True)

    def clear(self) -> None:
        self.discard_pending()
        self.parser.reset()
        self.buffer.clear()
        self._sync_model(full=True)
        self.clear_find()
        self._notify()

    def plain_text(self) -> str:
        return self.buffer.plain_text()

    def needs_prompt_leading_newline(self) -> bool:
        return self.buffer.needs_leading_newline_before_prompt()

    def trim_trailing_blank_lines(self, max_blanks: int = 1) -> int:
        removed = self.buffer.trim_trailing_blank_lines(max_blanks)
        if removed:
            self._sync_model(
                first_changed=max(0, self.buffer.line_count - 1),
                removed_head=0,
            )
            self._notify(plain_dirty=True)
        return removed

    def reset_output_style(self) -> None:
        self.parser.reset()

    def add_history_entry(self, command: str) -> None:
        normalized = str(command).strip()
        if normalized and (not self.history or self.history[-1] != normalized):
            self.history.append(normalized)
        self.history_index = len(self.history)
        self._history_draft = ""

    def history_previous(self, draft: str) -> str | None:
        if not self.history:
            return None
        if self.history_index >= len(self.history):
            self._history_draft = str(draft or "")
        self.history_index = max(0, self.history_index - 1)
        return self.history[self.history_index]

    def history_next(self) -> str | None:
        if not self.history or self.history_index >= len(self.history):
            return None
        self.history_index = min(len(self.history), self.history_index + 1)
        if self.history_index == len(self.history):
            draft = self._history_draft
            self._history_draft = ""
            return draft
        return self.history[self.history_index]

    @classmethod
    def default_highlighting_config(cls) -> dict[str, object]:
        return {
            "enabled": True,
            "rules": {
                "error": list(PLAIN_ERROR_TOKENS),
                "warn": list(PLAIN_WARN_TOKENS),
                "success": list(PLAIN_SUCCESS_TOKENS),
                "meta_prefixes": list(PLAIN_META_PREFIXES),
            },
            "colors": {
                scheme_name: {
                    severity: str(color_map[severity])
                    for severity in PLAIN_HIGHLIGHT_COLOR_KEYS
                }
                for scheme_name, color_map in PLAIN_LINE_COLORS.items()
            },
        }

    @staticmethod
    def _normalize_highlighting_tokens(raw_value: object, default_values: list[str]) -> list[str]:
        use_default = raw_value is None or not isinstance(raw_value, (str, list, tuple, set))
        source = default_values if use_default else raw_value
        if isinstance(source, str):
            items = source.replace("\r\n", "\n").replace(",", "\n").replace(";", "\n").split("\n")
        else:
            items = list(source)
        normalized: list[str] = []
        seen: set[str] = set()
        for item in items:
            text = str(item).strip()
            if not text:
                continue
            folded = text.casefold()
            if folded in seen:
                continue
            seen.add(folded)
            normalized.append(text)
        if normalized or not use_default:
            return normalized
        return list(default_values)

    @classmethod
    def normalize_highlighting_config(cls, config: object | None) -> dict[str, object]:
        defaults = cls.default_highlighting_config()
        raw_config = config if isinstance(config, dict) else {}
        raw_rules = raw_config.get("rules", {}) if isinstance(raw_config.get("rules"), dict) else {}
        raw_colors = raw_config.get("colors", {}) if isinstance(raw_config.get("colors"), dict) else {}
        colors: dict[str, dict[str, str]] = {}
        default_colors = defaults["colors"]
        if not isinstance(default_colors, dict):
            default_colors = {}
        for scheme_name in TERMINAL_COLOR_SCHEMES:
            default_scheme = default_colors.get(scheme_name, PLAIN_LINE_COLORS.get(scheme_name, {}))
            raw_scheme = raw_colors.get(scheme_name, {}) if isinstance(raw_colors.get(scheme_name), dict) else {}
            colors[scheme_name] = {
                severity: str(raw_scheme.get(severity) or default_scheme.get(severity, "#000000"))
                for severity in PLAIN_HIGHLIGHT_COLOR_KEYS
            }
        default_rules = defaults["rules"]
        if not isinstance(default_rules, dict):
            default_rules = {}
        rules = {
            "error": cls._normalize_highlighting_tokens(raw_rules.get("error"), list(default_rules.get("error", []))),
            "warn": cls._normalize_highlighting_tokens(raw_rules.get("warn"), list(default_rules.get("warn", []))),
            "success": cls._normalize_highlighting_tokens(
                raw_rules.get("success"), list(default_rules.get("success", []))
            ),
            "meta_prefixes": cls._normalize_highlighting_tokens(
                raw_rules.get("meta_prefixes"),
                list(default_rules.get("meta_prefixes", [])),
            ),
        }
        return {
            "enabled": bool(raw_config.get("enabled", defaults["enabled"])),
            "rules": rules,
            "colors": colors,
        }

    def apply_highlighting_config(self, config: object | None) -> dict[str, object]:
        self._highlighting_config = self.normalize_highlighting_config(config)
        self._refresh_highlighting_runtime_cache()
        self._restamp_all_highlights()
        return self.current_highlighting_config()

    def current_highlighting_config(self) -> dict[str, object]:
        return self.normalize_highlighting_config(self._highlighting_config)

    def _refresh_highlighting_runtime_cache(self) -> None:
        rules = self._highlighting_config.get("rules", {})
        if not isinstance(rules, dict):
            rules = {}
        self._highlighting_match_cache = {
            "error": tuple(str(t).casefold() for t in rules.get("error", []) if str(t).strip()),
            "warn": tuple(str(t).casefold() for t in rules.get("warn", []) if str(t).strip()),
            "success": tuple(str(t).casefold() for t in rules.get("success", []) if str(t).strip()),
            "meta_prefixes": tuple(
                str(t).casefold() for t in rules.get("meta_prefixes", []) if str(t).strip()
            ),
        }
        self._highlighting_enabled = bool(self._highlighting_config.get("enabled", True))
        self._highlighting_has_rules = any(
            self._highlighting_match_cache[key]
            for key in ("error", "warn", "success", "meta_prefixes")
        )
        needles: list[str] = []
        for key in ("error", "warn", "success"):
            needles.extend(self._highlighting_match_cache.get(key, ()))
        self._highlighting_needles = tuple(needles)

    def highlight_color(self, severity: str) -> str:
        colors = self._highlighting_config.get("colors", {})
        if isinstance(colors, dict):
            scheme_map = colors.get(self.scheme_name) or colors.get("workbench") or {}
            if isinstance(scheme_map, dict):
                value = str(scheme_map.get(severity) or "")
                if value:
                    return value
        fallback = PLAIN_LINE_COLORS.get(self.scheme_name) or PLAIN_LINE_COLORS["workbench"]
        return str(fallback.get(severity, "#334155"))

    def _collect_keyword_spans(self, text: str) -> list[tuple[int, int, str]]:
        if not text or not self._highlighting_enabled or not self._highlighting_has_rules:
            return []
        candidates: list[tuple[int, int, str, int]] = []
        priority = {"error": 0, "warn": 1, "success": 2, "meta": 3}
        lowered = text.casefold()
        # 快速拒绝：大多数 `ls` / 日志行根本对不上严重级别词。
        if self._highlighting_needles and not any(token in lowered for token in self._highlighting_needles):
            stripped = text.lstrip()
            if stripped:
                stripped_lower = stripped.casefold()
                if not any(
                    prefix and stripped_lower.startswith(prefix)
                    for prefix in self._highlighting_match_cache.get("meta_prefixes", ())
                ):
                    return []
            else:
                return []
        for severity in ("error", "warn", "success"):
            for token in self._highlighting_match_cache.get(severity, ()):
                if not token:
                    continue
                start = 0
                token_len = len(token)
                while True:
                    idx = lowered.find(token, start)
                    if idx < 0:
                        break
                    if self._is_keyword_boundary(text, idx, idx + token_len):
                        candidates.append((idx, idx + token_len, severity, priority[severity]))
                    start = idx + max(1, token_len)
        stripped = text.lstrip()
        lead = len(text) - len(stripped)
        if stripped:
            stripped_lower = stripped.casefold()
            for prefix in self._highlighting_match_cache.get("meta_prefixes", ()):
                if prefix and stripped_lower.startswith(prefix):
                    candidates.append((lead, lead + len(prefix), "meta", priority["meta"]))
        if not candidates:
            return []
        candidates.sort(key=lambda item: (item[0], item[3], -(item[1] - item[0])))
        accepted: list[tuple[int, int, str]] = []
        occupied_until = -1
        for start, end, severity, _prio in candidates:
            if start < occupied_until or end <= start:
                continue
            accepted.append((start, end, severity))
            occupied_until = end
        return accepted

    @staticmethod
    def _is_keyword_boundary(text: str, start: int, end: int) -> bool:
        """不要把 `mcu_ready` 里的 `ready` 点亮——那样会把一列拆开，
        剩下的单元格就和 `ls` 对不齐。
        """
        if start > 0 and _is_keyword_word_char(text[start - 1]):
            return False
        if end < len(text) and _is_keyword_word_char(text[end]):
            return False
        return True

    def _stamp_line_highlights(self, line) -> None:
        for run in line.runs:
            run.highlight = None
        if line.is_prompt or line.is_user_input or line.has_ansi:
            return
        spans = self._collect_keyword_spans(line.plain())
        if spans:
            line.apply_keyword_highlights(spans)

    def _stamp_highlights(self, first: int, last: int) -> None:
        if not self.buffer.lines:
            return
        start = max(0, first)
        end = min(len(self.buffer.lines) - 1, max(start, last))
        for i in range(start, end + 1):
            self._stamp_line_highlights(self.buffer.lines[i])

    def _restamp_all_highlights(self) -> None:
        if not self.buffer.lines:
            return
        self._stamp_highlights(0, len(self.buffer.lines) - 1)
        self._sync_model(first_changed=0, full=False)
        self._notify(plain_dirty=True)

    def set_find_query(self, query: str) -> tuple[int, int]:
        self._find_query = str(query or "")
        self._rebuild_find_matches()
        if self._find_matches:
            self._find_index = 0
            self._publish_find_marks()
            return 1, len(self._find_matches)
        self._find_index = -1
        self.model.clear_find_marks()
        return 0, 0

    def find_next(self) -> tuple[int, int]:
        if not self._find_matches:
            return 0, 0
        self._find_index = (self._find_index + 1) % len(self._find_matches)
        self._publish_find_marks()
        return self._find_index + 1, len(self._find_matches)

    def find_previous(self) -> tuple[int, int]:
        if not self._find_matches:
            return 0, 0
        self._find_index = (self._find_index - 1) % len(self._find_matches)
        self._publish_find_marks()
        return self._find_index + 1, len(self._find_matches)

    def clear_find(self) -> None:
        self._find_query = ""
        self._find_matches = []
        self._find_matches_truncated = False
        self._find_index = -1
        self.model.clear_find_marks()

    def current_find_selection(self) -> dict[str, int]:
        if self._find_index < 0 or self._find_index >= len(self._find_matches):
            return {"line": -1, "start": 0, "length": 0}
        line, start, end = self._find_matches[self._find_index]
        return {"line": line, "start": start, "length": end - start}

    def find_marks(self) -> dict[int, list[tuple[int, int, bool]]]:
        marks: dict[int, list[tuple[int, int, bool]]] = {}
        if not self._find_query or not self._find_matches:
            return marks
        for i, (line, start, end) in enumerate(self._find_matches):
            marks.setdefault(line, []).append((start, end - start, i == self._find_index))
        return marks

    def _rebuild_find_matches(self) -> None:
        matches = self._scan_find_matches(0, len(self.buffer.lines) - 1, limit=2001)
        self._find_matches_truncated = len(matches) > 2000
        self._find_matches = matches[:2000]

    def _scan_find_matches(
        self,
        first: int,
        last: int,
        *,
        limit: int = 2001,
    ) -> list[tuple[int, int, int]]:
        query = self._find_query
        matches: list[tuple[int, int, int]] = []
        if not query or not self.buffer.lines:
            return matches
        start = max(0, int(first))
        end = min(len(self.buffer.lines) - 1, max(start, int(last)))
        q = query.casefold()
        for i in range(start, end + 1):
            line = self.buffer.lines[i]
            plain = line.plain()
            if not plain:
                continue
            hay = plain.casefold()
            pos = 0
            while True:
                found = hay.find(q, pos)
                if found < 0:
                    break
                matches.append((i, found, found + len(query)))
                pos = found + max(1, len(query))
                if len(matches) >= limit:
                    return matches
        return matches

    def _update_find_matches(
        self,
        first_changed: int,
        last_changed: int,
        *,
        removed_head: int = 0,
        full: bool = False,
    ) -> None:
        old_index = self._find_index
        selected = (
            self._find_matches[old_index]
            if 0 <= old_index < len(self._find_matches)
            else None
        )
        removed_head = max(0, int(removed_head))
        first = max(0, int(first_changed))
        last = min(
            max(0, len(self.buffer.lines) - 1),
            max(first, int(last_changed)),
        )

        # 一旦封顶，严格晚于最后一条已记录匹配的输出，
        # 不会影响可见的 2000 条结果。头部删除或更早的重写会有影响，
        # 这些少见情况故意退回全量扫描。
        if self._find_matches_truncated and not full:
            last_recorded_line = self._find_matches[-1][0] if self._find_matches else -1
            if removed_head == 0 and first > last_recorded_line:
                return
            full = True

        if full:
            self._rebuild_find_matches()
        else:
            shifted: list[tuple[int, int, int]] = []
            if selected is not None:
                selected = (selected[0] - removed_head, selected[1], selected[2])
                if selected[0] < 0:
                    selected = None
            for line, start, end in self._find_matches:
                line -= removed_head
                if line < 0 or first <= line <= last:
                    continue
                shifted.append((line, start, end))
            changed = self._scan_find_matches(first, last, limit=2001)
            merged = sorted((*shifted, *changed))
            self._find_matches_truncated = len(merged) > 2000
            self._find_matches = merged[:2000]

        if not self._find_matches:
            self._find_index = -1
            self.model.clear_find_marks()
            return
        if selected is not None and selected in self._find_matches:
            self._find_index = self._find_matches.index(selected)
        else:
            self._find_index = min(max(0, old_index), len(self._find_matches) - 1)
        self._publish_find_marks()

    def _publish_find_marks(self) -> None:
        marks: dict[int, list[tuple[int, int, bool]]] = {}
        for i, (line, start, end) in enumerate(self._find_matches):
            is_cur = i == self._find_index
            marks.setdefault(line, []).append((start, end - start, is_cur))
        self.model.set_find_marks(marks)

    def _emit_parser_responses(self) -> None:
        take = getattr(self.parser, "take_responses", None)
        if take is None:
            return
        for reply in take():
            if reply and self.on_terminal_response is not None:
                self.on_terminal_response(reply)

    def _sync_model(self, **kwargs) -> None:
        if not self.model_sync_enabled:
            return
        self.model.sync_from_buffer(self.buffer, **kwargs)

    def _notify(self, *, plain_dirty: bool = True) -> None:
        if self.on_content_changed is not None:
            self.on_content_changed(plain_dirty=plain_dirty)
