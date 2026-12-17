"""ADB 可执行文件探测、设备列表解析和 Windows PATH 辅助逻辑。"""

from __future__ import annotations

import locale
import os
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from ..app_meta import APP_ROOT_PATH

try:
    import winreg
except ImportError:
    winreg = None


MAX_ADB_DEVICES_OUTPUT_CHARS = 200_000
MAX_ADB_DEVICE_LINES = 300
IGNORED_ADB_DEVICE_LINE_PREFIXES = (
    "* daemon",
    "adb server",
    "adb.exe:",
    "error:",
    "failed",
    "cannot",
)


@dataclass(frozen=True)
class AdbStatus:
    """描述当前 adb 的探测结果。"""

    found: bool
    path: str | None
    source: str | None


@dataclass(frozen=True)
class AdbDevice:
    """描述 `adb devices -l` 返回的一台设备。"""

    serial: str
    state: str
    model: str | None = None
    product: str | None = None
    device: str | None = None
    transport_id: str | None = None
    connection: str | None = None


class AdbDeviceListError(RuntimeError):
    """`adb devices -l` 无法可靠执行时抛出。"""


def _walk_for_target(start_dir: str, target_name: str, max_depth: int = 2) -> str | None:
    """在限定深度内遍历目录树，返回第一个匹配到的目标文件。"""
    if not start_dir or not os.path.isdir(start_dir):
        return None

    start_dir = os.path.normpath(start_dir)
    base_depth = start_dir.count(os.sep)
    target_name = target_name.lower()

    for current_root, dir_names, file_names in os.walk(start_dir):
        current_depth = current_root.count(os.sep) - base_depth
        lower_files = {name.lower(): name for name in file_names}
        if target_name in lower_files:
            return os.path.join(current_root, lower_files[target_name])
        if current_depth >= max_depth:
            dir_names[:] = []

    return None


def deduplicate_paths(path_entries: list[str]) -> list[str]:
    """保持 PATH 顺序不变，同时去掉空项和重复项。"""
    merged: list[str] = []
    seen: set[str] = set()

    for item in path_entries:
        if not item:
            continue
        normalized = os.path.normcase(os.path.normpath(item))
        if normalized in seen:
            continue
        seen.add(normalized)
        merged.append(item)

    return merged


_REGISTRY_MACHINE_ENV = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
_REGISTRY_USER_ENV = r"Environment"
# 安装或切换 platform-tools 时经常会变的环境变量。
_REFRESHABLE_ENV_KEYS = (
    "ANDROID_HOME",
    "ANDROID_SDK_ROOT",
    "ANDROID_SDK_HOME",
    "ANDROID_NDK_HOME",
    "JAVA_HOME",
)


def _query_registry_env_value(root, sub_key: str, name: str) -> str | None:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(root, sub_key) as handle:
            value, value_type = winreg.QueryValueEx(handle, name)
    except FileNotFoundError:
        return None
    except OSError:
        return None
    if value is None:
        return ""
    text = str(value)
    if winreg is not None and value_type == getattr(winreg, "REG_EXPAND_SZ", None):
        return os.path.expandvars(text)
    return text


def read_windows_registry_path() -> str:
    """直接从 Windows 注册表读取最新的用户 PATH 和系统 PATH。"""
    if winreg is None:
        return ""

    path_entries: list[str] = []
    registry_locations = [
        (winreg.HKEY_LOCAL_MACHINE, _REGISTRY_MACHINE_ENV),
        (winreg.HKEY_CURRENT_USER, _REGISTRY_USER_ENV),
    ]

    for root, sub_key in registry_locations:
        value = _query_registry_env_value(root, sub_key, "Path")
        if value:
            expanded_entries = [os.path.expandvars(item) for item in str(value).split(os.pathsep)]
            path_entries.extend(expanded_entries)

    return os.pathsep.join(deduplicate_paths(path_entries))


def read_windows_registry_env_var(name: str) -> str | None:
    """从当前注册表读一个环境变量。用户值覆盖系统值。"""
    if winreg is None or not name:
        return None
    user_value = _query_registry_env_value(winreg.HKEY_CURRENT_USER, _REGISTRY_USER_ENV, name)
    if user_value is not None:
        return user_value
    return _query_registry_env_value(winreg.HKEY_LOCAL_MACHINE, _REGISTRY_MACHINE_ENV, name)


def apply_windows_registry_environment() -> dict[str, str]:
    """把当前注册表里的 PATH / Android SDK 变量并进本进程。

    正在运行的进程保留启动时的 PATH 快照。系统属性里的改动，
    要等我们自己重读注册表才看得见。
    注册表项放在前面，新装的 adb 才能优先命中，同时不丢掉
    只存在于启动环境里的 Python / Qt 路径。
    """
    updated: dict[str, str] = {}
    registry_path = read_windows_registry_path()
    if registry_path:
        current_path = os.environ.get("PATH", "")
        merged = os.pathsep.join(
            deduplicate_paths(
                registry_path.split(os.pathsep) + (current_path.split(os.pathsep) if current_path else [])
            )
        )
        os.environ["PATH"] = merged
        updated["PATH"] = merged
    for key in _REFRESHABLE_ENV_KEYS:
        value = read_windows_registry_env_var(key)
        if value:
            os.environ[key] = value
            updated[key] = value
    return updated


ADB_SERVER_PORT = 5037
_ADB_TRANSIENT_FAULT_MARKERS = (
    "protocol fault",
    "couldn't read status",
    "could not read ok",
    "connection reset",
    "connection refused",
    "cannot connect to daemon",
    "daemon not running",
    "failed to start daemon",
    "cannot bind",
    "address already in use",
)


def is_transient_adb_server_error(detail: str) -> bool:
    """adb 正在和尚未退出的守护进程抢端口时为真（第一次重启最常见）。"""
    lowered = str(detail or "").casefold()
    if not lowered:
        return False
    return any(marker in lowered for marker in _ADB_TRANSIENT_FAULT_MARKERS)


def friendly_adb_restart_message(ok: bool, detail: str = "", device_count: int | None = None) -> str:
    """给用户看的重启文案。绝不把 adb 原始英文 stderr 露出来。"""
    text = str(detail or "").strip()
    if ok:
        if device_count is None:
            return text or "ADB 服务已重启"
        return f"ADB 服务已重启 · 设备 {int(device_count)} 台"
    if is_transient_adb_server_error(text):
        return "ADB 服务重启失败：旧进程尚未退出干净，请再试一次"
    if text.startswith("ADB ") or text.startswith("adb ") or text.startswith("未找到"):
        return text
    if text:
        return f"ADB 服务重启失败：{text}"
    return "ADB 服务重启失败"


def _adb_port_in_use() -> bool:
    """127.0.0.1:5037 上有东西在接受连接时为真。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.05)
    try:
        return sock.connect_ex(("127.0.0.1", ADB_SERVER_PORT)) == 0
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _wait_adb_port_released(timeout_sec: float = 0.4) -> bool:
    """等到 127.0.0.1:5037 不再接受连接。"""
    deadline = time.monotonic() + max(0.03, float(timeout_sec))
    while time.monotonic() < deadline:
        if not _adb_port_in_use():
            return True
        time.sleep(0.025)
    return not _adb_port_in_use()


def _run_adb_server_command(
    executable: str,
    args: list[str],
    *,
    timeout_sec: float,
    encoding: str,
    creation_flags: int,
) -> tuple[int, str]:
    """跑 kill-server / start-server，并等到客户端结束。

    不要缩短调用方给的超时。adb 冷启动本机大约 5s；刚 kill
    完立刻 start 时，失败也要约 9–10s 才返回。截成 6s 会把还在跑的
    start-server 误报成超时。
    """
    completed = subprocess.run(
        [executable, *args],
        capture_output=True,
        text=True,
        encoding=encoding,
        errors="replace",
        timeout=timeout_sec,
        check=False,
        creationflags=creation_flags,
        stdin=subprocess.DEVNULL,
    )
    detail = (completed.stderr or completed.stdout or "").strip()
    return int(completed.returncode or 0), detail


def restart_adb_daemon(
    executable: str,
    *,
    timeout_sec: float = 20,
) -> tuple[bool, str, list[AdbDevice]]:
    """先 kill-server，等 5037 释放，再重试 start-server，然后列设备。"""
    if not executable or not os.path.isfile(executable):
        return False, "ADB 可执行文件不存在或不可用", []

    timeout_sec = max(2.0, float(timeout_sec))
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    encoding = locale.getpreferredencoding(False)

    try:
        _run_adb_server_command(
            executable,
            ["kill-server"],
            timeout_sec=timeout_sec,
            encoding=encoding,
            creation_flags=creation_flags,
        )
    except subprocess.TimeoutExpired:
        # 客户端卡住了；守护进程可能还在退出。继续往下等 5037。
        pass
    except Exception as exc:
        return False, f"adb kill-server 失败：{exc}", []

    # 对还活着的 adb 发 kill-server，几十毫秒就返回，但旧守护进程
    # 仍在拆除。启动前要等到 5037 真正空出来。
    if not _wait_adb_port_released(timeout_sec=2.0):
        time.sleep(0.2)

    start_detail = ""
    started = False
    for attempt in range(3):
        timed_out = False
        try:
            code, start_detail = _run_adb_server_command(
                executable,
                ["start-server"],
                timeout_sec=timeout_sec,
                encoding=encoding,
                creation_flags=creation_flags,
            )
        except subprocess.TimeoutExpired:
            start_detail = f"adb start-server 超时（{timeout_sec:g}s）"
            code = -1
            timed_out = True
        except Exception as exc:
            return False, f"adb start-server 失败：{exc}", []
        # 客户端超时后握手可能还在进行；5037 已经在听，说明守护进程起来了。
        if code == 0 or _adb_port_in_use():
            started = True
            break
        if start_detail and not timed_out and not is_transient_adb_server_error(start_detail):
            return False, friendly_adb_restart_message(False, start_detail), []
        _wait_adb_port_released(timeout_sec=0.5)
        time.sleep(0.2 * (attempt + 1))

    if not started:
        return False, friendly_adb_restart_message(False, start_detail), []

    last_devices_error = ""
    devices_timeout_sec = min(12.0, max(5.0, timeout_sec))
    for attempt in range(2):
        try:
            devices = list_adb_devices(
                executable,
                timeout_sec=devices_timeout_sec,
                raise_on_error=True,
            )
            return True, friendly_adb_restart_message(True, device_count=len(devices)), devices
        except Exception as exc:
            last_devices_error = str(exc)
            if attempt == 0 and is_transient_adb_server_error(last_devices_error):
                time.sleep(0.2)
                continue
            break
    return True, f"ADB 服务已重启，但刷新设备失败：{last_devices_error}", []


def _where_adb() -> list[str]:
    """调用 Windows 的 `where adb`，尽量复用系统原生的查找能力。"""
    try:
        completed = subprocess.run(
            ["where.exe", "adb"],
            capture_output=True,
            text=True,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=3,
            check=False,
        )
        if completed.stdout:
            return [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    except Exception:
        pass
    return []


def _infer_connection_type(serial: str) -> str:
    lower = serial.lower()
    if lower.startswith("emulator-"):
        return "模拟器"
    if ":" in serial:
        return "Wi-Fi"
    return "USB"


def _parse_adb_devices_output(output: str) -> list[AdbDevice]:
    devices: list[AdbDevice] = []
    for raw_line in output.replace("\r\n", "\n").split("\n")[:MAX_ADB_DEVICE_LINES]:
        line = raw_line.strip()
        if not line:
            continue
        lowered = line.casefold()
        if lowered.startswith("list of devices attached"):
            continue
        if any(lowered.startswith(prefix) for prefix in IGNORED_ADB_DEVICE_LINE_PREFIXES):
            continue
        if len(line) > 4096:
            continue

        parts = line.split()
        if len(parts) < 2:
            continue

        serial = parts[0]
        state = parts[1]
        payload: dict[str, str] = {}
        for token in parts[2:]:
            if ":" not in token:
                continue
            key, value = token.split(":", 1)
            payload[key] = value

        devices.append(
            AdbDevice(
                serial=serial,
                state=state,
                model=payload.get("model"),
                product=payload.get("product"),
                device=payload.get("device"),
                transport_id=payload.get("transport_id"),
                connection=_infer_connection_type(serial),
            )
        )
    return devices


def detect_adb_candidates(
    search_path: str | None = None,
    *,
    include_drive_scan: bool = False,
) -> list[tuple[str, str]]:
    """从 PATH、SDK 环境变量、常见目录和磁盘浅扫描中收集 adb 候选路径。"""
    candidates: list[tuple[str, str]] = []

    for name in ("adb", "adb.exe"):
        found = shutil.which(name, path=search_path)
        if found:
            candidates.append(("path", found))

    # `where adb` 是一个 0–3 秒的子进程。PATH 已经解析到 adb 时跳过。
    if not any(os.path.isfile(os.path.normpath(path)) for _source, path in candidates):
        for item in _where_adb():
            candidates.append(("where", item))

    env_roots = [
        ("ANDROID_HOME", os.environ.get("ANDROID_HOME")),
        ("ANDROID_SDK_ROOT", os.environ.get("ANDROID_SDK_ROOT")),
        ("LOCALAPPDATA_SDK", os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk")),
        ("HOME_SDK", os.path.join(str(Path.home()), "AppData", "Local", "Android", "Sdk")),
    ]
    for source_name, root in env_roots:
        if root:
            candidates.append((source_name, os.path.join(root, "platform-tools", "adb.exe")))

    project_root = APP_ROOT_PATH
    candidates.extend(
        [
            ("project", str(project_root / "platform-tools" / "adb.exe")),
            ("project", str(project_root / "tools" / "platform-tools" / "adb.exe")),
            ("project", str(project_root / "adb.exe")),
        ]
    )

    has_existing_candidate = any(os.path.isfile(os.path.normpath(candidate)) for _source, candidate in candidates)
    if include_drive_scan and not has_existing_candidate:
        search_roots: list[str] = []
        project_drive = project_root.drive
        if project_drive:
            search_roots.append(f"{project_drive}{os.sep}")

        home_drive = Path.home().drive
        if home_drive:
            search_roots.append(f"{home_drive}{os.sep}")

        seen_roots: set[str] = set()
        for root in search_roots:
            normalized_root = os.path.normpath(root)
            if normalized_root in seen_roots:
                continue
            seen_roots.add(normalized_root)
            found = _walk_for_target(normalized_root, "adb.exe", max_depth=2)
            if found:
                candidates.append(("drive_scan", found))

    return candidates


def resolve_adb_executable(
    search_path: str | None = None,
    *,
    include_drive_scan: bool = False,
) -> str | None:
    """从候选列表中返回第一个真实存在且可用的 adb 路径。"""
    seen: set[str] = set()
    for _, candidate in detect_adb_candidates(search_path, include_drive_scan=include_drive_scan):
        normalized = os.path.normpath(candidate)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        if os.path.isfile(normalized):
            return normalized
    return None


def list_adb_devices(
    adb_executable: str | None = None,
    *,
    search_path: str | None = None,
    timeout_sec: int | float = 8,
    cancel_event: Event | None = None,
    raise_on_error: bool = False,
) -> list[AdbDevice]:
    """返回 `adb devices -l` 报上来的设备。

    必须用 communicate 读满管道。旧实现只 poll 不读 PIPE，adb 输出稍多就会
    塞满缓冲区并死锁；超时 kill 后若不排空管道，还可能残留进程锁住 5037，
    表现为「刷新设备有概率卡死」。
    """

    executable = adb_executable
    if not executable:
        executable = resolve_adb_executable(search_path)
    if not executable or not os.path.isfile(executable):
        if raise_on_error:
            raise AdbDeviceListError("ADB 可执行文件不存在或不可用")
        return []

    timeout_sec = max(0.5, float(timeout_sec))
    process: subprocess.Popen | None = None
    try:
        process = subprocess.Popen(
            [executable, "devices", "-l"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        stdout, stderr, timed_out, cancelled = _run_adb_devices_process(
            process,
            timeout_sec=timeout_sec,
            cancel_event=cancel_event,
        )
        if cancelled:
            return []
        if timed_out:
            if raise_on_error:
                raise AdbDeviceListError(f"adb devices -l 执行超时（{timeout_sec:g}s）")
            return []

        if process.returncode not in (0, None):
            message = (stderr or stdout or f"adb devices -l 返回码 {process.returncode}").strip()
            # daemon 刚启动时偶发非 0，仍尽量解析已有输出。
            devices = _parse_adb_devices_output((stdout or "")[:MAX_ADB_DEVICES_OUTPUT_CHARS])
            if devices:
                return devices
            if raise_on_error:
                raise AdbDeviceListError(message)
            return []
    except AdbDeviceListError:
        raise
    except Exception as exc:
        if process is not None:
            _force_kill_process(process)
            try:
                process.communicate(timeout=1)
            except Exception:
                pass
        if raise_on_error:
            raise AdbDeviceListError(str(exc) or exc.__class__.__name__) from exc
        return []

    return _parse_adb_devices_output((stdout or "")[:MAX_ADB_DEVICES_OUTPUT_CHARS])


def _force_kill_process(process: subprocess.Popen) -> None:
    """尽量干净地结束 adb 子进程（含 Windows 进程树兜底）。"""

    if process.poll() is not None:
        return
    try:
        process.kill()
    except OSError:
        pass
    if os.name == "nt" and getattr(process, "pid", None):
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                creationflags=creation_flags,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def _run_adb_devices_process(
    process: subprocess.Popen,
    *,
    timeout_sec: float,
    cancel_event: Event | None,
) -> tuple[str, str, bool, bool]:
    """执行 adb devices 子进程并读满输出。

    返回 (stdout, stderr, timed_out, cancelled)。
    """

    if cancel_event is None:
        try:
            stdout, stderr = process.communicate(timeout=timeout_sec)
            return stdout or "", stderr or "", False, False
        except subprocess.TimeoutExpired:
            _force_kill_process(process)
            try:
                stdout, stderr = process.communicate(timeout=2)
            except Exception:
                stdout, stderr = "", ""
            return stdout or "", stderr or "", True, False

    # cancel 路径：communicate 放到守护线程，避免阻塞无法响应取消/关闭。
    import threading

    box: dict[str, object] = {
        "done": False,
        "stdout": "",
        "stderr": "",
        "timed_out": False,
        "error": None,
    }

    def _reader() -> None:
        try:
            out, err = process.communicate(timeout=timeout_sec)
            box["stdout"] = out or ""
            box["stderr"] = err or ""
        except subprocess.TimeoutExpired:
            box["timed_out"] = True
            _force_kill_process(process)
            try:
                out, err = process.communicate(timeout=2)
                box["stdout"] = out or ""
                box["stderr"] = err or ""
            except Exception:
                pass
        except Exception as exc:  # pragma: no cover
            box["error"] = exc
            _force_kill_process(process)
            try:
                process.communicate(timeout=1)
            except Exception:
                pass
        finally:
            box["done"] = True

    reader = threading.Thread(target=_reader, name="adb-devices-reader", daemon=True)
    reader.start()
    while not box["done"]:
        if cancel_event.is_set():
            _force_kill_process(process)
            reader.join(timeout=3)
            return str(box.get("stdout") or ""), str(box.get("stderr") or ""), False, True
        reader.join(timeout=0.05)

    if box["error"] is not None:
        raise box["error"]  # type: ignore[misc]
    return (
        str(box.get("stdout") or ""),
        str(box.get("stderr") or ""),
        bool(box.get("timed_out")),
        False,
    )


def detect_adb_status(
    search_path: str | None = None,
    *,
    include_drive_scan: bool = False,
) -> AdbStatus:
    """返回 adb 探测结果，包含是否找到、路径和来源。"""
    for source, candidate in detect_adb_candidates(search_path, include_drive_scan=include_drive_scan):
        normalized = os.path.normpath(candidate)
        if normalized and os.path.isfile(normalized):
            return AdbStatus(found=True, path=normalized, source=source)

    return AdbStatus(found=False, path=None, source=None)
