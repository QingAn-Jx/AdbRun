"""给 QML 壳用的独立快捷指令加载/保存/解析（阶段 2）。

复用 terminal_app 的配置助手，不依赖任何窗口控件。
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from difflib import SequenceMatcher
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from terminal_app.config.app_config import load_app_section, save_app_section, write_json_payload
from terminal_app.config.app_config import app_config_path
from terminal_app.quick_commands.constants import (
    BUILTIN_PARAMETER_NAMES,
    HISTORY_COMMAND_MAX_ITEMS,
    PARAM_PLACEHOLDER_RE,
)
from terminal_app.quick_commands.defaults import (
    DEFAULT_QUICK_COMMANDS,
    DEFAULT_QUICK_COMMAND_GROUPS,
    QUICK_COMMAND_DEFAULTS_VERSION,
)


def _safe_non_negative_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value if value not in (None, "") else default))
    except (TypeError, ValueError, OverflowError):
        return max(0, int(default))


def _normalize_loop_intervals(value: Any) -> list[int] | None:
    if not isinstance(value, list) or not value:
        return None
    return [_safe_non_negative_int(item, 0) for item in value]


def _new_id() -> str:
    return uuid4().hex


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _sanitize_text(value: Any, *, strip_trailing_placeholders: bool = False) -> str:
    text = str(value or "").strip()
    normalized = text.replace("？", "?")
    if normalized and set(normalized) == {"?"}:
        return ""
    if strip_trailing_placeholders and normalized.endswith("???"):
        candidate = normalized.rstrip("?").rstrip()
        if candidate:
            return candidate
    return text


def _normalize_parameter_definition(parameter: Any) -> dict[str, Any] | None:
    if isinstance(parameter, str):
        name = parameter.strip()
        return {"name": name} if name else None
    if not isinstance(parameter, dict):
        return None
    normalized = dict(parameter)
    name = str(normalized.get("name") or normalized.get("key") or "").strip()
    if not name:
        return None
    label = str(normalized.get("label") or normalized.get("title") or "").strip()
    placeholder = str(
        normalized.get("placeholder") or normalized.get("hint") or normalized.get("prompt") or ""
    ).strip()
    kind = str(normalized.get("kind") or normalized.get("type") or "").strip().lower()
    default_value = normalized.get("default", "")
    normalized["name"] = name
    normalized["required"] = bool(normalized.get("required", True))
    if label:
        normalized["label"] = label
    else:
        normalized.pop("label", None)
    if placeholder:
        normalized["placeholder"] = placeholder
    else:
        normalized.pop("placeholder", None)
    if kind:
        normalized["kind"] = kind
    else:
        normalized.pop("kind", None)
    normalized["default"] = "" if default_value is None else str(default_value)
    return normalized


def _normalize_parameters(raw_parameters: Any) -> list[dict[str, Any]]:
    if isinstance(raw_parameters, dict):
        entries = []
        for name, value in raw_parameters.items():
            if isinstance(value, dict):
                entries.append({"name": name, **value})
            elif value is None:
                entries.append({"name": name})
            else:
                entries.append({"name": name, "default": value})
    elif isinstance(raw_parameters, list):
        entries = list(raw_parameters)
    elif isinstance(raw_parameters, str):
        entries = [raw_parameters]
    else:
        return []
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in entries:
        definition = _normalize_parameter_definition(entry)
        if definition is None:
            continue
        name = str(definition.get("name", "")).strip()
        if not name or name in seen:
            continue
        seen.add(name)
        normalized.append(definition)
    return normalized


def parse_parameter_placeholder(raw_placeholder: str) -> dict[str, Any] | None:
    parts = [segment.strip() for segment in str(raw_placeholder or "").split("|")]
    name = parts[0] if parts else ""
    if not name:
        return None
    transform = ""
    if "#" in name:
        name, transform = [segment.strip() for segment in name.split("#", 1)]
        if not name:
            return None
    label = parts[1] if len(parts) > 1 else ""
    default_value = "|".join(parts[2:]).strip() if len(parts) > 2 else ""
    definition: dict[str, Any] = {"name": name, "required": True}
    if transform:
        definition["transform"] = transform
    if label:
        definition["label"] = label
        definition["placeholder"] = label
    if default_value:
        definition["default"] = default_value
    return definition


def parameter_definitions_from_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    command_text = str(payload.get("command", "")).replace("\r\n", "\n")
    explicit = {
        str(definition.get("name", "")).strip(): definition
        for definition in _normalize_parameters(payload.get("parameters", []))
        if str(definition.get("name", "")).strip()
    }
    definitions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in PARAM_PLACEHOLDER_RE.finditer(command_text):
        parsed = parse_parameter_placeholder(match.group(1))
        if parsed is None:
            continue
        name = str(parsed.get("name", "")).strip()
        if not name or name in seen:
            continue
        if name.casefold() in BUILTIN_PARAMETER_NAMES:
            continue
        merged = dict(explicit.get(name, {}))
        merged["name"] = name
        if not str(merged.get("label", "")).strip() and str(parsed.get("label", "")).strip():
            merged["label"] = parsed["label"]
        if not str(merged.get("placeholder", "")).strip() and str(parsed.get("placeholder", "")).strip():
            merged["placeholder"] = parsed["placeholder"]
        if not str(merged.get("default", "")).strip() and str(parsed.get("default", "")).strip():
            merged["default"] = parsed["default"]
        if "required" not in merged:
            merged["required"] = True
        definitions.append(merged)
        seen.add(name)
    return definitions


def apply_parameter_transform(value: object, transform: object = "") -> str:
    text = str(value or "")
    normalized = str(transform or "").strip().lower()
    if normalized in {"", "raw"}:
        return text
    if normalized in {"basename", "filename", "file_name"}:
        return text.replace("\\", "/").rstrip("/").split("/")[-1]
    return text


def command_payload_lines(command: str) -> list[str]:
    """指令库载荷的非空行（多于一行即为复合指令）。"""
    text = str(command or "").replace("\r\n", "\n")
    return [line.strip() for line in text.split("\n") if line.strip()]


def remap_step_descriptions(old_command: str, descriptions: Any, new_command: str) -> list[str]:
    """描述跟着被移动的行走；等长替换时保留描述。"""
    old_lines = command_payload_lines(old_command)
    new_lines = command_payload_lines(new_command)
    values = descriptions if isinstance(descriptions, list) else []
    values = [str(values[i] or "").strip() if i < len(values) else "" for i in range(len(old_lines))]
    available: dict[str, deque[int]] = defaultdict(deque)
    for index, line in enumerate(old_lines):
        available[line].append(index)
    result = [""] * len(new_lines)
    matched_old: set[int] = set()
    matched_new: set[int] = set()
    for index, line in enumerate(new_lines):
        if available[line]:
            original = available[line].popleft()
            result[index] = values[original]
            matched_old.add(original)
            matched_new.add(index)
    for tag, a, b, c, d in SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes():
        if tag == "replace" and b - a == d - c:
            for original, index in zip(range(a, b), range(c, d)):
                if original not in matched_old and index not in matched_new:
                    result[index] = values[original]
    return result


def _prefix_match_line(lines: list[str], folded: str) -> str:
    for line in lines:
        if line.casefold().startswith(folded):
            return line
    return ""


def _collect_prefix_hits(
    items: list[dict[str, Any]] | None,
    usage_map: dict[str, dict[str, Any]],
    folded: str,
    needle: str,
    *,
    include_composite: bool,
    from_history: bool,
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        command = str(item.get("command", "")).replace("\r\n", "\n")
        lines = command_payload_lines(command)
        if not lines:
            continue
        composite = len(lines) > 1
        if composite and not include_composite:
            continue
        matched = _prefix_match_line(lines, folded)
        if not matched:
            continue
        command_id = str(item.get("id") or "").strip()
        if from_history:
            count = _safe_non_negative_int(item.get("use_count", 0))
            last_used_at = str(item.get("last_used_at", "") or "").strip()
        else:
            entry = usage_map.get(command_id, {}) if command_id else {}
            if not isinstance(entry, dict):
                entry = {}
            count = _safe_non_negative_int(entry.get("count", 0))
            last_used_at = str(entry.get("last_used_at", "") or "").strip()
        hits.append(
            {
                "id": command_id,
                "label": str(item.get("label") or "").strip(),
                "command": matched,
                "group": str(item.get("group") or "").strip(),
                "parameterized": bool(parameter_definitions_from_payload(item)),
                "composite": composite,
                "lineCount": len(lines),
                "fromHistory": from_history,
                "count": count,
                "last_used_at": last_used_at,
                "_payload": command.strip(),
                "_exact": matched.casefold() == folded,
                "_remaining": max(0, len(matched) - len(needle)),
                "_from_history": 1 if from_history else 0,
            }
        )
    return hits


def match_commands_by_prefix(
    commands: list[dict[str, Any]],
    usage: dict[str, dict[str, Any]] | None,
    prefix: str,
    *,
    limit: int = 12,
    include_composite: bool = False,
    history_commands: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """按前缀匹配指令库 + 历史，供 Tab 补全。

    默认只匹配单行指令的首行前缀。复合（多行）载荷会被跳过，
    除非打开 ``include_composite``；打开后任意一行都可匹配。
    载荷相同时指令库命中优先于历史。排序：精确命中、剩余长度，
    然后是最近使用 / 使用次数。
    """
    needle = str(prefix or "")
    if not needle.strip():
        return []
    folded = needle.casefold()
    usage_map = usage if isinstance(usage, dict) else {}
    library_hits = _collect_prefix_hits(
        commands,
        usage_map,
        folded,
        needle,
        include_composite=include_composite,
        from_history=False,
    )
    seen_payloads = {
        str(row.get("_payload") or "").casefold()
        for row in library_hits
        if str(row.get("_payload") or "").strip()
    }
    history_hits: list[dict[str, Any]] = []
    for row in _collect_prefix_hits(
        history_commands,
        {},
        folded,
        needle,
        include_composite=include_composite,
        from_history=True,
    ):
        payload_key = str(row.get("_payload") or "").casefold()
        if payload_key and payload_key in seen_payloads:
            continue
        if payload_key:
            seen_payloads.add(payload_key)
        history_hits.append(row)
    hits = library_hits + history_hits
    # 稳定排序：平局时指令库优先 → 最近使用 → 次数 → 紧密度 → 精确。
    hits.sort(key=lambda row: int(row.get("_from_history") or 0))
    hits.sort(key=lambda row: str(row.get("last_used_at") or ""), reverse=True)
    hits.sort(key=lambda row: -int(row.get("count") or 0))
    hits.sort(key=lambda row: int(row.get("_remaining") or 0))
    hits.sort(key=lambda row: 0 if row.get("_exact") else 1)
    cap = max(1, int(limit or 12))
    out: list[dict[str, Any]] = []
    for row in hits[:cap]:
        out.append(
            {
                "id": row["id"],
                "label": row["label"],
                "command": row["command"],
                "group": row["group"],
                "parameterized": bool(row["parameterized"]),
                "composite": bool(row["composite"]),
                "lineCount": int(row["lineCount"] or 1),
                "fromHistory": bool(row["fromHistory"]),
            }
        )
    return out


def normalize_quick_command(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    command_id = str(item.get("id") or "").strip() or _new_id()
    label = _sanitize_text(item.get("label", ""), strip_trailing_placeholders=True)
    description = _sanitize_text(item.get("description", ""))
    command = str(item.get("command", "")).replace("\r\n", "\n")
    group = str(item.get("group", "")).strip()
    interval_ms = _safe_non_negative_int(item.get("interval_ms", 0))
    parameters = _normalize_parameters(item.get("parameters", []))
    loop_intervals = _normalize_loop_intervals(item.get("loop_intervals"))
    if not label or not command.strip():
        return None
    normalized: dict[str, Any] = {
        "id": command_id,
        "label": label,
        "description": description,
        "command": command,
        "group": group,
        "interval_ms": interval_ms,
    }
    if parameters:
        normalized["parameters"] = parameters
    if loop_intervals:
        normalized["loop_intervals"] = loop_intervals
    step_descriptions = remap_step_descriptions(command, item.get("step_descriptions"), command)
    if any(step_descriptions):
        normalized["step_descriptions"] = step_descriptions
    return normalized


def normalize_group_names(raw_groups: list[str], commands: list[dict[str, Any]]) -> list[str]:
    groups: list[str] = []
    seen: set[str] = set()
    for raw_name in raw_groups or []:
        name = str(raw_name).strip()
        if not name or name in seen:
            continue
        seen.add(name)
        groups.append(name)
    for command in commands:
        name = str(command.get("group", "")).strip()
        if not name or name in seen:
            continue
        seen.add(name)
        groups.append(name)
    return groups


def normalize_favorite_ids(raw_ids: Any, commands: list[dict[str, Any]]) -> list[str]:
    available = {str(item.get("id") or "").strip() for item in commands}
    available.discard("")
    if isinstance(raw_ids, str):
        candidates = [raw_ids]
    elif isinstance(raw_ids, (list, tuple, set)):
        candidates = list(raw_ids)
    else:
        candidates = []
    out: list[str] = []
    seen: set[str] = set()
    for raw in candidates:
        command_id = str(raw or "").strip()
        if not command_id or command_id in seen or command_id not in available:
            continue
        seen.add(command_id)
        out.append(command_id)
    return out


def normalize_usage(raw_usage: Any, commands: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if not isinstance(raw_usage, dict):
        return {}
    available = {str(item.get("id") or "").strip() for item in commands}
    available.discard("")
    usage: dict[str, dict[str, Any]] = {}
    for raw_id, raw_entry in raw_usage.items():
        command_id = str(raw_id or "").strip()
        if not command_id or command_id not in available or not isinstance(raw_entry, dict):
            continue
        count = _safe_non_negative_int(raw_entry.get("count", 0))
        last_used_at = str(raw_entry.get("last_used_at", "") or "").strip()
        if count <= 0 and not last_used_at:
            continue
        usage[command_id] = {"count": count, "last_used_at": last_used_at}
    return usage


def normalize_history(raw_history: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_history, list):
        return []
    history: list[dict[str, Any]] = []
    seen_commands: set[str] = set()
    for raw_item in raw_history:
        if not isinstance(raw_item, dict):
            continue
        command = str(raw_item.get("command", "")).replace("\r\n", "\n").strip()
        if not command or command in seen_commands:
            continue
        seen_commands.add(command)
        history.append(
            {
                "id": str(raw_item.get("id") or "").strip() or _new_id(),
                "label": str(raw_item.get("label", "")).strip(),
                "description": str(raw_item.get("description", "")).strip(),
                "command": command,
                "group": str(raw_item.get("group", "")).strip(),
                "interval_ms": _safe_non_negative_int(raw_item.get("interval_ms", 0)),
                "last_used_at": str(raw_item.get("last_used_at", "")).strip(),
                "use_count": _safe_non_negative_int(raw_item.get("use_count", 0)),
            }
        )
    history.sort(
        key=lambda entry: (str(entry.get("last_used_at", "")), str(entry.get("id", ""))),
        reverse=True,
    )
    return history[:HISTORY_COMMAND_MAX_ITEMS]


def _history_path():
    return app_config_path().with_name("quick_command_history.json")


def load_history_commands() -> list[dict[str, Any]]:
    path = _history_path()
    if not path.exists():
        return []
    try:
        import json

        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(payload, dict):
        payload = payload.get("history_commands", [])
    return normalize_history(payload)


def save_history_commands(history_commands: list[dict[str, Any]]) -> None:
    write_json_payload(_history_path(), normalize_history(history_commands))


class QuickCommandStore(QObject):
    """内存中的快捷指令库，落在 app_config.json。"""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.groups: list[str] = []
        self.commands: list[dict[str, Any]] = []
        self.favorite_command_ids: list[str] = []
        self.quick_command_usage: dict[str, dict[str, Any]] = {}
        self.auto_favorite_ignored_ids: list[str] = []
        self.history_commands: list[dict[str, Any]] = []
        # 0 = 尚未写入过默认指令；>=1 后即使用户清空指令库也不再回填。
        self.defaults_version = 0
        # 使用次数只影响自动收藏排序，不需要每执行一条就整份重写配置。
        # 批量 / 循环下发时合并成一次落盘。
        self._usage_save_timer = QTimer(self)
        self._usage_save_timer.setSingleShot(True)
        self._usage_save_timer.setInterval(800)
        self._usage_save_timer.timeout.connect(self._flush_usage_save)
        self.reload()

    def reload(self) -> None:
        payload = load_app_section("quick_commands", {})
        if not isinstance(payload, dict):
            payload = {}
        raw_groups = list(payload.get("groups", [])) if isinstance(payload.get("groups"), list) else []
        raw_commands = payload.get("commands", [])
        commands: list[dict[str, Any]] = []
        if isinstance(raw_commands, list):
            for item in raw_commands:
                normalized = normalize_quick_command(item)
                if normalized is not None:
                    commands.append(normalized)

        stored_version = _safe_non_negative_int(payload.get("defaults_version", 0))
        seeded_now = False
        if not commands and not raw_groups and stored_version <= 0:
            # 首次启动（或旧版空配置升级）：写入一组通用 ADB 常用指令。
            # 只做一次；写 defaults_version 后，用户清空指令库不会被再次回填。
            for item in DEFAULT_QUICK_COMMANDS:
                normalized = normalize_quick_command(dict(item))
                if normalized is not None:
                    commands.append(normalized)
            raw_groups = list(DEFAULT_QUICK_COMMAND_GROUPS)
            if commands:
                self.defaults_version = QUICK_COMMAND_DEFAULTS_VERSION
                seeded_now = True
        elif stored_version <= 0 and (commands or raw_groups):
            self.defaults_version = QUICK_COMMAND_DEFAULTS_VERSION
        else:
            self.defaults_version = stored_version

        self.commands = commands
        self.groups = normalize_group_names(raw_groups, commands)
        self.favorite_command_ids = normalize_favorite_ids(
            payload.get("favorite_command_ids", []), commands
        )
        self.quick_command_usage = normalize_usage(payload.get("quick_command_usage", {}), commands)
        self.auto_favorite_ignored_ids = normalize_favorite_ids(
            payload.get("auto_favorite_ignored_ids", []), commands
        )
        self.history_commands = load_history_commands()
        # 嵌在 quick_commands 段里的旧历史。
        if not self.history_commands:
            legacy = normalize_history(payload.get("history_commands", []))
            if legacy:
                self.history_commands = legacy
                save_history_commands(legacy)
        if seeded_now or stored_version <= 0:
            self.save()
        self.changed.emit()

    def save(self) -> None:
        self._usage_save_timer.stop()
        payload = {
            "defaults_version": max(1, int(self.defaults_version or QUICK_COMMAND_DEFAULTS_VERSION)),
            "groups": normalize_group_names(self.groups, self.commands),
            "commands": self.commands,
            "favorite_command_ids": normalize_favorite_ids(self.favorite_command_ids, self.commands),
            "quick_command_usage": normalize_usage(self.quick_command_usage, self.commands),
            "auto_favorite_ignored_ids": normalize_favorite_ids(
                self.auto_favorite_ignored_ids, self.commands
            ),
        }
        save_app_section("quick_commands", payload)
        save_history_commands(self.history_commands)

    def _flush_usage_save(self) -> None:
        self.save()

    def flush_pending_save(self) -> None:
        """退出前把防抖中的使用计数落盘。"""
        if self._usage_save_timer.isActive():
            self._usage_save_timer.stop()
            self.save()

    def apply_payload(self, payload: dict[str, Any], *, preserve_local_metadata: bool = False) -> None:
        raw_groups = list(payload.get("groups", [])) if isinstance(payload.get("groups"), list) else []
        raw_commands = payload.get("commands", [])
        commands: list[dict[str, Any]] = []
        if isinstance(raw_commands, list):
            for item in raw_commands:
                normalized = normalize_quick_command(item)
                if normalized is not None:
                    commands.append(normalized)
        groups = normalize_group_names(raw_groups, commands)
        if preserve_local_metadata:
            fav_source = list(self.favorite_command_ids)
            usage_source = dict(self.quick_command_usage)
            ignored_source = list(self.auto_favorite_ignored_ids)
        else:
            fav_source = payload.get("favorite_command_ids", [])
            usage_source = payload.get("quick_command_usage", {})
            ignored_source = payload.get("auto_favorite_ignored_ids", [])
        self.commands = commands
        self.groups = groups
        self.defaults_version = max(1, int(self.defaults_version or QUICK_COMMAND_DEFAULTS_VERSION))
        self.favorite_command_ids = normalize_favorite_ids(fav_source, commands)
        self.quick_command_usage = normalize_usage(usage_source, commands)
        self.auto_favorite_ignored_ids = normalize_favorite_ids(ignored_source, commands)
        self.save()
        self.changed.emit()

    def match_command_prefix(
        self,
        prefix: str,
        *,
        limit: int = 12,
        include_composite: bool = False,
    ) -> list[dict[str, Any]]:
        return match_commands_by_prefix(
            self.commands,
            self.quick_command_usage,
            prefix,
            limit=limit,
            include_composite=include_composite,
            history_commands=self.history_commands,
        )

    def find_by_id(self, command_id: str) -> dict[str, Any] | None:
        needle = str(command_id or "").strip()
        if not needle:
            return None
        for item in self.commands:
            if str(item.get("id") or "").strip() == needle:
                return dict(item)
        for item in self.history_commands:
            if str(item.get("id") or "").strip() == needle:
                return dict(item)
        return None

    def find_library_index(self, command_id: str) -> int | None:
        needle = str(command_id or "").strip()
        if not needle:
            return None
        for index, item in enumerate(self.commands):
            if str(item.get("id") or "").strip() == needle:
                return index
        return None

    def ensure_group(self, group_name: str) -> None:
        name = str(group_name or "").strip()
        if not name:
            return
        if name not in self.groups:
            self.groups.append(name)

    def upsert_command(self, payload: dict[str, Any], *, insert_at: int | None = None) -> dict[str, Any] | None:
        normalized = normalize_quick_command(payload)
        if normalized is None:
            return None
        self.ensure_group(str(normalized.get("group") or ""))
        command_id = str(normalized.get("id") or "").strip()
        existing = self.find_library_index(command_id) if command_id else None
        if existing is not None:
            self.commands[existing] = normalized
        else:
            index = len(self.commands) if insert_at is None else max(0, min(int(insert_at), len(self.commands)))
            self.commands.insert(index, normalized)
        self.groups = normalize_group_names(self.groups, self.commands)
        self.favorite_command_ids = normalize_favorite_ids(self.favorite_command_ids, self.commands)
        self.quick_command_usage = normalize_usage(self.quick_command_usage, self.commands)
        self.save()
        self.changed.emit()
        return dict(normalized)

    def clone_command(self, command_id: str) -> dict[str, Any] | None:
        """在原指令后面插入一条指令库副本。"""
        index = self.find_library_index(command_id)
        if index is None:
            return None
        payload = dict(self.commands[index])
        label = str(payload.get("label") or "指令").strip() or "指令"
        payload["id"] = _new_id()
        payload["label"] = f"{label} 副本"
        return self.upsert_command(payload, insert_at=index + 1)

    def delete_command(self, command_id: str) -> bool:
        index = self.find_library_index(command_id)
        if index is None:
            return False
        removed = self.commands.pop(index)
        removed_id = str(removed.get("id") or "").strip()
        if removed_id:
            self.favorite_command_ids = [item for item in self.favorite_command_ids if item != removed_id]
            self.quick_command_usage.pop(removed_id, None)
            self.auto_favorite_ignored_ids = [
                item for item in self.auto_favorite_ignored_ids if item != removed_id
            ]
        self.groups = normalize_group_names(self.groups, self.commands)
        self.save()
        self.changed.emit()
        return True

    def is_favorite(self, command_id: str) -> bool:
        needle = str(command_id or "").strip()
        return bool(needle) and needle in set(self.favorite_command_ids)

    def toggle_favorite(self, command_id: str) -> bool:
        """现在已收藏则返回 True。"""
        needle = str(command_id or "").strip()
        if not needle or self.find_library_index(needle) is None:
            return False
        favs = list(self.favorite_command_ids)
        if needle in favs:
            favs = [item for item in favs if item != needle]
            favorited = False
            if needle not in self.auto_favorite_ignored_ids:
                self.auto_favorite_ignored_ids.append(needle)
        else:
            favs.append(needle)
            favorited = True
            self.auto_favorite_ignored_ids = [
                item for item in self.auto_favorite_ignored_ids if item != needle
            ]
        self.favorite_command_ids = normalize_favorite_ids(favs, self.commands)
        self.save()
        self.changed.emit()
        return favorited

    def extract_import_payload(self, raw: Any) -> dict[str, Any]:
        """接受完整 app_config、{quick_commands:…}，或裸的 groups/commands 对象。"""
        if not isinstance(raw, dict):
            raise ValueError("指令库 JSON 必须是对象")
        if isinstance(raw.get("quick_commands"), dict):
            raw = raw["quick_commands"]
        if "commands" not in raw and "groups" not in raw:
            raise ValueError("缺少 commands / groups 字段")
        groups = list(raw.get("groups", [])) if isinstance(raw.get("groups"), list) else []
        commands_raw = raw.get("commands", [])
        commands: list[dict[str, Any]] = []
        if isinstance(commands_raw, list):
            for item in commands_raw:
                normalized = normalize_quick_command(item)
                if normalized is not None:
                    commands.append(normalized)
        return {
            "groups": normalize_group_names(groups, commands),
            "commands": commands,
            "favorite_command_ids": normalize_favorite_ids(raw.get("favorite_command_ids", []), commands),
            "quick_command_usage": normalize_usage(raw.get("quick_command_usage", {}), commands),
            "auto_favorite_ignored_ids": normalize_favorite_ids(
                raw.get("auto_favorite_ignored_ids", []), commands
            ),
        }

    def record_usage(self, payload: dict[str, Any] | None) -> None:
        if not isinstance(payload, dict):
            return
        command_id = str(payload.get("id") or "").strip()
        if not command_id:
            return
        # 只统计指令库条目的使用（纯历史行不算）。
        if not any(str(item.get("id") or "").strip() == command_id for item in self.commands):
            return
        usage = normalize_usage(self.quick_command_usage, self.commands)
        entry = usage.get(command_id, {"count": 0, "last_used_at": ""})
        entry["count"] = _safe_non_negative_int(entry.get("count", 0)) + 1
        entry["last_used_at"] = _utc_now()
        usage[command_id] = entry
        self.quick_command_usage = usage
        if not self._usage_save_timer.isActive():
            self._usage_save_timer.start()

    def record_history(self, command: str, *, label: str = "", group: str = "", interval_ms: int = 0) -> None:
        text = str(command or "").replace("\r\n", "\n").strip()
        if not text:
            return
        history = normalize_history(self.history_commands)
        matched = None
        remaining: list[dict[str, Any]] = []
        for item in history:
            if matched is None and str(item.get("command", "")).strip() == text:
                matched = dict(item)
                continue
            remaining.append(item)
        now = _utc_now()
        if matched is None:
            matched = {
                "id": _new_id(),
                "label": str(label or "").strip(),
                "description": "",
                "command": text,
                "group": str(group or "").strip(),
                "interval_ms": _safe_non_negative_int(interval_ms),
                "last_used_at": now,
                "use_count": 0,
            }
        if label:
            matched["label"] = str(label).strip()
        if group is not None:
            matched["group"] = str(group or "").strip()
        matched["interval_ms"] = _safe_non_negative_int(interval_ms if interval_ms is not None else matched.get("interval_ms", 0))
        matched["last_used_at"] = now
        matched["use_count"] = _safe_non_negative_int(matched.get("use_count", 0)) + 1
        self.history_commands = [matched, *remaining][:HISTORY_COMMAND_MAX_ITEMS]
        save_history_commands(self.history_commands)
        self.changed.emit()

    def delete_history(self, history_id: str) -> bool:
        needle = str(history_id or "").strip()
        if not needle:
            return False
        before = len(self.history_commands)
        self.history_commands = [
            item for item in self.history_commands if str(item.get("id") or "").strip() != needle
        ]
        if len(self.history_commands) == before:
            return False
        save_history_commands(self.history_commands)
        self.changed.emit()
        return True

    def clear_history(self) -> int:
        count = len(self.history_commands)
        if count <= 0:
            return 0
        self.history_commands = []
        save_history_commands(self.history_commands)
        self.changed.emit()
        return count

    def promote_history_to_library(self, history_id: str, *, group: str = "") -> dict[str, Any] | None:
        """把一条历史复制进指令库（新 id）。"""
        needle = str(history_id or "").strip()
        payload = None
        for item in self.history_commands:
            if str(item.get("id") or "").strip() == needle:
                payload = dict(item)
                break
        if payload is None:
            return None
        target_group = str(group or payload.get("group") or "").strip() or "默认分组"
        new_payload = {
            "id": _new_id(),
            "label": str(payload.get("label") or "").strip()
            or str(payload.get("command") or "").split("\n", 1)[0][:40],
            "description": str(payload.get("description") or "").strip(),
            "command": str(payload.get("command") or "").replace("\r\n", "\n").strip(),
            "group": target_group,
            "interval_ms": _safe_non_negative_int(payload.get("interval_ms", 0)),
            "parameters": list(payload.get("parameters") or [])
            if isinstance(payload.get("parameters"), list)
            else [],
        }
        return self.upsert_command(new_payload)

    def add_group(self, group_name: str) -> tuple[bool, str]:
        name = str(group_name or "").strip()
        if not name:
            return False, "分组名称不能为空"
        if name in self.groups:
            return False, "该分组已经存在"
        self.groups.append(name)
        self.groups = normalize_group_names(self.groups, self.commands)
        self.save()
        self.changed.emit()
        return True, ""

    def rename_group(self, old_name: str, new_name: str) -> tuple[bool, str]:
        old = str(old_name or "").strip()
        new = str(new_name or "").strip()
        if not old:
            return False, "原分组无效"
        if not new:
            return False, "新分组名称不能为空"
        if old == new:
            return True, ""
        if old not in self.groups and not any(
            str(item.get("group") or "").strip() == old for item in self.commands
        ):
            return False, "找不到该分组"
        if new in self.groups and new != old:
            # 并入已有分组
            self.groups = [g for g in self.groups if g != old]
        else:
            self.groups = [new if g == old else g for g in self.groups]
            if new not in self.groups:
                self.groups.append(new)
        for item in self.commands:
            if str(item.get("group") or "").strip() == old:
                item["group"] = new
        self.groups = normalize_group_names(self.groups, self.commands)
        self.save()
        self.changed.emit()
        return True, ""

    def delete_group(self, group_name: str, *, delete_commands: bool = True) -> tuple[bool, str, int]:
        """删除分组。返回 (ok, message, deleted_command_count)。"""
        name = str(group_name or "").strip()
        if not name:
            return False, "分组无效", 0
        deleted = 0
        if delete_commands:
            kept: list[dict[str, Any]] = []
            removed_ids: list[str] = []
            for item in self.commands:
                if str(item.get("group") or "").strip() == name:
                    removed_ids.append(str(item.get("id") or "").strip())
                    deleted += 1
                else:
                    kept.append(item)
            self.commands = kept
            removed_set = {rid for rid in removed_ids if rid}
            if removed_set:
                self.favorite_command_ids = [
                    item for item in self.favorite_command_ids if item not in removed_set
                ]
                for rid in removed_set:
                    self.quick_command_usage.pop(rid, None)
                self.auto_favorite_ignored_ids = [
                    item for item in self.auto_favorite_ignored_ids if item not in removed_set
                ]
        else:
            # 把指令移到默认分组
            for item in self.commands:
                if str(item.get("group") or "").strip() == name:
                    item["group"] = "默认分组"
            self.ensure_group("默认分组")
        self.groups = [g for g in self.groups if g != name]
        self.groups = normalize_group_names(self.groups, self.commands)
        self.save()
        self.changed.emit()
        return True, "", deleted

    def clear_favorites(self) -> int:
        count = len(self.favorite_command_ids)
        if count <= 0:
            return 0
        self.favorite_command_ids = []
        self.save()
        self.changed.emit()
        return count

    def reorder_command(
        self,
        source_id: str,
        target_id: str,
        *,
        placement: str = "before",
        target_group: str | None = None,
    ) -> tuple[bool, str]:
        """把一条指令库指令移到另一条旁边，或移进某个分组。

        placement：
          - ``before`` / ``after``：紧挨目标指令（继承它的分组，
            除非设置了 ``target_group``）
          - ``into``：追加到 ``target_id``（或 ``target_group``）命名的分组
        """
        source = str(source_id or "").strip()
        target = str(target_id or "").strip()
        place = str(placement or "before").strip().lower()
        if place not in {"before", "after", "into"}:
            place = "before"
        if not source:
            return False, "无效的源指令"
        if source == target and place != "into":
            return False, ""
        src_index = self.find_library_index(source)
        if src_index is None:
            return False, "只能重排指令库中的条目"

        moving = dict(self.commands[src_index])
        remaining = [item for i, item in enumerate(self.commands) if i != src_index]

        if place == "into":
            group_name = str(target_group if target_group is not None else target).strip()
            if not group_name:
                return False, "目标分组无效"
            self.ensure_group(group_name)
            moving["group"] = group_name
            # 追加到该分组最后一条之后（没有则放到末尾）。
            insert_at = len(remaining)
            for i in range(len(remaining) - 1, -1, -1):
                if str(remaining[i].get("group") or "").strip() == group_name:
                    insert_at = i + 1
                    break
            remaining.insert(insert_at, moving)
            self.commands = remaining
            self.groups = normalize_group_names(self.groups, self.commands)
            self.save()
            self.changed.emit()
            return True, ""

        if not target:
            return False, "目标指令无效"
        tgt_index = None
        for i, item in enumerate(remaining):
            if str(item.get("id") or "").strip() == target:
                tgt_index = i
                break
        if tgt_index is None:
            return False, "找不到目标指令"

        group_name = (
            str(target_group).strip()
            if target_group is not None
            else str(remaining[tgt_index].get("group") or "").strip()
        )
        if group_name:
            self.ensure_group(group_name)
        moving["group"] = group_name
        insert_at = tgt_index if place == "before" else tgt_index + 1
        remaining.insert(insert_at, moving)
        self.commands = remaining
        self.groups = normalize_group_names(self.groups, self.commands)
        self.save()
        self.changed.emit()
        return True, ""

    def reorder_group(self, source_group: str, target_group: str, *, before: bool = True) -> tuple[bool, str]:
        """重排分组名；指令仍留在原分组。"""
        source = str(source_group or "").strip()
        target = str(target_group or "").strip()
        if not source or not target or source == target:
            return False, ""
        groups = normalize_group_names(self.groups, self.commands)
        if source not in groups:
            return False, "找不到源分组"
        if target not in groups:
            return False, "找不到目标分组"
        groups = [g for g in groups if g != source]
        try:
            tgt = groups.index(target)
        except ValueError:
            return False, "找不到目标分组"
        insert_at = tgt if before else tgt + 1
        groups.insert(insert_at, source)
        self.groups = groups
        self.save()
        self.changed.emit()
        return True, ""

    def current_payload(self) -> dict[str, Any]:
        return {
            "groups": list(self.groups),
            "commands": list(self.commands),
            "favorite_command_ids": list(self.favorite_command_ids),
            "quick_command_usage": dict(self.quick_command_usage),
            "auto_favorite_ignored_ids": list(self.auto_favorite_ignored_ids),
        }


def substitute_parameters(command_text: str, parameters: list[dict[str, Any]], values: dict[str, str]) -> str:
    definitions_by_name = {
        str(definition.get("name", "")).strip(): definition
        for definition in parameters
        if str(definition.get("name", "")).strip()
    }

    def replace(match: re.Match[str]) -> str:
        parsed = parse_parameter_placeholder(match.group(1))
        if parsed is None:
            return match.group(0)
        name = str(parsed.get("name", "")).strip()
        if name.casefold() in BUILTIN_PARAMETER_NAMES:
            return match.group(0)
        definition = definitions_by_name.get(name, parsed)
        raw_value = values.get(name, str(definition.get("default", "")))
        return apply_parameter_transform(raw_value, parsed.get("transform", definition.get("transform", "")))

    return PARAM_PLACEHOLDER_RE.sub(replace, command_text)
