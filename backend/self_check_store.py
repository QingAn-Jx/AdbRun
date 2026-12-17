"""供 QML 壳层使用的自检数据存储。"""

from __future__ import annotations

import copy
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from terminal_app.config.app_config import load_app_section, save_app_section
from terminal_app.self_check.models import (
    SELF_CHECK_CONFIG_SECTION,
    normalize_self_check_item,
    normalize_self_check_payload,
    normalize_self_check_profile,
    new_self_check_id,
    safe_text,
)


class SelfCheckStore(QObject):
    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.payload: dict[str, Any] = {"active_profile_id": "", "profiles": []}
        self.reload()

    def reload(self) -> None:
        raw = load_app_section(SELF_CHECK_CONFIG_SECTION, {})
        self.payload = normalize_self_check_payload(raw)
        self.changed.emit()

    def save(self) -> None:
        self.payload = normalize_self_check_payload(self.payload)
        save_app_section(SELF_CHECK_CONFIG_SECTION, self.payload)

    def apply_payload(self, payload: dict[str, Any]) -> None:
        self.payload = normalize_self_check_payload(payload if isinstance(payload, dict) else {})
        self.save()
        self.changed.emit()

    def profiles(self) -> list[dict[str, Any]]:
        profiles = self.payload.get("profiles", [])
        return profiles if isinstance(profiles, list) else []

    def profile_labels(self) -> list[str]:
        return [str(p.get("name") or p.get("id") or "方案") for p in self.profiles()]

    def active_profile_id(self) -> str:
        return safe_text(self.payload.get("active_profile_id"))

    def active_profile(self) -> dict[str, Any] | None:
        profiles = self.profiles()
        if not profiles:
            return None
        active = self.active_profile_id()
        for profile in profiles:
            if safe_text(profile.get("id")) == active:
                return profile
        return profiles[0]

    def set_active_profile_index(self, index: int) -> None:
        profiles = self.profiles()
        if not (0 <= int(index) < len(profiles)):
            return
        profile_id = safe_text(profiles[int(index)].get("id"))
        if not profile_id or profile_id == self.active_profile_id():
            return
        self.payload["active_profile_id"] = profile_id
        self.save()
        self.changed.emit()

    def active_items(self) -> list[dict[str, Any]]:
        profile = self.active_profile()
        if profile is None:
            return []
        items = profile.get("items", [])
        return items if isinstance(items, list) else []

    def set_item_enabled(self, item_id: str, enabled: bool) -> bool:
        needle = safe_text(item_id)
        if not needle:
            return False
        profile = self.active_profile()
        if profile is None:
            return False
        items = profile.get("items", [])
        if not isinstance(items, list):
            return False
        for item in items:
            if safe_text(item.get("id")) == needle:
                if bool(item.get("enabled")) == bool(enabled):
                    return True
                item["enabled"] = bool(enabled)
                self.save()
                self.changed.emit()
                return True
        return False

    def set_all_items_enabled(self, enabled: bool) -> int:
        """启用或停用当前配置里的每一项。返回变更条数。"""
        profile = self.active_profile()
        if profile is None:
            return 0
        items = profile.get("items", [])
        if not isinstance(items, list):
            return 0
        enabled = bool(enabled)
        changed = 0
        for item in items:
            if bool(item.get("enabled")) == enabled:
                continue
            item["enabled"] = enabled
            changed += 1
        if changed:
            self.save()
            self.changed.emit()
        return changed

    def find_item(self, item_id: str) -> dict[str, Any] | None:
        needle = safe_text(item_id)
        if not needle:
            return None
        for item in self.active_items():
            if safe_text(item.get("id")) == needle:
                return item
        return None

    def upsert_item(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        profile = self.active_profile()
        if profile is None:
            return None
        items = profile.get("items", [])
        if not isinstance(items, list):
            profile["items"] = []
            items = profile["items"]
        item = normalize_self_check_item(payload if isinstance(payload, dict) else {})
        item_id = safe_text(item.get("id"))
        for index, existing in enumerate(items):
            if safe_text(existing.get("id")) == item_id:
                items[index] = item
                self.save()
                self.changed.emit()
                return self.find_item(item_id)
        items.append(item)
        self.save()
        self.changed.emit()
        return self.find_item(item_id)

    def delete_item(self, item_id: str) -> bool:
        needle = safe_text(item_id)
        if not needle:
            return False
        profile = self.active_profile()
        if profile is None:
            return False
        items = profile.get("items", [])
        if not isinstance(items, list):
            return False
        next_items = [item for item in items if safe_text(item.get("id")) != needle]
        if len(next_items) == len(items):
            return False
        profile["items"] = next_items
        self.save()
        self.changed.emit()
        return True

    def add_profile(self, name: str) -> dict[str, Any] | None:
        label = safe_text(name)
        if not label:
            return None
        profile = normalize_self_check_profile(
            {
                "id": new_self_check_id("profile"),
                "name": label,
                "description": "",
                "items": [],
            }
        )
        profiles = self.profiles()
        profiles.append(profile)
        self.payload["profiles"] = profiles
        self.payload["active_profile_id"] = safe_text(profile.get("id"))
        self.save()
        self.changed.emit()
        return profile

    def rename_profile(self, profile_id: str, name: str) -> bool:
        needle = safe_text(profile_id)
        label = safe_text(name)
        if not needle or not label:
            return False
        for profile in self.profiles():
            if safe_text(profile.get("id")) != needle:
                continue
            if safe_text(profile.get("name")) == label:
                return True
            profile["name"] = label
            self.save()
            self.changed.emit()
            return True
        return False

    def delete_profile(self, profile_id: str) -> bool:
        needle = safe_text(profile_id)
        if not needle:
            return False
        profiles = self.profiles()
        if len(profiles) <= 1:
            return False
        next_profiles = [p for p in profiles if safe_text(p.get("id")) != needle]
        if len(next_profiles) == len(profiles):
            return False
        self.payload["profiles"] = next_profiles
        if self.active_profile_id() == needle:
            self.payload["active_profile_id"] = safe_text(next_profiles[0].get("id"))
        self.save()
        self.changed.emit()
        return True

    def reorder_item(self, item_id: str, target_id: str, *, before: bool = True) -> bool:
        """在当前配置内，把一项移到另一项之前或之后。"""
        source = safe_text(item_id)
        target = safe_text(target_id)
        if not source or not target or source == target:
            return False
        profile = self.active_profile()
        if profile is None:
            return False
        items = profile.get("items", [])
        if not isinstance(items, list):
            return False
        src_index = None
        tgt_index = None
        for i, item in enumerate(items):
            iid = safe_text(item.get("id"))
            if iid == source:
                src_index = i
            if iid == target:
                tgt_index = i
        if src_index is None or tgt_index is None:
            return False
        moving = items.pop(src_index)
        if src_index < tgt_index:
            tgt_index -= 1
        insert_at = tgt_index if before else tgt_index + 1
        items.insert(max(0, min(insert_at, len(items))), moving)
        profile["items"] = items
        self.save()
        self.changed.emit()
        return True

    def duplicate_item(self, item_id: str) -> dict[str, Any] | None:
        existing = self.find_item(item_id)
        if existing is None:
            return None
        clone = dict(existing)
        clone["id"] = new_self_check_id("item")
        name = safe_text(clone.get("name")) or "检查项"
        clone["name"] = f"{name} 副本"
        clone["enabled"] = bool(clone.get("enabled", True))
        return self.upsert_item(clone)

    def ensure_profile(self, name: str = "自动化方案") -> dict[str, Any] | None:
        profile = self.active_profile()
        if profile is not None:
            return profile
        return self.add_profile(name)

    def append_items(self, payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """把规范化后的项追加到当前配置。总会分配新 id。"""
        if self.ensure_profile() is None:
            return []
        profile = self.active_profile()
        if profile is None:
            return []
        items = profile.get("items", [])
        if not isinstance(items, list):
            profile["items"] = []
            items = profile["items"]
        created: list[dict[str, Any]] = []
        for payload in payloads or []:
            item = normalize_self_check_item(payload if isinstance(payload, dict) else {})
            item["id"] = new_self_check_id("item")
            items.append(item)
            created.append(item)
        if created:
            self.save()
            self.changed.emit()
        return created

    def replace_items(self, payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """替换当前配置的本地项，配置本身保留。"""
        if self.ensure_profile() is None:
            return []
        profile = self.active_profile()
        if profile is None:
            return []
        created: list[dict[str, Any]] = []
        for payload in payloads or []:
            item = normalize_self_check_item(payload if isinstance(payload, dict) else {})
            item["id"] = new_self_check_id("item")
            created.append(item)
        if not created:
            return []
        profile["items"] = created
        self.save()
        self.changed.emit()
        return created
