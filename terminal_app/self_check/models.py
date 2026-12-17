"""自检载荷常量和规范化辅助。"""

from __future__ import annotations

import re
from difflib import get_close_matches
from typing import Any
from uuid import uuid4


SELF_CHECK_CONFIG_SECTION = "self_check"
SELF_CHECK_CAPTURE_CLEANUP_DELAY_MS = 120

SELF_CHECK_RULE_OPERATORS: list[tuple[str, str]] = [
    ("contains", "包含"),
    ("not_contains", "不包含"),
    ("=", "等于"),
    ("!=", "不等于"),
    ("lines_equal", "整包判断"),
    ("lines_equal_ordered", "整包按序"),
    (">", "大于"),
    (">=", "大于等于"),
    ("<", "小于"),
    ("<=", "小于等于"),
    ("between", "区间"),
    ("regex_match", "正则匹配"),
    ("is_empty", "为空"),
    ("not_empty", "非空"),
]
SELF_CHECK_RULE_SOURCES: list[tuple[str, str]] = [
    ("value", "提取结果"),
    ("output", "原始回包"),
    ("split_field", "分隔字段"),
    ("regex_group", "正则提取"),
]
SELF_CHECK_RESULT_TEXT = {
    "idle": "待执行",
    "running": "执行中",
    "retrying": "重试中",
    "passed": "通过",
    "failed": "失败",
    "stopped": "已停止",
}

SELF_CHECK_PREVIEW_SAMPLE_TEXT = "ok,L:0, R:0;"
SELF_CHECK_DEFAULT_PROFILE_ID = "self_check_default"
SELF_CHECK_LEGACY_DEMO_PROFILE_ID = "self_check_demo"
SELF_CHECK_DEFAULT_TIMEOUT_MS = 10000
SELF_CHECK_MAX_TIMEOUT_MS = 600000
SELF_CHECK_MAX_STEP_INTERVAL_SEC = 86400
SELF_CHECK_TABLE_FIXED_WIDTHS = {
    0: 48,
    3: 80,
    5: 96,
    6: 136,
    7: 72,
}
# 紧凑密度：点击目标仍可读，行不要大得像卡片。
SELF_CHECK_TABLE_ROW_HEIGHT = 44
SELF_CHECK_TABLE_FLEX_COLUMNS = (
    (1, 100, 0.15),
    (2, 260, 0.46),
    (4, 160, 0.39),
)


def new_self_check_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:10]}"


def safe_int(value: Any, default: int, *, minimum: int = 0, maximum: int | None = None) -> int:
    try:
        normalized = int(value)
    except (TypeError, ValueError, OverflowError):
        normalized = int(default)
    normalized = max(minimum, normalized)
    if maximum is not None:
        normalized = min(maximum, normalized)
    return normalized


def _has_step_interval(payload: Any) -> bool:
    source = payload if isinstance(payload, dict) else {}
    return any(key in source for key in ("step_interval_sec", "interval_sec", "step_interval_ms"))


def _has_step_timeout(payload: Any) -> bool:
    source = payload if isinstance(payload, dict) else {}
    if "timeout_ms" in source:
        return True
    retry = source.get("retry")
    return isinstance(retry, dict) and "timeout_ms" in retry


def _normalize_step_interval_sec(payload: Any, *, fallback: int = 0) -> int:
    """一条命令结束后、下一步开始前要等的秒数。

    接受 step/item.step_interval_sec、interval_sec 或 step_interval_ms。
    0 表示立刻继续。
    """

    source = payload if isinstance(payload, dict) else {}
    default = safe_int(fallback, 0, minimum=0, maximum=SELF_CHECK_MAX_STEP_INTERVAL_SEC)
    if "step_interval_sec" in source or "interval_sec" in source:
        raw = source.get("step_interval_sec", source.get("interval_sec"))
        return safe_int(raw, default, minimum=0, maximum=SELF_CHECK_MAX_STEP_INTERVAL_SEC)
    if "step_interval_ms" in source:
        ms = safe_int(source.get("step_interval_ms"), 0, minimum=0)
        if ms <= 0:
            return 0
        return min(SELF_CHECK_MAX_STEP_INTERVAL_SEC, ms // 1000)
    return default


def _normalize_timeout_ms(payload: Any, *, fallback: int = SELF_CHECK_DEFAULT_TIMEOUT_MS) -> int:
    source = payload if isinstance(payload, dict) else {}
    retry = source.get("retry") if isinstance(source.get("retry"), dict) else {}
    raw = source.get("timeout_ms", retry.get("timeout_ms", fallback))
    return safe_int(
        raw,
        fallback,
        minimum=1000,
        maximum=SELF_CHECK_MAX_TIMEOUT_MS,
    )


def safe_text(value: Any) -> str:
    return str(value or "").strip()


def safe_float(value: Any) -> float | None:
    text = safe_text(value)
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError, OverflowError):
        return None


def safe_optional_int_text(value: Any, *, minimum: int = 0) -> int | None:
    text = safe_text(value)
    if not text:
        return None
    try:
        normalized = int(text)
    except (TypeError, ValueError, OverflowError):
        return None
    if normalized < minimum:
        return None
    return normalized


def decode_split_delimiter(value: Any) -> str:
    text = str(value or "")
    replacements = {
        r"\n": "\n",
        r"\r": "\r",
        r"\t": "\t",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)
    return text


def clean_split_segment(value: Any) -> str:
    return str(value or "").strip().rstrip(";").strip()


def single_line_result_text(value: Any) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    return " ".join(part.strip() for part in text.split("\n") if part.strip())


_OUTPUT_FIELD_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*[:=]\s*(.+?)\s*$")


def output_field_names(output: Any) -> list[str]:
    text = str(output or "").replace("\r\n", "\n").replace("\r", "\n")
    names: list[str] = []
    seen: set[str] = set()
    for line in text.split("\n"):
        match = _OUTPUT_FIELD_LINE_RE.match(line)
        if match is None:
            continue
        key = safe_text(match.group(1))
        if not key or key.casefold() in seen:
            continue
        seen.add(key.casefold())
        names.append(key)
    return names


def extract_literal_key_from_regex(pattern: Any) -> str:
    text = safe_text(pattern)
    if not text:
        return ""
    candidates = []
    for match in re.finditer(r"(?<!\\)([A-Za-z][A-Za-z0-9_.-]*)\s*[:=]", text):
        token = safe_text(match.group(1))
        if token:
            candidates.append(token)
    if candidates:
        return max(candidates, key=len)
    direct = re.match(r"^\^?\s*([A-Za-z][A-Za-z0-9_.-]*)\s*[:=]", text)
    if direct is not None:
        return safe_text(direct.group(1))
    return ""


def suggest_output_key_match(pattern: Any, output: Any) -> str:
    key = extract_literal_key_from_regex(pattern)
    if not key:
        return ""
    keys = output_field_names(output)
    if not keys:
        return f"回包里没找到字段 {key}。"
    for candidate in keys:
        if candidate == key:
            return f"回包里有字段 {candidate}，但这条正则还是没命中，先检查完整表达式是否多写了前后缀。"
    for candidate in keys:
        if candidate.casefold() == key.casefold():
            return f"回包里有字段 {candidate}，看起来是大小写不一致。"
    matches = get_close_matches(key, keys, n=3, cutoff=0.55)
    if matches:
        return f"回包里没找到字段 {key}，相近字段有：{'、'.join(matches)}。"
    return f"回包里没找到字段 {key}。"



# 表格显示时剥掉的常见命令前缀（完整命令仍留在提示和编辑里）。
SELF_CHECK_COMMAND_DISPLAY_PREFIXES = (
    "adb shell ",
    "adb ",
)


def self_check_command_lines(command: Any) -> list[str]:
    """把一步命令拆成顺序执行的 shell 载荷。

    空行忽略。运行器把剩下的每一行当作独立命令发送，只判定最后一行的输出。
    """

    text = str(command or "").replace("\r\n", "\n").replace("\r", "\n")
    return [line.strip() for line in text.split("\n") if line.strip()]


def summarize_self_check_command(command: Any, *, limit: int = 48) -> str:
    """给表格单元格用的紧凑命令文本；全文留在别处。"""
    lines = self_check_command_lines(command)
    if not lines:
        return ""
    compact = lines[-1]
    lowered = compact.lower()
    for prefix in SELF_CHECK_COMMAND_DISPLAY_PREFIXES:
        if lowered.startswith(prefix.lower()):
            compact = compact[len(prefix) :].lstrip()
            break
    # 长 shell 包装后面若有 AT 段，优先显示它。
    at_match = re.search(r"(AT\+[^\s;]+)", compact, flags=re.IGNORECASE)
    if at_match and len(compact) > limit:
        compact = at_match.group(1)
    if len(compact) > limit:
        compact = f"{compact[: max(1, limit - 1)]}…"
    if len(lines) > 1:
        return f"{len(lines)}条 · {compact}"
    return compact


def normalize_self_check_step(
    payload: Any,
    *,
    fallback_index: int = 0,
    default_interval_sec: int = 0,
    default_timeout_ms: int = SELF_CHECK_DEFAULT_TIMEOUT_MS,
) -> dict[str, Any]:
    """规范化自检条目里的一个可执行步骤。

    旧条目只有 item.command / item.extractor / item.rules。新条目可以带 steps[]，
    但每一步故意保持和条目相同的形状，方便提取器和规则判定。间隔和超时存在步骤本身。
    间隔默认 0（立刻继续）。超时优先用本载荷，否则用 default_timeout_ms。
    """

    source_payload = payload if isinstance(payload, dict) else {}
    rules_payload = source_payload.get("rules", [])
    if not isinstance(rules_payload, list):
        rules_payload = []
    step_number = max(1, int(fallback_index or 0) + 1)
    interval_sec = _normalize_step_interval_sec(
        source_payload,
        fallback=0,
    )
    timeout_ms = _normalize_timeout_ms(
        source_payload,
        fallback=default_timeout_ms,
    )
    return {
        "id": safe_text(source_payload.get("id")) or new_self_check_id("step"),
        "name": safe_text(source_payload.get("name")) or f"步骤 {step_number}",
        "description": safe_text(source_payload.get("description")),
        "command": safe_text(source_payload.get("command")),
        "extractor": normalize_self_check_extractor(source_payload.get("extractor", {})),
        "step_interval_sec": interval_sec,
        "timeout_ms": timeout_ms,
        "rules": [normalize_self_check_rule(item) for item in rules_payload],
    }


def self_check_item_steps(item: Any) -> list[dict[str, Any]]:
    """返回一条目规范化后的可执行步骤。"""

    source_item = item if isinstance(item, dict) else {}
    case_timeout_ms = _normalize_timeout_ms(
        source_item.get("retry", {}) if isinstance(source_item.get("retry"), dict) else source_item
    )
    steps_payload = source_item.get("steps", [])
    steps: list[dict[str, Any]] = []
    if isinstance(steps_payload, list):
        for index, step_payload in enumerate(steps_payload):
            if isinstance(step_payload, dict):
                steps.append(
                    normalize_self_check_step(
                        step_payload,
                        fallback_index=index,
                        default_timeout_ms=case_timeout_ms,
                    )
                )
    if steps:
        return steps
    legacy_step = {
        "name": "步骤 1",
        "command": source_item.get("command"),
        "extractor": source_item.get("extractor", {}),
        "rules": source_item.get("rules", []),
    }
    if _has_step_interval(source_item):
        legacy_step["step_interval_sec"] = _normalize_step_interval_sec(source_item)
    if _has_step_timeout(source_item) or (
        isinstance(source_item.get("retry"), dict) and "timeout_ms" in source_item["retry"]
    ):
        legacy_step["timeout_ms"] = case_timeout_ms
    return [
        normalize_self_check_step(
            legacy_step,
            fallback_index=0,
            default_timeout_ms=case_timeout_ms,
        )
    ]


def summarize_self_check_steps(item: Any, *, limit: int = 72) -> str:
    """给列表行和报告用的紧凑步骤摘要。"""

    steps = self_check_item_steps(item)
    if not steps:
        return ""
    if len(steps) == 1:
        return summarize_self_check_command(steps[0].get("command"), limit=limit)
    parts: list[str] = []
    for index, step in enumerate(steps[:3], 1):
        command = summarize_self_check_command(step.get("command"), limit=24)
        parts.append(f"{index}. {command or '空命令'}")
    suffix = f" +{len(steps) - 3} 步" if len(steps) > 3 else ""
    summary = f"{len(steps)} 步 · " + " · ".join(parts) + suffix
    if len(summary) <= limit:
        return summary
    return f"{summary[: max(1, limit - 1)]}…"


def default_self_check_payload() -> dict[str, Any]:
    """只有空骨架——业务自检条目不随包分发。

    内容必须从数据库下载，或从 JSON 导入。
    """

    return {
        "active_profile_id": "",
        "profiles": [],
    }


def normalize_self_check_rule(payload: Any) -> dict[str, Any]:
    source_payload = payload if isinstance(payload, dict) else {}
    operator_values = {value for value, _label in SELF_CHECK_RULE_OPERATORS}
    source_values = {value for value, _label in SELF_CHECK_RULE_SOURCES}
    operator = safe_text(source_payload.get("operator")) or "contains"
    if operator not in operator_values:
        operator = "contains"
    source = safe_text(source_payload.get("source")) or "output"
    if source == "output_field":
        source = "split_field"
    if source not in source_values:
        source = "output"
    return {
        "id": safe_text(source_payload.get("id")) or new_self_check_id("rule"),
        "label": safe_text(source_payload.get("label")),
        "source": source,
        "field_key": safe_text(source_payload.get("field_key")),
        "split_delimiter": safe_text(source_payload.get("split_delimiter")),
        "pattern": safe_text(source_payload.get("pattern")),
        "operator": operator,
        "expected": safe_text(source_payload.get("expected")),
        "expected2": safe_text(source_payload.get("expected2")),
    }


def resolve_self_check_extractor_mode(payload: Any) -> str:
    extractor_payload = payload if isinstance(payload, dict) else {}
    explicit_mode = safe_text(extractor_payload.get("mode"))
    if explicit_mode in {"direct", "split", "regex"}:
        return explicit_mode
    if safe_text(extractor_payload.get("pattern")):
        return "regex"
    if safe_text(extractor_payload.get("split_delimiter")) or safe_text(extractor_payload.get("field_key")):
        return "split"
    return "direct"


def normalize_self_check_extractor(payload: Any) -> dict[str, Any]:
    extractor_payload = payload if isinstance(payload, dict) else {"pattern": safe_text(payload), "group": 1}
    mode = resolve_self_check_extractor_mode(extractor_payload)
    normalized = {
        "mode": mode,
        "split_delimiter": "",
        "split_index": 0,
        "field_key": "",
        "pattern": "",
        "group": 0,
    }
    normalized["split_delimiter"] = safe_text(extractor_payload.get("split_delimiter"))
    normalized["split_index"] = safe_int(extractor_payload.get("split_index"), 0, minimum=0, maximum=99)
    normalized["field_key"] = safe_text(extractor_payload.get("field_key"))
    normalized["pattern"] = safe_text(extractor_payload.get("pattern"))
    normalized["group"] = safe_int(extractor_payload.get("group"), 0, minimum=0, maximum=99)
    return normalized


def normalize_self_check_item(payload: Any) -> dict[str, Any]:
    source_payload = payload if isinstance(payload, dict) else {}
    retry_payload = source_payload.get("retry", {})
    if not isinstance(retry_payload, dict):
        retry_payload = {}
    rules_payload = source_payload.get("rules", [])
    if not isinstance(rules_payload, list):
        rules_payload = []
    legacy_command = safe_text(source_payload.get("command"))
    legacy_extractor = normalize_self_check_extractor(source_payload.get("extractor", {}))
    legacy_rules = [normalize_self_check_rule(item) for item in rules_payload]
    steps = self_check_item_steps(
        {
            **source_payload,
            "command": legacy_command,
            "extractor": legacy_extractor,
            "rules": legacy_rules,
        }
    )
    first_step = steps[0] if steps else {}
    command = safe_text(first_step.get("command")) or legacy_command
    name = safe_text(source_payload.get("name")) or "未命名检查项"
    return {
        "id": safe_text(source_payload.get("id")) or new_self_check_id("item"),
        "name": name,
        "description": safe_text(source_payload.get("description")),
        "enabled": bool(source_payload.get("enabled", True)),
        "command": command,
        "extractor": normalize_self_check_extractor(first_step.get("extractor", legacy_extractor)),
        "execution_count": safe_int(source_payload.get("execution_count", source_payload.get("run_count", 1)), 1, minimum=1, maximum=20),
        "step_interval_sec": int((steps[0] if steps else {}).get("step_interval_sec") or 0),
        "retry": {
            "max_attempts": safe_int(retry_payload.get("max_attempts", source_payload.get("max_attempts", 1)), 1, minimum=1, maximum=20),
            "interval_ms": safe_int(retry_payload.get("interval_ms", source_payload.get("retry_interval_ms", 0)), 0, minimum=0, maximum=60000),
            "timeout_ms": int(
                (steps[0] if steps else {}).get("timeout_ms")
                or _normalize_timeout_ms(retry_payload)
            ),
        },
        "rules": [normalize_self_check_rule(item) for item in first_step.get("rules", legacy_rules)],
        "steps": steps,
    }


def normalize_self_check_profile(payload: Any) -> dict[str, Any]:
    source_payload = payload if isinstance(payload, dict) else {}
    items_payload = source_payload.get("items", [])
    if not isinstance(items_payload, list):
        items_payload = []
    profile_id = safe_text(source_payload.get("id")) or new_self_check_id("profile")
    is_legacy_demo = profile_id == SELF_CHECK_LEGACY_DEMO_PROFILE_ID
    if is_legacy_demo:
        profile_id = SELF_CHECK_DEFAULT_PROFILE_ID
    profile_name = safe_text(source_payload.get("name")) or "未命名方案"
    if is_legacy_demo and profile_name == "自检示例方案":
        profile_name = "默认自检方案"
    description = safe_text(source_payload.get("description"))
    if is_legacy_demo and description == "先用几条能直接跑通的示例命令把流程跑起来，后面再替换成真实 ADB 指令。":
        description = "用于设备自检的默认方案。"
    profile = {
        "id": profile_id,
        "name": profile_name,
        "description": description,
        "items": [normalize_self_check_item(item) for item in items_payload],
    }
    if is_legacy_demo:
        migrate_demo_self_check_profile(profile)
    return profile


def migrate_demo_self_check_profile(profile: dict[str, Any]) -> None:
    """一次性 id 迁移时，修补已退役演示方案里的字段。"""
    demo_commands = {
        "self_check_ready": ("echo shell_ready=1", ""),
        "self_check_battery": ("echo battery=87", r"battery=(\d+)"),
        "self_check_temp": ("echo temp=42.6", r"temp=([\d.]+)"),
    }
    items = profile.get("items", [])
    if not isinstance(items, list):
        return
    for item in items:
        item_id = safe_text(item.get("id"))
        if item_id not in demo_commands:
            continue
        expected_command, expected_pattern = demo_commands[item_id]
        command = safe_text(item.get("command"))
        extractor = item.get("extractor", {}) if isinstance(item.get("extractor"), dict) else {}
        pattern = safe_text(extractor.get("pattern"))
        if command.startswith("Write-Output ") or command == expected_command:
            item["command"] = expected_command
        if expected_pattern and pattern in {r"temp=([\\d.]+)", "", expected_pattern}:
            item["extractor"]["pattern"] = expected_pattern


def normalize_self_check_payload(payload: Any) -> dict[str, Any]:
    source_payload = payload if isinstance(payload, dict) else {}
    profiles_payload = source_payload.get("profiles", [])
    if not isinstance(profiles_payload, list):
        profiles_payload = []
    profiles = [normalize_self_check_profile(item) for item in profiles_payload]
    if not profiles:
        return default_self_check_payload()
    active_profile_id = safe_text(source_payload.get("active_profile_id"))
    if active_profile_id not in {profile["id"] for profile in profiles}:
        active_profile_id = profiles[0]["id"]
    return {
        "active_profile_id": active_profile_id,
        "profiles": profiles,
    }
