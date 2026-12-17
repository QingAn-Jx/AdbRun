"""自检摘要和状态徽标的展示。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

from .models import (
    SELF_CHECK_RULE_OPERATORS,
    SELF_CHECK_RULE_SOURCES,
    safe_int as _safe_int,
    safe_text as _safe_text,
    summarize_self_check_command as _summarize_self_check_command,
)


class SelfCheckPresentationMixin:
    """格式化自检摘要、状态和徽标。"""

    def _self_check_command_summary(self, command: str, *, limit: int = 48) -> str:
        return _summarize_self_check_command(command, limit=limit)

    def _self_check_extractor_summary(self, extractor: dict[str, Any]) -> str:
        extractor = self._normalize_self_check_extractor(extractor)
        mode = self._resolve_self_check_extractor_mode(extractor)
        if mode == "direct":
            return "整包判断"
        delimiter = _safe_text(extractor.get("split_delimiter"))
        split_index = _safe_int(extractor.get("split_index"), 0, minimum=0, maximum=99)
        field_key = _safe_text(extractor.get("field_key"))
        pattern = _safe_text(extractor.get("pattern"))
        summary_parts: list[str] = []
        if mode == "split":
            if delimiter:
                summary_parts.append(f"分隔 {split_index}" if split_index > 0 else "分隔")
            if field_key:
                summary_parts.append(f"键 {field_key}")
        elif mode == "regex" and pattern:
            group = _safe_int(extractor.get("group"), 0, minimum=0, maximum=99)
            summary_parts.append(f"正则 G{group}" if group > 0 else "正则整段")
        if not summary_parts:
            return "整包判断"
        return " + ".join(summary_parts)

    def _self_check_rule_display(self, rule: dict[str, Any]) -> str:
        operator_labels = dict(SELF_CHECK_RULE_OPERATORS)
        source_labels = dict(SELF_CHECK_RULE_SOURCES)
        operator = _safe_text(rule.get("operator"))
        source = source_labels.get(_safe_text(rule.get("source")), "原始回包")
        field_key = _safe_text(rule.get("field_key"))
        pattern = _safe_text(rule.get("pattern"))
        split_delimiter = _safe_text(rule.get("split_delimiter"))
        expected = _safe_text(rule.get("expected"))
        expected2 = _safe_text(rule.get("expected2"))
        label = _safe_text(rule.get("label"))
        if label:
            return label
        rule_source = _safe_text(rule.get("source"))
        if rule_source == "regex_group" and pattern:
            source = f"{source} /{pattern}/"
        if rule_source == "split_field" and split_delimiter:
            source = f"{source} [{split_delimiter}]"
        if field_key and rule_source in {"split_field", "regex_group"}:
            source = f"{source} {field_key}"
        if operator == "between":
            return f"{source} {operator_labels.get(operator, operator)} {expected} ~ {expected2}"
        if operator in {"is_empty", "not_empty"}:
            return f"{source} {operator_labels.get(operator, operator)}"
        return f"{source} {operator_labels.get(operator, operator)} {expected}".strip()

    def _self_check_rule_summary(self, rules: list[dict[str, Any]]) -> str:
        if not rules:
            return "未配置规则"
        summary = " · ".join(self._self_check_rule_display(rule) for rule in rules[:2])
        if len(rules) > 2:
            summary = f"{summary} · +{len(rules) - 2} 条"
        return summary

    def _self_check_rule_tooltip(self, rules: list[dict[str, Any]]) -> str:
        if not rules:
            return "未配置规则"
        if len(rules) == 1:
            return self._self_check_rule_display(rules[0])
        return "\n".join(f"{index}. {self._self_check_rule_display(rule)}" for index, rule in enumerate(rules, 1))

    def _self_check_result_status_class(self, status: str) -> str:
        normalized = _safe_text(status)
        if normalized in {"passed", "failed", "running", "retrying", "stopped"}:
            return normalized
        return "idle"

    def _self_check_status_tokens(self, status: str, theme_name: str | None) -> tuple[str, str, str]:
        """柔和的状态胶囊：低饱和填充，换主题时也不刺眼。"""
        dark_theme = str(theme_name or "") in {"workbench_dark", "graphite_pro"}
        theme = str(theme_name or "")
        normalized = self._self_check_result_status_class(status)
        if normalized == "passed":
            return (
                ("rgba(52, 211, 153, 0.16)", "#6ee7b7", "rgba(52, 211, 153, 0.32)")
                if dark_theme
                else ("#ecfdf5", "#047857", "rgba(16, 185, 129, 0.28)")
            )
        if normalized == "failed":
            return (
                ("rgba(251, 113, 133, 0.16)", "#fda4af", "rgba(251, 113, 133, 0.32)")
                if dark_theme
                else ("#fef2f2", "#b91c1c", "rgba(239, 68, 68, 0.24)")
            )
        if normalized in {"running", "retrying"}:
            if theme == "metric_cyan":
                return ("#ecfeff", "#0e7490", "rgba(8, 145, 178, 0.24)")
            if theme == "graphite_pro":
                return ("rgba(94, 234, 212, 0.14)", "#5eead4", "rgba(94, 234, 212, 0.30)")
            return (
                ("rgba(56, 189, 248, 0.16)", "#7dd3fc", "rgba(56, 189, 248, 0.30)")
                if dark_theme
                else ("#eff6ff", "#1d4ed8", "rgba(59, 130, 246, 0.22)")
            )
        if normalized == "stopped":
            return (
                ("rgba(148, 163, 184, 0.14)", "#cbd5e1", "rgba(148, 163, 184, 0.24)")
                if dark_theme
                else ("#f8fafc", "#64748b", "rgba(148, 163, 184, 0.30)")
            )
        # 空闲：更安静的胶囊，不要一块发灰的禁用底板
        return (
            ("rgba(148, 163, 184, 0.08)", "#94a3b8", "rgba(148, 163, 184, 0.16)")
            if dark_theme
            else ("#f8fafc", "#94a3b8", "rgba(148, 163, 184, 0.20)")
        )

    def _make_self_check_result_badge(self, text: Any, status: Any, theme_name: str | None, *, fill: bool = False) -> QWidget:
        bg, fg, border = self._self_check_status_tokens(_safe_text(status), theme_name)
        badge = QLabel(_safe_text(text) or "—")
        badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        badge.setSizePolicy(QSizePolicy.Expanding if fill else QSizePolicy.Maximum, QSizePolicy.Fixed)
        badge.setFixedHeight(22)
        badge.setAlignment(Qt.AlignCenter if not fill else Qt.AlignLeft | Qt.AlignVCenter)
        badge.setStyleSheet(
            "QLabel {"
            f"background: {bg};"
            f"color: {fg};"
            f"border: 1px solid {border};"
            "border-radius: 6px;"
            "padding: 1px 8px;"
            "font-size: 11.5px;"
            "font-weight: 600;"
            "}"
        )
        return badge
