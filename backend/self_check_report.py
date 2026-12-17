"""供 QML 壳层使用的独立自检 HTML 报告导出。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from terminal_app.app_meta import APP_LOGS_DIR_PATH
from terminal_app.self_check.models import (
    SELF_CHECK_RESULT_TEXT,
    normalize_self_check_extractor,
    resolve_self_check_extractor_mode,
    safe_int,
    safe_text,
)
from terminal_app.self_check.presentation import SelfCheckPresentationMixin
from terminal_app.self_check.report import SelfCheckReportMixin


class SelfCheckReportBuilder(SelfCheckReportMixin, SelfCheckPresentationMixin):
    """组合报告混入类，不依赖任何窗口控件。"""

    def __init__(
        self,
        profile: dict[str, Any],
        results: dict[str, dict[str, Any]],
    ) -> None:
        self._profile = profile if isinstance(profile, dict) else {}
        self._self_check_results = results if isinstance(results, dict) else {}

    def _current_self_check_profile(self) -> dict[str, Any] | None:
        return self._profile or None

    def _normalize_self_check_extractor(self, payload: Any) -> dict[str, Any]:
        return normalize_self_check_extractor(payload)

    def _resolve_self_check_extractor_mode(self, payload: Any) -> str:
        return resolve_self_check_extractor_mode(payload)

    def _status_display_text(self, result: dict[str, Any] | None) -> str:
        if not result:
            return "待执行"
        status = safe_text(result.get("status"))
        execution_index = safe_int(result.get("execution_index"), 0, minimum=0)
        execution_count = safe_int(result.get("execution_count"), 1, minimum=1)
        if status == "retrying":
            attempt = safe_int(result.get("attempt"), 1, minimum=1)
            max_attempts = safe_int(result.get("max_attempts"), attempt, minimum=attempt)
            if execution_count > 1 and execution_index:
                return f"{execution_index}/{execution_count} · 重试 {attempt}/{max_attempts}"
            return f"重试 {attempt}/{max_attempts}"
        if status == "running" and execution_count > 1 and execution_index:
            return f"执行 {execution_index}/{execution_count}"
        return SELF_CHECK_RESULT_TEXT.get(status, str(result.get("status_text") or "待执行"))

    def _logs_dir(self) -> Path:
        return APP_LOGS_DIR_PATH

    def default_report_path(self) -> Path:
        profile = self._profile or {"name": "self-check"}
        return self._self_check_report_dir() / self._self_check_report_file_name(profile)

    def write_html(self, target: Path | None = None) -> Path:
        profile = self._profile
        if not profile:
            raise ValueError("没有可导出的自动化方案")
        path = Path(target) if target is not None else self.default_report_path()
        if path.suffix.lower() not in {".html", ".htm"}:
            path = path.with_suffix(".html")
        return self._write_self_check_html_report(path, profile)
