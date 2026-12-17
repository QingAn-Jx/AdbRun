"""在线更新配置、版本清单解析、下载校验和安装器启动。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from ..app_meta import APP_NAME, APP_VERSION
from ..config.app_config import (
    app_config_path,
    load_app_section,
    save_app_section,
    write_json_payload,
)

DEFAULT_TIMEOUT_SEC = 20
DOWNLOAD_CHUNK_SIZE = 128 * 1024


@dataclass(frozen=True)
class UpdateConfig:
    """在线更新的用户配置。"""

    manifest_url: str
    request_timeout_sec: int = DEFAULT_TIMEOUT_SEC
    download_dir: str = ""


@dataclass(frozen=True)
class UpdateInfo:
    """从更新清单解析出的新版本信息。"""

    version: str
    installer_url: str
    installer_name: str
    notes: str = ""
    published_at: str = ""
    sha256: str = ""


def update_config_path() -> Path:
    """返回更新配置所在的统一配置文件路径。"""

    return app_config_path()


def parse_update_config_payload(payload: Any) -> UpdateConfig:
    """把配置 JSON 归一成 UpdateConfig，并校验基本字段。"""

    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ValueError("更新配置必须是 JSON 对象")

    manifest_url = str(payload.get("manifest_url", "")).strip()

    raw_timeout = payload.get("request_timeout_sec", DEFAULT_TIMEOUT_SEC)
    try:
        request_timeout_sec = int(raw_timeout)
    except (TypeError, ValueError) as exc:
        raise ValueError("request_timeout_sec 必须是整数") from exc
    if request_timeout_sec < 5:
        raise ValueError("request_timeout_sec 不能小于 5")

    download_dir = str(payload.get("download_dir", "")).strip()

    return UpdateConfig(
        manifest_url=manifest_url,
        request_timeout_sec=request_timeout_sec,
        download_dir=download_dir,
    )


def update_config_to_payload(config: UpdateConfig) -> dict[str, Any]:
    """把 UpdateConfig 转成可写入配置文件的 JSON 对象。"""

    return {
        "manifest_url": str(config.manifest_url).strip(),
        "request_timeout_sec": max(5, int(config.request_timeout_sec)),
        "download_dir": str(config.download_dir).strip(),
    }


def load_update_config(path: Path | None = None) -> UpdateConfig:
    """读取更新配置，并允许环境变量覆盖清单地址和下载目录。"""

    config = UpdateConfig(manifest_url="")
    try:
        if path is not None and path.exists():
            payload = json.loads(path.read_text(encoding="utf-8"))
            config = parse_update_config_payload(payload)
        else:
            payload = load_app_section("update_config", {})
            config = parse_update_config_payload(payload)
    except (OSError, json.JSONDecodeError, ValueError):
        config = UpdateConfig(manifest_url="")

    manifest_url = config.manifest_url
    env_manifest = os.getenv("ADB_RUN_UPDATE_MANIFEST_URL", "").strip()
    if env_manifest:
        manifest_url = env_manifest

    request_timeout_sec = max(5, int(config.request_timeout_sec))
    download_dir = config.download_dir
    env_download_dir = os.getenv("ADB_RUN_UPDATE_DOWNLOAD_DIR", "").strip()
    if env_download_dir:
        download_dir = env_download_dir

    return UpdateConfig(
        manifest_url=manifest_url,
        request_timeout_sec=request_timeout_sec,
        download_dir=download_dir,
    )


def save_update_config(config: UpdateConfig, path: Path | None = None) -> Path:
    """保存更新配置到统一配置分区或指定文件。"""

    payload = update_config_to_payload(config)
    if path is not None:
        return write_json_payload(path, payload)
    return save_app_section("update_config", payload)


def parse_update_info(payload: Any) -> UpdateInfo:
    """解析远端版本清单，得到安装包地址、版本和校验信息。"""

    if not isinstance(payload, dict):
        raise ValueError("manifest 必须是 JSON 对象")

    windows_payload = payload.get("windows")
    if isinstance(windows_payload, dict):
        payload = windows_payload

    version = str(payload.get("version", "")).strip().lstrip("vV")
    installer_url = str(payload.get("installer_url", "")).strip()
    if not version:
        raise ValueError("缺少 version")
    if not installer_url:
        raise ValueError("缺少 installer_url")

    installer_name = str(payload.get("installer_name", "")).strip()
    if not installer_name:
        installer_name = _installer_name_from_source(installer_url, version)
    installer_name = _safe_installer_file_name(installer_name, version)

    notes = str(payload.get("notes") or payload.get("release_notes") or "").strip()
    published_at = str(payload.get("published_at", "")).strip()
    sha256 = str(payload.get("installer_sha256") or payload.get("sha256") or "").strip().lower()

    return UpdateInfo(
        version=version,
        installer_url=installer_url,
        installer_name=installer_name,
        notes=notes,
        published_at=published_at,
        sha256=sha256,
    )


def is_newer_version(candidate: str, current: str) -> bool:
    """比较版本号，判断候选版本是否高于当前版本。"""

    return _version_tuple(candidate) > _version_tuple(current)


def describe_update_config(config: UpdateConfig) -> str:
    """生成适合展示在菜单里的更新配置摘要。"""

    if config.manifest_url:
        return f"manifest: {config.manifest_url}"
    return f"manifest 未配置，请编辑 {update_config_path().name}"


def launch_installer_after_exit(installer_path: str | os.PathLike[str]) -> Path:
    """校验安装包路径并通过临时 cmd 在应用退出后启动安装器。"""

    installer = Path(installer_path).resolve()
    if not installer.exists():
        raise FileNotFoundError(f"安装包不存在: {installer}")

    launcher_path = installer.with_suffix(installer.suffix + ".launch.cmd")
    launcher_text = "\r\n".join(
        [
            "@echo off",
            "setlocal",
            "timeout /t 2 /nobreak >nul",
            f'start "" "{installer}"',
            'del "%~f0"',
            "",
        ]
    )
    launcher_path.write_text(launcher_text, encoding="utf-8")

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(["cmd.exe", "/c", str(launcher_path)], creationflags=creation_flags)
    return launcher_path


class UpdateCheckWorker(QObject):
    """后台检查更新，避免网络请求阻塞主界面。"""

    finished = Signal(bool, bool, object, str)

    def __init__(self, current_version: str, config: UpdateConfig):
        super().__init__()
        self.current_version = current_version
        self.config = config

    @Slot()
    def run(self) -> None:
        manifest_url = self.config.manifest_url.strip()
        if not manifest_url:
            self.finished.emit(False, False, None, f"未配置在线更新地址，请编辑 {update_config_path()}")
            return

        try:
            manifest_payload = _load_json_source(manifest_url, self.config.request_timeout_sec)
            update_info = parse_update_info(manifest_payload)
        except Exception as exc:
            self.finished.emit(False, False, None, f"检查更新失败: {exc}")
            return

        if is_newer_version(update_info.version, self.current_version):
            self.finished.emit(True, True, update_info, f"发现新版本 v{update_info.version}")
            return

        if _version_tuple(update_info.version) == _version_tuple(self.current_version):
            self.finished.emit(True, False, update_info, f"当前已是最新版本 v{self.current_version}")
            return

        self.finished.emit(
            True,
            False,
            update_info,
            f"服务器版本 v{update_info.version} 不高于当前版本 v{self.current_version}",
        )


class UpdateDownloadWorker(QObject):
    """后台下载安装包并做可选 SHA-256 校验。"""

    progress = Signal(int, int)
    finished = Signal(bool, str, object, bool)

    def __init__(self, update_info: UpdateInfo, config: UpdateConfig):
        super().__init__()
        self.update_info = update_info
        self.config = config
        self._cancel_requested = False

    @Slot()
    def cancel(self) -> None:
        self._cancel_requested = True

    @Slot()
    def run(self) -> None:
        target_path = self._target_installer_path()
        temp_path = target_path.with_suffix(target_path.suffix + ".part")
        hasher = hashlib.sha256() if self.update_info.sha256 else None
        bytes_received = 0

        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            if temp_path.exists():
                temp_path.unlink()

            source_path = Path(self.update_info.installer_url)
            if source_path.exists():
                total_bytes = source_path.stat().st_size
                with source_path.open("rb") as source, temp_path.open("wb") as handle:
                    bytes_received = self._copy_stream(source, handle, total_bytes, hasher)
            else:
                request = urllib.request.Request(
                    self.update_info.installer_url,
                    headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"},
                )
                with urllib.request.urlopen(request, timeout=self.config.request_timeout_sec) as response:
                    total_bytes = int(response.headers.get("Content-Length") or 0)
                    with temp_path.open("wb") as handle:
                        bytes_received = self._copy_stream(response, handle, total_bytes, hasher)

            if self._cancel_requested:
                raise RuntimeError("下载已取消")

            if hasher is not None and hasher.hexdigest().lower() != self.update_info.sha256.lower():
                raise RuntimeError("下载完成，但 sha256 校验失败")

            if target_path.exists():
                target_path.unlink()
            temp_path.replace(target_path)
            self.progress.emit(bytes_received, bytes_received)
            self.finished.emit(True, f"更新包已下载到:\n{target_path}", str(target_path), False)
        except Exception as exc:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
            cancelled = self._cancel_requested
            message = "下载已取消" if cancelled else f"下载更新失败: {exc}"
            self.finished.emit(False, message, None, cancelled)

    def _copy_stream(self, source, handle, total_bytes: int, hasher) -> int:
        bytes_received = 0
        self.progress.emit(0, total_bytes)
        while True:
            if self._cancel_requested:
                break
            chunk = source.read(DOWNLOAD_CHUNK_SIZE)
            if not chunk:
                break
            handle.write(chunk)
            bytes_received += len(chunk)
            if hasher is not None:
                hasher.update(chunk)
            self.progress.emit(bytes_received, total_bytes)
        return bytes_received

    def _target_installer_path(self) -> Path:
        if self.config.download_dir:
            root = Path(self.config.download_dir).expanduser()
        else:
            root = Path(tempfile.gettempdir()) / "terminal_console_updates"
        return root / self.update_info.installer_name


def _version_tuple(version: str) -> tuple[int, ...]:
    cleaned = str(version).strip().lstrip("vV")
    if not cleaned:
        return (0, 0, 0, 0)

    parts: list[int] = []
    for raw_part in cleaned.replace("-", ".").split("."):
        digits = "".join(ch for ch in raw_part if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


def _installer_name_from_source(installer_url: str, version: str) -> str:
    parsed = urllib.parse.urlsplit(installer_url)
    if parsed.scheme or parsed.netloc:
        remote_name = Path(urllib.parse.unquote(parsed.path)).name
        if remote_name:
            return remote_name

    local_candidate = Path(installer_url)
    if local_candidate.name and local_candidate.suffix:
        return local_candidate.name

    remote_name = Path(urllib.parse.unquote(parsed.path)).name
    if remote_name:
        return remote_name
    return f"terminal-console-{version}-setup.exe"


def _safe_installer_file_name(file_name: str, version: str) -> str:
    raw_name = str(file_name or "").strip()
    name = PureWindowsPath(raw_name).name
    name = Path(name).name
    name = "".join(char for char in name if char not in '<>:"/\\|?*').strip().strip(".")
    if not name:
        return f"terminal-console-{version}-setup.exe"
    return name


def _load_json_source(source: str, timeout_sec: int) -> Any:
    local_path = Path(source)
    if local_path.exists():
        return json.loads(local_path.read_text(encoding="utf-8"))

    request = urllib.request.Request(source, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    with urllib.request.urlopen(request, timeout=timeout_sec) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return json.loads(response.read().decode(charset))
