"""终端配色方案和 ANSI 色表。

这里集中放置终端面板用到的所有颜色和文本常量：完整的配色方案（背景、前景、
命令色、选区、滚动条）、ANSI 基础色、纯文本行的关键字配色、搜索高亮色，
以及字号和字体候选。想让终端换色，改这里就够了，QML 那边只是消费方。
"""

from __future__ import annotations

# 终端主题：浅色一套，深色若干套（graphite/workbench/amber/matrix 等）。
# 键名会被配置持久化，改名会导致旧配置读不到配色，只能加不能改。
TERMINAL_COLOR_SCHEMES: dict[str, dict[str, str]] = {
    "light": {
        # 与壳层浅色 token 对齐（terminalWell / onSurface / primary / outlineVariant）。
        "label": "\u6d45\u8272",
        "background": "#FCFDFE",
        "foreground": "#141A21",
        "command": "#2D68C4",
        "border": "#D9DFE6",
        "selection_background": "#DFE9F8",
        "selection_foreground": "#1C3C6C",
        "scrollbar": "#E9EDF2",
        "scrollbar_hover": "#2D68C4",
    },
    "graphite": {
        # 深色默认款：低饱和中性底 + 青色命令色，长时间看输出不刺眼。
        "label": "\u77f3\u58a8",
        "background": "#0a0c11",
        "foreground": "#c8cdd9",
        "command": "#5eead4",
        "border": "#262b38",
        "selection_background": "#0d9488",
        "selection_foreground": "#ffffff",
        "scrollbar": "#1f2330",
        "scrollbar_hover": "#5eead4",
    },
    "graphite_pro": {
        # 与 graphite 同色，只留作配置兼容；label 也和键名一致，避免下拉框重名。
        "label": "graphite_pro",
        "background": "#0a0c11",
        "foreground": "#c8cdd9",
        "command": "#5eead4",
        "border": "#262b38",
        "selection_background": "#0d9488",
        "selection_foreground": "#ffffff",
        "scrollbar": "#1f2330",
        "scrollbar_hover": "#5eead4",
    },
    "workbench": {
        # 偏 IDE 工作台观感：底色略亮于 graphite，选区更实。
        "label": "workbench",
        "background": "#1A1C1C",
        "foreground": "#E6E6E6",
        "command": "#2dd4bf",
        "border": "#2A2C2C",
        "selection_background": "#0d9488",
        "selection_foreground": "#061311",
        "scrollbar": "#2b3036",
        "scrollbar_hover": "#2dd4bf",
    },
    "nebula": {
        # 白底冷色调，适合白天或投屏演示。
        "label": "nebula",
        "background": "#ffffff",
        "foreground": "#1a3a44",
        "command": "#0891b2",
        "border": "#b3d2d8",
        "selection_background": "#a5e8f0",
        "selection_foreground": "#ffffff",
        "scrollbar": "#d4e6ea",
        "scrollbar_hover": "#0891b2",
    },
    "amber": {
        # 暖色复古终端：深棕底 + 琥珀色文字。
        "label": "amber",
        "background": "#1a1410",
        "foreground": "#f1c27d",
        "command": "#f59e0b",
        "border": "#4d3a24",
        "selection_background": "#a55b18",
        "selection_foreground": "#fff5e7",
        "scrollbar": "#5a4428",
        "scrollbar_hover": "#d07a1f",
    },
    "matrix": {
        # 黑底绿字，黑客帝国风；绿字对比度压得比较低，只适合当主题选项。
        "label": "matrix",
        "background": "#08110b",
        "foreground": "#7ee787",
        "command": "#23d18b",
        "border": "#1f4d2a",
        "selection_background": "#1f6f3a",
        "selection_foreground": "#f5fff6",
        "scrollbar": "#12301b",
        "scrollbar_hover": "#2ea043",
    },
}

# ANSI 标准 16 色，取 VS Code 终端配色（识别度高、和常见工具输出不打架）。
# 顺序固定为 黑/红/绿/黄/蓝/品红/青/白，ansi.py 里按 30-37 直接下标取用。
ANSI_BASE_COLORS = (
    "#000000", "#cd3131", "#0dbc79", "#949800",
    "#2472c8", "#bc3fbc", "#11a8cd", "#e5e5e5",
)
# ANSI 亮色 8 色（SGR 90-97 / 100-107），顺序与基础色一致。
ANSI_BRIGHT_COLORS = (
    "#666666", "#f14c4c", "#23d18b", "#f5f543",
    "#3b8eea", "#d670d6", "#29b8db", "#ffffff",
)

# 纯文本行（没有 ANSI 颜色时）按关键字分类上色的背景色。
# engine.py 会把这些表下发给 QML，所以每套终端主题都必须有同名键。
PLAIN_LINE_COLORS: dict[str, dict[str, str]] = {
    "light": {"error": "#F7D7D6", "warn": "#F5E4BD", "success": "#CDE8D8", "meta": "#E9EDF2"},
    "graphite": {"error": "#7f1d1d", "warn": "#78350f", "success": "#134e4a", "meta": "#1f2937"},
    "graphite_pro": {"error": "#7f1d1d", "warn": "#78350f", "success": "#134e4a", "meta": "#1f2937"},
    "workbench": {"error": "#7f1d1d", "warn": "#78350f", "success": "#115e59", "meta": "#2A2C2C"},
    "nebula": {"error": "#7f1d1d", "warn": "#78350f", "success": "#164e63", "meta": "#1e3a3f"},
    "amber": {"error": "#7c2d12", "warn": "#78350f", "success": "#14532d", "meta": "#44403c"},
    "matrix": {"error": "#7f1d1d", "warn": "#3f3f1a", "success": "#14532d", "meta": "#1a2e22"},
}

# 关键字分类顺序即优先级：先判错误，再警告、成功，兜底元信息。
PLAIN_HIGHLIGHT_COLOR_KEYS = ("error", "warn", "success", "meta")
# 搜索命中高亮：普通命中黄色，当前命中橙色，字色统一用深色保证可读。
FIND_HIGHLIGHT_BG = "#facc15"
FIND_HIGHLIGHT_CURRENT_BG = "#ea580c"
FIND_HIGHLIGHT_FG = "#111827"
# 输出量极大的命令。host.py 靠它提前进入高吞吐模式（拉大刷新间隔），
# 不等实测速率超阈值，避免一开 logcat 就先卡一下。
HIGH_VOLUME_COMMAND_TOKENS = ("logcat", "top", "htop", "dmesg")

# 纯文本判色用的关键字表，全部小写匹配；顺序为 错误 → 警告 → 成功。
PLAIN_ERROR_TOKENS = ("error", "failed", "failure", "fatal", "exception", "traceback", "not found", "denied", "unable")
PLAIN_WARN_TOKENS = ("warning", "warn", "unauthorized", "offline", "timeout", "timed out")
PLAIN_SUCCESS_TOKENS = ("success", "succeeded", "completed", "done", "installed", "connected", "ready")
# 以 [ 开头（如 [INFO]、[adb]）的行按元信息弱化显示。
PLAIN_META_PREFIXES = ("[",)

# 字号候选和默认值；MAX_LINES 是行缓冲上限（超出后从最老的开始丢）。
FONT_SIZE_OPTIONS = (9, 10, 11, 12, 13, 14, 16, 18, 20, 22, 24)
DEFAULT_FONT_SIZE = 11
MAX_LINES = 5000
# 按顺序挑第一个系统里装了的等宽字体，都没有就退回 Qt 默认。
TERMINAL_FONT_CANDIDATES = ("Cascadia Mono", "Cascadia Code", "Consolas", "Courier New")
