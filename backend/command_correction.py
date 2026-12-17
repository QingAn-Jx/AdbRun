"""基于指令库的命令模式，以及只改草稿、偏保守的纠错。"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

from terminal_app.devices.command_prefix import ADB_GLOBAL_OPTIONS_WITH_VALUE

_TOKEN = re.compile(r'''(?:\{\{[^{}\n]*\}\}|"[^"\n]*"|'[^'\n]*'|[^\s"'{}]+|[{}"'])+''')
_WORD = re.compile(r"(?:--?)?[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
_SHELL_SYNTAX = re.compile(r"[\r\n;&|<>`$()]")
_TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
        return value[1:-1]
    return value


@dataclass(frozen=True)
class _ParameterToken:
    """可变值，字面前缀和后缀原样保留。"""

    literals: tuple[str, ...]

    def matches(self, value: str) -> bool:
        value = _unquote(value)
        first, last = self.literals[0], self.literals[-1]
        if not value.startswith(first) or not value.endswith(last):
            return False
        cursor, end = len(first), len(value) - len(last)
        if cursor > end:
            return False
        # 字面量用贪心查找，参数多时避免正则回溯。
        for literal in self.literals[1:-1]:
            found = value.find(literal, cursor, end)
            if found < 0:
                return False
            cursor = found + len(literal)
        return True


def _pattern_token(value: str) -> str | _ParameterToken | None:
    if _TEMPLATE.search(value):
        # root:{{password}} 接受 root:...，不会接受无关的命令词。
        # 所有字面片段都保留，包括多个占位符之间的。
        return _ParameterToken(tuple(_TEMPLATE.split(_unquote(value))))
    return value if _WORD.fullmatch(value) else None


def _has_shell_syntax(text: str) -> bool:
    # 占位符的标签或默认值里可以有 |，这并不构成管道。
    return bool(_SHELL_SYNTAX.search(_TEMPLATE.sub("", text)))


def _command_tokens(matches: list[re.Match[str]], executable: str) -> list[re.Match[str]]:
    """忽略可选的 ADB 传输参数，原样保留它们的区间和取值。

    这里只处理参数安全和可选的传输配置；
    命令名和嵌套完全来自指令库，不来自语法表。
    """
    tool = executable.strip("\"'").replace("\\", "/").rsplit("/", 1)[-1]
    for suffix in (".exe", ".cmd", ".bat"):
        if tool.endswith(suffix):
            tool = tool[:-len(suffix)]
            break
    if tool not in {"adb", "fastboot"}:
        return matches
    index = 1
    prefix = matches[:index]
    while index < len(matches):
        option = matches[index].group()
        if option in ADB_GLOBAL_OPTIONS_WITH_VALUE | {"-i"}:
            index += 2
        elif option in {"-d", "-e", "-a"}:
            index += 1
        else:
            break
    return prefix + matches[index:]


@lru_cache(maxsize=8192)
def _typo_distance(word: str, candidate: str) -> int | None:
    """有上限的编辑距离，含相邻对调，任意位置都算。"""
    if word == candidate:
        return 0
    if not _WORD.fullmatch(word) or not _WORD.fullmatch(candidate):
        return None
    # 不要把参数改成位置词，也不要改写单字母开关。
    if len(word) - len(word.lstrip("-")) != len(candidate) - len(candidate.lstrip("-")):
        return None
    word, candidate = word.lstrip("-"), candidate.lstrip("-")
    if min(len(word), len(candidate)) < 2 or abs(len(word) - len(candidate)) > 2:
        return None
    previous = list(range(len(candidate) + 1))
    before_previous = previous
    for i, letter in enumerate(word, 1):
        current = [i]
        for j, other in enumerate(candidate, 1):
            cost = min(previous[j] + 1, current[j - 1] + 1,
                       previous[j - 1] + (letter != other))
            if i > 1 and j > 1 and letter == candidate[j - 2] and word[i - 2] == other:
                cost = min(cost, before_previous[j - 2] + 1)
            current.append(cost)
        before_previous, previous = previous, current
    distance = previous[-1]
    # 两处编辑要求留下足够原文（例如 shl → shell：3/5）。
    if distance <= 2 and distance / max(len(word), len(candidate)) <= 0.4:
        return distance
    return None


class CommandCorrectionIndex:
    def __init__(self, commands: Iterable[dict]):
        self.patterns: dict[str, set[tuple[str | _ParameterToken | None, ...]]] = defaultdict(set)
        for item in commands:
            for line in str(item.get("command") or "").splitlines():
                if len(line) > 2048 or _has_shell_syntax(line):
                    continue
                matches = list(_TOKEN.finditer(line))
                if not matches or _TEMPLATE.search(matches[0].group()):
                    continue
                executable = matches[0].group()
                tokens = _command_tokens(matches, executable)
                # 固定词和长参数在每一层都是候选。路径、
                # 带引号的载荷、数字和 {{parameters}} 是值槽。
                pattern = tuple(match.group() if i == 0 else _pattern_token(match.group())
                                for i, match in enumerate(tokens))
                self.patterns[executable].add(pattern)

    def suggest(self, draft: str) -> dict[str, str]:
        if not draft.strip() or len(draft) > 512 or _has_shell_syntax(draft):
            return {}
        matches = list(_TOKEN.finditer(draft))
        first = matches[0].group()
        if len(matches) == 1 and len(first) < 3:
            return {}
        results: dict[str, tuple[tuple[int, int], dict[str, str]]] = {}
        for executable, patterns in self.patterns.items():
            if first in self.patterns and first != executable:
                continue
            if first != executable and _typo_distance(first, executable) is None:
                continue
            tokens = _command_tokens(matches, executable)
            for pattern in patterns:
                changes = []
                distance = 0
                for match, candidate in zip(tokens, pattern):
                    word = match.group()
                    if isinstance(candidate, _ParameterToken):
                        if candidate.matches(word):
                            continue
                        break
                    if candidate is None or word == candidate:
                        continue
                    # 只有还在输入的那个词才算补全前缀。
                    # 更早的词也可能缺最后一个字母。
                    if match is matches[-1] and match.end() == len(draft) and candidate.startswith(word):
                        continue
                    cost = _typo_distance(word, candidate)
                    if cost is None:
                        break
                    changes.append((match, candidate))
                    distance += cost
                else:
                    coverage = min(len(tokens), len(pattern))
                    if not changes:
                        # 与指令库完全一致的命令/模板，或只是前缀，都算合法。
                        # 更短的条目不能盖住更深的笔误。
                        if len(pattern) >= len(tokens):
                            return {}
                        continue
                    corrected = draft
                    for match, candidate in reversed(changes):
                        corrected = corrected[:match.start()] + candidate + corrected[match.end():]
                    # 优先采用整条已输入命令的证据，其次才是最小编辑。
                    # 指令库里重复的行共用一条建议。
                    rank = (-coverage, distance)
                    result = {"command": corrected, "original": draft,
                              "before": " ".join(match.group() for match, _ in changes),
                              "after": " ".join(candidate for _, candidate in changes)}
                    if corrected not in results or rank < results[corrected][0]:
                        results[corrected] = rank, result
        if not results:
            return {}
        ranked = sorted(results.values(), key=lambda entry: entry[0])
        if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
            return {}
        return ranked[0][1]
