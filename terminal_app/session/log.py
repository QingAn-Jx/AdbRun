"""终端会话日志写入、ANSI 清洗、刷新和旧日志清理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import time
from uuid import uuid4


SESSION_LOG_RETENTION = 30
SESSION_LOG_FLUSH_INTERVAL_SEC = 0.25
SESSION_LOG_MKDIR_FAILURE_COOLDOWN_SEC = 5.0  # mkdir 失败后 5s 内不再重试
ANSI_LOG_CSI_PATTERN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ANSI_LOG_OSC_PATTERN = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
ANSI_LOG_SEQUENCE_PATTERN = re.compile(
    rf"(?:{ANSI_LOG_CSI_PATTERN.pattern}|{ANSI_LOG_OSC_PATTERN.pattern})"
)


class SessionLogger:
    """按窗口实例维护一份终端日志，负责补时间戳、清 ANSI 和定期落盘。"""

    def __init__(self, logs_dir: Path, window_instance_label: str) -> None:
        self.logs_dir = logs_dir
        self.window_instance_label = window_instance_label
        self.path: Path | None = None
        self._handle = None
        self._last_flush_at = 0.0
        self._line_needs_timestamp = True
        self._ansi_buffer = ""
        self._mkdir_failed_at = 0.0

    def ensure(self) -> None:
        """按需创建当次会话日志文件；目录创建失败会在冷却期内不再重试。

        文件名带时间戳、窗口标识和 8 位随机后缀，同名会话不会互相覆盖。
        """
        if self.path is not None:
            return

        now = time.monotonic()
        if self._mkdir_failed_at > 0 and now - self._mkdir_failed_at < SESSION_LOG_MKDIR_FAILURE_COOLDOWN_SEC:
            return

        try:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            self._mkdir_failed_at = now
            self.path = None
            return

        self._mkdir_failed_at = 0.0

        started_at = datetime.now()
        session_name = (
            f"adb_terminal_{started_at.strftime('%Y%m%d_%H%M%S')}_"
            f"{self.window_instance_label}_{uuid4().hex[:8]}.log"
        )
        session_path = self.logs_dir / session_name
        header = [
            "=== ADB Terminal Session Log ===\n",
            f"window_instance: {self.window_instance_label}\n",
            f"started_at: {started_at.strftime('%Y-%m-%d %H:%M:%S')}\n",
            "line_format: [YYYY-MM-DD HH:MM:SS.mmm] data\n",
            f"cwd: {Path.cwd()}\n",
            f"log_file: {session_path}\n",
            "\n",
        ]
        try:
            session_path.write_text("".join(header), encoding="utf-8")
        except OSError:
            self.path = None
            return

        self.path = session_path
        self._line_needs_timestamp = True
        try:
            self._handle = session_path.open("a", encoding="utf-8")
            self._last_flush_at = time.monotonic()
        except OSError:
            self._handle = None
        self.prune()

    def start_new(self) -> None:
        """关掉当前日志另起一份（新会话 / 手动分割时用），状态一并重置。"""
        self.close()
        self.path = None
        self._last_flush_at = 0.0
        self._line_needs_timestamp = True
        self._ansi_buffer = ""
        self.ensure()

    def append(self, text: str) -> None:
        """写一段文本；每行前补时间戳，写失败只跳过不抛（日志不能拖垮终端）。"""
        if not text:
            return

        self.ensure()
        if self._handle is None:
            return

        try:
            self._handle.write(self._format_lines(text))
        except OSError:
            return

    def append_event(self, message: str) -> None:
        """记一条应用事件（连接、断开、错误提示之类），自动补换行。"""
        self.append(f"{message}\n")

    def append_command(self, command: str) -> None:
        """记一条用户发出的命令。"""
        self.append(f"{command}\n")

    def append_terminal_text(self, text: str) -> None:
        """记终端原始输出：先清 ANSI 和控制字符，清完为空就不写。"""
        stripped = self._strip_ansi(text)
        if stripped:
            self.append(stripped)

    def flush(self, *, force: bool = False) -> None:
        """落盘；默认按间隔限流，`force=True`（关闭窗口、崩溃兜底）时立即刷。"""
        if self._handle is None:
            return
        now = time.monotonic()
        if not force and now - self._last_flush_at < SESSION_LOG_FLUSH_INTERVAL_SEC:
            return
        try:
            self._handle.flush()
        except OSError:
            return
        self._last_flush_at = now

    def close(self) -> None:
        """刷盘并关闭句柄；已关闭或出错都安静返回。"""
        handle = self._handle
        self._handle = None
        if handle is None:
            return
        try:
            handle.flush()
        except OSError:
            pass
        try:
            handle.close()
        except OSError:
            pass

    def prune(self) -> None:
        """只保留最近 SESSION_LOG_RETENTION 份会话日志，更早的删掉。"""
        try:
            log_files = sorted(
                self.logs_dir.glob("adb_terminal_*.log"),
                key=lambda item: item.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return

        for stale_path in log_files[SESSION_LOG_RETENTION:]:
            try:
                stale_path.unlink()
            except OSError:
                continue

    def _format_lines(self, text: str) -> str:
        """给每个逻辑行加上 `[时间戳] ` 前缀；跨多次 append 的半行不会重复加。

        终端输出常被切成碎片，所以用 `_line_needs_timestamp` 记住“当前行还没开头”。
        """
        if not text:
            return ""

        output: list[str] = []
        for chunk in text.splitlines(keepends=True):
            if self._line_needs_timestamp:
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                output.append(f"[{timestamp}] ")
                self._line_needs_timestamp = False
            output.append(chunk)
            if chunk.endswith(("\n", "\r")):
                self._line_needs_timestamp = True
        return "".join(output)

    def _pending_ansi_suffix(self, text: str) -> str:
        """取出结尾那个还没收全的转义序列，留到下次拼接。

        例如本批数据以 `\\x1b[3` 结尾，直接删会漏掉半截，先缓存等后续字符再一起处理。
        """
        last_escape_index = text.rfind("\x1b")
        if last_escape_index == -1:
            return ""

        suffix = text[last_escape_index:]
        if len(suffix) == 1:
            return suffix

        leader = suffix[1]
        if leader == "[":
            return "" if ANSI_LOG_CSI_PATTERN.match(suffix) else suffix
        if leader == "]":
            return "" if ANSI_LOG_OSC_PATTERN.match(suffix) else suffix
        return ""

    def _strip_ansi(self, text: str) -> str:
        """清掉 ANSI 序列并把退格/回车规整成纯文本，跨批次的半个序列会缓存到下次。"""
        if not text and not self._ansi_buffer:
            return ""

        combined = f"{self._ansi_buffer}{text}"
        self._ansi_buffer = self._pending_ansi_suffix(combined)
        if self._ansi_buffer:
            combined = combined[: -len(self._ansi_buffer)]
        return self._normalize_control_chars(ANSI_LOG_SEQUENCE_PATTERN.sub("", combined))

    def _normalize_control_chars(self, text: str) -> str:
        """把终端的 \\b 和 \\r 折算成结果文本：退格删一个字符，回车丢掉（不覆盖整行）。"""
        if not text or ("\b" not in text and "\r" not in text):
            return text

        output: list[str] = []
        for char in text:
            if char == "\b":
                if output and output[-1] not in ("\n", "\r"):
                    output.pop()
                continue
            if char == "\r":
                continue
            output.append(char)
        return "".join(output)
