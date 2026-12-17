"""兼容门面：QML 终端现在走原生行模型宿主。

旧的隐藏 TerminalEdit + HTML 路径已换成 backend.terminal.host。
本模块再导出 TerminalHost，已有的 import 还能用。
"""

from backend.terminal.host import TerminalHost, resolve_terminal_font_family

__all__ = ["TerminalHost", "resolve_terminal_font_family"]
