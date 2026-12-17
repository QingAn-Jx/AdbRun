"""终端包占位：QML 版的终端实现都在 backend.terminal。

旧 Widgets 版的终端控件自带配色、高亮和行模型；QML 版把这些拆到了
backend.terminal（ANSI 解析、行模型、配色）。当前目录只剩这个 __init__，
没有对外导出的符号，请不要在这里加实现。
"""
