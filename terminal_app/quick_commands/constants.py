"""QML 存储共用的快捷指令数据常量。

这些名字旁边以前放着控件树类。工作台现在只需要匹配规则和历史上限。
"""

from __future__ import annotations

import re

from PySide6.QtCore import Qt

DEFAULT_GROUP_NAME = "默认分组"
FAVORITE_GROUP_NAME = "常用指令"
HISTORY_GROUP_NAME = "历史命令"
AUTO_FAVORITE_MAX_ITEMS = 8
AUTO_FAVORITE_MIN_COUNT = 2
HISTORY_COMMAND_MAX_ITEMS = 120
FAVORITE_SOURCE_MANUAL = "manual"
FAVORITE_SOURCE_AUTO = "auto"
COMMAND_ROLE = Qt.UserRole
INDEX_ROLE = Qt.UserRole + 1
GROUP_ROLE = Qt.UserRole + 2
FAVORITE_ROLE = Qt.UserRole + 3
FAVORITE_SOURCE_ROLE = Qt.UserRole + 4
HISTORY_ROLE = Qt.UserRole + 5
PARAM_PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
BUILTIN_PARAMETER_NAMES = frozenset(
    {
        "adb_endpoint",
        "adb_ip",
        "adb_port",
        "adb_serial",
        "adb_target",
        "device_endpoint",
        "device_ip",
        "device_port",
        "device_serial",
        "target_endpoint",
        "target_ip",
        "target_port",
        "target_serial",
        "wireless_endpoint",
        "wireless_ip",
        "wireless_port",
    }
)
GROUP_EXPANDED_SETTINGS_KEY = "quick_command_group_expanded"
QUICK_COMMAND_COLUMN_WIDTHS_SETTINGS_KEY = "quick_command_column_widths"
INLINE_COMMAND_EDITOR_HEIGHT = 32
INLINE_COMMAND_EDITOR_COMMIT_DELAY_MS = 350
INLINE_COMMAND_EDITOR_SYNC_DELAY_MS = 16
QUICK_COMMAND_TREE_ANIMATION_SYNC_DELAY_MS = 220
QUICK_COMMAND_SAVE_IDLE_DELAY_MS = 1500
QUICK_COMMAND_COLUMN_PERSIST_DELAY_MS = 160
