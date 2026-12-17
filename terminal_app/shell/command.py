"""Shell 命令的轻量解析和 ADB 特殊命令识别。"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
import shlex


ADB_EXECUTABLE_NAMES = {"adb", "adb.exe"}
ADB_INTERACTIVE_COMMANDS = {"shell", "exec-out", "exec-in"}
WINDOW_SCRIPT_EXTENSIONS = {".py", ".pyw"}
WINDOW_BATCH_EXTENSIONS = {".bat", ".cmd"}
WINDOW_SCRIPT_INTERPRETER_NAMES = {"py", "py.exe", "python", "python.exe", "python3", "python3.exe"}
WINDOW_SHELL_WRAPPER_NAMES = {"call", "cmd", "cmd.exe", "start"}
WINDOW_REPL_INTERPRETER_NAMES = WINDOW_SCRIPT_INTERPRETER_NAMES | {
    "ipython",
    "ipython.exe",
    "pwsh",
    "pwsh.exe",
    "powershell",
    "powershell.exe",
    "node",
    "node.exe",
}


_COMMAND_SEPARATOR_RE = re.compile(r"(\s*(?:&&|\|\||\||&)\s*)")


def _companion_adb_executable(adb_path: str, executable_name: str) -> str:
    """在已检测到的可执行文件旁边解析 ``adb``。"""

    directory = os.path.dirname(str(adb_path or ""))
    if not directory:
        return ""
    stem = Path(executable_name).stem.casefold()
    for candidate in (f"{stem}.exe", stem):
        path = os.path.join(directory, candidate)
        if os.path.isfile(path):
            return path
    if stem in {"adb", "adb.exe"} and os.path.isfile(adb_path):
        return adb_path
    return ""


def qualify_adb_executables(command: str, adb_path: str | None) -> str:
    """把裸的 ``adb`` 改写成已检测到的可执行文件。

    CMD 会在 shell PATH 上查这个名字。ConPTY 会话经常在那个目录已知之前就启动，
    而注入 ``set PATH=...`` 会把这一行打到终端上。把可执行文件写成完整路径，
    查找就局限在这条命令里，屏幕也不会被改动。
    """

    detected = str(adb_path or "").strip()
    text = str(command or "")
    if not detected or not text.strip() or not os.path.isfile(detected):
        return text

    def qualify_segment(segment: str) -> str:
        match = re.match(r"(\s*)(\S+)", segment)
        if match is None:
            return segment
        raw_token = match.group(2)
        first = _strip_outer_quotes(raw_token)
        name = Path(first).name.casefold()
        if name not in ADB_EXECUTABLE_NAMES:
            return segment
        if os.path.isabs(first) and os.path.isfile(first):
            return segment
        resolved = _companion_adb_executable(detected, name)
        if not resolved:
            return segment
        quoted = subprocess.list2cmdline([resolved])
        return f"{match.group(1)}{quoted}{segment[match.end():]}"

    pieces = _COMMAND_SEPARATOR_RE.split(text)
    return "".join(
        qualify_segment(piece) if index % 2 == 0 else piece
        for index, piece in enumerate(pieces)
    )


def command_needs_adb_qualify(command: str) -> bool:
    """某一段仍以裸的 ``adb`` 开头时为真。"""

    pieces = _COMMAND_SEPARATOR_RE.split(str(command or ""))
    for index, piece in enumerate(pieces):
        if index % 2:
            continue
        match = re.match(r"\s*(\S+)", piece)
        if match is None:
            continue
        first = _strip_outer_quotes(match.group(1))
        name = Path(first).name.casefold()
        if name not in ADB_EXECUTABLE_NAMES:
            continue
        if os.path.isabs(first) and os.path.isfile(first):
            continue
        return True
    return False


def quote_cmd_injected_line(command: str) -> str:
    """给会被 CMD 命令行解析器提前拆开的行加上引号。

    手打的按键是逐字到达 CMD 的，所以 ``cmd=/mnt/data%`` 仍是一个词。
    注入的行会先被解析：``=`` 和 ``,`` 是分隔符，于是 CMD 去查 ``cmd``，
    并把它报成未知的内部/外部命令，屏幕上却仍显示整行。
    整行包起来，解析器才会把它当成一条命令。
    """

    text = str(command or "")
    stripped = text.strip()
    if not stripped:
        return text
    if any(op in stripped for op in ("&&", "||", "|", ">", "<")):
        return text
    if stripped.startswith('"') and stripped.endswith('"'):
        return text
    if not any(mark in stripped for mark in ("=", ",", "(", ")")):
        return text
    if " " in stripped:
        return text
    escaped = stripped.replace('"', "")
    return f'"{escaped}"'


def sanitize_shell_command_text(command: str) -> str:
    """去掉会让 CMD 执行一条合法命令片段的字符。

    注入行里的 CR/LF 等于第二次回车。``adb\\r version`` 会先跑 ``adb``，
    再跑 ``version``，CMD 就把 ``version`` 报成未知的内部/外部命令。
    制表符和不可见格式字符也会让可执行文件查找偏移，一并去掉。
    """

    text = str(command or "").replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    sanitized: list[str] = []
    for character in text:
        category = unicodedata.category(character)
        if character == "\t" or category == "Cf" or category == "Cc":
            sanitized.append(" ")
            continue
        sanitized.append(character)
    return " ".join("".join(sanitized).split())


def _strip_outer_quotes(token: str) -> str:
    """去掉 shlex 在 Windows 风格拆分后保留下来的成对外层引号。"""

    if len(token) >= 2 and token[0] == token[-1] and token[0] in {"'", '"'}:
        return token[1:-1]
    return token


def command_tokens(command: str) -> list[str]:
    """按 shell 规则拆分命令，拆分失败时回退到普通空格切分。"""

    try:
        return shlex.split(str(command or ""), posix=False)
    except ValueError:
        return str(command or "").split()


def normalized_command(command: str) -> str:
    """压缩空白并统一大小写，方便做命令前缀判断。"""

    return " ".join(str(command or "").strip().casefold().split())


def command_expects_utf8_output(command: str) -> bool:
    """判断命令输出是否应优先按 UTF-8 处理。"""

    normalized = normalized_command(command)
    return normalized == "adb" or normalized.startswith("adb ")


def is_interactive_adb_shell_command(command: str) -> bool:
    """识别会进入交互式 adb shell / exec 的命令。"""

    tokens = [token.strip().strip('"').strip("'") for token in command_tokens(command)]
    tokens = [token for token in tokens if token]
    if len(tokens) < 2:
        return False

    executable = Path(tokens[0]).name.casefold()
    if executable not in ADB_EXECUTABLE_NAMES:
        return False
    return tokens[-1].casefold() in ADB_INTERACTIVE_COMMANDS


def is_interactive_repl_command(command: str) -> bool:
    """裸的解释器 REPL（python / py / node）为真，跑脚本不算。"""

    tokens = [_strip_outer_quotes(token.strip()) for token in command_tokens(command)]
    tokens = [token for token in tokens if token]
    if not tokens:
        return False
    if any(token in command for token in ("|", ">", "<", "&&", "||")):
        return False

    name = Path(tokens[0]).name.casefold()
    if name not in WINDOW_REPL_INTERPRETER_NAMES:
        return False

    index = 1
    if name in {"py", "py.exe"}:
        while index < len(tokens) and tokens[index].startswith("-") and len(tokens[index]) >= 2 and tokens[index][1].isdigit():
            index += 1

    python_like = name in WINDOW_SCRIPT_INTERPRETER_NAMES or name in {"ipython", "ipython.exe"}
    skip_value = {"-c", "-m", "-W", "-X", "--check-hash-based-pycs"}
    while index < len(tokens):
        arg = tokens[index]
        if python_like and arg in skip_value:
            return False
        if python_like and arg.startswith("-") and arg not in {"-", "--"}:
            if arg in {"-c", "-m"}:
                return False
            index += 1
            continue
        if not python_like and arg.startswith("-"):
            index += 1
            continue
        return False
    return True


def normalize_interactive_repl_command(command: str) -> str:
    """stdin 是管道（没有 TTY）时，强制出一个可用的 REPL。"""

    if not is_interactive_repl_command(command):
        return command
    tokens = [_strip_outer_quotes(token.strip()) for token in command_tokens(command)]
    tokens = [token for token in tokens if token]
    if not tokens:
        return command
    name = Path(tokens[0]).name.casefold()
    if name not in WINDOW_SCRIPT_INTERPRETER_NAMES:
        return command
    flags = {token.casefold() for token in tokens[1:]}
    insert_at = 1
    if name in {"py", "py.exe"}:
        while insert_at < len(tokens) and tokens[insert_at].startswith("-") and len(tokens[insert_at]) >= 2 and tokens[insert_at][1].isdigit():
            insert_at += 1
    extras: list[str] = []
    if "-u" not in flags:
        extras.append("-u")
    if "-i" not in flags:
        extras.append("-i")
    if not extras:
        return command
    rebuilt = [*tokens[:insert_at], *extras, *tokens[insert_at:]]
    return subprocess.list2cmdline(rebuilt)


def is_windows_batch_command(command: str) -> bool:
    """规范化后的命令会调用 Windows 批处理脚本时返回 True。"""

    if os.name != "nt":
        return False
    tokens = [_strip_outer_quotes(token.strip()) for token in command_tokens(command)]
    tokens = [token for token in tokens if token]
    if not tokens:
        return False

    first_name = Path(tokens[0]).name.casefold()
    if first_name == "call" and len(tokens) >= 2:
        return Path(tokens[1]).suffix.casefold() in WINDOW_BATCH_EXTENSIONS
    return Path(tokens[0]).suffix.casefold() in WINDOW_BATCH_EXTENSIONS


def _has_windows_shell_variable(text: str) -> bool:
    return "%" in text or "!" in text


def _batch_file_missing_message(target: str) -> str:
    safe_target = str(target or "").replace('"', "'")
    return f'echo [ADBRUN] Batch file not found: "{safe_target}"'


def normalize_windows_shell_command(
    command: str,
    *,
    working_directory: str | None = None,
    script_search_paths: list[str | Path] | tuple[str | Path, ...] = (),
) -> str:
    """把 Windows 下的单文件脚本命令归一成 shell 可直接执行的形式。"""

    if os.name != "nt":
        return command

    raw_command = str(command or "").strip()
    if not raw_command:
        return command
    if any(token in raw_command for token in ("|", ">", "<", "&&", "||")):
        return command

    tokens = command_tokens(raw_command)
    if not tokens:
        return command

    first_token = _strip_outer_quotes(tokens[0].strip())
    first_name = Path(first_token).name.casefold()
    if first_name in WINDOW_SCRIPT_INTERPRETER_NAMES or first_name in WINDOW_SHELL_WRAPPER_NAMES:
        return command

    expanded_first_token = os.path.expanduser(os.path.expandvars(first_token))
    script_path = Path(expanded_first_token)
    script_suffix = script_path.suffix.casefold()
    if script_suffix not in WINDOW_SCRIPT_EXTENSIONS | WINDOW_BATCH_EXTENSIONS:
        return command

    candidate_paths = [script_path]
    if not script_path.is_absolute():
        for search_path in script_search_paths:
            if search_path:
                candidate_paths.insert(0, Path(search_path) / script_path)
        if working_directory:
            candidate_paths.append(Path(working_directory) / script_path)
        candidate_paths.append(Path.cwd() / script_path)

    resolved_script_path = next((path for path in candidate_paths if path.is_file()), None)
    if resolved_script_path is None and not script_path.is_absolute() and not script_path.parent.parts:
        path_candidate = shutil.which(first_token)
        if path_candidate:
            resolved_script_path = Path(path_candidate)

    if script_suffix in WINDOW_BATCH_EXTENSIONS:
        if resolved_script_path is None and not _has_windows_shell_variable(first_token):
            return _batch_file_missing_message(first_token)
        batch_target = str(resolved_script_path) if resolved_script_path is not None else first_token
        script_command = f'"{batch_target}"'
        arguments = subprocess.list2cmdline([_strip_outer_quotes(token) for token in tokens[1:]])
        return f"call {script_command}{f' {arguments}' if arguments else ''}"

    if resolved_script_path is None:
        return command

    interpreter = shutil.which("py") or shutil.which("python")
    if not interpreter:
        return command

    rebuilt_tokens = [
        interpreter,
        str(resolved_script_path),
        *(_strip_outer_quotes(token) for token in tokens[1:]),
    ]
    return subprocess.list2cmdline(rebuilt_tokens)
