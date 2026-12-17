"""供 QML 使用的自动化批量运行生命周期（由 shell 驱动）。

行为对齐 terminal_app.automation.mixin：按顺序下发命令，
收到提示符前持续采集输出，再按期望关键字判定通过或失败。
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

AUTOMATION_CAPTURE_CLEANUP_DELAY_MS = 100


class AutomationRunner(QObject):
    activeChanged = Signal()
    statusTextChanged = Signal()
    commandStarted = Signal(int, str)  # 行号、命令
    commandResult = Signal(int, bool, str)  # 行号、是否通过、输出摘要
    finished = Signal(bool)  # 是否被停止
    errorOccurred = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._shell = None
        self._submit: Callable[[str], None] | None = None
        self._active = False
        self._status_text = "就绪"
        self._test_cases: list[dict[str, str]] = []
        self._current_index = -1
        self._output_buffer = ""
        self._signals_connected = False
        self._pass_count = 0
        self._fail_count = 0

    def bind(self, shell, submit_command: Callable[[str], None]) -> None:
        self._shell = shell
        self._submit = submit_command

    def getActive(self) -> bool:
        return self._active

    active = property(getActive)

    def getStatusText(self) -> str:
        return self._status_text

    def getPassCount(self) -> int:
        return self._pass_count

    def getFailCount(self) -> int:
        return self._fail_count

    def _set_status(self, text: str) -> None:
        text = str(text or "")
        if self._status_text == text:
            return
        self._status_text = text
        self.statusTextChanged.emit()

    def start(self, test_cases: list[dict[str, str]]) -> tuple[bool, str]:
        if self._active:
            return False, "自动化已在运行"
        if self._shell is None or self._submit is None:
            return False, "Shell 未就绪"
        try:
            if not self._shell.is_shell_running():
                return False, "Shell 还没准备好，请先等终端提示符"
        except Exception:
            pass

        cases = [
            {
                "description": str(case.get("description") or "").strip(),
                "command": str(case.get("command") or "").strip(),
                "expected": str(case.get("expected") or "").strip(),
            }
            for case in (test_cases or [])
            if isinstance(case, dict)
        ]
        if not cases:
            return False, "没有可执行的命令"

        self._active = True
        self.activeChanged.emit()
        self._test_cases = cases
        self._current_index = -1
        self._output_buffer = ""
        self._pass_count = 0
        self._fail_count = 0
        self._set_status(f"执行中 · 共 {len(cases)} 条")
        self._connect_signals()
        QTimer.singleShot(AUTOMATION_CAPTURE_CLEANUP_DELAY_MS, self._dispatch_next)
        return True, ""

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        self._disconnect_signals()
        self._test_cases = []
        self._current_index = -1
        self._output_buffer = ""
        self._set_status("已停止")
        self.activeChanged.emit()
        self.finished.emit(True)

    def on_output(self, text: str) -> None:
        if not self._active:
            return
        self._output_buffer += str(text or "")

    def on_prompt(self, _prompt: str = "") -> None:
        if not self._active:
            return
        current_index = self._current_index
        if current_index < 0 or current_index >= len(self._test_cases):
            return

        test_case = self._test_cases[current_index]
        expected = str(test_case.get("expected") or "").strip()
        output = self._output_buffer
        self._output_buffer = ""

        passed = (expected in output) if expected else True
        if passed:
            self._pass_count += 1
        else:
            self._fail_count += 1

        summary = self._summarize_output(output)
        self.commandResult.emit(current_index, passed, summary)

        remaining = len(self._test_cases) - current_index - 1
        if remaining > 0:
            self._set_status(
                f"执行中 · 已完成 {current_index + 1}/{len(self._test_cases)} · "
                f"PASS {self._pass_count} · FAIL {self._fail_count}"
            )
            QTimer.singleShot(AUTOMATION_CAPTURE_CLEANUP_DELAY_MS, self._dispatch_next)
        else:
            self._finish(stopped=False)

    def _connect_signals(self) -> None:
        if self._signals_connected or self._shell is None:
            return
        try:
            self._shell.output_received.connect(self.on_output)
            self._shell.prompt_detected.connect(self.on_prompt)
            self._signals_connected = True
        except Exception:
            self._signals_connected = False

    def _disconnect_signals(self) -> None:
        if not self._signals_connected or self._shell is None:
            return
        try:
            self._shell.output_received.disconnect(self.on_output)
        except (TypeError, RuntimeError):
            pass
        try:
            self._shell.prompt_detected.disconnect(self.on_prompt)
        except (TypeError, RuntimeError):
            pass
        self._signals_connected = False

    def _dispatch_next(self) -> None:
        if not self._active:
            return
        self._current_index += 1
        if self._current_index >= len(self._test_cases):
            self._finish(stopped=False)
            return

        test_case = self._test_cases[self._current_index]
        command = str(test_case.get("command") or "").strip()
        if not command:
            self._fail_count += 1
            self.commandResult.emit(self._current_index, False, "[empty command]")
            QTimer.singleShot(AUTOMATION_CAPTURE_CLEANUP_DELAY_MS, self._dispatch_next)
            return

        self._output_buffer = ""
        self._set_status(
            f"执行中 · 第 {self._current_index + 1}/{len(self._test_cases)} 条"
        )
        self.commandStarted.emit(self._current_index, command)
        if self._submit is None:
            self.errorOccurred.emit("提交函数不可用")
            self.stop()
            return
        try:
            self._submit(command)
        except Exception as exc:
            self.errorOccurred.emit(str(exc))
            self._fail_count += 1
            self.commandResult.emit(self._current_index, False, str(exc))
            QTimer.singleShot(AUTOMATION_CAPTURE_CLEANUP_DELAY_MS, self._dispatch_next)

    def _finish(self, *, stopped: bool) -> None:
        was_active = self._active
        self._active = False
        self._disconnect_signals()
        if not stopped:
            self._set_status(
                f"已完成 · PASS {self._pass_count} · FAIL {self._fail_count}"
            )
        if was_active:
            self.activeChanged.emit()
            self.finished.emit(stopped)

    @staticmethod
    def _summarize_output(output: str) -> str:
        cleaned = output.replace("\r\n", "\n").replace("\r", "\n")
        lines = [line.strip() for line in cleaned.split("\n") if line.strip()]
        meaningful = [
            line
            for line in lines
            if not line.startswith("[") and "prompt" not in line.lower()
        ]
        if not meaningful:
            meaningful = lines
        if not meaningful:
            return "(empty)"
        summary = meaningful[-1]
        if len(summary) > 120:
            summary = summary[:117] + "..."
        return summary
