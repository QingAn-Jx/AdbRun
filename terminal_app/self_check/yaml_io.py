"""自检自动化用例的 YAML 导入导出辅助。

这份文件要同时应付两种读者：QML 界面里存的是内部英文键和英文枚举值，
而人工维护的 YAML 允许写中文键（「名称」「判断」「期望值」…）。
所以导入时先 `_canonicalize_yaml_keys` 把中文键和中文运算符全部转回内部值，
再交给 `models` 里的 normalize 收口；导出时反过来 `_localize_yaml_*`
把键和枚举值翻成中文，并把空字段删掉，让导出的文件能直接手改再导回。

导入整体走宽松策略：字段缺省给默认值、单命令用例自动包成一个步骤、
只写 `expected` 时自动补一条「原始回包包含」规则。
真正会抛 `SelfCheckYamlError` 的只有结构性错误——顶层不是对象、
找不到用例列表、用例里没有任何可执行的 command。
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from terminal_app.self_check.models import (
    SELF_CHECK_DEFAULT_TIMEOUT_MS,
    SELF_CHECK_RULE_OPERATORS,
    SELF_CHECK_RULE_SOURCES,
    normalize_self_check_extractor,
    normalize_self_check_item,
    normalize_self_check_rule,
    safe_text,
)


# 导出文档的格式标识与版本号，写在 YAML 顶部，方便以后做格式升级时的判别。
YAML_FORMAT_NAME = "adbrun-self-check"
YAML_FORMAT_VERSION = 1
# 允许导入的后缀，app_controller 打开文件前会按它校验一次。
YAML_SUFFIXES = {".yaml", ".yml"}

# 中文键 / 同义写法 → 内部英文键。同一个字段允许多种写法，
# 例如「间隔秒」「间隔时间」「steps.interval_sec」都落到 step_interval_sec。
# 只做键名映射，不动值；值的翻译在 _canonical_operator / _canonical_source 等处。
_KEY_ALIASES = {
    "格式": "format",
    "版本": "version",
    "方案": "profile",
    "用例": "cases",
    "用例列表": "cases",
    "条目": "items",
    "名称": "name",
    "标题": "name",
    "说明": "description",
    "描述": "description",
    "启用": "enabled",
    "执行次数": "execution_count",
    "运行次数": "execution_count",
    "间隔秒": "step_interval_sec",
    "间隔时间": "step_interval_sec",
    "步骤间隔秒": "step_interval_sec",
    "step_interval_sec": "step_interval_sec",
    "interval_sec": "step_interval_sec",
    "重试": "retry",
    "最大次数": "max_attempts",
    "最大尝试次数": "max_attempts",
    "重试次数": "max_attempts",
    "间隔毫秒": "interval_ms",
    "重试间隔毫秒": "interval_ms",
    "超时毫秒": "timeout_ms",
    "步骤": "steps",
    "指令": "command",
    "命令": "command",
    "提取": "extractor",
    "取值": "extractor",
    "方式": "mode",
    "分隔符": "split_delimiter",
    "分隔序号": "split_index",
    "字段序号": "field_key",
    "字段": "field_key",
    "正则": "pattern",
    "正则表达式": "pattern",
    "提取正则": "pattern",
    "取值正则": "pattern",
    "分组": "group",
    "判断": "rules",
    "判定": "rules",
    "规则": "rules",
    "来源": "source",
    "判断来源": "source",
    "条件": "operator",
    "判断方式": "operator",
    "操作符": "operator",
    "标签": "label",
    "字段名": "field_key",
    "期望值": "expected",
    "期望": "expected",
    "期望上限": "expected2",
    "期望值2": "expected2",
}
# 导出方向的键名映射：内部键 → 推荐中文键。
# 这里没列出的键会按原样写进 YAML，所以新增字段要么补一行，要么接受英文键。
_CHINESE_KEYS = {
    "format": "格式",
    "version": "版本",
    "profile": "方案",
    "cases": "用例",
    "items": "条目",
    "name": "名称",
    "description": "说明",
    "enabled": "启用",
    "execution_count": "执行次数",
    "step_interval_sec": "间隔秒",
    "retry": "重试",
    "max_attempts": "最大次数",
    "interval_ms": "间隔毫秒",
    "timeout_ms": "超时毫秒",
    "steps": "步骤",
    "command": "指令",
    "extractor": "提取",
    "mode": "方式",
    "split_delimiter": "分隔符",
    "split_index": "分隔序号",
    "field_key": "字段",
    "pattern": "正则",
    "group": "分组",
    "rules": "判断",
    "source": "来源",
    "operator": "条件",
    "label": "标签",
    "expected": "期望值",
    "expected2": "期望上限",
}
# 判断条件的多种中文写法 → 内部运算符。导入时用。
# 注意 "整包按序" 这类有序比较的别名映射到 lines_equal_ordered，
# 但导出侧会把它降级成无序的 lines_equal（见 _clean_rule 的注释）。
_OPERATOR_ALIASES = {
    "等于": "=",
    "不等于": "!=",
    "包含": "contains",
    "不包含": "not_contains",
    "大于": ">",
    "大于等于": ">=",
    "小于": "<",
    "小于等于": "<=",
    "区间": "between",
    "正则匹配": "regex_match",
    "为空": "is_empty",
    "非空": "not_empty",
    "整包判断": "lines_equal",
    "整包按序": "lines_equal_ordered",
    "清单等于": "lines_equal",
    "整包按顺序": "lines_equal_ordered",
}
# 导出时写到 YAML 里的运算符显示名，要能对上 _OPERATOR_ALIASES 才可回读。
_OPERATOR_LABELS = {
    "contains": "包含",
    "not_contains": "不包含",
    "=": "等于",
    "!=": "不等于",
    "lines_equal": "整包判断",
    "lines_equal_ordered": "整包按序",
    ">": "大于",
    ">=": "大于等于",
    "<": "小于",
    "<=": "小于等于",
    "between": "区间",
    "regex_match": "正则匹配",
    "is_empty": "为空",
    "not_empty": "非空",
}
# 规则取值来源的中文写法 → 内部值。value=用步骤提取结果，output=用原始回包，
# split_field / regex_group=在规则里再提取一次。
_SOURCE_ALIASES = {
    "提取结果": "value",
    "旧提取结果": "value",
    "原始回包": "output",
    "分隔字段": "split_field",
    "正则分组": "regex_group",
    "正则提取": "regex_group",
}
# 导出用的来源显示名，和 _SOURCE_ALIASES 互为反向。
_SOURCE_LABELS = {
    "value": "提取结果",
    "output": "原始回包",
    "split_field": "分隔字段",
    "regex_group": "正则提取",
}
# 提取方式的中文写法 → 内部值。注意「原始回包」同时是 mode 和 source 的说法，
# 这里只影响 extractor.mode，规则来源走 _SOURCE_ALIASES。
_MODE_ALIASES = {
    "直接": "direct",
    "直接使用": "direct",
    "不提取": "direct",
    "原始回包": "direct",
    "分隔": "split",
    "分隔提取": "split",
    "正则": "regex",
    "正则提取": "regex",
}
# 导出用的提取方式显示名。
_MODE_LABELS = {
    "direct": "直接",
    "split": "分隔提取",
    "regex": "正则提取",
}


class SelfCheckYamlError(ValueError):
    """YAML 自检文档无法导入时抛出。"""


def _require_yaml_module() -> Any:
    """延迟导入 PyYAML。

    只有真正读写 YAML 时才需要它，所以不在模块顶部 import：
    没装 PyYAML 的用户照样能用自检的其它功能，点了导入才看到明确提示。
    """
    try:
        import yaml
    except ImportError as exc:
        raise ImportError("缺少 PyYAML 依赖，请先安装 PyYAML 后再导入 YAML。") from exc
    return yaml


def _canonical_key(value: Any) -> str:
    """把任意键名转成内部键；不认识的键原样返回（允许用户塞自定义字段）。"""
    text = safe_text(value)
    return _KEY_ALIASES.get(text, text)


def _canonicalize_yaml_keys(payload: Any) -> Any:
    """递归把整棵树里的键换成内部英文键，顺带处理同义键冲突。

    冲突规则：先到的非空值优先。用户常把「名称」和 name 都写上，
    或者模板里既留了空 `description` 又写了「说明」；
    这里让先出现的有效值赢，后面的空壳不会把有效值冲掉。
    """
    if isinstance(payload, dict):
        normalized: dict[str, Any] = {}
        for key, value in payload.items():
            canonical_key = _canonical_key(key)
            if canonical_key in normalized and normalized[canonical_key] not in (None, "", [], {}):
                continue
            normalized[canonical_key] = _canonicalize_yaml_keys(value)
        return normalized
    if isinstance(payload, list):
        return [_canonicalize_yaml_keys(value) for value in payload]
    return payload


def _localize_yaml_values(payload: Any, *, field: str = "") -> Any:
    """把枚举值翻成中文：只认 operator / source / mode 三个字段。

    其余字段的值是命令、正则、期望值这类原文，翻译会坏事，所以原样返回。
    `field` 沿途往下传，这样列表里的元素也能知道自己处在哪个字段下。
    """
    if isinstance(payload, dict):
        return {
            key: _localize_yaml_values(value, field=str(key))
            for key, value in payload.items()
        }
    if isinstance(payload, list):
        return [_localize_yaml_values(value, field=field) for value in payload]
    if field == "operator":
        return _OPERATOR_LABELS.get(safe_text(payload), payload)
    if field == "source":
        return _SOURCE_LABELS.get(safe_text(payload), payload)
    if field == "mode":
        return _MODE_LABELS.get(safe_text(payload), payload)
    return payload


def _localize_yaml_keys(payload: Any) -> Any:
    """递归把内部键换成中文键，供导出使用（与 _canonicalize_yaml_keys 反向）。"""
    if isinstance(payload, dict):
        return {
            _CHINESE_KEYS.get(str(key), str(key)): _localize_yaml_keys(value)
            for key, value in payload.items()
        }
    if isinstance(payload, list):
        return [_localize_yaml_keys(value) for value in payload]
    return payload


def _localize_yaml_document(payload: Any) -> Any:
    """导出前的统一翻译入口：先翻枚举值，再翻键名。"""
    return _localize_yaml_keys(_localize_yaml_values(payload))


def _canonical_operator(value: Any) -> str:
    """运算符归一：中文别名表 → 显示名反查 → 原样返回。

    第二步兜住 models 里 SELF_CHECK_RULE_OPERATORS 的显示名，
    这样两处文案改了也不会漏；都对不上就原样交给 normalize 去校验。
    """
    text = safe_text(value)
    display_map = {label: operator for operator, label in SELF_CHECK_RULE_OPERATORS}
    return _OPERATOR_ALIASES.get(text) or display_map.get(text) or text


def _canonical_source(value: Any) -> str:
    """取值来源归一，逻辑同 _canonical_operator。"""
    text = safe_text(value)
    display_map = {label: source for source, label in SELF_CHECK_RULE_SOURCES}
    return _SOURCE_ALIASES.get(text) or display_map.get(text) or text


def _canonical_mode(value: Any) -> str:
    """提取方式归一；只有 _MODE_ALIASES 这一张表，对不上就原样返回。"""
    text = safe_text(value)
    return _MODE_ALIASES.get(text) or text


def _copy_mapping(payload: Any) -> dict[str, Any]:
    """深拷贝一份 dict 并顺手做键归一。

    后面 normalize 会直接往字典里写默认值，必须拷贝，
    否则会把 QML 传过来的原始结构（或调用方缓存的用例）改脏。
    非 dict 一律降级成空字典，让调用方统一走「缺字段」分支。
    """
    return _canonicalize_yaml_keys(deepcopy(payload)) if isinstance(payload, dict) else {}


def _copy_list(payload: Any) -> list[Any]:
    """深拷贝列表；不是列表时返回空列表，避免 None 到处判空。"""
    return deepcopy(payload) if isinstance(payload, list) else []


def _normalize_rule_payload(payload: Any) -> dict[str, Any]:
    """规范化单条规则：兼容旧键 expected_value，再交给 models 补默认值。"""
    rule = _copy_mapping(payload)
    if "expected_value" in rule and "expected" not in rule:
        rule["expected"] = rule.get("expected_value")
    if "operator" in rule:
        rule["operator"] = _canonical_operator(rule.get("operator"))
    if "source" in rule:
        rule["source"] = _canonical_source(rule.get("source"))
    return normalize_self_check_rule(rule)


def _rules_from_simple_expected(expected: Any) -> list[dict[str, Any]]:
    """把「只写了期望值」的旧式写法变成一条规则。

    YAML 里常见的简写是步骤只写 `expected: xxx`，
    等价于「原始回包包含 xxx」；期望为空则不生成规则（等于不判定）。
    """
    text = safe_text(expected)
    if not text:
        return []
    return [
        normalize_self_check_rule(
            {
                "source": "output",
                "operator": "contains",
                "expected": text,
            }
        )
    ]


def _normalize_step_payload(payload: Any, *, fallback_index: int) -> dict[str, Any]:
    """规范化单个步骤：补名称、把 expected 简写转成规则、修正常 extractor。

    规则来源只有两种：写全的 `rules` 列表，或者简写的 `expected`，
    两者都没有等同于该步骤不做判定（执行只看回包，不看结果）。
    """
    step = _copy_mapping(payload)
    if "title" in step and "name" not in step:
        step["name"] = step.get("title")
    if "expected_value" in step and "expected" not in step:
        step["expected"] = step.get("expected_value")
    rules = step.get("rules")
    if isinstance(rules, list):
        step["rules"] = [_normalize_rule_payload(rule) for rule in rules if isinstance(rule, dict)]
    else:
        step["rules"] = _rules_from_simple_expected(step.get("expected"))
    if "extractor" not in step or not isinstance(step.get("extractor"), dict):
        step["extractor"] = {"mode": "direct"}
    if isinstance(step.get("extractor"), dict) and "mode" in step["extractor"]:
        step["extractor"]["mode"] = _canonical_mode(step["extractor"].get("mode"))
    step["extractor"] = normalize_self_check_extractor(step.get("extractor"))
    if not safe_text(step.get("name")):
        step["name"] = f"步骤 {fallback_index + 1}"
    return step


def normalize_yaml_case(payload: Any, *, fallback_index: int = 0) -> dict[str, Any]:
    """把一条 YAML 用例规范成自检项的数据结构。

    两种写法都支持：`steps` 列表（多步骤），或直接在用例上写 `command`
    （单命令快写，自动包成一个步骤）。没有 command 的步骤会被丢掉，
    全部丢完就报错——空用例拖进列表只会让执行结果一片空白。
    最后把首步的 command / extractor / rules 回填到 item 上，
    兼容那些只读顶层字段的老代码路径。
    """
    item = _copy_mapping(payload)
    if not item:
        raise SelfCheckYamlError(f"第 {fallback_index + 1} 条用例不是有效对象。")
    if "title" in item and "name" not in item:
        item["name"] = item.get("title")
    if "run_count" in item and "execution_count" not in item:
        item["execution_count"] = item.get("run_count")
    if "expected_value" in item and "expected" not in item:
        item["expected"] = item.get("expected_value")

    steps_payload = item.get("steps")
    if isinstance(steps_payload, list) and steps_payload:
        item["steps"] = [
            _normalize_step_payload(step, fallback_index=index)
            for index, step in enumerate(steps_payload)
            if isinstance(step, dict)
        ]
    elif safe_text(item.get("command")):
        item["steps"] = [
            _normalize_step_payload(
                {
                    "name": item.get("name") or f"步骤 {fallback_index + 1}",
                    "description": item.get("description"),
                    "command": item.get("command"),
                    "extractor": item.get("extractor", {"mode": "direct"}),
                    "rules": item.get("rules"),
                    "expected": item.get("expected"),
                },
                fallback_index=0,
            )
        ]
    else:
        item["steps"] = []

    executable_steps = [step for step in item["steps"] if safe_text(step.get("command"))]
    if not executable_steps:
        label = safe_text(item.get("name")) or f"第 {fallback_index + 1} 条用例"
        raise SelfCheckYamlError(f"「{label}」没有可执行的 command。")
    item["steps"] = executable_steps
    item["command"] = safe_text(executable_steps[0].get("command"))
    item["extractor"] = normalize_self_check_extractor(executable_steps[0].get("extractor", {}))
    item["rules"] = [
        _normalize_rule_payload(rule)
        for rule in executable_steps[0].get("rules", [])
        if isinstance(rule, dict)
    ]
    if not safe_text(item.get("name")):
        item["name"] = f"用例 {fallback_index + 1}"
    return normalize_self_check_item(item)


def _extract_cases(document: Any) -> list[Any]:
    """从 YAML 顶层结构里找出用例列表。

    兼容三种布局：整份就是列表、`cases`、`items`，以及导出格式里的
    `profile.items`。都找不到才报错，错误信息里点明可以写哪个键。
    """
    if isinstance(document, list):
        return document
    if not isinstance(document, dict):
        raise SelfCheckYamlError("YAML 顶层需要是对象，或直接是一组用例列表。")
    cases = document.get("cases")
    if isinstance(cases, list):
        return cases
    items = document.get("items")
    if isinstance(items, list):
        return items
    profile = document.get("profile")
    if isinstance(profile, dict) and isinstance(profile.get("items"), list):
        return profile["items"]
    raise SelfCheckYamlError("YAML 中没有找到 cases / items 用例列表。")


def load_self_check_yaml(path: str | Path) -> list[dict[str, Any]]:
    """从 adbRun 的 YAML 文档加载自检项。

    PyYAML 的语法错误会带 problem_mark，这里转成「第几行第几列」，
    免得用户只看到一段 python 对象没法定位。读文件失败和空用例也各给一句中文。
    """
    yaml = _require_yaml_module()
    yaml_path = Path(path)
    try:
        document = _canonicalize_yaml_keys(yaml.safe_load(yaml_path.read_text(encoding="utf-8")))
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        if mark is not None:
            raise SelfCheckYamlError(f"YAML 格式错误：第 {mark.line + 1} 行，第 {mark.column + 1} 列。") from exc
        raise SelfCheckYamlError(f"YAML 格式错误：{exc}") from exc
    except OSError as exc:
        raise SelfCheckYamlError(f"读取 YAML 失败：{exc}") from exc

    cases = _extract_cases(document)
    items = [normalize_yaml_case(case, fallback_index=index) for index, case in enumerate(cases)]
    if not items:
        raise SelfCheckYamlError("YAML 里没有可导入的有效用例。")
    return items


def _clean_extractor(payload: Any) -> dict[str, Any]:
    """导出用的提取配置：只保留当前 mode 真正用到的字段。

    direct 模式不带任何多余键，split 只留分隔符/序号/字段，regex 只留正则和分组。
    这样导出的 YAML 不会出现一堆对当前模式无意义的空配置。
    """
    extractor = normalize_self_check_extractor(payload)
    mode = safe_text(extractor.get("mode")) or "direct"
    cleaned: dict[str, Any] = {"mode": mode}
    if mode == "split":
        delimiter = safe_text(extractor.get("split_delimiter"))
        field_key = safe_text(extractor.get("field_key"))
        if delimiter:
            cleaned["split_delimiter"] = delimiter
        cleaned["split_index"] = int(extractor.get("split_index") or 0)
        if field_key:
            cleaned["field_key"] = field_key
    elif mode == "regex":
        cleaned["pattern"] = safe_text(extractor.get("pattern"))
        cleaned["group"] = int(extractor.get("group") or 0)
    return cleaned


def _clean_rule(payload: Any) -> dict[str, Any]:
    """导出用的一条规则：去掉空字段，保持固定顺序方便人工阅读。

    两个要注意的取舍：
    - `lines_equal_ordered` 写成 `lines_equal`。有序比较只存在于运行时，
      回写 YAML 后再导入会变成无序比较（这是现有导出行为）。
    - `is_empty` / `not_empty` 不写 expected，写法上就表明它不需要期望值。
    """
    rule = normalize_self_check_rule(payload)
    operator = safe_text(rule.get("operator"))
    if operator == "lines_equal_ordered":
        operator = "lines_equal"
    cleaned: dict[str, Any] = {
        "source": safe_text(rule.get("source")) or "output",
        "operator": operator or "contains",
    }
    label = safe_text(rule.get("label"))
    field_key = safe_text(rule.get("field_key"))
    split_delimiter = safe_text(rule.get("split_delimiter"))
    pattern = safe_text(rule.get("pattern"))
    expected = safe_text(rule.get("expected"))
    expected2 = safe_text(rule.get("expected2"))
    if label:
        cleaned["label"] = label
    if split_delimiter:
        cleaned["split_delimiter"] = split_delimiter
    if pattern:
        cleaned["pattern"] = pattern
    if field_key:
        cleaned["field_key"] = field_key
    if expected or cleaned["operator"] not in {"is_empty", "not_empty"}:
        cleaned["expected"] = expected
    if expected2:
        cleaned["expected2"] = expected2
    return cleaned


def _clean_step(payload: Any, *, fallback_index: int) -> dict[str, Any]:
    """导出用的一个步骤：名称/命令/间隔/超时/提取固定在前，描述和规则放后面。"""
    step = _copy_mapping(payload)
    cleaned: dict[str, Any] = {
        "name": safe_text(step.get("name")) or f"步骤 {fallback_index + 1}",
        "command": safe_text(step.get("command")),
        "step_interval_sec": int(step.get("step_interval_sec") or 0),
        "timeout_ms": int(step.get("timeout_ms") or SELF_CHECK_DEFAULT_TIMEOUT_MS),
        "extractor": _clean_extractor(step.get("extractor", {})),
    }
    description = safe_text(step.get("description"))
    rules = step.get("rules", [])
    if description:
        cleaned["description"] = description
    if isinstance(rules, list) and rules:
        cleaned["rules"] = [_clean_rule(rule) for rule in rules if isinstance(rule, dict)]
    else:
        cleaned["rules"] = []
    return cleaned


def _clean_item(payload: Any, *, fallback_index: int) -> dict[str, Any]:
    """导出用的一条用例：重试参数摊平成三键，空描述整条不写。

    步骤在这里再过滤一次：导出时只保留有 command 的步骤，
    免得手改过的用例带着空步骤存进文件。
    """
    item = normalize_self_check_item(payload)
    cleaned: dict[str, Any] = {
        "name": safe_text(item.get("name")) or f"用例 {fallback_index + 1}",
        "description": safe_text(item.get("description")),
        "enabled": bool(item.get("enabled", True)),
        "execution_count": int(item.get("execution_count") or 1),
        "step_interval_sec": int(item.get("step_interval_sec") or 0),
        "retry": {
            "max_attempts": int((item.get("retry") or {}).get("max_attempts") or 1),
            "interval_ms": int((item.get("retry") or {}).get("interval_ms") or 0),
            "timeout_ms": int((item.get("retry") or {}).get("timeout_ms") or SELF_CHECK_DEFAULT_TIMEOUT_MS),
        },
        "steps": [
            _clean_step(step, fallback_index=index)
            for index, step in enumerate(item.get("steps", []))
            if isinstance(step, dict) and safe_text(step.get("command"))
        ],
    }
    if not cleaned["description"]:
        cleaned.pop("description")
    return cleaned


def sample_self_check_yaml_document() -> dict[str, Any]:
    """返回一份可手改的 YAML 模板，包含多步骤、多规则用例。

    当用户点导出但当前没有用例时，导出这份模板当示例。
    """
    return {
        "format": YAML_FORMAT_NAME,
        "version": YAML_FORMAT_VERSION,
        "profile": {
            "name": "自动化方案",
            "description": "自检方案示例，可按需修改命令与判定规则。",
        },
        "cases": [
            {
                "name": "检查设备型号",
                "description": "执行命令并判断输出中是否包含期望内容。",
                "enabled": True,
                "execution_count": 1,
                "step_interval_sec": 0,
                "retry": {"max_attempts": 1, "interval_ms": 0, "timeout_ms": 10000},
                "steps": [
                    {
                        "name": "读取型号",
                        "command": "adb shell getprop ro.product.model",
                        "extractor": {"mode": "direct"},
                        "rules": [
                            {
                                "source": "regex_group",
                                "pattern": r"([A-Za-z0-9_]+)",
                                "field_key": "1",
                                "operator": "not_empty",
                                "label": "型号不能为空",
                            }
                        ],
                    }
                ],
            },
            {
                "name": "检查电池状态",
                "description": "一条规则提取一个值再判断。",
                "enabled": True,
                "execution_count": 1,
                "step_interval_sec": 0,
                "retry": {"max_attempts": 1, "interval_ms": 0, "timeout_ms": 10000},
                "steps": [
                    {
                        "name": "读取电池信息",
                        "command": "adb shell dumpsys battery",
                        "extractor": {"mode": "direct"},
                        "rules": [
                            {
                                "source": "regex_group",
                                "pattern": r"level:\s*(\d+)",
                                "field_key": "1",
                                "operator": ">=",
                                "label": "电量不低于 30",
                                "expected": "30",
                            }
                        ],
                    }
                ],
            },
            {
                "name": "多步骤示例",
                "description": "每个步骤都有自己的判定条件，报告里会按步骤展示。",
                "enabled": True,
                "execution_count": 1,
                "retry": {"max_attempts": 1, "interval_ms": 0, "timeout_ms": 10000},
                "steps": [
                    {
                        "name": "确认 shell 可用",
                        "command": "adb shell echo shell_ready=1",
                        "step_interval_sec": 1,
                        "timeout_ms": 8000,
                        "extractor": {"mode": "direct"},
                        "rules": [
                            {"source": "output", "operator": "contains", "expected": "shell_ready=1"}
                        ],
                    },
                    {
                        "name": "读取屏幕分辨率",
                        "command": "adb shell wm size",
                        "step_interval_sec": 0,
                        "timeout_ms": 15000,
                        "extractor": {"mode": "direct"},
                        "rules": [
                            {"source": "output", "operator": "contains", "expected": "Physical size"}
                        ],
                    },
                ],
            },
            {
                "name": "跨步骤对比示例",
                "description": "后面的步骤可以把期望值写成 ${步骤1.条件1} 或 ${步骤1.原始回包}。",
                "enabled": True,
                "execution_count": 1,
                "step_interval_sec": 0,
                "retry": {"max_attempts": 1, "interval_ms": 0, "timeout_ms": 10000},
                "steps": [
                    {
                        "name": "第一次读取版本",
                        "command": "adb shell getprop ro.build.version.release",
                        "extractor": {"mode": "direct"},
                        "rules": [
                            {
                                "source": "regex_group",
                                "pattern": r"([0-9.]+)",
                                "field_key": "1",
                                "operator": "not_empty",
                            }
                        ],
                    },
                    {
                        "name": "第二次读取版本",
                        "command": "adb shell getprop ro.build.version.release",
                        "extractor": {"mode": "direct"},
                        "rules": [
                            {
                                "source": "regex_group",
                                "pattern": r"([0-9.]+)",
                                "field_key": "1",
                                "operator": "=",
                                "label": "第二次版本值要等于第一次",
                                "expected": "${步骤1.条件1}",
                            }
                        ],
                    },
                ],
            },
        ],
    }


class _LiteralStr(str):
    """标记「这段字符串有多行，请用 | 块输出」的字符串子类。"""


def _literal_str_representer(dumper: Any, data: _LiteralStr) -> Any:
    """PyYAML 的自定义输出：多行文本写成 `|` 块，保住换行、方便手改。"""
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")


def _mark_multiline_strings(payload: Any) -> Any:
    """递归把含换行的字符串包成 _LiteralStr（就地替换，不改内容）。"""
    if isinstance(payload, dict):
        return {key: _mark_multiline_strings(value) for key, value in payload.items()}
    if isinstance(payload, list):
        return [_mark_multiline_strings(value) for value in payload]
    if isinstance(payload, str) and "\n" in payload:
        return _LiteralStr(payload)
    return payload


def dump_self_check_yaml(profile: dict[str, Any] | None) -> str:
    """把当前自检配置序列化成可手改的 YAML 文档。

    几个刻意的选择：
    - `increase_indent` 覆写：PyYAML 默认把列表写在键的同一列（indentless），
      缩进 2 空格后 `- ` 才看得出层级，长用例更好读。
    - 键和枚举值都翻成中文，多行期望值用 `|` 块。
    - 当前方案没有用例时导出模板，而不是甩一个空文件给用户。
    """
    yaml = _require_yaml_module()

    class Dumper(yaml.SafeDumper):
        """只为改缩进策略而派生的 Dumper，其余行为与 SafeDumper 一致。"""

        def increase_indent(self, flow: bool = False, indentless: bool = False) -> Any:
            """强制 indentless=False，让列表项相对父键缩进。

            PyYAML 默认 indentless 会把 `- ` 顶到和父键同一列，
            嵌套的用例 / 步骤层级就看不出来了；这里无视调用方传的 indentless。
            """
            return super().increase_indent(flow, False)

    Dumper.add_representer(_LiteralStr, _literal_str_representer)

    if profile and isinstance(profile, dict) and isinstance(profile.get("items"), list) and profile.get("items"):
        document = {
            "format": YAML_FORMAT_NAME,
            "version": YAML_FORMAT_VERSION,
            "profile": {
                "name": safe_text(profile.get("name")) or "自动化方案",
                "description": safe_text(profile.get("description")),
            },
            "cases": [
                _clean_item(item, fallback_index=index)
                for index, item in enumerate(profile.get("items", []))
                if isinstance(item, dict)
            ],
        }
        if not document["profile"]["description"]:
            document["profile"].pop("description")
    else:
        document = sample_self_check_yaml_document()

    return yaml.dump(
        _mark_multiline_strings(_localize_yaml_document(document)),
        Dumper=Dumper,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=120,
    )
