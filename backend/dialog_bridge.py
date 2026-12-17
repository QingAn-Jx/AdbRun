"""同步的 QML 对话框桥：发出请求，等槽函数回结果。"""

from __future__ import annotations

import json
import uuid
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal, Slot


class DialogBridge(QObject):
    """产品 QML 浮层在宿主侧的对话框编排。

    Python 业务代码调用 ``ask_*``，用 ``QEventLoop`` 堵住界面线程
    （和 ``QMessageBox.exec`` 一样）。QML 监听 ``*Requested``
    信号、显示浮层，再调用 ``resolve*`` 槽。
    """

    confirmRequested = Signal(str, str)  # 令牌、JSON
    promptRequested = Signal(str, str)
    choiceRequested = Signal(str, str)
    quickCommandEditRequested = Signal(str, str)
    paramInputRequested = Signal(str, str)
    selfCheckItemRequested = Signal(str, str)
    formRequested = Signal(str, str)
    multiSelectRequested = Signal(str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pending: dict[str, dict[str, Any]] = {}
        self._enabled = True

    def setEnabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)

    def isEnabled(self) -> bool:
        return self._enabled

    def has_pending(self) -> bool:
        return bool(self._pending)

    def _token(self) -> str:
        return uuid.uuid4().hex

    def _wait(self, token: str, timeout_ms: int = 300_000) -> dict[str, Any]:
        from PySide6.QtCore import QEventLoop

        entry = self._pending.get(token)
        if entry is None:
            return {"accepted": False}
        loop = QEventLoop(self)
        entry["loop"] = loop
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(max(5_000, int(timeout_ms)))
        loop.exec()
        timer.stop()
        finished = self._pending.pop(token, entry)
        return dict(finished.get("result") or {"accepted": False})

    def _resolve(self, token: str, result: dict[str, Any]) -> None:
        token = str(token or "").strip()
        entry = self._pending.get(token)
        if entry is None:
            return
        entry["result"] = result
        loop = entry.get("loop")
        if loop is not None:
            loop.quit()

    # ── 对外的 ask 接口 ────────────────────────────────────────────

    def ask_confirm(
        self,
        *,
        title: str,
        message: str = "",
        confirm_text: str = "确定",
        cancel_text: str = "取消",
        confirm_type: str = "danger",
    ) -> bool:
        if not self._enabled:
            return False
        token = self._token()
        payload = {
            "title": title,
            "message": message,
            "confirmText": confirm_text,
            "cancelText": cancel_text,
            "confirmType": confirm_type,
        }
        self._pending[token] = {"result": {"accepted": False}}
        self.confirmRequested.emit(token, json.dumps(payload, ensure_ascii=False))
        result = self._wait(token)
        return bool(result.get("accepted"))

    def ask_prompt(
        self,
        *,
        title: str,
        message: str = "",
        label: str = "",
        placeholder: str = "",
        value: str = "",
        confirm_text: str = "确定",
        cancel_text: str = "取消",
        confirm_type: str = "filled",
        allow_empty: bool = False,
    ) -> str | None:
        if not self._enabled:
            return None
        token = self._token()
        payload = {
            "title": title,
            "message": message,
            "label": label,
            "placeholder": placeholder,
            "value": value,
            "confirmText": confirm_text,
            "cancelText": cancel_text,
            "confirmType": confirm_type,
            "allowEmpty": allow_empty,
        }
        self._pending[token] = {"result": {"accepted": False, "text": ""}}
        self.promptRequested.emit(token, json.dumps(payload, ensure_ascii=False))
        result = self._wait(token)
        if not result.get("accepted"):
            return None
        return str(result.get("text") or "")

    def ask_choice(
        self,
        *,
        title: str,
        message: str = "",
        option1: str = "选项一",
        option2: str = "选项二",
        cancel_text: str = "取消",
        option1_type: str = "filled",
        option2_type: str = "outlined",
    ) -> str | None:
        """返回 ``option1``、``option2``，或 None（取消）。"""
        if not self._enabled:
            return None
        token = self._token()
        payload = {
            "title": title,
            "message": message,
            "option1": option1,
            "option2": option2,
            "cancelText": cancel_text,
            "option1Type": option1_type,
            "option2Type": option2_type,
        }
        self._pending[token] = {"result": {"accepted": False, "choice": ""}}
        self.choiceRequested.emit(token, json.dumps(payload, ensure_ascii=False))
        result = self._wait(token)
        if not result.get("accepted"):
            return None
        choice = str(result.get("choice") or "").strip()
        return choice or None

    def ask_quick_command_edit(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if not self._enabled:
            return None
        token = self._token()
        self._pending[token] = {"result": {"accepted": False, "data": {}}}
        self.quickCommandEditRequested.emit(
            token, json.dumps(payload or {}, ensure_ascii=False)
        )
        result = self._wait(token)
        if not result.get("accepted"):
            return None
        data = result.get("data")
        return data if isinstance(data, dict) else None

    def ask_param_input(self, payload: dict[str, Any]) -> dict[str, str] | None:
        if not self._enabled:
            return None
        token = self._token()
        self._pending[token] = {"result": {"accepted": False, "values": {}}}
        self.paramInputRequested.emit(
            token, json.dumps(payload or {}, ensure_ascii=False)
        )
        result = self._wait(token)
        if not result.get("accepted"):
            return None
        values = result.get("values")
        if not isinstance(values, dict):
            return None
        return {str(k): str(v) for k, v in values.items()}

    def ask_self_check_item(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if not self._enabled or self._pending:
            return None
        token = self._token()
        self._pending[token] = {"result": {"accepted": False, "data": {}}}
        self.selfCheckItemRequested.emit(
            token, json.dumps(payload or {}, ensure_ascii=False)
        )
        result = self._wait(token, timeout_ms=600_000)
        if not result.get("accepted"):
            return None
        data = result.get("data")
        return data if isinstance(data, dict) else None

    def ask_form(self, payload: dict[str, Any]) -> dict[str, str] | None:
        """动态的标签和值表单（可复用的表单对话框）。"""
        if not self._enabled:
            return None
        token = self._token()
        self._pending[token] = {"result": {"accepted": False, "values": {}}}
        self.formRequested.emit(token, json.dumps(payload or {}, ensure_ascii=False))
        result = self._wait(token)
        if not result.get("accepted"):
            return None
        values = result.get("values")
        if not isinstance(values, dict):
            return None
        return {str(k): str(v) for k, v in values.items()}

    def ask_multi_select(self, payload: dict[str, Any]) -> list[str] | None:
        """返回选中的选项 id；取消时返回 None。"""
        if not self._enabled:
            return None
        token = self._token()
        self._pending[token] = {"result": {"accepted": False, "selected": []}}
        self.multiSelectRequested.emit(
            token, json.dumps(payload or {}, ensure_ascii=False)
        )
        result = self._wait(token)
        if not result.get("accepted"):
            return None
        selected = result.get("selected")
        if not isinstance(selected, list):
            return []
        return [str(x) for x in selected]

    # ── 回传结果的槽（由 QML 调用）────────────────────────────

    @Slot(str, bool)
    def resolveConfirm(self, token: str, accepted: bool) -> None:
        self._resolve(token, {"accepted": bool(accepted)})

    @Slot(str, bool, str)
    def resolvePrompt(self, token: str, accepted: bool, text: str) -> None:
        self._resolve(token, {"accepted": bool(accepted), "text": str(text or "")})

    @Slot(str, bool, str)
    def resolveChoice(self, token: str, accepted: bool, choice: str) -> None:
        self._resolve(
            token, {"accepted": bool(accepted), "choice": str(choice or "")}
        )

    @Slot(str, bool, str)
    def resolveQuickCommandEdit(self, token: str, accepted: bool, data_json: str) -> None:
        data: dict[str, Any] = {}
        if accepted and data_json:
            try:
                parsed = json.loads(data_json)
                if isinstance(parsed, dict):
                    data = parsed
            except Exception:
                data = {}
        self._resolve(token, {"accepted": bool(accepted), "data": data})

    @Slot(str, bool, str)
    def resolveParamInput(self, token: str, accepted: bool, values_json: str) -> None:
        values: dict[str, Any] = {}
        if accepted and values_json:
            try:
                parsed = json.loads(values_json)
                if isinstance(parsed, dict):
                    values = parsed
            except Exception:
                values = {}
        self._resolve(token, {"accepted": bool(accepted), "values": values})

    @Slot(str, bool, str)
    def resolveSelfCheckItem(self, token: str, accepted: bool, data_json: str) -> None:
        data: dict[str, Any] = {}
        if accepted and data_json:
            try:
                parsed = json.loads(data_json)
                if isinstance(parsed, dict):
                    data = parsed
            except Exception:
                data = {}
        self._resolve(token, {"accepted": bool(accepted), "data": data})

    @Slot(str, bool, str)
    def resolveForm(self, token: str, accepted: bool, values_json: str) -> None:
        values: dict[str, Any] = {}
        if accepted and values_json:
            try:
                parsed = json.loads(values_json)
                if isinstance(parsed, dict):
                    values = parsed
            except Exception:
                values = {}
        self._resolve(token, {"accepted": bool(accepted), "values": values})

    @Slot(str, bool, str)
    def resolveMultiSelect(self, token: str, accepted: bool, selected_json: str) -> None:
        selected: list[Any] = []
        if accepted and selected_json:
            try:
                parsed = json.loads(selected_json)
                if isinstance(parsed, list):
                    selected = parsed
            except Exception:
                selected = []
        self._resolve(token, {"accepted": bool(accepted), "selected": selected})
