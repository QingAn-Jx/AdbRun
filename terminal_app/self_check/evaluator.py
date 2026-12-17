"""自检输出提取和规则判定辅助。"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from typing import Any

from ..shell.output import strip_terminal_control_sequences
from .models import (
    clean_split_segment as _clean_split_segment,
    decode_split_delimiter as _decode_split_delimiter,
    suggest_output_key_match as _suggest_output_key_match,
    safe_float as _safe_float,
    safe_int as _safe_int,
    safe_text as _safe_text,
)

_STEP_REFERENCE_RE = re.compile(r"\$\{\s*([^}]+?)\s*\}")


def _normalize_rule_lines(value: Any) -> list[str]:
    """把文本规范成严格的行列表，供列表式断言使用。"""

    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    if "\n" not in text and "\\n" in text:
        text = text.replace("\\n", "\n")
    return [line.strip() for line in text.split("\n") if line.strip()]


def _expanded_counter_items(counter: Counter[str]) -> list[str]:
    """把 Counter 展开成人类可读的列表：出现多次的写成「值 ×次数」。"""
    items: list[str] = []
    for value, count in counter.items():
        if count <= 1:
            items.append(value)
        else:
            items.append(f"{value} ×{count}")
    return items


def _format_line_list_delta(actual_lines: list[str], expected_lines: list[str], *, ordered: bool) -> str:
    """生成清单式断言的中文差异说明：缺哪些、多哪些、顺序是否一致。

    ordered 为真时，内容相同但顺序不同也会单独点出来，而不是笼统判失败。
    """
    actual_counter = Counter(actual_lines)
    expected_counter = Counter(expected_lines)
    missing_counter = expected_counter - actual_counter
    extra_counter = actual_counter - expected_counter
    missing = "、".join(_expanded_counter_items(missing_counter)) or "无"
    extra = "、".join(_expanded_counter_items(extra_counter)) or "无"
    order_note = ""
    if ordered and not missing_counter and not extra_counter and actual_lines != expected_lines:
        order_note = "；内容一样，但顺序不一致"
    return (
        f"实际清单 {len(actual_lines)} 项，期望清单 {len(expected_lines)} 项；"
        f"缺少：{missing}；多出：{extra}{order_note}"
    )


def _split_step_reference_token(token: str) -> tuple[str, str]:
    """把 `${步骤1.提取结果}` 里的 token 拆成 (选择器, 字段)。

    分隔符兼容中英文点号和冒号，只拆第一段；没有字段时返回空串。
    """
    parts = re.split(r"[.．。:：]", str(token or ""), maxsplit=1)
    selector = parts[0].strip()
    field = parts[1].strip() if len(parts) > 1 else ""
    return selector, field


def _resolve_step_reference_index(selector: str, context: dict[str, Any]) -> int | None:
    """把选择器解析成 0 基的步骤下标。

    「上一步 / 上一条 / prev / last」取当前步减一；纯数字和「第 2 步」都按 1 基理解。
    认不出来返回 None，交给调用方报错，避免悄悄引错步骤。
    """
    normalized = str(selector or "").strip().casefold()
    current_step_index = _safe_int(context.get("current_step_index"), 0, minimum=0)
    if normalized in {"上一步", "上一条", "previous", "prev", "last"}:
        return current_step_index - 1
    if normalized.isdigit():
        return int(normalized) - 1
    match = re.search(r"(?:步骤|step|第)?\s*(\d+)\s*(?:步|step)?", normalized)
    if match is not None:
        return int(match.group(1)) - 1
    return None


def _resolve_step_reference_field(field: str) -> str:
    """字段别名归一化：中文/英文写法都映射到步骤结果里的内部键。

    认不出来的字段原样返回，让调用方取到空值而不是抛异常。
    """
    normalized = str(field or "").strip().casefold()
    aliases = {
        "": "display_value",
        "值": "display_value",
        "结果": "display_value",
        "实际值": "display_value",
        "提取结果": "display_value",
        "提取值": "display_value",
        "value": "display_value",
        "display_value": "display_value",
        "actual": "display_value",
        "actual_value": "display_value",
        "原始回包": "output",
        "回包": "output",
        "输出": "output",
        "output": "output",
        "状态": "status",
        "status": "status",
        "摘要": "summary",
        "summary": "summary",
        "消息": "message",
        "message": "message",
        "指令": "command",
        "命令": "command",
        "command": "command",
    }
    return aliases.get(normalized, normalized)


def _resolve_step_rule_reference(field: str, result: dict[str, Any]) -> str | None:
    """支持引用某一步里「第 N 条条件」的实际值，如 `${步骤1.条件2}`。

    只处理「条件2 / 规则2 / rule 2」这类字段名；不是这种写法返回 None，
    交给普通字段解析继续处理。编号越界直接抛 ValueError，提示到具体下标。
    """
    normalized = str(field or "").strip().casefold()
    match = re.fullmatch(r"(?:条件|规则|rule)\s*(\d+)(?:\s*(?:实际值|结果|值|actual|value))?", normalized)
    if match is None:
        return None
    rule_index = int(match.group(1)) - 1
    if rule_index < 0:
        raise ValueError(f"规则编号从 1 开始，无法引用「{field}」。")
    rule_results = result.get("rule_results", [])
    if not isinstance(rule_results, list) or rule_index >= len(rule_results):
        raise ValueError(f"步骤里没有第 {rule_index + 1} 条条件结果。")
    rule_result = rule_results[rule_index]
    if not isinstance(rule_result, dict):
        raise ValueError(f"步骤第 {rule_index + 1} 条条件结果无效。")
    return _safe_text(rule_result.get("actual_value"))


class SelfCheckEvaluatorMixin:
    """从命令输出里取值，并判定自检规则。"""

    def _evaluate_self_check_item(
        self,
        item: dict[str, Any],
        output: str,
        *,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """判定一条自检项，返回统一结构的结果字典。

        流程：先剥终端控制序列并统一换行，再按提取器取值；
        取值失败或任何一条规则不通过都算失败，并记住第一条失败原因用于提示。
        返回的 display_value / output / rule_results 会被步骤结果表格直接使用，
        所以字段名不要随意改。
        """
        plain_output = strip_terminal_control_sequences(output)
        normalized_output = plain_output.replace("\r\n", "\n").replace("\r", "\n").strip()
        extracted_value, extractor_message = self._extract_self_check_value(item, normalized_output)
        evaluation_context = context if isinstance(context, dict) else {}
        rule_results: list[dict[str, Any]] = []
        passed = True
        first_failure_message = extractor_message
        first_failed_rule_result: dict[str, Any] | None = None
        extractor_mode = self._resolve_self_check_extractor_mode(item.get("extractor", {}))

        rules = item.get("rules", [])
        if extractor_message:
            passed = False
        elif isinstance(rules, list) and rules:
            for rule_index, rule in enumerate(rules, 1):
                result = self._evaluate_self_check_rule(
                    rule,
                    normalized_output,
                    extracted_value,
                    extractor=item.get("extractor", {}),
                    has_extractor=extractor_mode != "direct",
                    context=evaluation_context,
                )
                result["rule_index"] = rule_index
                rule_results.append(result)
                if not result["passed"] and not first_failure_message:
                    first_failure_message = result["message"]
                if not result["passed"]:
                    if first_failed_rule_result is None:
                        first_failed_rule_result = result
                    passed = False
        else:
            rule_results.append(
                {
                    "rule": {},
                    "label": "未配置规则",
                    "passed": True,
                    "message": "没有配置规则，默认按命令执行成功处理。",
                }
            )

        failed_rule_label = ""
        failed_rule_value = ""
        expected_text = self._self_check_rule_summary(rules) if isinstance(rules, list) else "未配置规则"
        actual_text = extracted_value or self._summarize_self_check_output(normalized_output) or "空"
        diagnostic = ""
        if passed:
            summary = self._summarize_self_check_output(extracted_value) or "通过"
            message = "全部判定条件通过。" if rule_results else "执行完成。"
        elif first_failed_rule_result is not None:
            failed_rule_label = _safe_text(first_failed_rule_result.get("label")) or f"条件 {first_failed_rule_result.get('rule_index', 1)}"
            failed_rule_value = _safe_text(first_failed_rule_result.get("actual_value"))
            expected_text = failed_rule_label
            actual_text = self._summarize_self_check_output(failed_rule_value) or "空"
            diagnostic = _safe_text(first_failed_rule_result.get("message")) or first_failure_message or "请检查判定条件。"
            summary = f"预期：{expected_text} · 实际：{actual_text}"
            message = f"预期：{expected_text}\n实际：{actual_text}"
        else:
            summary = "提取失败" if extractor_message else "失败"
            expected_text = "按配置提取有效值" if extractor_message else expected_text
            diagnostic = first_failure_message or "判定失败。"
            message = f"预期：{expected_text} · 实际：{actual_text}"
        return {
            "status": "passed" if passed else "failed",
            "passed": passed,
            "summary": summary,
            "display_value": extracted_value,
            "output": normalized_output,
            "message": message,
            "expected_text": expected_text,
            "actual_text": actual_text,
            "diagnostic": diagnostic,
            "failed_rule_label": failed_rule_label,
            "failed_rule_value": failed_rule_value,
            "rule_results": rule_results,
            "finished_at": datetime.now().strftime("%H:%M:%S"),
        }

    def _extract_self_check_value(self, item: dict[str, Any], output: str) -> tuple[str, str]:
        """按配置的提取器从输出里取出待判定值，返回 (值, 错误提示)。

        没有配置提取器时用整段输出当值；出错时第一个元素为空串、第二个是给人看的原因。
        """
        extractor = self._normalize_self_check_extractor(item.get("extractor", {}) if isinstance(item, dict) else {})
        mode = self._resolve_self_check_extractor_mode(extractor)
        working_text = output
        if mode == "direct":
            return _safe_text(working_text) or self._summarize_self_check_output(output), ""
        split_delimiter = _safe_text(extractor.get("split_delimiter"))
        split_index = _safe_int(extractor.get("split_index"), 0, minimum=0, maximum=99)
        field_key = _safe_text(extractor.get("field_key"))
        pattern = _safe_text(extractor.get("pattern"))
        if mode == "split" and split_delimiter:
            delimiter = _decode_split_delimiter(split_delimiter)
            if not delimiter:
                return "", "分隔符无效，无法完成分割提取。"
            segments = [_clean_split_segment(part) for part in working_text.split(delimiter)]
            segments = [part for part in segments if part]
            if not segments:
                return "", "分割后没有可用数据。"
            if split_index > 0:
                if split_index > len(segments):
                    return "", f"分割后只有 {len(segments)} 段，取不到第 {split_index} 段。"
                working_text = segments[split_index - 1]
        if mode == "split" and field_key:
            key_pattern = re.compile(rf"{re.escape(field_key)}\s*[:=]\s*([^,;\s]+)")
            key_match = key_pattern.search(working_text)
            if key_match is None:
                return "", f"没有找到键 {field_key} 对应的值。"
            working_text = _clean_split_segment(key_match.group(1))
        if mode != "regex" or not pattern:
            return _safe_text(working_text) or self._summarize_self_check_output(output), ""
        group_index = _safe_int(extractor.get("group"), 0, minimum=0, maximum=99)
        try:
            match = re.search(pattern, working_text, flags=re.MULTILINE)
        except re.error as exc:
            return "", f"提取正则不合法：{exc}"
        if match is None:
            return "", "没有匹配到提取规则。"
        try:
            value = match.group(group_index)
        except IndexError:
            return "", f"提取分组 G{group_index} 不存在。"
        return _safe_text(value), ""

    def _split_self_check_output(self, output: str, split_delimiter: str) -> tuple[list[str], str]:
        """按分隔符把回包切成字段片段，返回 (片段列表, 错误提示)。

        统一换行后再切分并清掉空白段；分隔符为空、或拆完没有可用字段时，
        返回空列表加中文原因，调用方直接把原因展示给用户。
        """
        normalized_output = str(output or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not normalized_output:
            return [], "原始回包为空，没法拆字段。"

        if not split_delimiter:
            return [], "用了“分隔字段”，但还没有设置分隔符。"

        delimiter = _decode_split_delimiter(split_delimiter)
        if not delimiter:
            return [], "分隔符无效，没法按字段拆回包。"

        segments = [_clean_split_segment(part) for part in normalized_output.split(delimiter)]
        segments = [part for part in segments if part]
        if not segments:
            return [], "按分隔符拆开后，没有拿到可用字段。"
        return segments, ""

    def _extract_regex_group_value(self, output: str, field_key: str, pattern: str) -> tuple[str, str]:
        """用正则取指定分组（编号或命名组）的值，返回 (值, 错误提示)。

        正则不合法、没匹配上、分组不存在都走错误分支而不抛异常；
        没匹配上时还会附上「可能想用的回包键名」提示，方便调规则。
        """
        normalized_group = _safe_text(field_key)
        if not normalized_group:
            return "", "正则提取需要填写分组编号或分组名。"

        normalized_pattern = _safe_text(pattern)
        if not normalized_pattern:
            return "", "当前没有可用的正则表达式，没法取分组。"

        try:
            match = re.search(normalized_pattern, str(output or ""), flags=re.MULTILINE)
        except re.error as exc:
            return "", f"提取正则不合法：{exc}"
        if match is None:
            hint = _suggest_output_key_match(normalized_pattern, output)
            return "", f"当前正则没有匹配到回包内容。{hint}" if hint else "当前正则没有匹配到回包内容。"

        group_ref: int | str
        if normalized_group.isdigit():
            group_ref = int(normalized_group)
        else:
            group_ref = normalized_group
        try:
            return _safe_text(match.group(group_ref)), ""
        except (IndexError, KeyError):
            return "", f"当前正则里没有分组 {normalized_group}。"

    def _extract_split_field_value(self, output: str, field_key: str, split_delimiter: str) -> tuple[str, str]:
        """按分隔字段取值，返回 (值, 错误提示)。

        字段可以填：位置编号（1 基）、键名（找 `key: value` 写法）、
        status/state 这类别名（直接取第一段），
        或者按 key/value 成对排列的片段里逐个比对。都找不到才报错。
        """
        normalized_field = _safe_text(field_key)
        if not normalized_field:
            return "", "分隔字段需要填写字段或位置。"

        segments, segment_error = self._split_self_check_output(output, split_delimiter)
        if segment_error:
            return "", segment_error

        if normalized_field.isdigit():
            index = int(normalized_field)
            if index < 1:
                return "", "分隔字段的位置编号从 1 开始。"
            if index > len(segments):
                return "", f"当前回包按分隔符拆开后只有 {len(segments)} 段，取不到第 {index} 个值。"
            return segments[index - 1], ""

        direct_pattern = re.compile(
            rf"(?<!\w){re.escape(normalized_field)}\s*[:=]\s*([^,;\s]+)",
            flags=re.IGNORECASE,
        )
        for segment in segments:
            direct_match = direct_pattern.search(segment)
            if direct_match is not None:
                return _clean_split_segment(direct_match.group(1)), ""

        first_token_aliases = {"status", "state", "result", "first", "首状态", "状态"}
        if normalized_field.casefold() in {alias.casefold() for alias in first_token_aliases}:
            return segments[0], ""

        pair_sources = []
        if len(segments) >= 3:
            pair_sources.append(segments[1:])
        pair_sources.append(segments)
        for source_segments in pair_sources:
            for index in range(0, len(source_segments) - 1, 2):
                key = _safe_text(source_segments[index])
                if key.casefold() == normalized_field.casefold():
                    return _clean_split_segment(source_segments[index + 1]), ""

        return "", f"按当前分隔符拆开后，没有找到字段 {normalized_field}。"

    def _evaluate_self_check_rule(
        self,
        rule: dict[str, Any],
        output: str,
        extracted_value: str,
        *,
        extractor: dict[str, Any],
        has_extractor: bool,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """判定单条规则，返回 {passed, message, actual_value} 结构的结果。

        先按 source 决定拿谁比对（整段输出 / 正则分组 / 分隔字段 / 已提取的值），
        再走统一运算符：等于、包含、正则、数字比较、区间、清单等。
        不认识的规则一律按通过处理，避免旧配置因为新增规则类型集体变红。
        """
        operator = _safe_text(rule.get("operator"))
        source = _safe_text(rule.get("source")) or "output"
        label = self._self_check_rule_display(rule)
        field_key = _safe_text(rule.get("field_key"))
        extractor_payload = self._normalize_self_check_extractor(extractor)
        if source == "split_field":
            split_delimiter = _safe_text(rule.get("split_delimiter")) or _safe_text(
                extractor_payload.get("split_delimiter")
            )
            target_text, target_error = self._extract_split_field_value(
                output,
                field_key,
                split_delimiter,
            )
            target_text = str(target_text or "").strip()
            if target_error:
                return {
                    "rule": rule,
                    "label": label,
                    "passed": False,
                    "message": target_error,
                    "actual_value": target_text,
                }
        elif source == "regex_group":
            pattern = _safe_text(rule.get("pattern")) or _safe_text(extractor_payload.get("pattern"))
            target_text, target_error = self._extract_regex_group_value(
                output,
                field_key,
                pattern,
            )
            target_text = str(target_text or "").strip()
            if target_error:
                return {
                    "rule": rule,
                    "label": label,
                    "passed": False,
                    "message": target_error,
                    "actual_value": target_text,
                }
        else:
            target_text = extracted_value if source == "value" and has_extractor else output if source == "output" else (extracted_value or output)
            target_text = str(target_text or "").strip()
        expected, expected_error = self._resolve_self_check_expected_value(
            rule.get("expected"),
            context=context,
        )
        expected2, expected2_error = self._resolve_self_check_expected_value(
            rule.get("expected2"),
            context=context,
        )

        def result(passed: bool, message: str, *, actual_value: str | None = None) -> dict[str, Any]:
            return {
                "rule": rule,
                "label": label,
                "passed": passed,
                "message": message,
                "actual_value": target_text if actual_value is None else actual_value,
            }

        def actual_expected_message(actual_label: str, expected_label: str) -> str:
            return f"实际值：{actual_label}\n{expected_label}"

        if expected_error:
            return result(False, f"期望值引用失败：{expected_error}")
        if expected2_error:
            return result(False, f"期望上限引用失败：{expected2_error}")

        if operator == "contains":
            return result(expected in target_text, actual_expected_message(target_text or "空", f"期待包含：{expected}"))
        if operator == "not_contains":
            return result(expected not in target_text, actual_expected_message(target_text or "空", f"期待不包含：{expected}"))
        if operator == "regex_match":
            try:
                matched = bool(re.search(expected, target_text, flags=re.MULTILINE))
            except re.error as exc:
                return result(False, f"规则正则不合法：{exc}")
            return result(matched, actual_expected_message(target_text or "空", f"正则：{expected}"))
        if operator == "is_empty":
            return result(not target_text, "期待为空。")
        if operator == "not_empty":
            return result(bool(target_text), actual_expected_message(target_text or "空", "期待非空。"))
        if operator in {"=", "!="}:
            passed = target_text == expected if operator == "=" else target_text != expected
            return result(passed, actual_expected_message(target_text or "空", f"期待值：{expected}"))

        if operator in {"lines_equal", "lines_equal_ordered"}:
            actual_lines = _normalize_rule_lines(target_text)
            expected_lines = _normalize_rule_lines(expected)
            actual_value = "\n".join(actual_lines)
            ordered = operator == "lines_equal_ordered"
            passed = actual_lines == expected_lines if ordered else Counter(actual_lines) == Counter(expected_lines)
            if passed:
                return result(
                    True,
                    f"清单完全一致：实际 {len(actual_lines)} 项，期望 {len(expected_lines)} 项。",
                    actual_value=actual_value,
                )
            return result(
                False,
                _format_line_list_delta(actual_lines, expected_lines, ordered=ordered),
                actual_value=actual_value,
            )

        actual_number = _safe_float(target_text)
        expected_number = _safe_float(expected)
        expected2_number = _safe_float(expected2)
        if actual_number is None:
            return result(False, f"实际值不能转成数字：{target_text or '空'}")
        if operator in {">", ">=", "<", "<="} and expected_number is None:
            return result(False, f"规则值不是有效数字：{expected}")
        if operator == "between" and (expected_number is None or expected2_number is None):
            return result(False, f"区间边界不是有效数字：{expected} / {expected2}")

        if operator == ">":
            passed = actual_number > float(expected_number)
            return result(passed, actual_expected_message(f"{actual_number}", f"期待大于：{expected_number}"))
        if operator == ">=":
            passed = actual_number >= float(expected_number)
            return result(passed, actual_expected_message(f"{actual_number}", f"期待大于等于：{expected_number}"))
        if operator == "<":
            passed = actual_number < float(expected_number)
            return result(passed, actual_expected_message(f"{actual_number}", f"期待小于：{expected_number}"))
        if operator == "<=":
            passed = actual_number <= float(expected_number)
            return result(passed, actual_expected_message(f"{actual_number}", f"期待小于等于：{expected_number}"))
        if operator == "between":
            lower = min(float(expected_number), float(expected2_number))
            upper = max(float(expected_number), float(expected2_number))
            passed = lower <= actual_number <= upper
            return result(passed, actual_expected_message(f"{actual_number}", f"期待区间：[{lower}, {upper}]"))
        return result(True, "没有识别到规则，按通过处理。")

    def _resolve_self_check_expected_value(
        self,
        value: Any,
        *,
        context: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        """把期望值里的 `${步骤N.字段}` 引用替换成前面步骤的实际值。

        返回 (替换后文本, 错误提示)；引用写错、指向不存在的步骤、
        或引用了还没执行的步骤时，返回原文加具体原因，方便直接对着改规则。
        """
        text = _safe_text(value)
        if "${" not in text:
            return text, ""
        evaluation_context = context if isinstance(context, dict) else {}
        step_results = evaluation_context.get("step_results", [])
        if not isinstance(step_results, list):
            step_results = []

        def replace_reference(match: re.Match[str]) -> str:
            """替换单个 `${...}` 引用；引用无效时抛 ValueError 交给外层汇总。"""
            token = match.group(1)
            selector, field = _split_step_reference_token(token)
            step_index = _resolve_step_reference_index(selector, evaluation_context)
            if step_index is None:
                raise ValueError(f"无法识别引用「{token}」，请写成 ${{步骤1.提取结果}} 这种格式。")
            if step_index < 0:
                raise ValueError(f"引用「{token}」指向的步骤不存在。")
            if step_index >= len(step_results):
                raise ValueError(f"引用「{token}」还没有执行结果，只能引用前面已经执行完成的步骤。")
            result = step_results[step_index]
            if not isinstance(result, dict):
                raise ValueError(f"步骤 {step_index + 1} 没有有效结果。")
            rule_value = _resolve_step_rule_reference(field, result)
            if rule_value is not None:
                return rule_value
            field_key = _resolve_step_reference_field(field)
            return _safe_text(result.get(field_key))

        try:
            return _STEP_REFERENCE_RE.sub(replace_reference, text), ""
        except ValueError as exc:
            return text, str(exc)

    def _summarize_self_check_output(self, output: str) -> str:
        """把回包压成一行摘要给列表展示用。

        先丢掉以 [ 开头的日志行和带 prompt 的行，全被过滤掉时退回原始行；
        拼起来超过 160 字就截断加省略号，避免撑破表格列宽。
        """
        if not output:
            return ""
        lines = [line.strip() for line in output.split("\n") if line.strip()]
        meaningful = [line for line in lines if not line.startswith("[") and "prompt" not in line.lower()]
        target_lines = meaningful or lines
        if not target_lines:
            return ""
        summary = " | ".join(target_lines)
        return summary if len(summary) <= 160 else f"{summary[:157]}..."
