"""Shell 输出解码、ANSI 控制序列清理和乱码修复。"""

from __future__ import annotations

import codecs
import locale
import os
import re
import sys


ANSI_CSI_PATTERN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ANSI_OSC_PATTERN = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
ANSI_SEQUENCE_PATTERN = re.compile(
    rf"(?:{ANSI_CSI_PATTERN.pattern}|{ANSI_OSC_PATTERN.pattern})"
)
ANSI_CONTROL_SEQUENCE_PATTERN = re.compile(
    rf"(?:{ANSI_CSI_PATTERN.pattern}|{ANSI_OSC_PATTERN.pattern}|\x1b[ -/]*[@-~])"
)
TERMINAL_STRING_SEQUENCE_PATTERN = re.compile(
    r"(?:\x1b\]|\x9d).*?(?:\x07|\x1b\\|\x9c)"
    r"|(?:\x1b[P^_X]|[\x90\x98\x9e\x9f]).*?(?:\x1b\\|\x9c)",
    flags=re.DOTALL,
)
C1_CSI_PATTERN = re.compile(r"\x9b[0-?]*[ -/]*[@-~]")
UNSUPPORTED_TERMINAL_CONTROL_PATTERN = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]"
)
# 只匹配主设备属性查询（`CSI c` / `CSI 0c`）。不要匹配应答
# `CSI ?1;0c`——再写一次会被 CMD 回显成 `^[[?1;0c`。
PTY_PRIMARY_DA_PATTERN = re.compile(r"\x1b\[[0-9]*c")
PTY_STATUS_REPORT_PATTERN = re.compile(r"\x1b\[(?:5|6)n")
PTY_CURSOR_POSITION_PATTERN = re.compile(r"\x1b\[\d+;\d+[Hf]")


def candidate_output_encodings() -> list[str]:
    """按优先级返回可尝试的输出编码，兼顾中文 Windows。"""

    encodings: list[str | None] = [
        "utf-8",
        "utf-8-sig",
        locale.getpreferredencoding(False),
        getattr(sys.stdout, "encoding", None),
        "mbcs" if os.name == "nt" else None,
        "gbk",
        "cp936",
    ]
    normalized: list[str] = []
    seen: set[str] = set()
    for encoding in encodings:
        if not encoding:
            continue
        key = encoding.casefold()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(encoding)
    return normalized


def decode_output_bytes(raw_bytes: bytes, pending_bytes: bytes = b"", *, final: bool = False) -> tuple[str, bytes]:
    """增量解码进程输出，并保留末尾还没凑齐的多字节字符。"""

    data = pending_bytes + bytes(raw_bytes)
    if not data:
        return "", b""

    for encoding in candidate_output_encodings():
        try:
            decoder = codecs.getincrementaldecoder(encoding)(errors="strict")
            text = decoder.decode(data, final=final)
            pending, _state = decoder.getstate()
            return text, bytes(pending)
        except (LookupError, UnicodeDecodeError):
            continue

    return data.decode("utf-8", errors="replace"), b""


def pending_ansi_suffix(text: str) -> str:
    """提取文本末尾可能未完整接收的 ANSI 控制序列。"""

    last_escape_index = text.rfind("\x1b")
    if last_escape_index == -1:
        return ""

    suffix = text[last_escape_index:]
    if len(suffix) == 1:
        return suffix

    leader = suffix[1]
    if leader == "[":
        return "" if ANSI_CSI_PATTERN.match(suffix) else suffix
    if leader == "]":
        return "" if ANSI_OSC_PATTERN.match(suffix) else suffix
    return ""


def strip_ansi_sequences(text: str, ansi_buffer: str = "") -> tuple[str, str]:
    """移除完整 ANSI 序列，并把不完整尾部留到下次拼接。"""

    if not text and not ansi_buffer:
        return "", ""

    combined = f"{ansi_buffer}{text}"
    next_buffer = pending_ansi_suffix(combined)
    if next_buffer:
        combined = combined[: -len(next_buffer)]
    return ANSI_SEQUENCE_PATTERN.sub("", combined), next_buffer


def strip_terminal_control_sequences(text: str) -> str:
    """把采集到的终端输出整理成可读纯文本。

    终端渲染会消费 OSC 标题变更、CSI 光标/样式命令，以及其他 C0/C1 控制符。
    规则判定、HTML 报告这类纯文本消费方必须显式去掉同样的不可打印协议字节。
    """

    cleaned = str(text or "")
    if not cleaned:
        return ""
    cleaned = TERMINAL_STRING_SEQUENCE_PATTERN.sub("", cleaned)
    cleaned, _incomplete_sequence = strip_ansi_sequences(cleaned)
    cleaned = ANSI_CONTROL_SEQUENCE_PATTERN.sub("", cleaned)
    cleaned = C1_CSI_PATTERN.sub("", cleaned)
    return UNSUPPORTED_TERMINAL_CONTROL_PATTERN.sub("", cleaned)


def has_visible_pty_prompt_text(text: str) -> bool:
    """判断 PTY 回传内容里是否包含真实可见的提示符文本。"""

    stripped = ANSI_CONTROL_SEQUENCE_PATTERN.sub("", text)
    stripped = stripped.replace("\r", "").replace("\n", "").replace("\t", "").strip()
    return bool(stripped)


def has_prompt_prefix_content(text: str) -> bool:
    """判断一段提示符前缀是否应转发给终端。

    只有 CSI 的垃圾可以丢掉。单独的 CR/LF 必须保留——那是 CMD 在命令
    （例如 `adb`）之后、下一条提示符之前打出的空行。把换行当成「不可见」
    会吃掉这段间隔。
    """

    cleaned = ANSI_CONTROL_SEQUENCE_PATTERN.sub("", text)
    if not cleaned:
        return False
    if "\n" in cleaned or "\r" in cleaned:
        return True
    return bool(cleaned.replace("\t", "").strip())


def split_trailing_line_break(text: str) -> tuple[str, str]:
    """从一段终端输出末尾拆出最后一组 CR/LF。"""

    if text.endswith("\r\n"):
        return text[:-2], "\r\n"
    if text.endswith(("\r", "\n")):
        return text[:-1], text[-1]
    return text, ""


def repair_pty_utf8_mojibake(text: str, *, expects_utf8_output: bool) -> str:
    """修复部分 PTY 场景下 UTF-8 被按本地编码误解后的中文乱码。"""

    if os.name != "nt" or not text or not expects_utf8_output:
        return text

    repaired_chunks: list[str] = []
    changed = False
    for chunk in text.splitlines(keepends=True):
        line_ending = ""
        body = chunk
        if chunk.endswith("\r\n"):
            body = chunk[:-2]
            line_ending = "\r\n"
        elif chunk.endswith(("\r", "\n")):
            body = chunk[:-1]
            line_ending = chunk[-1]
        try:
            repaired_body = body.encode("cp936").decode("utf-8")
        except UnicodeError:
            repaired_chunks.append(chunk)
            continue
        changed = changed or repaired_body != body
        repaired_chunks.append(f"{repaired_body}{line_ending}")
    return "".join(repaired_chunks) if changed else text
