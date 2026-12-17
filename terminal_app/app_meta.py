"""应用名称、版本号和资源/用户数据根路径等全局元信息。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "ADBRUN"
APP_VERSION = "1.0.0"


def app_install_root_path() -> Path:
    """返回安装根目录，源码运行和打包后的可执行文件都适用。"""

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def app_resource_root_path() -> Path:
    """返回打包资源所在的根目录。"""

    if getattr(sys, "frozen", False):
        return Path(__file__).resolve().parents[1]
    return app_install_root_path()


def app_user_data_root_path() -> Path:
    """返回当前用户可写的数据目录，用来放配置和日志。"""

    override_path = os.environ.get("ADBRUN_USER_DATA_DIR", "").strip()
    if override_path:
        return Path(override_path).expanduser()

    if not getattr(sys, "frozen", False):
        return app_install_root_path() / ".adbrun-dev"

    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / APP_NAME

    user_profile = os.environ.get("USERPROFILE", "").strip()
    if user_profile:
        return Path(user_profile) / "AppData" / "Local" / APP_NAME

    return Path.home() / f".{APP_NAME.lower()}"


def app_logs_dir_path() -> Path:
    """返回终端会话日志目录。"""

    override_path = os.environ.get("ADBRUN_LOGS_DIR", "").strip()
    if override_path:
        return Path(override_path).expanduser()

    if getattr(sys, "frozen", False):
        return app_install_root_path() / "logs"

    return app_user_data_root_path() / "logs"


APP_ROOT_PATH = app_install_root_path()
APP_RESOURCE_ROOT_PATH = app_resource_root_path()
APP_USER_DATA_ROOT_PATH = app_user_data_root_path()
APP_LOGS_DIR_PATH = app_logs_dir_path()
APP_ICON_PATH = APP_RESOURCE_ROOT_PATH / "favicon.ico"
