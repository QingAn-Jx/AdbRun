"""Shell/PTY 进程控制、ADB 探测和命令执行调度。"""

from __future__ import annotations

import locale
import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from threading import Event
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QThread, QTimer, Qt, Signal

from ..app_meta import APP_NAME, APP_ROOT_PATH
from ..devices.adb import (
    AdbDevice,
    AdbStatus,
    apply_windows_registry_environment,
    deduplicate_paths,
    detect_adb_status,
    list_adb_devices,
    read_windows_registry_path,
)
from .command import (
    command_expects_utf8_output,
    command_tokens,
    is_interactive_adb_shell_command,
    is_interactive_repl_command,
    is_windows_batch_command,
    command_needs_adb_qualify,
    normalize_interactive_repl_command,
    normalize_windows_shell_command,
    qualify_adb_executables,
    quote_cmd_injected_line,
    sanitize_shell_command_text,
)
from backend.terminal.cell_width import text_cell_width
from .output import (
    PTY_CURSOR_POSITION_PATTERN,
    PTY_PRIMARY_DA_PATTERN,
    PTY_STATUS_REPORT_PATTERN,
    decode_output_bytes,
    has_prompt_prefix_content,
    has_visible_pty_prompt_text,
    repair_pty_utf8_mojibake,
    split_trailing_line_break,
)

PROMPT_TOKEN = "__PYSIDE6_PROMPT__"
# 回放回显在输出流里的占位符。写进 stdout_buffer 后由 _append_output_text
# 在正确位置改发 replayed_command_echoed，让宿主按自己的光标补画。
REPLAY_ECHO_TOKEN_PREFIX = "\x00__ADBRUN_REPLAY_ECHO__:"
REPLAY_ECHO_TOKEN_SUFFIX = "\x00"
_REPLAY_ECHO_SPLIT_RE = re.compile(
    re.escape(REPLAY_ECHO_TOKEN_PREFIX) + r"(.*?)" + re.escape(REPLAY_ECHO_TOKEN_SUFFIX)
)
DEFAULT_PTY_COLUMNS = 120
DEFAULT_PTY_ROWS = 30
MIN_PTY_COLUMNS = DEFAULT_PTY_COLUMNS
MAX_PTY_COLUMNS = 512
PTY_INJECT_MARGIN = 8
PTY_SPAWN_FALLBACK_MS = 8000
PTY_PROMPT_FALLBACK_MS = 1200
# 命令运行中按键是原样写进 ConPTY 的。CMD 会等进程退出后才回放这些按键，
# 回显紧跟在提示符后面。先扣住提示符，等回显到达（或确认没有回显）再放行。
PTY_TYPETAHEAD_PROMPT_HOLD_MS = 400


def pty_columns_for_viewport(viewport_columns: int) -> int:
    """给 CMD 换行用的 ConPTY 宽度。不要跟着半成品或过窄的视口走。

    首帧画布可能只有大约 40 列。ConPTY 若缩到同样宽度，CMD 会把当前提示符
    的换行宽度钉死，后面注入的命令会变成 ``\\radb``。宽度下限保持 120 列；
    界面仍按自己的网格做视觉换行。
    """
    return max(MIN_PTY_COLUMNS, min(MAX_PTY_COLUMNS, int(viewport_columns or MIN_PTY_COLUMNS)))


def command_inject_columns(prompt: str, command: str, viewport_columns: int) -> int:
    """注入一行命令时，避免 CMD 中途换行所需的列数。

    ConPTY 按显示单元换行。``len()`` 会少算中文（行走 = 4 格、2 个字符）。
    被折断的片段会当成另一条命令提交，于是 CMD 报 ``adb`` 不是可识别的程序，
    屏幕上却仍是完整的一行。
    """
    needed = text_cell_width(prompt or "") + text_cell_width(command or "") + PTY_INJECT_MARGIN
    return min(
        MAX_PTY_COLUMNS,
        max(pty_columns_for_viewport(viewport_columns), needed),
    )


def default_shell_working_directory() -> str:
    """为新的 shell 会话挑一个用户熟悉的启动目录。"""
    candidates: list[Path] = []
    if os.name == "nt":
        username = os.environ.get("USERNAME", "").strip()
        if username:
            candidates.append(Path("C:/Users") / username)
        user_profile = os.environ.get("USERPROFILE", "").strip()
        if user_profile:
            candidates.append(Path(user_profile))
    candidates.append(Path.home())
    candidates.append(Path.cwd())

    for candidate in candidates:
        try:
            resolved = candidate.expanduser()
            if resolved.is_dir():
                return str(resolved)
        except OSError:
            continue
    return str(Path.cwd())


def windows_shell_program() -> str:
    """为冻结后的 GUI 启动返回一条稳定的 Windows 命令行路径。"""

    candidates: list[Path] = []
    comspec = os.environ.get("COMSPEC", "").strip()
    if comspec:
        candidates.append(Path(comspec))
    system_root = os.environ.get("SystemRoot", "").strip() or os.environ.get("WINDIR", "").strip()
    if system_root:
        candidates.append(Path(system_root) / "System32" / "cmd.exe")
    candidates.append(Path("C:/Windows/System32/cmd.exe"))

    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return "cmd.exe"


def _winpty_child_pid(process) -> int:
    """尽量拿到 PTY 里正在跑的进程 PID。"""
    if process is None:
        return 0
    for candidate in (process, getattr(process, "pty", None)):
        if candidate is None:
            continue
        try:
            value = int(getattr(candidate, "pid", 0) or 0)
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            return value
    return 0


def _send_windows_ctrl_c(pid: int) -> bool:
    """从无控制台的窗口宿主向控制台进程树投递 CTRL_C_EVENT。

    源码运行会继承 python.exe 的控制台，ConPTY 已经能看到 ``\\x03``。
    冻结且 ``console=False`` 的构建没有控制台；必须先 AttachConsole，
    GenerateConsoleCtrlEvent 才能送到 cmd / adb / ping。
    """
    if os.name != "nt" or pid <= 0 or not getattr(sys, "frozen", False):
        return False
    try:
        import ctypes
    except Exception:
        return False

    kernel32 = ctypes.windll.kernel32
    ctrl_c_event = 0
    attached = False
    sent = False
    try:
        if not kernel32.AttachConsole(pid):
            return False
        attached = True
        # 本进程忽略 CTRL_C，避免我们发出的事件把窗口宿主一起干掉。
        # 处理函数要留到事件有机会落到子进程之后再撤。
        kernel32.SetConsoleCtrlHandler(None, True)
        sent = bool(kernel32.GenerateConsoleCtrlEvent(ctrl_c_event, 0))
        time.sleep(0.05)
        return sent
    except Exception:
        return False
    finally:
        if attached:
            try:
                kernel32.SetConsoleCtrlHandler(None, False)
            except Exception:
                pass
            try:
                kernel32.FreeConsole()
            except Exception:
                pass


def _token_suffix_length(text: str, token: str) -> int:
    """返回 text 末尾中仍可能拼成完整 token 的最长前缀长度。"""
    max_suffix = min(len(text), len(token) - 1)
    for length in range(max_suffix, 0, -1):
        if text.endswith(token[:length]):
            return length
    return 0


class AdbDetectionWorker(QObject):
    """把耗时的 ADB 探测放到 UI 线程之外。"""

    finished = Signal(int, object, object, object)

    def __init__(
        self,
        search_path: str,
        *,
        include_drive_scan: bool,
        list_devices: bool = False,
        generation: int = 0,
    ) -> None:
        super().__init__()
        self.search_path = search_path
        self.include_drive_scan = include_drive_scan
        self.list_devices = list_devices
        self.generation = generation
        self._cancel_event = Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        error = ""
        try:
            status = detect_adb_status(self.search_path, include_drive_scan=self.include_drive_scan)
            devices: tuple[AdbDevice, ...] = ()
            # 仅在明确要求时执行 adb devices；路径探测本身不应触发设备列表查询。
            if self.list_devices and status.path and not self._cancel_event.is_set():
                devices = tuple(
                    list_adb_devices(
                        status.path,
                        search_path=self.search_path,
                        timeout_sec=12,
                        cancel_event=self._cancel_event,
                        raise_on_error=True,
                    )
                )
        except Exception as exc:
            if "status" not in locals():
                status = AdbStatus(found=False, path=None, source=None)
            devices = ()
            error = str(exc) or exc.__class__.__name__
        self.finished.emit(self.generation, status, devices, error)


class DeviceRefreshWorker(QObject):
    """在 UI 线程之外刷新已连接设备列表。"""

    finished = Signal(int, object, object)

    def __init__(self, adb_path: str | None, search_path: str, generation: int = 0) -> None:
        super().__init__()
        self.adb_path = adb_path
        self.search_path = search_path
        self.generation = generation
        self._cancel_event = Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        error = ""
        try:
            devices: tuple[AdbDevice, ...] = ()
            if self.adb_path and not self._cancel_event.is_set():
                # 冷启动 adb server 本机实测可超过 5s；给足超时，避免误杀后锁 server。
                devices = tuple(
                    list_adb_devices(
                        self.adb_path,
                        search_path=self.search_path,
                        timeout_sec=12,
                        cancel_event=self._cancel_event,
                        raise_on_error=True,
                    )
                )
        except Exception as exc:
            devices = ()
            error = str(exc) or exc.__class__.__name__
        self.finished.emit(self.generation, devices, error)


class ShellController(QObject):
    """负责 shell 会话、提示符解析和 ADB 状态探测的控制器。"""

    output_received = Signal(str)
    retired_output_received = Signal(int, str)
    retired_output_finished = Signal(int)
    prompt_detected = Signal(str)
    # CMD 回放上键历史时的命令行。走这个信号让终端宿主本地补画，
    # 既保持行数与 CMD 屏幕一致，又不会落在错位的绝对坐标上。
    replayed_command_echoed = Signal(str)
    adb_status_changed = Signal(object)
    devices_changed = Signal(object)
    title_changed = Signal(str)
    session_finished = Signal(int)
    session_error = Signal(str)
    startup_trace = Signal(str)
    _subprocess_output_received = Signal(int, object)
    _subprocess_finished_received = Signal(int, int)
    _pty_output_received = Signal(int, object)
    _pty_finished_received = Signal(int, int)
    _pty_spawn_received = Signal(int, object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = self._create_process()

        self.stdout_buffer = ""
        self.ansi_buffer = ""
        self.last_prompt = ""
        self.restart_pending = False
        self.cached_registry_path = read_windows_registry_path()
        self.cached_adb_status = AdbStatus(found=False, path=None, source=None)
        self.cached_devices: tuple[AdbDevice, ...] = ()
        # PATH/环境探测只做一次；未找到也不要在每次启动 shell 时重复扫。
        self._adb_path_probe_done = False
        self.prompt_pattern = re.compile(re.escape(PROMPT_TOKEN) + r"([^\r\n]*>)")
        self._decode_pending_bytes = b""
        self._subprocess: subprocess.Popen | None = None
        self._subprocess_generation = 0
        self._subprocess_working_directory = default_shell_working_directory()
        self._pty_process = None
        self._pty_generation = 0
        self._pty_working_directory = default_shell_working_directory()
        self._pty_columns = DEFAULT_PTY_COLUMNS
        self._pty_rows = DEFAULT_PTY_ROWS
        self._pty_viewport_columns = DEFAULT_PTY_COLUMNS
        self._pty_skip_coalesce = threading.Event()
        # 延迟的 Ctrl+C 重试绝不能漏进新拉起的 shell。
        self._ctrl_c_sequence = 0
        # 为重建 shell 主动 kill 之后，QProcess 会发出 Crashed。
        # 这种预期停止要和真正的进程失败分开。
        self._expected_process_stop_until = 0.0
        self._pending_pty_command_echoes: deque[str] = deque()
        self._pending_pty_command_echo_buffer = ""
        self._pending_pty_echo_cursor_cleanup = False
        # CMD 历史里保存的是实际写进 PTY 的完整命令行（裸 adb 会
        # 被 qualify_adb_executables 换成全路径）。上键回放时用它识别回显。
        self._known_pty_command_texts: deque[str] = deque(maxlen=128)
        # 命令运行中是否有按键被原样转发。非交互命令退出后 CMD 会回放它们。
        self._pty_command_in_flight = False
        self._pty_typeahead_line_dirty = False
        self._pty_typeahead_enters = 0
        self._pty_typeahead_echo_pending = False
        self._pty_typeahead_echo_seen = False
        # 回显可能和提示符落在同一次读取里，且排在提示符匹配之前就被剥掉。
        # 记下时间，提示符到达时据此判断“回放已经在跑”。
        self._pty_unexpected_echo_at = 0.0
        self._held_prompt_text = ""
        self._pty_typeahead_prompt_timer = QTimer(self)
        self._pty_typeahead_prompt_timer.setSingleShot(True)
        self._pty_typeahead_prompt_timer.setInterval(PTY_TYPETAHEAD_PROMPT_HOLD_MS)
        self._pty_typeahead_prompt_timer.timeout.connect(self._on_typeahead_prompt_timeout)
        self._active_command = ""
        self._interactive_pty_command = ""
        self._qprocess_fallback_attempted = False
        self._pty_fallback_attempted = False
        self._qprocess_start_inflight = False
        self._winpty_ok: bool | None = None
        self._winpty_warm_started = False
        self._pty_spawn_inflight = 0
        self._pty_reader_generation = 0
        self._connect_pending = False
        self._pending_startup_commands: list[str] = []
        self._adb_detection_thread: QThread | None = None
        self._adb_detection_worker: AdbDetectionWorker | None = None
        self._adb_detection_generation = 0
        self._last_shell_start: tuple[str, list[str], str, QProcessEnvironment] | None = None
        self._startup_trace_active = False
        self._startup_trace_started_at = 0.0
        self._startup_trace_first_output_seen = False
        self._retired_processes: list[QProcess] = []
        self._retired_process_pending_bytes: dict[int, bytes] = {}
        self._retired_process_sinks: dict[int, int] = {}
        self._retired_subprocess_pending_bytes: dict[int, bytes] = {}
        self._retired_subprocess_sinks: dict[int, int] = {}
        self._retired_pty_sinks: dict[int, int] = {}
        self._retired_sink_refcounts: dict[int, int] = {}
        self._subprocess_output_received.connect(self._handle_subprocess_stdout)
        self._subprocess_finished_received.connect(self._handle_subprocess_finished)
        self._pty_output_received.connect(self._handle_pty_stdout, Qt.QueuedConnection)
        self._pty_finished_received.connect(self._handle_pty_finished, Qt.QueuedConnection)
        self._pty_spawn_received.connect(self._handle_pty_spawned, Qt.QueuedConnection)
        # 冻结包首次 import winpty/ConPTY 很慢，和 QML 加载叠在一起做。
        self.warm_pty_runtime()

    def _create_process(self) -> QProcess:
        process = QProcess(self)
        process.setProcessChannelMode(QProcess.MergedChannels)
        process.readyReadStandardOutput.connect(self._handle_stdout)
        process.started.connect(self._handle_started)
        process.finished.connect(self._handle_finished)
        process.errorOccurred.connect(self._handle_error)
        return process

    def _merged_path_with_adb(self, base_path: str, adb_path: str | None = None) -> str:
        target_path = adb_path or self.cached_adb_status.path
        if not target_path:
            return base_path

        adb_dir = os.path.dirname(target_path)
        merged = deduplicate_paths([adb_dir] + (base_path.split(os.pathsep) if base_path else []))
        return os.pathsep.join(merged)

    def _persist_detected_adb_path(self, adb_path: str | None) -> None:
        if not adb_path:
            return
        os.environ["PATH"] = self._merged_path_with_adb(os.environ.get("PATH", ""), adb_path)

    def apply_detection_result(
        self,
        status: AdbStatus,
        devices: tuple[AdbDevice, ...] | tuple = (),
        *,
        update_devices: bool = True,
    ) -> None:
        self.cached_adb_status = status
        self._adb_path_probe_done = True
        if status.path:
            self._persist_detected_adb_path(status.path)
            if update_devices:
                self.cached_devices = tuple(devices)
        elif update_devices:
            self.cached_devices = ()
        self.adb_status_changed.emit(self.cached_adb_status)
        if update_devices:
            self.devices_changed.emit(self.cached_devices)
        self._emit_window_title()

    def _emit_window_title(self) -> None:
        """根据当前 adb 状态刷新窗口标题。"""
        if self.cached_adb_status.path:
            title = f"{APP_NAME}  |  adb[{self.cached_adb_status.source}]: {self.cached_adb_status.path}"
        else:
            title = APP_NAME
        self.title_changed.emit(title)

    def set_terminal_size(self, columns: int, rows: int) -> None:
        viewport_columns = max(20, min(MAX_PTY_COLUMNS, int(columns or DEFAULT_PTY_COLUMNS)))
        safe_rows = max(5, int(rows or DEFAULT_PTY_ROWS))
        self._pty_viewport_columns = viewport_columns
        needed = pty_columns_for_viewport(viewport_columns)
        # 列数只增不减。缩到绘制宽度后，半成品大约 40 列的布局会让
        # CMD 把 ``adb`` 折成 ``\\radb``。
        safe_columns = max(self._pty_columns, needed)
        if safe_columns == self._pty_columns and safe_rows == self._pty_rows:
            return
        self._apply_pty_size(safe_columns, safe_rows)

    def _apply_pty_size(self, columns: int, rows: int) -> None:
        self._pty_columns = max(MIN_PTY_COLUMNS, min(MAX_PTY_COLUMNS, int(columns)))
        self._pty_rows = max(5, int(rows))
        if self._pty_process is None:
            return
        try:
            self._pty_process.setwinsize(self._pty_rows, self._pty_columns)
        except Exception:
            pass

    def _write_pty_commands(self, commands: list[str]) -> None:
        if self._pty_process is None or not commands:
            return
        self._remember_pty_command_texts(commands)
        self._clear_pty_typeahead_flags()
        self._pty_command_in_flight = True
        widest = max(commands, key=len)
        prompt = self.last_prompt or self.startup_prompt_text()
        needed = command_inject_columns(prompt, widest, self._pty_viewport_columns)
        if needed > self._pty_columns:
            self._apply_pty_size(needed, self._pty_rows)
            # setwinsize 不是同步的。还按旧宽度写入会把这一行折断，
            # CMD 执行的就是折下来的那一段。
            time.sleep(0.08)
        self._pty_process.write("".join(f"{item}\r" for item in commands))

    def refresh_adb_status(
        self,
        search_path: str | None = None,
        *,
        include_drive_scan: bool = False,
        force: bool = True,
    ) -> AdbStatus:
        """重新检测 adb，并把结果同步给界面。

        默认 force=True（手动检测）。启动环境注入应走 _ensure_adb_path，
        且不会调用 adb devices。
        """
        if not force and self._adb_path_probe_done:
            return self.cached_adb_status
        status = detect_adb_status(search_path, include_drive_scan=include_drive_scan)
        # 路径探测不改设备列表，避免顺带/反复 adb devices。
        self.apply_detection_result(status, update_devices=False)
        return self.cached_adb_status

    def describe_adb_detection(self) -> str:
        """手动探测 adb，并返回适合显示到终端区域的描述文本。"""
        status = self.refresh_adb_status(self.compose_search_path(), include_drive_scan=True)
        if status.found:
            return f"[adb detected] source={status.source} path={status.path}"
        return "[adb not found] checked PATH, registry PATH, Android SDK envs, common SDK paths and nearby drive scan."

    def refresh_connected_devices(
        self,
        search_path: str | None = None,
        *,
        include_drive_scan: bool = False,
        use_cached_status: bool = False,
    ) -> tuple[AdbDevice, ...]:
        """用当前已解析的 adb 可执行文件刷新已连接设备。"""

        base_path = search_path or self.compose_search_path()
        status = self.cached_adb_status if use_cached_status else self.refresh_adb_status(
            base_path,
            include_drive_scan=include_drive_scan,
        )
        if not status.path:
            self.cached_devices = ()
            self.devices_changed.emit(self.cached_devices)
            return self.cached_devices

        try:
            self.cached_devices = tuple(list_adb_devices(status.path, search_path=base_path, raise_on_error=True))
        except Exception as exc:
            self.cached_devices = ()
            self.devices_changed.emit(self.cached_devices)
            self.session_error.emit(f"ADB 设备刷新失败: {exc}")
            return self.cached_devices
        self.devices_changed.emit(self.cached_devices)
        return self.cached_devices

    def apply_device_list(self, devices: tuple[AdbDevice, ...] | tuple = ()) -> tuple[AdbDevice, ...]:
        self.cached_devices = tuple(devices)
        self.devices_changed.emit(self.cached_devices)
        return self.cached_devices

    def _decode_bytes(self, raw_bytes: bytes, *, final: bool = False) -> str:
        """按流式方式解码 shell 输出，避免中文字符跨 chunk 时变成替换符。"""
        text, self._decode_pending_bytes = decode_output_bytes(
            raw_bytes,
            self._decode_pending_bytes,
            final=final,
        )
        return text

    def _pty_prompt_prefix_has_visible_text(self, text: str) -> bool:
        return has_visible_pty_prompt_text(text)

    def _pty_prompt_prefix_has_content(self, text: str) -> bool:
        return has_prompt_prefix_content(text)

    def _append_prompt_prefix_output(self, text: str) -> None:
        if not text:
            return
        # 第一个提示符：丢掉 shell 启动时开头的 CSI 和多余换行。
        if not self.last_prompt and not self._pty_prompt_prefix_has_visible_text(text):
            return
        # 命令回显被剥掉后，ConPTY 还会留下一个换行。宿主本地已经画过
        # 那条已提交的行，再把这个收尾换行转发出去，提示符前面就会空一行。
        stripped_prompt_break = ""
        if self._pty_process is not None:
            text, stripped_prompt_break = split_trailing_line_break(text)
        if not self._pty_prompt_prefix_has_content(text):
            return
        if (
            self._pty_process is not None
            and self._pty_prompt_prefix_has_visible_text(text)
            and not stripped_prompt_break
            and not text.endswith(("\r", "\n", REPLAY_ECHO_TOKEN_SUFFIX))
        ):
            text = f"{text}\n"
        self._append_output_text(text)

    def _active_command_expects_utf8_output(self) -> bool:
        return command_expects_utf8_output(self._active_command)

    def _command_tokens(self, command: str) -> list[str]:
        return command_tokens(command)

    def _is_interactive_adb_shell_command(self, command: str) -> bool:
        return is_interactive_adb_shell_command(command)

    def _is_interactive_repl_command(self, command: str) -> bool:
        return is_interactive_repl_command(command)

    def is_interactive_command(self, command: str) -> bool:
        return self._is_interactive_adb_shell_command(command) or self._is_interactive_repl_command(command)

    def _is_windows_batch_command(self, command: str) -> bool:
        return is_windows_batch_command(command)

    def _repair_pty_utf8_mojibake(self, text: str) -> str:
        return repair_pty_utf8_mojibake(
            text,
            expects_utf8_output=self._active_command_expects_utf8_output(),
        )

    def _normalize_pty_shell_output(self, text: str) -> str:
        if self._pty_process is None or not text:
            return text
        normalized = self._strip_pending_pty_command_echo(text)
        if self._pty_typeahead_echo_pending:
            normalized = self._strip_typeahead_echo_prefix(normalized)
        return self._repair_pty_utf8_mojibake(normalized)

    def _reset_pending_pty_command_echoes(self) -> None:
        self._pending_pty_command_echoes.clear()
        self._pending_pty_command_echo_buffer = ""
        self._pending_pty_echo_cursor_cleanup = False
        self._known_pty_command_texts.clear()
        self._pty_command_in_flight = False
        self._pty_unexpected_echo_at = 0.0
        self._held_prompt_text = ""
        self._pty_typeahead_prompt_timer.stop()
        self._clear_pty_typeahead_flags()

    def _queue_pending_pty_command_echoes(self, commands: list[str]) -> int:
        queued = [str(command) for command in commands if str(command)]
        self._pending_pty_command_echoes.extend(queued)
        return len(queued)

    def _rollback_pending_pty_command_echoes(self, count: int) -> None:
        for _ in range(min(max(0, count), len(self._pending_pty_command_echoes))):
            self._pending_pty_command_echoes.pop()
        if not self._pending_pty_command_echoes:
            self._pending_pty_command_echo_buffer = ""
            self._pending_pty_echo_cursor_cleanup = False

    @staticmethod
    def _is_partial_pty_cursor_position(text: str) -> bool:
        if text == "\x1b":
            return True
        if not text.startswith("\x1b["):
            return False
        return re.fullmatch(r"\d*(?:;\d*)?", text[2:]) is not None

    def _consume_pending_pty_echo_terminator(self, text: str) -> tuple[str, bool]:
        """丢掉本地已绘制回显末尾的光标移动和换行。"""
        if not self._pending_pty_echo_cursor_cleanup:
            return text, False
        if not text:
            return "", True

        offset = 0
        while True:
            match = PTY_CURSOR_POSITION_PATTERN.match(text, offset)
            if match is None:
                break
            offset = match.end()

        tail = text[offset:]
        if tail.startswith("\x1b") and self._is_partial_pty_cursor_position(tail):
            self._pending_pty_command_echo_buffer = text
            return "", True
        if not tail:
            return "", True
        if tail.startswith("\r\n"):
            offset += 2
        elif tail.startswith(("\r", "\n")):
            offset += 1
        elif offset == 0:
            self._pending_pty_echo_cursor_cleanup = False
            return text, False

        self._pending_pty_echo_cursor_cleanup = False
        return text[offset:], False

    @staticmethod
    def _find_pty_command_echo(text: str, command: str) -> re.Match[str] | None:
        cursor = PTY_CURSOR_POSITION_PATTERN.pattern
        escaped_command = re.escape(command)
        match = re.match(rf"^(?:{cursor})*{escaped_command}(?:{cursor})*", text)
        if match is not None:
            return match
        # 命令叠在一起时，一次 ConPTY 读取里 CMD 可能先返回上一条输出和提示符，
        # 再跟上一条带光标定位的回显。
        return re.search(rf"(?:{cursor})+{escaped_command}(?:{cursor})*", text)

    def _pending_pty_echo_partial_start(self, text: str, command: str) -> int | None:
        scan_start = max(0, len(text) - len(command) - 64)
        candidates = {0}
        candidates.update(
            index
            for index in range(scan_start, len(text))
            if text[index] == "\x1b" or (index > 0 and text[index - 1] in "\r\n")
        )

        for index in sorted(candidates):
            suffix = text[index:]
            offset = 0
            cursor_count = 0
            while True:
                match = PTY_CURSOR_POSITION_PATTERN.match(suffix, offset)
                if match is None:
                    break
                cursor_count += 1
                offset = match.end()

            tail = suffix[offset:]
            if tail.startswith("\x1b") and self._is_partial_pty_cursor_position(tail):
                return index
            at_line_start = index == 0 or text[index - 1] in "\r\n"
            if (cursor_count or at_line_start) and command.startswith(tail):
                return index
        return None

    def _strip_pending_pty_command_echo(self, text: str) -> str:
        combined = f"{self._pending_pty_command_echo_buffer}{text}"
        self._pending_pty_command_echo_buffer = ""
        combined, waiting_for_terminator = self._consume_pending_pty_echo_terminator(combined)
        if waiting_for_terminator:
            return ""
        if not self._pending_pty_command_echoes:
            return self._strip_known_pty_command_echoes(combined)

        output: list[str] = []
        while combined and self._pending_pty_command_echoes:
            command = self._pending_pty_command_echoes[0]
            match = self._find_pty_command_echo(combined, command)
            if match is None:
                partial_start = self._pending_pty_echo_partial_start(combined, command)
                if partial_start is None:
                    output.append(combined)
                else:
                    output.append(combined[:partial_start])
                    self._pending_pty_command_echo_buffer = combined[partial_start:]
                combined = ""
                break

            output.append(combined[: match.start()])
            combined = combined[match.end() :]
            self._pending_pty_command_echoes.popleft()
            self._pending_pty_echo_cursor_cleanup = True
            combined, waiting_for_terminator = self._consume_pending_pty_echo_terminator(combined)
            if waiting_for_terminator:
                break

        if combined:
            output.append(combined)
        return self._strip_known_pty_command_echoes("".join(output))

    def _remember_pty_command_texts(self, commands: list[str]) -> None:
        """记住真正写进 PTY 的整行命令；CMD 的历史回放存的就是这些文本。"""
        for command in commands:
            text = str(command or "")
            if not text:
                continue
            try:
                self._known_pty_command_texts.remove(text)
            except ValueError:
                pass
            self._known_pty_command_texts.append(text)

    def _clear_pty_typeahead_flags(self) -> None:
        self._pty_typeahead_line_dirty = False
        self._pty_typeahead_enters = 0
        self._pty_typeahead_echo_pending = False
        self._pty_typeahead_echo_seen = False
        if not self._held_prompt_text:
            self._pty_typeahead_prompt_timer.stop()

    def _mark_typeahead_echo_seen(self) -> None:
        self._pty_unexpected_echo_at = time.monotonic()
        if not self._pty_typeahead_echo_pending:
            return
        self._pty_typeahead_echo_seen = True
        self._pty_typeahead_echo_pending = False
        self._pty_typeahead_prompt_timer.stop()

    def _note_pty_typeahead_input(self, text: str) -> None:
        """记录命令运行期间被原样转发的按键。

        这些按键会留在 ConPTY 的输入队列里，等当前进程退出后由 CMD 回放。
        交互式会话（adb shell / REPL）本来就该把按键交给进程，不参与回放。
        """
        if not text or not self._pty_command_in_flight:
            return
        if self.is_interactive_session_active():
            return
        if text == "\x03":
            # Ctrl+C 走 interrupt 通道，不会留成命令行回放。
            return
        enters = text.count("\r") + text.count("\n")
        if enters:
            self._pty_typeahead_enters += enters
        self._pty_typeahead_line_dirty = True

    def _strip_known_pty_command_echoes(self, text: str) -> str:
        """剥掉 CMD 自己回放的已知命令回显。

        按上键从 CMD 历史里取命令不会再走 send_command，也就不在待剥队列里。
        历史里只会保存真正写进 PTY 的整行；这里只认“绝对光标定位 + 已知命令
        + 光标定位”的形状，避免误删正常输出。
        """
        if not text or not self._known_pty_command_texts:
            return text
        if not PTY_CURSOR_POSITION_PATTERN.search(text):
            return text
        candidates = [command for command in self._known_pty_command_texts if command in text]
        if not candidates:
            return text
        if self.is_interactive_session_active():
            return text

        replay = bool(
            self._pty_typeahead_echo_pending
            or self._pty_typeahead_enters
            or self._pty_typeahead_line_dirty
        )
        cursor = PTY_CURSOR_POSITION_PATTERN.pattern
        output: list[str] = []
        removed = False
        while text:
            best: tuple[int, int, str] | None = None
            for command in sorted(candidates, key=len, reverse=True):
                match = re.search(rf"(?:{cursor})+{re.escape(command)}(?:{cursor})*", text)
                if match is None:
                    continue
                if best is None or match.start() < best[0]:
                    best = (match.start(), match.end(), command)
            if best is None:
                output.append(text)
                break
            start, end, command = best
            output.append(text[:start])
            if replay:
                output.append(
                    f"{REPLAY_ECHO_TOKEN_PREFIX}{command}{REPLAY_ECHO_TOKEN_SUFFIX}"
                )
            text = text[end:]
            removed = True
            self._pending_pty_echo_cursor_cleanup = True
            text, waiting = self._consume_pending_pty_echo_terminator(text)
            if waiting:
                break
        if removed:
            self._mark_typeahead_echo_seen()
        return "".join(output)

    def _strip_typeahead_echo_prefix(self, text: str) -> str:
        """剥掉提示符后紧跟的回放回显（不依赖命令内容）。

        没有按上键、只是敲了半行再回车时，回放内容不在已知命令表里；这时
        按“行首光标定位 + 一行文本 + 光标定位”识别，只处理这一次回放。
        """
        if not text or not self._pty_typeahead_echo_pending:
            return text
        cursor = PTY_CURSOR_POSITION_PATTERN.pattern
        match = re.match(
            rf"(?:(?:\r\n|\r|\n))*(?:{cursor})+([^\r\n\x1b]+)(?:{cursor})*",
            text,
        )
        if match is None:
            return text
        echo_text = match.group(1)
        remainder = text[match.end() :]
        if remainder.startswith("\r\n"):
            remainder = remainder[2:]
        elif remainder.startswith(("\r", "\n")):
            remainder = remainder[1:]
        if echo_text:
            remainder = (
                f"{REPLAY_ECHO_TOKEN_PREFIX}{echo_text}{REPLAY_ECHO_TOKEN_SUFFIX}"
                + remainder
            )
        self._mark_typeahead_echo_seen()
        return remainder

    def _dispatch_detected_prompt(self, prompt_text: str) -> None:
        # 命令运行期间转发的按键，CMD 会在进程退出后回放。先扣住提示符：
        # 确认回显（确实要执行回放命令）后再等下一个提示符解锁。
        if self._pty_typeahead_enters or self._pty_typeahead_line_dirty:
            had_enter = bool(self._pty_typeahead_enters)
            if self._pty_typeahead_enters:
                self._pty_typeahead_enters -= 1
            self._pty_typeahead_line_dirty = False
            # 回显和提示符可能在同一次读取里，并且先于提示符被剥掉。
            echo_recent = (time.monotonic() - self._pty_unexpected_echo_at) <= 0.5
            if not had_enter:
                # 没有回车：CMD 行编辑器里留着回放内容，用 Ctrl+C 清掉。
                try:
                    if self._pty_process is not None:
                        self._pty_process.write("\x03")
                except Exception:
                    pass
            if had_enter and echo_recent:
                # 回放命令已经在执行；等它结束后的提示符再解锁。
                self._held_prompt_text = ""
                self._pty_typeahead_echo_pending = False
                self._pty_typeahead_echo_seen = True
                self._pty_typeahead_prompt_timer.stop()
                return
            self._held_prompt_text = prompt_text
            self._pty_typeahead_echo_pending = not echo_recent
            self._pty_typeahead_echo_seen = echo_recent
            self._pty_typeahead_prompt_timer.start()
            return
        self._held_prompt_text = ""
        self._pty_typeahead_prompt_timer.stop()
        self._pty_command_in_flight = False
        self.prompt_detected.emit(prompt_text)

    def _on_typeahead_prompt_timeout(self) -> None:
        prompt = self._held_prompt_text
        self._held_prompt_text = ""
        self._pty_typeahead_echo_pending = False
        self._pty_typeahead_echo_seen = False
        if not prompt:
            return
        # 没等到回显：按键多半被运行中的程序当成输入吃掉了，CMD 只是正常
        # 回到提示符。照常解锁，不能把界面锁死。
        self._pty_command_in_flight = False
        self.prompt_detected.emit(prompt)

    def _answer_pty_terminal_queries(self, text: str, process=None) -> bool:
        """在读线程上、第一个提示符出现前，只应答一次 ConPTY 的 DA/DSR。

        握手没人答的话，CMD 会空等大约 3 秒。提示符已经出来之后，
        多答一次会被 CMD 当成输入，回显成 ``^[[?1;0c``。
        """
        if self.last_prompt or not text or PROMPT_TOKEN in text:
            return False
        target = process if process is not None else self._pty_process
        if target is None:
            return False
        responses: list[str] = []
        if PTY_PRIMARY_DA_PATTERN.search(text):
            responses.append("\x1b[?1;0c")
        for match in PTY_STATUS_REPORT_PATTERN.finditer(text):
            responses.append("\x1b[0n" if match.group(0).endswith("5n") else "\x1b[1;1R")
        if not responses:
            return False
        try:
            target.write("".join(responses))
        except Exception:
            return False
        return True

    def refresh_live_environment(self, *, rediscover_adb: bool = False) -> str:
        """把注册表里当前的 PATH / SDK 变量重新读进本进程。

        正在跑的 ADBRUN 仍拿着启动时的 PATH。用户改过系统属性之后，
        重启会话 / 重启 ADB / 探测 ADB 必须能读到新值，不必重开整个应用。
        """
        apply_windows_registry_environment()
        self.cached_registry_path = read_windows_registry_path()
        if rediscover_adb:
            self._adb_path_probe_done = False
            self.cached_adb_status = AdbStatus(found=False, path=None, source=None)
        return self.compose_search_path()

    def compose_search_path(self) -> str:
        """把当前进程 PATH 和注册表中的最新 PATH 合并成一份搜索路径。"""
        current_path = os.environ.get("PATH", "")
        registry_entries = self.cached_registry_path.split(os.pathsep) if self.cached_registry_path else []
        current_entries = current_path.split(os.pathsep) if current_path else []
        return os.pathsep.join(deduplicate_paths(registry_entries + current_entries))

    def _ensure_adb_path(self, base_path: str) -> str:
        """缓存 adb 探测结果；找到后把 adb 所在目录前置到 PATH。

        仅做一次系统环境/PATH 查找，不执行 adb devices，也不在失败后反复重试。
        """
        if self.cached_adb_status.path:
            return self._merged_path_with_adb(base_path)
        if not self._adb_path_probe_done:
            self.refresh_adb_status(base_path, include_drive_scan=False, force=True)
        return self._merged_path_with_adb(base_path)

    def startup_prompt_text(self) -> str:
        """ConPTY 还没就绪时先显示的本地提示符，界面可以马上打字。"""
        cwd = self.current_working_directory() if self.last_prompt else default_shell_working_directory()
        if os.name == "nt":
            text = os.path.normpath(cwd)
            if len(text) == 2 and text.endswith(":"):
                text += "\\"
            return f"{text}>"
        return f"{cwd}$ "

    def warm_pty_runtime(self) -> None:
        """在 UI 线程之外 import winpty，避免第一次拉起还在付导入的代价。"""
        if os.name != "nt":
            return
        if self._winpty_ok is not None or self._winpty_warm_started:
            return
        self._winpty_warm_started = True
        worker = threading.Thread(
            target=self._warm_pty_runtime_worker,
            daemon=True,
            name="adbrun-pty-warm",
        )
        worker.start()

    def _warm_pty_runtime_worker(self) -> None:
        try:
            import winpty  # noqa: F401

            self._patch_winpty_reader()
            self._winpty_ok = True
        except Exception:
            self._winpty_ok = False

    def build_shell_environment(self, *, probe_adb: bool = True) -> QProcessEnvironment:
        """在启动 shell 前构造环境变量，并尽量使用最新 PATH。"""
        # 始终并入注册表里当前的 PATH，这样重启后的会话能看到
        # 用户在 ADBRUN 启动之后才加进去的 platform-tools。
        apply_windows_registry_environment()
        env = QProcessEnvironment.systemEnvironment()
        self.cached_registry_path = read_windows_registry_path()
        merged_path = self.compose_search_path()
        if probe_adb:
            merged_path = self._ensure_adb_path(merged_path)
        elif self.cached_adb_status.path:
            merged_path = self._merged_path_with_adb(merged_path)

        if merged_path:
            env.insert("PATH", merged_path)
        for key in (
            "ANDROID_HOME",
            "ANDROID_SDK_ROOT",
            "ANDROID_SDK_HOME",
            "ANDROID_NDK_HOME",
            "JAVA_HOME",
        ):
            value = os.environ.get(key)
            if value:
                env.insert(key, value)

        env.insert("ADBRUN_HOME", str(APP_ROOT_PATH))
        env.insert("LANG", "en_US.UTF-8")
        env.insert("LC_ALL", "en_US.UTF-8")
        env.insert("LANGUAGE", "en_US:en")
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")

        return env

    def _environment_to_dict(self, env: QProcessEnvironment) -> dict[str, str]:
        values = os.environ.copy()
        for key in env.keys():
            values[key] = env.value(key)
        return values

    def _shell_program_and_args(self) -> tuple[str, list[str]]:
        """选择宿主 shell。Windows 禁用 AutoRun；QProcess 回退时再补 prompt。"""
        if os.name == "nt":
            return windows_shell_program(), ["/D", "/Q", "/K"]

        shell = os.environ.get("SHELL") or "/bin/bash"
        return shell, []

    def _pywinpty_available(self) -> bool:
        if self._winpty_ok is not None:
            return self._winpty_ok
        if os.name != "nt":
            self._winpty_ok = False
            return False
        try:
            import winpty  # noqa: F401
        except Exception:
            self._winpty_ok = False
            return False
        self._patch_winpty_reader()
        self._winpty_ok = True
        return True

    @staticmethod
    def _patch_winpty_reader() -> None:
        """去掉 pywinpty 在两次 ConPTY 读取之间的 1ms 睡眠。

        那次睡眠会把 20 行的 `ls` 拆成几百次 1–6 字符的套接字写入。
        我们这边仍然做 Nagle 合并；这里只是让内核把突发数据排进队列，
        好让一个合并窗口一次吞掉。
        """
        try:
            import winpty.ptyprocess as ptyprocess
        except Exception:
            return
        if getattr(ptyprocess, "_adbrun_fast_reader", False):
            return

        def _read_in_thread(address, pty, blocking):
            client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            client.connect(address)
            while True:
                try:
                    data = pty.read(blocking=blocking) or "0011Ignore"
                    try:
                        client.send(bytes(data, "utf-8"))
                    except socket.error:
                        break
                    if pty.iseof():
                        try:
                            client.send(b"")
                        except socket.error:
                            pass
                        break
                except Exception:
                    break
            client.close()

        ptyprocess._read_in_thread = _read_in_thread
        ptyprocess._adbrun_fast_reader = True

    @staticmethod
    def _tune_pty_socket(process) -> None:
        fileobj = getattr(process, "fileobj", None)
        if fileobj is None:
            return
        try:
            fileobj.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass

    def _prepare_shell_environment(
        self,
        environment: QProcessEnvironment,
        *,
        pty: bool,
    ) -> QProcessEnvironment:
        if os.name == "nt" and pty:
            environment.insert("PROMPT", f"{PROMPT_TOKEN}$P$G")
            environment.insert("TERM", "xterm-256color")
        return environment

    def start_shell(self, working_directory: str | None = None) -> None:
        """在指定目录中启动一个新的持久 shell 会话。

        Windows ConPTY spawn 放到后台线程：创建伪终端会卡住数百毫秒到数秒，
        不能挡主线程编 QML / 画第一帧。读线程在 spawn 成功后立刻拉起并应答
        DA/DSR，不把首个提示符绑在 Qt 事件循环上。
        """
        self.stdout_buffer = ""
        self.ansi_buffer = ""
        self.last_prompt = ""
        self._decode_pending_bytes = b""
        self._reset_pending_pty_command_echoes()
        self._active_command = ""
        self._interactive_pty_command = ""
        self._pending_startup_commands = []
        self._pending_adb_commands = []
        self._pty_skip_coalesce.clear()
        self._startup_trace_active = True
        self._startup_trace_started_at = time.monotonic()
        self._startup_trace_first_output_seen = False
        self._connect_pending = True
        self.startup_trace.emit("start_shell entered")

        program, arguments = self._shell_program_and_args()
        # 注册表 PATH 在 UI 线程上合并。ADB 查找放在拉起工作线程里，
        # 这样 ConPTY 能继承 platform-tools，又不会拖住 QML。
        environment = self.build_shell_environment(probe_adb=False)
        shell_directory = working_directory or default_shell_working_directory()
        self._subprocess = None
        self._pty_process = None
        self._qprocess_fallback_attempted = False
        self._qprocess_start_inflight = False
        self._pty_fallback_attempted = False
        self._last_shell_start = (program, arguments, shell_directory, environment)
        self._invalidate_ctrl_c_retries()
        self._pty_generation += 1
        generation = self._pty_generation
        if os.name != "nt":
            self._pty_spawn_inflight = 0
            self.startup_trace.emit("using qprocess fallback on non-windows")
            self._start_qprocess_shell(program, arguments, shell_directory, environment)
            QTimer.singleShot(0, self._probe_adb_after_shell_start)
            return
        self._pty_spawn_inflight = generation
        self.startup_trace.emit(f"pty worker scheduled generation={generation}")
        env = self._environment_to_dict(self._prepare_shell_environment(environment, pty=True))
        spawn_columns = pty_columns_for_viewport(self._pty_viewport_columns)
        worker = threading.Thread(
            target=self._spawn_pty_worker,
            args=(generation, program, list(arguments), shell_directory, env, self._pty_rows, spawn_columns),
            daemon=True,
            name="adbrun-pty-spawn",
        )
        worker.start()
        QTimer.singleShot(PTY_SPAWN_FALLBACK_MS, lambda gen=generation: self._fallback_unready_pty_start(gen))
        QTimer.singleShot(0, self._probe_adb_after_shell_start)

    def _fallback_unready_pty_start(self, generation: int) -> None:
        """原生 ConPTY 创建本身卡住时，改走 QProcess。"""

        if os.name != "nt" or generation != self._pty_generation or self.last_prompt:
            return
        if self._last_shell_start is None:
            return
        if self.process.state() != QProcess.NotRunning or self._subprocess is not None:
            return
        if self._pty_spawn_inflight and self._pty_spawn_inflight == generation:
            self.startup_trace.emit(
                f"pty spawn still in flight after {PTY_SPAWN_FALLBACK_MS} ms; "
                "falling back to qprocess"
            )
        elif self._pty_process is not None:
            self.startup_trace.emit(
                f"pty prompt not detected within {PTY_SPAWN_FALLBACK_MS} ms; "
                "falling back to qprocess"
            )
        else:
            return

        self._fallback_to_qprocess(generation)

    def _fallback_unready_pty_prompt(self, generation: int) -> None:
        """ConPTY 已经拉起之后，不要再把终端空等八秒。"""

        if os.name != "nt" or generation != self._pty_generation or self.last_prompt:
            return
        if self._last_shell_start is None or self._pty_process is None:
            return
        if self._pty_spawn_inflight == generation:
            return
        if self.process.state() != QProcess.NotRunning or self._subprocess is not None:
            return
        self.startup_trace.emit(
            f"pty prompt not detected within {PTY_PROMPT_FALLBACK_MS} ms after spawn; "
            "falling back to qprocess"
        )
        self._fallback_to_qprocess(generation)

    def _fallback_to_qprocess(self, generation: int) -> None:
        if generation != self._pty_generation or self._last_shell_start is None:
            return

        self._pty_fallback_attempted = True
        # 启动 QProcess 之前先让工作线程失效。原生 ConPTY 创建若稍后才返回，
        # 代数检查会把它收掉，不会碰到已经在用的回退 shell。
        self._pty_generation += 1
        self._pty_spawn_inflight = 0
        stale_process = self._pty_process
        self._pty_process = None
        self._dispose_pty_process_async(stale_process)
        self.stdout_buffer = ""
        self.ansi_buffer = ""
        self._decode_pending_bytes = b""
        program, arguments, working_directory, environment = self._last_shell_start
        self._start_qprocess_shell(program, arguments, working_directory, environment)

    def _spawn_pty_worker(
        self,
        generation: int,
        program: str,
        arguments: list[str],
        working_directory: str,
        env: dict[str, str],
        rows: int,
        columns: int,
    ) -> None:
        try:
            worker_started_at = time.monotonic()
            self.startup_trace.emit("pty worker entered")
            import winpty

            self.startup_trace.emit(
                f"pty import finished in {int((time.monotonic() - worker_started_at) * 1000)} ms"
            )
            env = self._enrich_spawn_env_with_adb(env)
            self._patch_winpty_reader()
            spawn_started_at = time.monotonic()
            self.startup_trace.emit(
                f"pty spawn starting cwd={working_directory!r} rows={rows} cols={columns}"
            )
            process = winpty.PtyProcess.spawn(
                [program, *arguments],
                cwd=working_directory,
                env=env,
                dimensions=(rows, columns),
                backend=winpty.Backend.ConPTY,
            )
            self.startup_trace.emit(
                f"pty spawn finished in {int((time.monotonic() - spawn_started_at) * 1000)} ms"
            )
        except Exception as exc:
            self.startup_trace.emit(f"pty spawn failed: {exc!r}")
            self._pty_spawn_received.emit(generation, None, exc)
            return
        # 宿主一起来，ConPTY 就会问 DA/DSR。若等排队的 Qt 挂接，
        # 这些询问要到 app.exec() 才有人答——大约 3 秒，也就是打包后
        # “第一个提示符很慢”（相对旧 widgets：事件循环起来之后才拉起）。
        # 现在就在这一侧读并应答。
        if generation != self._pty_generation:
            self._dispose_pty_process_async(process)
            return
        self._pty_process = process
        self._tune_pty_socket(process)
        self._start_pty_reader(generation, process)
        self.startup_trace.emit("pty reader started in spawn worker")
        self._pty_spawn_received.emit(generation, process, None)

    def _start_pty_reader(self, generation: int, process) -> None:
        if generation != self._pty_generation or process is None:
            return
        if self._pty_reader_generation == generation:
            return
        self._pty_reader_generation = generation
        reader = threading.Thread(
            target=self._read_pty_stdout,
            args=(generation, process),
            daemon=True,
            name="adbrun-pty-read",
        )
        reader.start()

    def _handle_pty_spawned(self, generation: int, process, error) -> None:
        if generation != self._pty_generation:
            if process is not None:
                self._dispose_pty_process_async(process)
            return
        self._pty_spawn_inflight = 0
        if process is None:
            start = self._last_shell_start
            if start is not None:
                self.startup_trace.emit(f"pty fallback to qprocess error={error!r}")
                self._start_qprocess_shell(*start)
            elif error is not None:
                self.session_error.emit(f"Failed to start shell: {error}")
            return
        self._pty_process = process
        self.startup_trace.emit("pty process attached on main thread")
        self._tune_pty_socket(process)
        if self._last_shell_start is not None:
            self._pty_working_directory = self._last_shell_start[2]
        # 拉起时用的尺寸可能已经过期。即使首帧画布只有大约 40 列，
        # 也绝不能缩到 120 列下限以下。
        self._apply_pty_size(
            max(self._pty_columns, pty_columns_for_viewport(self._pty_viewport_columns)),
            self._pty_rows,
        )
        # 读线程已经在拉起工作线程里排空数据。这里再启动一次，
        # 只是为了那条路径被跳过的情况（活着的 ConPTY 不该走到）。
        self._start_pty_reader(generation, process)
        QTimer.singleShot(
            PTY_PROMPT_FALLBACK_MS,
            lambda gen=generation: self._fallback_unready_pty_prompt(gen),
        )
        self._emit_window_title()

    def _enrich_spawn_env_with_adb(self, env: dict[str, str]) -> dict[str, str]:
        """若已经找到 adb，确保这个 ConPTY 继承它所在的目录。"""

        adb_path = str(self.cached_adb_status.path or "").strip()
        if not adb_path:
            return env
        merged = dict(env)
        merged["PATH"] = self._merged_path_with_adb(str(merged.get("PATH", "")), adb_path)
        return merged

    def _probe_adb_after_shell_start(self) -> None:
        if (
            self._adb_path_probe_done
            or self.cached_adb_status.path
            or self._adb_detection_thread is not None
        ):
            return
        self._adb_detection_generation += 1
        generation = self._adb_detection_generation
        worker = AdbDetectionWorker(
            self.compose_search_path(),
            include_drive_scan=False,
            list_devices=False,
            generation=generation,
        )
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_async_adb_detection_finished)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._teardown_async_adb_detection)
        self._adb_detection_worker = worker
        self._adb_detection_thread = thread
        self.startup_trace.emit("adb path probe scheduled in worker")
        thread.start()

    def _on_async_adb_detection_finished(
        self,
        generation: int,
        status: object,
        _devices: object,
        error: object,
    ) -> None:
        if generation != self._adb_detection_generation:
            return
        if error:
            self.startup_trace.emit(f"adb path probe failed: {error!s}")
        if isinstance(status, AdbStatus):
            self.apply_detection_result(status, update_devices=False)
            self.startup_trace.emit(
                f"adb path probe finished found={status.found} path={status.path!r}"
            )
            if status.path:
                self._release_held_adb_commands()

    def _teardown_async_adb_detection(self) -> None:
        self._adb_detection_thread = None
        self._adb_detection_worker = None

    def _hold_until_adb_known(self, command: str) -> None:
        """可执行文件路径还没定之前，先按住裸的 ``adb``。

        现在就发出去的话，CMD 会在还没有 platform-tools 的 PATH 上查这个名字，
        界面上就会出现「不是内部或外部命令」。
        """
        pending = getattr(self, "_pending_adb_commands", None)
        if pending is None:
            pending = []
            self._pending_adb_commands = pending
        pending.append(command)
        self.startup_trace.emit("held adb command until path probe finishes")
        self._probe_adb_after_shell_start()

    def _release_held_adb_commands(self) -> None:
        pending = list(getattr(self, "_pending_adb_commands", []) or [])
        self._pending_adb_commands = []
        if not pending or not self.cached_adb_status.path:
            return
        for command in pending:
            self.send_command(command, self.current_working_directory())

    def enqueue_startup_command(self, command: str) -> None:
        queued = sanitize_shell_command_text(command)
        self._pending_startup_commands.append(queued)

    def _flush_pending_startup_commands(self) -> None:
        pending = list(self._pending_startup_commands)
        if not pending:
            return
        queued_echoes = 0
        try:
            self._active_command = pending[-1]
            if self._pty_process is not None:
                queued_echoes = self._queue_pending_pty_command_echoes(pending)
                self._write_pty_commands(pending)
            elif self.process.state() == QProcess.Running:
                payload = "".join(f"{item}\r\n" for item in pending).encode(
                    locale.getpreferredencoding(False),
                    errors="replace",
                )
                self.process.write(payload)
            elif self._subprocess is not None and self._subprocess.stdin is not None:
                payload = "".join(f"{item}\r\n" for item in pending).encode(
                    locale.getpreferredencoding(False),
                    errors="replace",
                )
                self._subprocess.stdin.write(payload)
                self._subprocess.stdin.flush()
            else:
                return
            self._pending_startup_commands = []
        except Exception as exc:
            self._active_command = ""
            self._rollback_pending_pty_command_echoes(queued_echoes)
            self.session_error.emit(f"Failed to write queued command: {exc}")

    def _classic_shell_arguments(self, arguments: list[str]) -> list[str]:
        if os.name == "nt" and arguments == ["/D", "/Q", "/K"]:
            return ["/D", "/Q", "/K", f"prompt {PROMPT_TOKEN}$P$G"]
        return list(arguments)

    def _start_qprocess_shell(
        self,
        program: str,
        arguments: list[str],
        working_directory: str,
        environment: QProcessEnvironment,
    ) -> None:
        classic_arguments = self._classic_shell_arguments(arguments)
        adb_path = str(self.cached_adb_status.path or "").strip()
        if adb_path:
            environment.insert(
                "PATH",
                self._merged_path_with_adb(environment.value("PATH"), adb_path),
            )
        self._last_shell_start = (program, classic_arguments, working_directory, environment)
        self.process.setProcessEnvironment(environment)
        self.process.setWorkingDirectory(working_directory)
        self._qprocess_start_inflight = True
        self.process.start(program, classic_arguments)

    def _interactive_pty_tokens(self, command: str) -> list[str]:
        if os.name == "nt" and self._is_windows_batch_command(command):
            return [windows_shell_program(), "/Q", "/C", command]
        return self._command_tokens(command)

    def _start_interactive_pty_command(self, command: str) -> bool:
        if not self._pywinpty_available():
            return False
        tokens = self._interactive_pty_tokens(command)
        if not tokens:
            return False
        try:
            import winpty

            self._patch_winpty_reader()
            environment = self.build_shell_environment()
            env = self._environment_to_dict(self._prepare_shell_environment(environment, pty=True))
            process = winpty.PtyProcess.spawn(
                tokens,
                cwd=self.current_working_directory(),
                env=env,
                dimensions=(self._pty_rows, self._pty_columns),
                backend=winpty.Backend.ConPTY,
            )
        except Exception as exc:
            self.session_error.emit(f"Failed to start interactive command: {exc}")
            return False

        self._pty_generation += 1
        generation = self._pty_generation
        self._pty_process = process
        self._tune_pty_socket(process)
        self._interactive_pty_command = command
        self._active_command = command
        self._reset_pending_pty_command_echoes()
        self._start_pty_reader(generation, process)
        return True

    def _start_subprocess_shell(
        self,
        program: str,
        arguments: list[str],
        working_directory: str,
        environment: QProcessEnvironment,
    ) -> None:
        self._subprocess_generation += 1
        generation = self._subprocess_generation
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            process = subprocess.Popen(
                [program, *arguments],
                cwd=working_directory,
                env=self._environment_to_dict(environment),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=creation_flags,
            )
        except OSError as exc:
            self.session_error.emit(f"Failed to start shell: {exc}")
            return

        self._subprocess = process
        self._subprocess_working_directory = working_directory
        self._emit_window_title()
        reader = threading.Thread(
            target=self._read_subprocess_stdout,
            args=(generation, process),
            daemon=True,
        )
        reader.start()

    def _read_subprocess_stdout(self, generation: int, process: subprocess.Popen) -> None:
        stdout = process.stdout
        if stdout is not None:
            while True:
                try:
                    chunk = stdout.read1(4096) if hasattr(stdout, "read1") else stdout.read(1)
                except OSError:
                    break
                if not chunk:
                    break
                self._subprocess_output_received.emit(generation, bytes(chunk))

        exit_code = process.wait()
        self._subprocess_finished_received.emit(generation, int(exit_code))

    @staticmethod
    def _coalesce_pty_chunks(
        read_chunk,
        *,
        idle_sec: float = 0.024,
        max_sec: float = 0.080,
        max_chars: int = 65536,
        abort_event=None,
        now=time.perf_counter,
        sleep=time.sleep,
    ) -> str:
        """先堵住等第一块 PTY 数据，再按 Nagle 把细流合并。

        对 `ls` 这类输出，ConPTY / pywinpty 常常一次只给 1–6 个字符，
        而且读线程在两次原生读取之间还会睡 1ms。每一小段都发给 Qt，
        列表就会像打字一样自己往外蹦。等到流空闲（或已经攒够一屏）再发，
        一次绘制就是完整的一帧。
        """
        first = read_chunk()
        parts = [first] if first else []
        total = len(first) if first else 0
        started = now()
        last_data = started
        saw_newline = "\n" in (first or "")
        # 空闲窗口一定要坐满。ConPTY 常常在第一次 recv 之后 0.5–2ms
        # 就来下一段 1–6 个字符；套接字一空就返回，打字机效果又会出现。
        while total < max_chars and (now() - started) < max_sec:
            if abort_event is not None and abort_event.is_set():
                break
            more = read_chunk()
            if more:
                parts.append(more)
                total += len(more)
                last_data = now()
                if "\n" in more:
                    saw_newline = True
                # 一份列完的列表（或一大段突发）现在就可以画。
                if saw_newline and total >= 512:
                    peek = read_chunk()
                    if peek:
                        parts.append(peek)
                        total += len(peek)
                        last_data = now()
                        if "\n" in peek:
                            saw_newline = True
                    else:
                        break
                continue
            # 按键是 1–8 个字符、没有换行——不要按整份列表的空闲时间扣住，
            # 否则打字会滞后。列表很快就会超过这个量，然后再等真正的停顿。
            effective_idle = idle_sec if (saw_newline or total >= 32) else min(idle_sec, 0.004)
            if (now() - last_data) >= effective_idle:
                break
            sleep(0.0004)
        return "".join(parts)

    def _read_pty_stdout(self, generation: int, process) -> None:
        exit_code = 0

        def _pull() -> str:
            # 非阻塞排空 pywinpty 读线程已经灌进套接字的数据。
            # 读空表示内核队列里没有东西。
            process.fileobj.settimeout(0.0)
            try:
                data = process.fileobj.recv(65536)
            except (BlockingIOError, TimeoutError, OSError):
                return ""
            if not data:
                raise EOFError("Pty is closed")
            if data == b"0011Ignore":
                return ""
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError:
                extra = b""
                try:
                    extra = process.fileobj.recv(8)
                except (BlockingIOError, TimeoutError, OSError):
                    extra = b""
                return (data + extra).decode("utf-8", errors="replace")

        def _blocking_pull() -> str:
            process.fileobj.settimeout(None)
            data = process.fileobj.recv(65536)
            if not data:
                raise EOFError("Pty is closed")
            if data == b"0011Ignore":
                return ""
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError:
                extra = process.fileobj.recv(8)
                return (data + extra).decode("utf-8", errors="replace")

        while generation == self._pty_generation:
            try:
                first = _blocking_pull()
            except EOFError:
                break
            except Exception:
                break
            if first:
                # 每次询问只答一次。把 first+rest（或 GUI 槽）再答一遍，
                # 会往 CMD 里再写一个 DA，回显就变成 ^[[?1;0c。
                answered = self._answer_pty_terminal_queries(first, process)
                rest = self._coalesce_pty_chunks(
                    _pull,
                    idle_sec=0.024,
                    max_sec=0.080,
                    abort_event=self._pty_skip_coalesce,
                )
                if rest:
                    if answered:
                        self._answer_pty_terminal_queries(rest, process)
                    else:
                        self._answer_pty_terminal_queries(first + rest, process)
                self._pty_output_received.emit(generation, first + rest)
                continue
            try:
                if not process.isalive():
                    break
            except Exception:
                break
            time.sleep(0.001)

        try:
            status = process.exitstatus
            if status is None:
                process.wait()
                status = process.exitstatus
            exit_code = int(status or 0)
        except Exception:
            exit_code = 0
        self._pty_finished_received.emit(generation, exit_code)

    def is_shell_running(self) -> bool:
        if self.process.state() == QProcess.Running:
            return True
        if self._subprocess is not None and self._subprocess.poll() is None:
            return True
        if self._pty_process is not None:
            try:
                return bool(self._pty_process.isalive())
            except Exception:
                return False
        return False

    def is_shell_starting(self) -> bool:
        if self._connect_pending and not self.last_prompt:
            return True
        if bool(self._pty_spawn_inflight) and self._pty_spawn_inflight == self._pty_generation:
            return True
        return self._qprocess_start_inflight or self.process.state() == QProcess.Starting

    def is_interactive_pty_active(self) -> bool:
        if not self._interactive_pty_command or self._pty_process is None:
            return False
        try:
            return bool(self._pty_process.isalive())
        except Exception:
            return False

    def current_active_command(self) -> str:
        return str(self._interactive_pty_command or self._active_command or "")

    def is_interactive_session_active(self) -> bool:
        if self.is_interactive_pty_active():
            return True
        command = self.current_active_command()
        return bool(command) and self.is_interactive_command(command)

    def restart_shell(self, working_directory: str | None = None) -> None:
        """重启 shell，会尽量压制普通退出提示，避免界面噪音。"""
        self.refresh_live_environment(rediscover_adb=True)
        self._invalidate_ctrl_c_retries()
        if self.is_shell_running():
            if self.process.state() != QProcess.NotRunning:
                self._expected_process_stop_until = time.monotonic() + 2.0
            self.restart_pending = True
            self._terminate_process_tree()
            if self.process.state() != QProcess.NotRunning:
                self.process.kill()
                self.process.waitForFinished(1000)
            if self._subprocess is not None:
                try:
                    self._subprocess.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self._subprocess.kill()
            if self._pty_process is not None:
                try:
                    self._pty_process.terminate(force=True)
                except Exception:
                    pass
            self.restart_pending = False
        self.start_shell(working_directory=working_directory)

    def detach_active_shell_for_restart(self, retired_sink_id: int) -> str:
        """拆掉并结束当前 shell，不挡住下一次 shell 启动。"""
        restart_directory = self.current_working_directory()
        self.restart_pending = True
        retired_count = 0
        retired_count += int(self._retire_qprocess(retired_sink_id))
        retired_count += int(self._retire_subprocess(retired_sink_id))
        retired_count += int(self._retire_pty_process(retired_sink_id))
        self.stdout_buffer = ""
        self.ansi_buffer = ""
        self.last_prompt = ""
        self._decode_pending_bytes = b""
        self._reset_pending_pty_command_echoes()
        self._active_command = ""
        self._interactive_pty_command = ""
        self.restart_pending = False
        if retired_count <= 0:
            try:
                self.retired_output_finished.emit(retired_sink_id)
            except RuntimeError:
                pass
        return restart_directory

    def stop_shell(self, *, wait: bool = True) -> None:
        """停掉当前 shell 后端，不另开新会话。"""
        self._pty_generation += 1
        self._invalidate_ctrl_c_retries()
        self._expected_process_stop_until = time.monotonic() + 2.0
        self._pty_spawn_inflight = 0
        detection_worker = self._adb_detection_worker
        detection_thread = self._adb_detection_thread
        if detection_worker is not None:
            detection_worker.cancel()
        if detection_thread is not None and wait:
            detection_thread.quit()
            detection_thread.wait(1000)
        self._adb_detection_thread = None
        self._adb_detection_worker = None
        self.restart_pending = True
        self._terminate_process_tree(wait=wait)
        if wait and self.process.state() != QProcess.NotRunning:
            self.process.kill()
            self.process.waitForFinished(1000)
        self.restart_pending = False

    def _start_async_taskkill(self, process_id: int) -> None:
        if process_id <= 0:
            return
        if os.name == "nt":
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                subprocess.Popen(
                    ["taskkill", "/PID", str(process_id), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creation_flags,
                )
            except (OSError, subprocess.SubprocessError):
                pass
            return
        try:
            os.kill(process_id, 9)
        except OSError:
            pass

    @staticmethod
    def _close_pty_process(process) -> None:
        if process is None:
            return
        try:
            process.close(force=True)
            return
        except Exception:
            pass
        try:
            process.terminate(force=True)
        except Exception:
            pass

    def _dispose_pty_process_async(self, process) -> None:
        """在 UI 线程之外关掉 pywinpty 套接字，并清掉残留子进程。"""

        if process is None:
            return
        process_id = int(getattr(process, "pid", 0) or 0)
        cleanup = threading.Thread(
            target=self._close_pty_process,
            args=(process,),
            daemon=True,
            name="adbrun-pty-close",
        )
        cleanup.start()
        if process_id > 0:
            self._start_async_taskkill(process_id)

    def _disconnect_active_process(self, process: QProcess) -> None:
        pairs = (
            (process.readyReadStandardOutput, self._handle_stdout),
            (process.started, self._handle_started),
            (process.finished, self._handle_finished),
            (process.errorOccurred, self._handle_error),
        )
        for signal, slot in pairs:
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def _register_retired_source(self, sink_id: int) -> None:
        self._retired_sink_refcounts[sink_id] = self._retired_sink_refcounts.get(sink_id, 0) + 1

    def _finish_retired_source(self, sink_id: int | None) -> None:
        if sink_id is None:
            return
        remaining = self._retired_sink_refcounts.get(sink_id, 0) - 1
        if remaining > 0:
            self._retired_sink_refcounts[sink_id] = remaining
            return
        self._retired_sink_refcounts.pop(sink_id, None)
        try:
            self.retired_output_finished.emit(sink_id)
        except RuntimeError:
            pass

    def _emit_retired_output(self, sink_id: int | None, text: str) -> None:
        if not text:
            return
        cleaned = text.replace(PROMPT_TOKEN, "")
        if cleaned:
            try:
                self.retired_output_received.emit(int(sink_id or 0), cleaned.replace("\r\n", "\n"))
            except RuntimeError:
                pass

    def _retire_qprocess(self, sink_id: int) -> bool:
        if self.process.state() == QProcess.NotRunning:
            return False
        old_process = self.process
        process_key = id(old_process)
        process_id = int(old_process.processId() or 0)
        self._disconnect_active_process(old_process)
        self._retired_processes.append(old_process)
        self._retired_process_pending_bytes[process_key] = self._decode_pending_bytes
        self._retired_process_sinks[process_key] = sink_id
        self._register_retired_source(sink_id)
        old_process.readyReadStandardOutput.connect(
            lambda proc=old_process, key=process_key: self._handle_retired_qprocess_stdout(proc, key)
        )
        old_process.finished.connect(
            lambda *_args, proc=old_process, key=process_key: self._handle_retired_qprocess_finished(proc, key)
        )
        self.process = self._create_process()
        self._start_async_taskkill(process_id)
        return True

    def _handle_retired_qprocess_stdout(self, process: QProcess, process_key: int) -> None:
        if process_key not in self._retired_process_pending_bytes:
            return
        raw = process.readAllStandardOutput()
        pending = self._retired_process_pending_bytes.get(process_key, b"")
        text, pending = decode_output_bytes(raw.data(), pending)
        self._retired_process_pending_bytes[process_key] = pending
        self._emit_retired_output(self._retired_process_sinks.get(process_key), text)

    def _handle_retired_qprocess_finished(self, process: QProcess, process_key: int) -> None:
        if process_key not in self._retired_process_pending_bytes:
            return
        pending = self._retired_process_pending_bytes.pop(process_key, b"")
        sink_id = self._retired_process_sinks.pop(process_key, None)
        text, _pending = decode_output_bytes(b"", pending, final=True)
        self._emit_retired_output(sink_id, text)
        try:
            self._retired_processes.remove(process)
        except ValueError:
            pass
        try:
            process.deleteLater()
        except RuntimeError:
            pass
        self._finish_retired_source(sink_id)

    def _retire_subprocess(self, sink_id: int) -> bool:
        if self._subprocess is None:
            return False
        generation = self._subprocess_generation
        self._retired_subprocess_pending_bytes[generation] = self._decode_pending_bytes
        self._retired_subprocess_sinks[generation] = sink_id
        self._register_retired_source(sink_id)
        process_id = int(self._subprocess.pid or 0)
        self._subprocess = None
        self._start_async_taskkill(process_id)
        return True

    def _retire_pty_process(self, sink_id: int) -> bool:
        if self._pty_process is None:
            return False
        self._retired_pty_sinks[self._pty_generation] = sink_id
        self._register_retired_source(sink_id)
        retired_process = self._pty_process
        self._pty_process = None
        self._dispose_pty_process_async(retired_process)
        return True

    def current_working_directory(self) -> str:
        prompt = self.last_prompt.strip()
        if prompt.endswith(">"):
            prompt_path = prompt[:-1].strip()
            if prompt_path and Path(prompt_path).is_dir():
                return prompt_path

        working_directory = self.process.workingDirectory()
        if working_directory and Path(working_directory).is_dir():
            return working_directory
        if self._subprocess_working_directory and Path(self._subprocess_working_directory).is_dir():
            return self._subprocess_working_directory
        if self._pty_working_directory and Path(self._pty_working_directory).is_dir():
            return self._pty_working_directory
        return default_shell_working_directory()

    def _terminate_process_tree(self, *, wait: bool = True) -> None:
        if self.process.state() != QProcess.NotRunning:
            process_id = int(self.process.processId() or 0)
        elif self._subprocess is not None:
            process_id = int(self._subprocess.pid or 0)
        elif self._pty_process is not None:
            process_id = int(getattr(self._pty_process, "pid", 0) or 0)
        else:
            process_id = 0

        if self._pty_process is not None:
            self._pty_generation += 1
            stale_process = self._pty_process
            self._pty_process = None
            if wait:
                self._close_pty_process(stale_process)
                if process_id > 0:
                    self._start_async_taskkill(process_id)
            else:
                self._dispose_pty_process_async(stale_process)
            return

        if process_id <= 0:
            return

        if os.name == "nt":
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                if wait:
                    subprocess.run(
                        ["taskkill", "/PID", str(process_id), "/T", "/F"],
                        check=False,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=3,
                        creationflags=creation_flags,
                    )
                else:
                    subprocess.Popen(
                        ["taskkill", "/PID", str(process_id), "/T", "/F"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=creation_flags,
                    )
            except (OSError, subprocess.SubprocessError):
                pass
            if wait and self._subprocess is not None:
                try:
                    self._subprocess.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self._subprocess.kill()
            return

        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            self.process.waitForFinished(1000)
        if self._subprocess is not None and self._subprocess.poll() is None:
            self._subprocess.kill()

    def send_command(self, command: str, working_directory: str | None = None) -> None:
        """把一行命令发送给持久 shell，空命令也会正常发送。"""
        command = sanitize_shell_command_text(command)
        command = quote_cmd_injected_line(command)
        command = normalize_windows_shell_command(
            command,
            working_directory=working_directory or self.current_working_directory(),
            script_search_paths=(APP_ROOT_PATH,),
        )
        command = qualify_adb_executables(command, self.cached_adb_status.path)
        if command_needs_adb_qualify(command):
            self._hold_until_adb_known(command)
            return
        if self._pty_process is None:
            command = normalize_interactive_repl_command(command)
        if not self.is_shell_running():
            if self.is_shell_starting():
                self.enqueue_startup_command(command)
                return
            self.output_received.emit("[shell not running]\n")
            self.start_shell()
            if self.is_shell_starting():
                self.enqueue_startup_command(command)
                return
            # start_shell 是异步的；再发一次上次的提示符（或空串），
            # 让界面解开输入，而不是一直卡在 lock_input()。
            if self.last_prompt:
                self.prompt_detected.emit(self.last_prompt)
            else:
                self.prompt_detected.emit("")
            return

        # CMD 打出真正的提示符之前不要写。本地壳上的提示符只负责显示；
        # 这时注入会变成 `\radb`。
        if not self.last_prompt:
            if self.is_shell_starting() or self.is_shell_running():
                self.enqueue_startup_command(command)
                return
            self.output_received.emit("[shell not running]\n")
            self.start_shell()
            self.enqueue_startup_command(command)
            return

        if (
            self.process.state() == QProcess.Running
            and self._pty_process is None
            and self.is_interactive_command(command)
        ):
            if self._start_interactive_pty_command(command):
                return
        if self._pty_process is not None:
            queued_echoes = 0
            try:
                self._active_command = command
                queued_echoes = self._queue_pending_pty_command_echoes([command])
                self._write_pty_commands([command])
            except Exception as exc:
                self._active_command = ""
                self._rollback_pending_pty_command_echoes(queued_echoes)
                self.session_error.emit(f"Failed to write to pty: {exc}")
            return

        payload = f"{command}\r\n".encode(locale.getpreferredencoding(False), errors="replace")
        if self.process.state() == QProcess.Running:
            self._active_command = command
            self.process.write(payload)
            return

        if self._subprocess is not None and self._subprocess.stdin is not None:
            try:
                self._active_command = command
                self._subprocess.stdin.write(payload)
                self._subprocess.stdin.flush()
            except OSError as exc:
                self._active_command = ""
                self.session_error.emit(f"Failed to write to shell: {exc}")

    def send_raw_input(self, text: str, *, track_typeahead: bool = True) -> None:
        """把按键原样转发给正在运行的交互式终端程序。"""
        if not text or not self.is_shell_running():
            return
        if self._pty_process is not None:
            try:
                if track_typeahead:
                    self._note_pty_typeahead_input(text)
                self._pty_process.write(text)
            except Exception as exc:
                self.session_error.emit(f"Failed to write to pty: {exc}")
            return
        # 管道会话没有回显。本地把打进去的 REPL 文本显示出来，
        # 这样 `python` 在回车之后才不会看起来像卡死。
        visible = "".join(ch if ch >= " " or ch in "\r\n\t" else "" for ch in text)
        if visible:
            self.output_received.emit(visible.replace("\r", "\n"))
        payload = text.encode(locale.getpreferredencoding(False), errors="replace")
        if self.process.state() == QProcess.Running:
            self.process.write(payload)
            return
        if self._subprocess is not None and self._subprocess.stdin is not None:
            try:
                self._subprocess.stdin.write(payload)
                self._subprocess.stdin.flush()
            except OSError as exc:
                self.session_error.emit(f"Failed to write to shell: {exc}")

    def is_pty_session(self) -> bool:
        return self._pty_process is not None

    def send_ctrl_c(self) -> bool:
        """向活着的 shell 发 Ctrl+C，不拆掉整个会话。"""
        if not self.is_shell_running():
            return False
        # 大流量（logcat / tail -F）会坐在 24–80ms 的合并窗口里。
        # 先叫醒读线程，避免 SIGINT 排在一整段突发后面。
        self._pty_skip_coalesce.set()
        if self._pty_process is not None:
            self._ctrl_c_sequence += 1
            sequence = self._ctrl_c_sequence
            try:
                self._send_pty_interrupt(console_event=True)
                QTimer.singleShot(50, lambda seq=sequence: self._repeat_pty_interrupt(seq))
                QTimer.singleShot(160, lambda seq=sequence: self._repeat_pty_interrupt(seq))
                QTimer.singleShot(320, lambda seq=sequence: self._repeat_pty_interrupt(seq))
                return True
            except Exception as exc:
                self.session_error.emit(f"Failed to send Ctrl+C: {exc}")
                return False
        try:
            self.send_raw_input("\x03")
        except Exception as exc:
            self.session_error.emit(f"Failed to send Ctrl+C: {exc}")
            return False
        return True

    def _send_pty_interrupt(self, *, console_event: bool = False) -> None:
        """往 ConPTY 里多推几次 Ctrl+C，忙着的子进程才会真正停下来。

        pywinpty 的 ``sendintr()`` 只写一个 ``\\x03``。单个字节常常被
        logcat/tail 的洪流吃掉，所以再跟一个 ETX。冻结后的 GUI 宿主没有控制台，
        ``\\x03`` 可能永远变不成 CTRL_C_EVENT，因此第一次按下还会挂上控制台
        并向进程组发信号。
        """
        process = self._pty_process
        if process is None:
            return
        try:
            process.sendintr()
        except Exception:
            try:
                process.write("\x03")
            except Exception:
                pass
        try:
            # 第二个 ETX：单个字节常常被 logcat/tail 的洪流吞掉。
            process.write("\x03")
        except Exception:
            pass
        if console_event:
            pid = _winpty_child_pid(process)
            if pid > 0:
                _send_windows_ctrl_c(pid)

    def _invalidate_ctrl_c_retries(self) -> None:
        self._ctrl_c_sequence += 1

    def _repeat_pty_interrupt(self, sequence: int) -> None:
        if sequence != self._ctrl_c_sequence or self._pty_process is None:
            return
        self._pty_skip_coalesce.set()
        try:
            self._send_pty_interrupt()
        except Exception:
            pass

    def send_interrupt(self, working_directory: str | None = None) -> bool:
        """硬重建 shell。普通停止优先用 send_ctrl_c()。"""
        if not self.is_shell_running() and not self.is_shell_starting():
            return False
        restart_directory = working_directory or self.current_working_directory()
        self._invalidate_ctrl_c_retries()
        self._expected_process_stop_until = time.monotonic() + 2.0
        self.restart_pending = True
        self._terminate_process_tree(wait=False)
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            # 给 QProcess 一小段时间，在 restart_pending 仍为真时送出
            # finished/error。_handle_error 里的时间窗仍是兜底，
            # 不会把界面冻太久。
            self.process.waitForFinished(200)
        self.restart_pending = False
        self.start_shell(working_directory=restart_directory)
        return True

    def _append_output_text(self, text: str) -> None:
        """统一换行符格式后，再把输出转发给界面。

        回放回显在流里是一个占位符；到这里按它所在的位置改发
        ``replayed_command_echoed``，宿主才会在正确的行补画命令行。
        """
        if not text:
            return
        if REPLAY_ECHO_TOKEN_PREFIX not in text:
            self.output_received.emit(text.replace("\r\n", "\n"))
            return
        for index, part in enumerate(_REPLAY_ECHO_SPLIT_RE.split(text)):
            if index % 2:
                if part:
                    self.replayed_command_echoed.emit(part)
            elif part:
                self.output_received.emit(part.replace("\r\n", "\n"))

    def _consume_non_prompt_output(self) -> None:
        """先输出安全内容，同时保留可能尚未接收完整的提示符片段。"""
        if not self.stdout_buffer:
            return

        token_index = self.stdout_buffer.find(PROMPT_TOKEN)
        if token_index == -1:
            # 纯 CSI 垃圾先留在缓冲里。末尾一个换行也先扣住，
            # 等下一块数据再判断它是不是后面输出的一部分，
            # 还是 ConPTY 重复的命令回显结束符。
            if self._pty_process is not None and not self._pty_prompt_prefix_has_content(self.stdout_buffer):
                return
            safe_length = len(self.stdout_buffer) - _token_suffix_length(self.stdout_buffer, PROMPT_TOKEN)
            if safe_length > 0:
                safe_text = self.stdout_buffer[:safe_length]
                held_break = ""
                if self._pty_process is not None:
                    safe_text, held_break = split_trailing_line_break(safe_text)
                if safe_text:
                    self._append_output_text(safe_text)
                self.stdout_buffer = held_break + self.stdout_buffer[safe_length:]
            return

        if token_index > 0:
            self._append_prompt_prefix_output(self.stdout_buffer[:token_index])
            self.stdout_buffer = self.stdout_buffer[token_index:]

    def _process_prompt_buffer(self) -> None:
        """拆分普通输出和提示符标记；一旦识别到提示符就通知界面解锁输入。"""
        while self.stdout_buffer:
            token_index = self.stdout_buffer.find(PROMPT_TOKEN)
            if token_index == -1:
                self._consume_non_prompt_output()
                break

            if token_index > 0:
                self._append_prompt_prefix_output(self.stdout_buffer[:token_index])
                self.stdout_buffer = self.stdout_buffer[token_index:]

            match = self.prompt_pattern.match(self.stdout_buffer)
            if not match:
                break

            prompt_text = match.group(1)
            self.stdout_buffer = self.stdout_buffer[match.end() :]
            self.last_prompt = prompt_text
            self._connect_pending = False
            self._active_command = ""
            self._pty_skip_coalesce.clear()
            if self._startup_trace_active:
                self.startup_trace.emit(
                    f"prompt detected after {int((time.monotonic() - self._startup_trace_started_at) * 1000)} ms"
                )
                self._startup_trace_active = False
            if self._pending_startup_commands:
                pending = list(self._pending_startup_commands)
                self._pending_startup_commands = [
                    qualify_adb_executables(item, self.cached_adb_status.path)
                    for item in pending
                ]
                self._flush_pending_startup_commands()
                continue
            # 提示符说明中断已经完成；下一条命令打进去之前，
            # 把还没到点的重试作废。
            self._invalidate_ctrl_c_retries()
            self._dispatch_detected_prompt(prompt_text)
            # 回放回显可能和提示符落在同一次读取里，先就地剥掉。
            if self._pty_typeahead_echo_pending:
                self.stdout_buffer = self._strip_typeahead_echo_prefix(self.stdout_buffer)

    def _handle_stdout(self) -> None:
        """读取 shell 的增量输出，并交给提示符解析流程处理。"""
        process = self.sender()
        if isinstance(process, QProcess) and process is not self.process:
            self._handle_retired_qprocess_stdout(process, id(process))
            return
        raw = self.process.readAllStandardOutput()
        text = self._decode_bytes(raw.data())
        if not text:
            return

        self.stdout_buffer += text
        self._process_prompt_buffer()

    def _handle_subprocess_stdout(self, generation: int, raw: object) -> None:
        if generation in self._retired_subprocess_pending_bytes:
            pending = self._retired_subprocess_pending_bytes.get(generation, b"")
            text, pending = decode_output_bytes(bytes(raw), pending)
            self._retired_subprocess_pending_bytes[generation] = pending
            self._emit_retired_output(self._retired_subprocess_sinks.get(generation), text)
            return
        if generation != self._subprocess_generation:
            return
        text = self._decode_bytes(bytes(raw))
        if not text:
            return

        self.stdout_buffer += text
        self._process_prompt_buffer()

    def _handle_pty_stdout(self, generation: int, raw: object) -> None:
        if generation in self._retired_pty_sinks:
            self._emit_retired_output(self._retired_pty_sinks.get(generation), str(raw))
            return
        if generation != self._pty_generation:
            return
        text = str(raw)
        if not text:
            return
        text = self._normalize_pty_shell_output(text)
        if self._startup_trace_active and not self._startup_trace_first_output_seen:
            self._startup_trace_first_output_seen = True
            self.startup_trace.emit(
                f"first output after {int((time.monotonic() - self._startup_trace_started_at) * 1000)} ms"
            )
        self.stdout_buffer += text
        self._process_prompt_buffer()

    def _handle_started(self) -> None:
        process = self.sender()
        if isinstance(process, QProcess) and process is not self.process:
            return
        self._qprocess_start_inflight = False
        """shell 启动完成后，刷新窗口标题中的 adb 状态信息。"""
        self._emit_window_title()

    def _handle_finished(self, exit_code: int, exit_status) -> None:
        """shell 结束时刷新剩余输出，并在非重启场景下通知界面。"""
        process = self.sender()
        if isinstance(process, QProcess) and process is not self.process:
            self._handle_retired_qprocess_finished(process, id(process))
            return
        self._qprocess_start_inflight = False
        trailing_text = self._decode_bytes(b"", final=True)
        if trailing_text:
            self.stdout_buffer += trailing_text
        self._process_prompt_buffer()
        if self.stdout_buffer:
            self._append_output_text(self.stdout_buffer)
            self.stdout_buffer = ""
        self.ansi_buffer = ""

        if self.restart_pending:
            self.restart_pending = False
            return
        self._connect_pending = False
        self.session_finished.emit(exit_code)

    def _handle_subprocess_finished(self, generation: int, exit_code: int) -> None:
        if generation in self._retired_subprocess_pending_bytes:
            pending = self._retired_subprocess_pending_bytes.pop(generation, b"")
            sink_id = self._retired_subprocess_sinks.pop(generation, None)
            text, _pending = decode_output_bytes(b"", pending, final=True)
            self._emit_retired_output(sink_id, text)
            self._finish_retired_source(sink_id)
            return
        if generation != self._subprocess_generation:
            return
        self._subprocess = None
        trailing_text = self._decode_bytes(b"", final=True)
        if trailing_text:
            self.stdout_buffer += trailing_text
        self._process_prompt_buffer()
        if self.stdout_buffer:
            self._append_output_text(self.stdout_buffer)
            self.stdout_buffer = ""
        self.ansi_buffer = ""

        if self.restart_pending:
            self.restart_pending = False
            return
        self._connect_pending = False
        self.session_finished.emit(exit_code)

    def _handle_pty_finished(self, generation: int, exit_code: int) -> None:
        if generation in self._retired_pty_sinks:
            sink_id = self._retired_pty_sinks.pop(generation, None)
            self._finish_retired_source(sink_id)
            return
        if generation != self._pty_generation:
            return
        finished_process = self._pty_process
        self._pty_process = None
        self._dispose_pty_process_async(finished_process)
        interactive_command = self._interactive_pty_command
        self._interactive_pty_command = ""
        if self.restart_pending:
            self.stdout_buffer = ""
            self.restart_pending = False
            return
        if interactive_command:
            self._process_prompt_buffer()
            if self.stdout_buffer:
                self._append_output_text(self.stdout_buffer)
                self.stdout_buffer = ""
            self.ansi_buffer = ""
            self._active_command = ""
            if self.last_prompt:
                self.prompt_detected.emit(self.last_prompt)
            return
        if (
            not self._pty_fallback_attempted
            and not self.last_prompt
            and self._last_shell_start is not None
        ):
            self._pty_fallback_attempted = True
            program, arguments, working_directory, environment = self._last_shell_start
            self.stdout_buffer = ""
            self.ansi_buffer = ""
            self._decode_pending_bytes = b""
            self._start_qprocess_shell(program, arguments, working_directory, environment)
            return
        self._process_prompt_buffer()
        if self.stdout_buffer:
            self._append_output_text(self.stdout_buffer)
            self.stdout_buffer = ""
        self.ansi_buffer = ""

        self._connect_pending = False
        self.session_finished.emit(exit_code)

    def _handle_error(self, process_error) -> None:
        process = self.sender()
        if isinstance(process, QProcess) and process is not self.process:
            return
        self._qprocess_start_inflight = False
        """把 QProcess 级别的错误直接同步给界面。"""
        # 走 QProcess 时，``kill()`` / ``taskkill`` 是停掉持续命令的主动回退。
        # Qt 会把这种正常停止报成 ``Crashed``。不要把它当成应用错误抛出来；
        # 结束处理函数会自己更新 shell 状态。
        if (
            process_error == QProcess.Crashed
            and (
                self.restart_pending
                or time.monotonic() <= self._expected_process_stop_until
            )
        ):
            return
        if (
            process_error == QProcess.FailedToStart
            and not self._qprocess_fallback_attempted
            and self._last_shell_start is not None
        ):
            self._qprocess_fallback_attempted = True
            program, arguments, working_directory, environment = self._last_shell_start
            self._start_subprocess_shell(program, arguments, working_directory, environment)
            return

        error_text = self.process.errorString()
        if error_text:
            self.session_error.emit(f"{process_error}: {error_text}")
            return
        self.session_error.emit(str(process_error))
