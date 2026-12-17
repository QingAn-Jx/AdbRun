"""Windows 执行状态（防休眠）请求的封装；非 Windows 平台直接返回成功。"""

from __future__ import annotations

import ctypes
import os

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


def is_supported() -> bool:
    """当前平台是否提供这套 Windows API。"""
    return os.name == "nt"


def _set_execution_state(flags: int) -> bool:
    if not is_supported():
        # 开发和其它桌面平台上直接成功，保持可移植、无副作用。
        return True
    try:
        result = ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except (AttributeError, OSError, TypeError):
        return False
    return bool(result)


def enable_keep_awake() -> bool:
    """阻止系统休眠，并阻止本进程线程上的显示器空闲超时。"""
    return _set_execution_state(
        ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
    )


def disable_keep_awake() -> bool:
    """恢复 Windows 默认的执行状态策略。"""
    return _set_execution_state(ES_CONTINUOUS)
