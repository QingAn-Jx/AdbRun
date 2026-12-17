"""供 QML 壳层使用的独立自检判定辅助。

复用 terminal_app.evaluator / models，不依赖任何窗口控件。
"""

from __future__ import annotations

from typing import Any

from terminal_app.self_check.evaluator import SelfCheckEvaluatorMixin
from terminal_app.self_check.models import (
    normalize_self_check_extractor,
    resolve_self_check_extractor_mode,
)
from terminal_app.self_check.presentation import SelfCheckPresentationMixin


class SelfCheckEngine(SelfCheckEvaluatorMixin, SelfCheckPresentationMixin):
    """把判定器、展示层和纯函数规范化组合在一起。"""

    def _normalize_self_check_extractor(self, payload: Any) -> dict[str, Any]:
        return normalize_self_check_extractor(payload)

    def _resolve_self_check_extractor_mode(self, payload: Any) -> str:
        return resolve_self_check_extractor_mode(payload)

    def evaluate(
        self,
        item: dict[str, Any],
        output: str,
        *,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self._evaluate_self_check_item(item, output, context=context)
