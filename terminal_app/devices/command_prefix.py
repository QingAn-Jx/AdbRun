"""QML 工作台使用的类 ADB 命令前缀匹配。

设置键和解析器以前在已移除的 Widgets 设备面板里。工作台仍读同一份已保存的键，所以留在这里。
"""

from __future__ import annotations

import re

DEFAULT_TARGET_DEVICE_SETTINGS_KEY = "default_target_device_serial"
COMMAND_PREFIX_NAMES_SETTINGS_KEY = "command_prefix_names"
DEFAULT_COMMAND_PREFIX_NAMES = ("adb",)
DEFAULT_COMMAND_PREFIX_NAMES_TEXT = "adb"
SEND_PREFIX_1_ENABLED_SETTINGS_KEY = "send_prefix_1_enabled"
SEND_PREFIX_1_TEXT_SETTINGS_KEY = "send_prefix_1_text"
SEND_PREFIX_1_ACTIVE_SETTINGS_KEY = "send_prefix_1_active"
SEND_PREFIX_2_ENABLED_SETTINGS_KEY = "send_prefix_2_enabled"
SEND_PREFIX_2_TEXT_SETTINGS_KEY = "send_prefix_2_text"
SEND_PREFIX_2_ACTIVE_SETTINGS_KEY = "send_prefix_2_active"
DEFAULT_SEND_PREFIX_1_TEXT = "adb shell"
DEFAULT_SEND_PREFIX_2_TEXT = "adb shell"
ADB_HOST_COMMAND_TOKENS = {
    "devices",
    "help",
    "version",
    "start-server",
    "kill-server",
    "connect",
    "disconnect",
    "pair",
    "server-version",
    "host-features",
    "features",
    "mdns",
}
ADB_GLOBAL_OPTIONS_WITH_VALUE = {"-s", "-t", "-H", "-P", "-L"}


def parse_command_prefix_names(value: object | None) -> tuple[str, ...]:
    """把设置字符串拆成可执行文件名，用于类 ADB 匹配。"""
    raw = str(value or "").strip()
    if not raw:
        return DEFAULT_COMMAND_PREFIX_NAMES
    names: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[,;\s]+", raw):
        name = part.strip().strip("\"'")
        if not name:
            continue
        name = name.replace("\\", "/").split("/")[-1]
        if name.lower().endswith(".exe"):
            name = name[:-4]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]*", name):
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return tuple(names) if names else DEFAULT_COMMAND_PREFIX_NAMES


def format_command_prefix_names(names: tuple[str, ...] | list[str] | None = None) -> str:
    items = tuple(names) if names else DEFAULT_COMMAND_PREFIX_NAMES
    return ", ".join(items)


def build_command_prefix_re(names: tuple[str, ...] | list[str] | None = None) -> re.Pattern[str]:
    items = tuple(names) if names else DEFAULT_COMMAND_PREFIX_NAMES
    if not items:
        items = DEFAULT_COMMAND_PREFIX_NAMES
    alt = "|".join(re.escape(name) for name in items)
    return re.compile(
        rf'^(?P<prefix>\s*(?:"[^"]*[\\/](?:{alt})(?:\.exe)?"|(?:[^\s"]*[\\/])?(?:{alt})(?:\.exe)?))'
        r"(?P<suffix>(?:\s+.*)?)$",
        re.IGNORECASE,
    )
