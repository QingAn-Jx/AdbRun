"""终端显示格宽度辅助。

终端画布按等宽格子排。Python 字符串长度
不等于终端格宽：中日韩全角字形占两格，
组合记号不额外占格。
"""

from __future__ import annotations

import unicodedata


def char_cell_width(char: str) -> int:
    """返回一个 Unicode 字符占用的显示格数。"""
    if not char:
        return 0
    if char.isascii():
        return 1
    if unicodedata.combining(char):
        return 0
    category = unicodedata.category(char)
    if category in {"Mn", "Me", "Cf"}:
        return 0
    return 2 if unicodedata.east_asian_width(char) in {"F", "W"} else 1


def text_cell_width(text: str) -> int:
    """返回 *text* 占用的终端显示格数。"""
    if text.isascii():
        return len(text)
    return sum(char_cell_width(char) for char in text)


def index_for_cell(text: str, target_cell: int) -> int:
    """返回终端网格上最接近 *target_cell* 的字符串下标。"""
    if target_cell <= 0 or not text:
        return 0
    if text.isascii():
        return min(len(text), target_cell)
    cell = 0
    for index, char in enumerate(text):
        width = max(1, char_cell_width(char))
        next_cell = cell + width
        if target_cell < next_cell:
            midpoint = cell + width / 2
            return index + 1 if target_cell >= midpoint else index
        cell = next_cell
    return len(text)


def index_at_cell(text: str, target_cell: int) -> int:
    """返回第一个格子位置大于等于 target_cell 的字符串下标。"""
    if target_cell <= 0 or not text:
        return 0
    if text.isascii():
        return min(len(text), target_cell)
    cell = 0
    for index, char in enumerate(text):
        width = max(1, char_cell_width(char))
        if cell >= target_cell or cell + width > target_cell:
            return index
        cell += width
    return len(text)


def take_cells(text: str, max_cells: int) -> tuple[str, str, int]:
    """取下不超过 max_cells 的前缀，返回（片段、剩余、宽度）。"""
    if max_cells <= 0 or not text:
        return "", text, 0
    if text.isascii():
        end = min(len(text), max_cells)
        return text[:end], text[end:], end
    cell = 0
    for index, char in enumerate(text):
        width = char_cell_width(char)
        if width <= 0:
            continue
        if cell > 0 and cell + width > max_cells:
            return text[:index], text[index:], cell
        if cell == 0 and width > max_cells:
            return "", text, 0
        cell += width
    return text, "", cell


def wrap_cell_segments(text: str, cols: int) -> list[tuple[int, int]]:
    """按终端列宽把文本切成以字符串下标计的片段。"""
    if not text:
        return [(0, 0)]
    cols = max(1, int(cols))
    if text.isascii():
        return [(start, min(len(text), start + cols)) for start in range(0, len(text), cols)]
    rows: list[tuple[int, int]] = []
    start = 0
    cell = 0
    index = 0
    while index < len(text):
        width = char_cell_width(text[index])
        if width <= 0:
            index += 1
            continue
        if cell > 0 and cell + width > cols:
            rows.append((start, index))
            start = index
            cell = 0
            continue
        cell += width
        index += 1
    rows.append((start, len(text)))
    return rows
