"""快捷指令默认数据。

业务指令不得随安装包分发，也不在首次启动时从代码回填。
空配置应保持为空，由用户从数据库下载或本地导入 JSON。
"""

from __future__ import annotations


# 保留空常量，兼容旧调用方；内容一律从远程/导入获取。
DEFAULT_QUICK_COMMAND_GROUPS: tuple[str, ...] = ()

DEFAULT_QUICK_COMMANDS: tuple[dict[str, object], ...] = ()
