"""供 QML 使用的自检运行生命周期（由 shell 驱动）。

这个类不自己开进程、不读管道，而是挂在 shell 的两个信号上：
`output_received` 累积当前指令的输出，`prompt_detected` 表示一条指令真的执行完了。
「执行完」只认提示符，所以命令本身不需要带结束标记。

一次 run 的层级是：用例（enabled 的那些）→ 执行轮次 execution_count
→ 步骤 steps → 重试尝试 attempts。三层计数分别存在 `_current_index` /
`_current_execution` / `_current_step_index` / `_current_attempt`，
所有状态文案都从这几个字段推出来。

超时处理比较绕，单独说明：超时后先中断 shell（发 Ctrl+C）并置
`_timeout_recovery`，等下一条提示符到达才继续——因为被中断的命令还会吐尾巴，
不等提示符就继续发命令，输出会串到下一条判定里。
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer, Signal

from terminal_app.self_check.models import (
    SELF_CHECK_CAPTURE_CLEANUP_DELAY_MS,
    SELF_CHECK_DEFAULT_TIMEOUT_MS,
    SELF_CHECK_MAX_STEP_INTERVAL_SEC,
    SELF_CHECK_MAX_TIMEOUT_MS,
    SELF_CHECK_RESULT_TEXT,
    safe_int,
    safe_text,
    self_check_command_lines,
    self_check_item_steps,
    summarize_self_check_command,
)

from backend.self_check_engine import SelfCheckEngine


class SelfCheckRunner(QObject):
    """自检执行器：把用例列表逐条喂给 shell，并按规则判定结果。"""

    activeChanged = Signal()
    statusTextChanged = Signal()
    progressChanged = Signal()
    itemUpdated = Signal(str, str, str, str)  # id、状态、摘要、说明
    finished = Signal(bool)  # 是否被停止

    def __init__(self, parent: QObject | None = None) -> None:
        """建好引擎和空的运行态，此时还没绑定 shell，start 会被拒绝。"""
        super().__init__(parent)
        self._engine = SelfCheckEngine()
        # shell 和发送函数由 bind 注入；没有它们 start 会直接拒绝。
        self._shell = None
        self._submit: Callable[[str], None] | None = None
        self._active = False
        self._status_text = "就绪"
        # 本轮要跑的用例（已按 enabled 过滤并深拷贝）。
        self._run_items: list[dict[str, Any]] = []
        self._current_index = -1
        self._current_item: dict[str, Any] | None = None
        self._current_attempt = 0
        self._current_execution = 0
        self._current_step_index = 0
        self._current_step_results: list[dict[str, Any]] = []
        # 当前步骤被拆成的多行指令，以及正在提交第几行。
        self._command_lines: list[str] = []
        self._command_line_index = 0
        # 当前这条指令从发出到现在收到的输出。
        self._output_buffer = ""
        self._results: dict[str, dict[str, Any]] = {}
        self._signals_connected = False
        self._timeout_recovery = False

        # 一条指令等多久算超时（每次提交前按步骤/用例配置重置）。
        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.timeout.connect(self._on_timeout)

        # 失败后的重试等待；到点重发当前步骤。
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._retry_current)

        # 步骤间隔（以及步骤之间的最小清理延迟）；到点执行 _pending_after_step。
        self._step_timer = QTimer(self)
        self._step_timer.setSingleShot(True)
        self._step_timer.timeout.connect(self._on_step_interval_elapsed)
        self._pending_after_step = None

    def bind(self, shell, submit_command: Callable[[str], None]) -> None:
        """注入 shell 和「把文本当命令提交」的回调；运行中不要换。"""
        self._shell = shell
        self._submit = submit_command

    def getActive(self) -> bool:
        """是否正在跑（QML 用它控制按钮可用性）。"""
        return self._active

    active = property(getActive)

    def getStatusText(self) -> str:
        """状态栏文案，直接绑定到界面。"""
        return self._status_text

    def _set_status(self, text: str) -> None:
        """只在文案变化时发信号，避免每轮都触发 QML 重算。"""
        text = str(text or "")
        if self._status_text == text:
            return
        self._status_text = text
        self.statusTextChanged.emit()

    def start(self, items: list[dict[str, Any]]) -> tuple[bool, str]:
        """开始一轮自检，返回 (是否成功, 失败原因)。

        进入前做三道检查：是否已在跑、shell 是否注入、shell 是否真的启动。
        用例先深拷贝再跑——执行过程中界面可能继续编辑，不拷贝会读到脏数据。
        未启用的用例直接跳过；一条都没有就当场拒绝，而不是跑完给个空结果。
        第一轮用 singleShot 延迟，给终端一点时间把上一条命令的尾巴收干净。
        """
        if self._active:
            return False, "自动化已经在运行"
        if self._shell is None or self._submit is None:
            return False, "Shell 未就绪"
        try:
            if not self._shell.is_shell_running():
                return False, "Shell 还没准备好，请先等待终端提示符"
        except Exception:
            pass

        run_items = [copy.deepcopy(item) for item in items if item.get("enabled")]
        if not run_items:
            return False, "没有可执行的用例（请先启用）"

        self._active = True
        self.activeChanged.emit()
        self._run_items = run_items
        self._current_index = -1
        self._current_item = None
        self._current_attempt = 0
        self._current_execution = 0
        self._current_step_index = 0
        self._current_step_results = []
        self._command_lines = []
        self._command_line_index = 0
        self._output_buffer = ""
        self._results = {}
        self._timeout_recovery = False
        # 先把每条用例铺成 idle，界面立刻能看到完整列表而不是空的。
        for item in run_items:
            item_id = safe_text(item.get("id"))
            self._results[item_id] = {
                "status": "idle",
                "summary": "",
                "message": "",
                "step_results": [],
            }
            self.itemUpdated.emit(item_id, "idle", SELF_CHECK_RESULT_TEXT["idle"], "")
        self._set_status(f"开始执行 · 共 {len(run_items)} 条")
        self.progressChanged.emit()
        self._connect_signals()
        QTimer.singleShot(SELF_CHECK_CAPTURE_CLEANUP_DELAY_MS, self._dispatch_next)
        return True, ""

    def stop(self) -> None:
        """手动停止：停掉三个定时器，把当前用例标成 stopped，再收尾。"""
        if not self._active:
            return
        self._timeout_timer.stop()
        self._retry_timer.stop()
        self._step_timer.stop()
        self._pending_after_step = None
        if self._current_item is not None:
            item_id = safe_text(self._current_item.get("id"))
            self._emit_item(
                item_id,
                status="stopped",
                summary="手动停止",
                message="已手动停止",
            )
        self._finish(stopped=True)

    def on_output(self, text: str) -> None:
        """攒输出。间隔等待期间的输出直接丢掉，它是上一条命令的余音。"""
        if not self._active:
            return
        if self._step_timer.isActive() or self._pending_after_step is not None:
            return
        self._output_buffer += str(text or "")

    def on_prompt(self, _prompt: str = "") -> None:
        """提示符到达 = 当前这条指令结束，这里是整个执行流程的推进点。

        顺序上有三类分支：
        1. 多行命令还没发完 → 清缓冲、发下一行（判定只在最后一行之后做）；
        2. 处于超时恢复中 → 丢掉残留输出，等超时流程决定重试还是下一条；
        3. 正常结束 → 跑一次规则判定，失败且还有次数就重试，通过就下一步。

        判定失败时会补齐 attempt / execution / step 等上下文写进结果，
        报告里展示的「第几步第几次」就来自这里。
        """
        if not self._active or self._current_item is None:
            return
        if self._step_timer.isActive() or self._pending_after_step is not None:
            return
        if self._timeout_recovery:
            # 被 Ctrl+C 打断的命令会吐一点残留，这里丢掉再继续。
            self._output_buffer = ""
            self._timeout_recovery = False
            self._continue_after_timeout()
            return

        self._timeout_timer.stop()
        item = self._current_item
        step = self._current_step()
        if not self._is_last_command_line():
            # 多行命令：中间行不做判定，只把输出清掉继续发。
            self._output_buffer = ""
            self._command_line_index += 1
            self._submit_current_command_line()
            return

        output = self._output_buffer
        self._output_buffer = ""

        # 判定交给 SelfCheckEngine；context 里带上已完成的步骤结果，
        # 供 ${步骤N.条件M} 这类跨步骤引用取值。
        evaluation = self._engine.evaluate(
            step,
            output,
            context={
                "current_step_index": self._current_step_index,
                "step_results": list(self._current_step_results),
            },
        )
        max_attempts = self._max_attempts(item)
        evaluation["attempt"] = self._current_attempt
        evaluation["max_attempts"] = max_attempts
        evaluation["execution_index"] = self._current_execution
        evaluation["execution_count"] = self._execution_count(item)
        evaluation["step_index"] = self._current_step_index + 1
        evaluation["step_count"] = len(self._current_steps())
        evaluation["step_name"] = safe_text(step.get("name")) or f"步骤 {self._current_step_index + 1}"
        evaluation["command"] = self._current_command_line() or safe_text(step.get("command"))

        if not evaluation.get("passed") and self._current_attempt < max_attempts:
            # 还有重试次数：计数 +1，等 retry.interval_ms 后重发当前步骤。
            self._current_attempt += 1
            interval_ms = safe_int(item.get("retry", {}).get("interval_ms"), 0, minimum=0)
            msg = f"第 {self._current_step_index + 1} 步第 {self._current_attempt - 1} 次失败，{interval_ms}ms 后重试"
            self._emit_item(safe_text(item.get("id")), status="retrying", summary=msg, message=msg)
            self._set_status(
                f"{item.get('name')} · 第 {self._current_step_index + 1}/{len(self._current_steps())} 步重试 "
                f"{self._current_attempt}/{max_attempts}"
            )
            self._retry_timer.start(interval_ms)
            return

        self._record_step_result(evaluation)
        if not evaluation.get("passed"):
            self._finish_current_item_failed(evaluation)
            return

        if self._current_step_index + 1 < len(self._current_steps()):
            # 还有下一步：重置尝试计数，按步骤间隔等一会儿再发。
            self._current_step_index += 1
            self._current_attempt = 1
            self._schedule_after_step(self._dispatch_current, reason="下一步")
            return

        self._finish_current_item_passed()

    def _connect_signals(self) -> None:
        """接上 shell 信号；重复调用安全，shell 异常时保持未连接状态。"""
        if self._signals_connected or self._shell is None:
            return
        try:
            self._shell.output_received.connect(self.on_output)
            self._shell.prompt_detected.connect(self.on_prompt)
            self._signals_connected = True
        except Exception:
            self._signals_connected = False

    def _disconnect_signals(self) -> None:
        """断开 shell 信号；已经断开或 shell 销毁时静默返回。"""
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
        """切到下一条用例；越界说明跑完了，直接收尾。"""
        if not self._active:
            return
        self._current_index += 1
        if self._current_index >= len(self._run_items):
            self._finish(stopped=False)
            return
        # 再深拷贝一次：本轮执行里可能被 normalize 补过字段，别污染原列表。
        self._current_item = copy.deepcopy(self._run_items[self._current_index])
        self._current_execution = 1
        self._current_attempt = 1
        self._current_step_index = 0
        self._current_step_results = []
        self._command_lines = []
        self._command_line_index = 0
        self.progressChanged.emit()
        self._dispatch_current()

    def _retry_current(self) -> None:
        """重试定时器回调：重发当前步骤（不推进任何计数，计数在失败时已加过）。"""
        if self._active and self._current_item is not None:
            self._dispatch_current()

    def _dispatch_current(self) -> None:
        """发当前步骤的第一条指令。

        把步骤里的多行命令拆成 `_command_lines`，先发第一行；
        后面的行等提示符回来再由 on_prompt 推进。
        命令为空时不发任何东西，直接记一次「空命令」失败——
        静默跳过会让用户以为步骤通过了。
        """
        item = self._current_item
        if not self._active or item is None or self._submit is None:
            return
        step = self._current_step()
        command = str(step.get("command") or "")
        self._command_lines = self_check_command_lines(command)
        self._command_line_index = 0
        item_id = safe_text(item.get("id"))
        max_attempts = self._max_attempts(item)
        step_count = len(self._current_steps())
        step_label = f"第 {self._current_step_index + 1}/{step_count} 步"
        summary = summarize_self_check_command(command, limit=48) if self._command_lines else "空命令"

        self._emit_item(
            item_id,
            status="running",
            summary=f"{step_label} · {summary}",
            message="",
        )
        self._set_status(self._running_status_text(item, step_label, max_attempts))
        self._output_buffer = ""
        if not self._command_lines:
            evaluation = self._manual_step_failure("空命令", "该步骤没有配置命令")
            self._record_step_result(evaluation)
            self._finish_current_item_failed(evaluation)
            return

        self._submit_current_command_line()

    def _running_status_text(self, item: dict[str, Any], step_label: str, max_attempts: int) -> str:
        """运行中的状态栏文案：轮次 · 用例 · 步骤 · 指令行 · 尝试次数。"""
        line_count = len(self._command_lines)
        line_label = ""
        if line_count > 1:
            line_label = f" · 指令 {self._command_line_index + 1}/{line_count}"
        return (
            f"执行中 {self._current_index + 1}/{len(self._run_items)} · "
            f"{item.get('name')} · {step_label}{line_label} · "
            f"尝试 {self._current_attempt}/{max_attempts}"
        )

    def _is_last_command_line(self) -> bool:
        """当前是不是这段命令的最后一行（没有命令时也算最后一行）。"""
        if not self._command_lines:
            return True
        return self._command_line_index >= len(self._command_lines) - 1

    def _current_command_line(self) -> str:
        """取当前行；下标越界时夹到有效范围内，不抛异常。"""
        if not self._command_lines:
            return ""
        index = max(0, min(self._command_line_index, len(self._command_lines) - 1))
        return self._command_lines[index]

    def _step_line_label(self) -> str:
        """超时/失败文案里的位置标签；单行命令不额外提指令序号。"""
        step_label = f"第 {self._current_step_index + 1} 步"
        line_count = len(self._command_lines)
        if line_count > 1:
            return f"{step_label}第 {self._command_line_index + 1}/{line_count} 条指令"
        return step_label

    def _submit_current_command_line(self) -> None:
        """把当前这一行真正发给 shell，并启动超时计时。

        发送前先复位输出缓冲和超时恢复标记：新的一条命令自己重新开始攒输出。
        发送本身抛异常（shell 已退出之类）也算这一步失败，并且要停掉计时器，
        否则过一会儿还会莫名其妙再触发一次超时。
        """
        item = self._current_item
        if not self._active or item is None or self._submit is None:
            return
        command = self._current_command_line()
        if not command:
            evaluation = self._manual_step_failure("空命令", "该步骤没有配置命令")
            self._record_step_result(evaluation)
            self._finish_current_item_failed(evaluation)
            return

        item_id = safe_text(item.get("id"))
        max_attempts = self._max_attempts(item)
        step_count = len(self._current_steps())
        step_label = f"第 {self._current_step_index + 1}/{step_count} 步"
        line_count = len(self._command_lines)
        summary = summarize_self_check_command(command, limit=48)
        if line_count > 1:
            summary = f"{step_label} · 指令 {self._command_line_index + 1}/{line_count} · {summary}"
        else:
            summary = f"{step_label} · {summary}"
        self._emit_item(item_id, status="running", summary=summary, message="")
        self._set_status(self._running_status_text(item, step_label, max_attempts))
        self._output_buffer = ""
        self._timeout_recovery = False
        self._timeout_timer.start(self._timeout_ms(item, self._current_step()))
        try:
            self._submit(command)
        except Exception as exc:
            self._timeout_timer.stop()
            evaluation = self._manual_step_failure(
                "发送失败",
                str(exc),
                command=command,
            )
            self._record_step_result(evaluation)
            self._finish_current_item_failed(evaluation)

    def _on_timeout(self) -> None:
        """单条指令超时。还有重试次数就中断 shell 后重发，否则直接判这一步失败。

        两个分支都要中断 shell：卡住的命令还占着终端，不发 Ctrl+C 就抢不回来。
        中断后不能立刻发下一条，得等 `on_prompt` 收到恢复后的提示符（见模块说明）。
        """
        if not self._active or self._current_item is None:
            return
        item = self._current_item
        item_id = safe_text(item.get("id"))
        max_attempts = self._max_attempts(item)
        if self._current_attempt < max_attempts:
            self._current_attempt += 1
            msg = f"{self._step_line_label()}超时，准备重试"
            self._emit_item(item_id, status="retrying", summary=msg, message=msg)
            self._interrupt_shell()
            self._timeout_recovery = True
            self._output_buffer = ""
            interval_ms = safe_int(item.get("retry", {}).get("interval_ms"), 500, minimum=0)
            self._retry_timer.start(max(200, interval_ms))
            return

        evaluation = self._manual_step_failure(
            f"{self._step_line_label()}超时",
            f"超过 {self._timeout_ms(item, self._current_step())}ms",
            command=self._current_command_line() or safe_text(self._current_step().get("command")),
            output=self._output_buffer,
        )
        self._record_step_result(evaluation)
        self._emit_item(
            item_id,
            status="failed",
            summary=evaluation["summary"],
            message=evaluation["message"],
        )
        self._interrupt_shell()
        self._timeout_recovery = True
        QTimer.singleShot(1500, self._force_next_after_timeout)

    def _continue_after_timeout(self) -> None:
        """超时恢复后的提示符到了：上一步已判失败就继续下一条。

        这里只在结果状态是 failed 时推进。重试路径不会走到这——
        重试会重新 `_dispatch_current`，状态已改成 retrying。
        """
        if not self._active:
            return
        item = self._current_item
        if item is None:
            return
        item_id = safe_text(item.get("id"))
        result = self._results.get(item_id, {})
        if result.get("status") == "failed":
            if self._has_more_run_items():
                self._schedule_after_step(self._dispatch_next, reason="下一条", announce=False)
            else:
                QTimer.singleShot(SELF_CHECK_CAPTURE_CLEANUP_DELAY_MS, self._dispatch_next)

    def _force_next_after_timeout(self) -> None:
        """兜底推进：中断后 1.5 秒还没等到提示符，也强行去下一条。

        设备端偶尔吞掉 Ctrl+C，提示符永远不来；不设这个兜底整轮会卡死。
        同时检查两个定时器都没在跑，避免和重试/间隔流程重复推进。
        """
        if not self._active:
            return
        item = self._current_item
        if item is None:
            return
        item_id = safe_text(item.get("id"))
        result = self._results.get(item_id, {})
        if result.get("status") == "failed" and not self._retry_timer.isActive() and not self._step_timer.isActive():
            self._timeout_recovery = False
            if self._has_more_run_items():
                self._schedule_after_step(self._dispatch_next, reason="下一条", announce=False)
            else:
                QTimer.singleShot(SELF_CHECK_CAPTURE_CLEANUP_DELAY_MS, self._dispatch_next)

    def _interrupt_shell(self) -> None:
        """给 shell 发 Ctrl+C；shell 已销毁或接口不支持时静默忽略（只是尽力打断）。"""
        try:
            if self._shell is not None:
                self._shell.send_interrupt(
                    working_directory=self._shell.current_working_directory()
                )
        except Exception:
            pass

    def _current_steps(self) -> list[dict[str, Any]]:
        """当前用例的步骤列表（兼容老结构，由 models 里的 helper 统一拆）。"""
        return self_check_item_steps(self._current_item or {})

    def _current_step(self) -> dict[str, Any]:
        """当前步骤；下标越界夹到范围内，空列表返回空字典让上层走「空命令」分支。"""
        steps = self._current_steps()
        if not steps:
            return {}
        index = max(0, min(self._current_step_index, len(steps) - 1))
        return steps[index]

    def _execution_count(self, item: dict[str, Any]) -> int:
        """每条用例要跑几轮，上限 20 轮（防手滑填个 9999）。"""
        return safe_int(item.get("execution_count"), 1, minimum=1, maximum=20)

    def _max_attempts(self, item: dict[str, Any]) -> int:
        """单步最多试几次（含首次），至少 1。"""
        return safe_int(item.get("retry", {}).get("max_attempts"), 1, minimum=1)

    def _timeout_ms(self, item: dict[str, Any], step: dict[str, Any] | None = None) -> int:
        """取超时毫秒数：步骤自己配了就用步骤的，否则落到用例 retry.timeout_ms。

        两条兜底都夹在 1s ~ SELF_CHECK_MAX_TIMEOUT_MS 之间，
        小于 1 秒会把慢命令误判成超时。
        """
        current = step if isinstance(step, dict) else self._current_step()
        if current.get("timeout_ms") not in (None, ""):
            return safe_int(
                current.get("timeout_ms"),
                SELF_CHECK_DEFAULT_TIMEOUT_MS,
                minimum=1000,
                maximum=SELF_CHECK_MAX_TIMEOUT_MS,
            )
        return safe_int(
            (item or {}).get("retry", {}).get("timeout_ms"),
            SELF_CHECK_DEFAULT_TIMEOUT_MS,
            minimum=1000,
            maximum=SELF_CHECK_MAX_TIMEOUT_MS,
        )

    def _step_interval_ms(self, item: dict[str, Any] | None = None, step: dict[str, Any] | None = None) -> int:
        """步骤间隔（秒 → 毫秒）。`item` 参数保留了旧签名，实际只看步骤的 step_interval_sec。"""
        current = step if isinstance(step, dict) else self._current_step()
        sec = safe_int(
            current.get("step_interval_sec"),
            0,
            minimum=0,
            maximum=SELF_CHECK_MAX_STEP_INTERVAL_SEC,
        )
        return sec * 1000

    def _has_more_run_items(self) -> bool:
        """后面还有没跑的用例。"""
        return self._current_index + 1 < len(self._run_items)

    def _schedule_after_step(
        self,
        callback: Callable[[], None],
        *,
        reason: str,
        announce: bool = True,
    ) -> None:
        """一条命令结束后按配置间隔等待，再继续。

        等待时长取 max(清理延迟, 步骤间隔)：即使间隔配 0，也要留出
        SELF_CHECK_CAPTURE_CLEANUP_DELAY_MS 让终端的输出尾巴落完，
        否则下一段输出会被前一条的判定吃掉。
        回调先存到 `_pending_after_step`，定时器到点由
        `_on_step_interval_elapsed` 取出来执行；等待期间 `on_output`
        会把新输出丢掉，就是为了隔离这两段。
        `announce=False` 用于用例之间的自动切换，避免刷屏。
        """
        if not self._active:
            return
        item = self._current_item or {}
        interval_ms = self._step_interval_ms(item, self._current_step())
        delay_ms = max(SELF_CHECK_CAPTURE_CLEANUP_DELAY_MS, interval_ms)
        self._pending_after_step = callback
        if interval_ms > 0:
            seconds = interval_ms // 1000
            summary = f"等待 {seconds}s 后{reason}"
            self._set_status(f"{item.get('name')} · {summary}")
            if announce:
                self._emit_item(
                    safe_text(item.get("id")),
                    status="running",
                    summary=summary,
                    message=summary,
                )
        self._step_timer.start(delay_ms)

    def _on_step_interval_elapsed(self) -> None:
        """间隔结束：取出待执行回调并清空；期间被停止的话回调不再执行。"""
        callback = self._pending_after_step
        self._pending_after_step = None
        if not self._active or callback is None:
            return
        callback()

    def _manual_step_failure(
        self,
        summary: str,
        message: str,
        *,
        command: str = "",
        output: str = "",
    ) -> dict[str, Any]:
        """不经过规则判定、由执行侧直接判失败时，构造一份和 engine 同构的结果。

        空命令、发送异常、超时这三种情况没有规则可跑，但报告需要和正常失败
        长得一样，所以字段得对齐 engine 的返回结构（status/passed/summary/...）。
        """
        item = self._current_item or {}
        step = self._current_step()
        return {
            "status": "failed",
            "passed": False,
            "summary": summary,
            "message": message,
            "diagnostic": message,
            "output": output,
            "expected_text": "",
            "actual_text": "",
            "attempt": self._current_attempt,
            "max_attempts": self._max_attempts(item),
            "execution_index": self._current_execution,
            "execution_count": self._execution_count(item),
            "step_index": self._current_step_index + 1,
            "step_count": len(self._current_steps()),
            "step_name": safe_text(step.get("name")) or f"步骤 {self._current_step_index + 1}",
            "command": command or safe_text(step.get("command")),
            "finished_at": datetime.now().strftime("%H:%M:%S"),
        }

    def _record_step_result(self, evaluation: dict[str, Any]) -> None:
        """把这一步的结果追加到当前用例，并同步进 `_results` 供报告导出。

        每次追加都是拷贝：evaluation 之后还会被改（比如补 attempt），
        存引用会让历史步骤的结果跟着变。
        """
        self._current_step_results.append(dict(evaluation))
        item_id = safe_text((self._current_item or {}).get("id"))
        if item_id:
            self._results[item_id] = {
                **self._results.get(item_id, {}),
                "step_results": list(self._current_step_results),
            }

    def _finish_current_item_failed(self, evaluation: dict[str, Any]) -> None:
        """当前步骤失败后的收尾：标红、补「后续步骤未执行」，再切下一条。

        失败即放弃该用例剩余步骤和剩余轮次——继续跑只会产生一串连带失败。
        """
        item = self._current_item
        if item is None:
            return
        item_id = safe_text(item.get("id"))
        step_index = safe_int(evaluation.get("step_index"), self._current_step_index + 1, minimum=1)
        summary = safe_text(evaluation.get("summary")) or f"第 {step_index} 步失败"
        message = safe_text(evaluation.get("message")) or safe_text(evaluation.get("diagnostic")) or summary
        step_count = len(self._current_steps())
        if step_count > step_index:
            message = f"{message}\n后续 {step_count - step_index} 个步骤未执行。"
        self._emit_item(
            item_id,
            status="failed",
            summary=f"第 {step_index} 步失败 · {summary}",
            message=message,
        )
        if self._has_more_run_items():
            self._schedule_after_step(self._dispatch_next, reason="下一条", announce=False)
        else:
            QTimer.singleShot(SELF_CHECK_CAPTURE_CLEANUP_DELAY_MS, self._dispatch_next)

    def _finish_current_item_passed(self) -> None:
        """整个用例的所有步骤都过了：还有轮次就再来一轮，否则标记通过。

        多轮执行时每轮都从头跑一遍所有步骤，轮次之间同样走步骤间隔；
        只有最后一轮结束才算最终通过。
        """
        item = self._current_item
        if item is None:
            return
        item_id = safe_text(item.get("id"))
        step_count = len(self._current_steps())
        exec_count = self._execution_count(item)
        if self._current_execution < exec_count:
            self._emit_item(
                item_id,
                status="running",
                summary=f"第 {self._current_execution}/{exec_count} 轮通过，准备下一轮",
                message="",
            )
            self._current_execution += 1
            self._current_step_index = 0
            self._current_attempt = 1
            self._current_step_results = []
            self._set_status(f"{item.get('name')} 第 {self._current_execution}/{exec_count} 轮")
            self._schedule_after_step(self._dispatch_current, reason="下一轮")
            return

        last_summary = safe_text((self._current_step_results[-1] if self._current_step_results else {}).get("summary"))
        summary = f"{step_count} 步全部通过" if step_count > 1 else (last_summary or "通过")
        self._emit_item(
            item_id,
            status="passed",
            summary=summary,
            message=f"全部 {step_count} 个步骤通过。" if step_count > 1 else "全部判定条件通过。",
        )
        if self._has_more_run_items():
            self._schedule_after_step(self._dispatch_next, reason="下一条", announce=False)
        else:
            QTimer.singleShot(SELF_CHECK_CAPTURE_CLEANUP_DELAY_MS, self._dispatch_next)

    def _emit_item(self, item_id: str, *, status: str, summary: str, message: str) -> None:
        """更新单条用例的结果并通知界面；没变过的字段（如 step_results）保留。"""
        self._results[item_id] = {
            **self._results.get(item_id, {}),
            "status": status,
            "summary": summary,
            "message": message,
            "finished_at": datetime.now().strftime("%H:%M:%S"),
        }
        self.itemUpdated.emit(item_id, status, summary, message)

    def _finish(self, *, stopped: bool) -> None:
        """收尾：停定时器、断信号、清当前上下文，最后发 finished。

        结果字典 `_results` 故意不清空——报告和导出用的就是它。
        """
        self._timeout_timer.stop()
        self._retry_timer.stop()
        self._step_timer.stop()
        self._pending_after_step = None
        self._disconnect_signals()
        self._active = False
        self.activeChanged.emit()
        self._current_item = None
        self._command_lines = []
        self._command_line_index = 0
        self.progressChanged.emit()
        passed = sum(1 for r in self._results.values() if r.get("status") == "passed")
        failed = sum(1 for r in self._results.values() if r.get("status") == "failed")
        if stopped:
            self._set_status(f"已停止 · 通过 {passed} · 失败 {failed}")
        else:
            self._set_status(f"已完成 · 通过 {passed} · 失败 {failed}")
        self.finished.emit(stopped)

    def run_progress(self) -> tuple[int, int]:
        """返回（当前序号，从 1 计；总数）。空闲时两者都是 0。"""
        if not self._active:
            return 0, 0
        total = len(self._run_items)
        current = min(total, max(0, self._current_index + 1))
        return current, total

    def current_name(self) -> str:
        """当前进度的简短描述：用例名 · 第几步 · 第几条指令。"""
        item = self._current_item
        if not item:
            return ""
        name = safe_text(item.get("name"))
        steps = self._current_steps()
        parts = [name]
        if len(steps) > 1:
            parts.append(f"第 {self._current_step_index + 1}/{len(steps)} 步")
        line_count = len(self._command_lines)
        if line_count > 1:
            parts.append(f"指令 {self._command_line_index + 1}/{line_count}")
        return " · ".join(parts)

    def summary_counts(self) -> tuple[int, int, int]:
        """返回 (通过数, 失败数, 总数)；总数取自 `_results`，含 idle 的用例。"""
        passed = sum(1 for r in self._results.values() if r.get("status") == "passed")
        failed = sum(1 for r in self._results.values() if r.get("status") == "failed")
        total = len(self._results)
        return passed, failed, total

    def results(self) -> dict[str, dict[str, Any]]:
        """结果快照（深拷贝，调用方随便改不会影响执行器）。"""
        return copy.deepcopy(self._results)

    def has_exportable_results(self) -> bool:
        """有没有值得导出的结果：全是 idle 就没必要生成空报告。"""
        valid = {"passed", "failed", "stopped", "running", "retrying"}
        for result in self._results.values():
            if safe_text(result.get("status")) in valid:
                return True
        return False
