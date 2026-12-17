"""统一应用配置文件的读取、迁移、归一化和保存入口。"""

from __future__ import annotations

import copy
import json
import tempfile
import threading
from pathlib import Path
from typing import Any

from ..app_meta import APP_USER_DATA_ROOT_PATH


APP_CONFIG_FILE_NAME = "app_config.json"
APP_CONFIG_DIR = APP_USER_DATA_ROOT_PATH
LEGACY_APP_CONFIG_DIR = Path(__file__).resolve().parent.parent
CONFIG_SECTION_NAMES = (
    "quick_commands",
    "settings",
    "update_config",
    "self_check",
)
LEGACY_SECTION_FILES = {
    "quick_commands": "quick_commands.json",
    "settings": "settings.json",
    "update_config": "update_config.json",
}

# 配置体量会随快捷指令增长。每次 load_app_section 都重新
# 解析 + 规范化整份 JSON 会让启动和每条指令的保存都变慢；这里按
# (mtime, size) 缓存解析结果，写入后直接回填。
_CONFIG_CACHE: dict[str, tuple[int, int, dict[str, Any]]] = {}
_CONFIG_CACHE_LOCK = threading.RLock()


def app_config_path() -> Path:
    """返回统一的可写配置路径。"""

    return APP_CONFIG_DIR / APP_CONFIG_FILE_NAME


def _legacy_config_path(file_name: str) -> Path:
    return LEGACY_APP_CONFIG_DIR / file_name


def default_app_config() -> dict[str, Any]:
    """构造默认配置骨架。"""

    return {
        "quick_commands": {
            "groups": [],
            "commands": [],
        },
        "settings": {},
        "update_config": {},
        "self_check": {
            "active_profile_id": "",
            "profiles": [],
        },
    }


def _normalize_app_config_payload(payload: Any) -> dict[str, Any]:
    if payload is None:
        return default_app_config()
    if not isinstance(payload, dict):
        raise ValueError("应用配置必须是 JSON 对象")

    normalized = copy.deepcopy(payload)
    normalized.pop("remote_control", None)
    defaults = default_app_config()
    for section_name in CONFIG_SECTION_NAMES:
        section_payload = payload.get(section_name, defaults[section_name])
        if section_name == "quick_commands" and isinstance(section_payload, list):
            normalized[section_name] = {
                "groups": [],
                "commands": section_payload,
            }
        elif isinstance(section_payload, dict):
            section_copy = copy.deepcopy(section_payload)
            if section_name == "quick_commands":
                section_copy.setdefault("groups", [])
                section_copy.setdefault("commands", [])
            elif section_name == "self_check":
                section_copy.setdefault("active_profile_id", "")
                section_copy.setdefault("profiles", [])
            normalized[section_name] = section_copy
        else:
            normalized[section_name] = copy.deepcopy(defaults[section_name])
    return normalized


def _load_json_file(path: Path, default: Any) -> Any:
    if not path.exists():
        return copy.deepcopy(default)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return copy.deepcopy(default)


def _load_legacy_app_config() -> dict[str, Any]:
    legacy_unified_path = _legacy_config_path(APP_CONFIG_FILE_NAME)
    if legacy_unified_path.exists():
        return _normalize_app_config_payload(_load_json_file(legacy_unified_path, default_app_config()))

    payload = default_app_config()
    for section_name, file_name in LEGACY_SECTION_FILES.items():
        legacy_path = _legacy_config_path(file_name)
        payload[section_name] = _load_json_file(legacy_path, payload[section_name])
    return payload


def _has_legacy_config_files() -> bool:
    return any(_legacy_config_path(file_name).exists() for file_name in LEGACY_SECTION_FILES.values())


def write_json_payload(path: Path, payload: Any, *, pretty: bool = True) -> Path:
    """把 JSON 数据原子写入磁盘。

    ``pretty=False`` 用于体量大的应用配置：紧凑格式能省掉约 40% 体积，
    读取也更快；导出包仍保持缩进，方便人看。
    """

    target_path = Path(path).expanduser()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if pretty:
        encoded = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            delete=False,
            dir=str(target_path.parent),
            prefix=f".{target_path.name}.",
            suffix=".tmp",
        ) as handle:
            handle.write(encoded)
            temp_path = Path(handle.name)
        temp_path.replace(target_path)
        return target_path
    except Exception:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except OSError:
                pass
        raise


def _config_file_signature(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def load_app_config(path: Path | None = None) -> dict[str, Any]:
    """读取统一配置，需要时把旧的拆分配置迁过来。

    返回的是进程内缓存对象，调用方**只读**；要改某一段请走
    ``save_app_section``。这样启动时的十几次设置读取不用反复解析整份 JSON。
    """

    target_path = path or app_config_path()
    signature = _config_file_signature(target_path)
    if signature is not None:
        cache_key = str(target_path)
        with _CONFIG_CACHE_LOCK:
            cached = _CONFIG_CACHE.get(cache_key)
            if cached is not None and cached[0] == signature[0] and cached[1] == signature[1]:
                return cached[2]
        payload = _normalize_app_config_payload(
            _load_json_file(target_path, default_app_config())
        )
        with _CONFIG_CACHE_LOCK:
            _CONFIG_CACHE[cache_key] = (signature[0], signature[1], payload)
        return payload

    payload = _load_legacy_app_config()
    if path is None and (_has_legacy_config_files() or _legacy_config_path(APP_CONFIG_FILE_NAME).exists()):
        save_app_config(payload)
    return payload


def save_app_config(payload: Any, path: Path | None = None) -> Path:
    """把规范化后的配置原子写回磁盘。"""

    target_path = path or app_config_path()
    normalized = _normalize_app_config_payload(payload)
    written = write_json_payload(target_path, normalized, pretty=False)
    signature = _config_file_signature(written)
    if signature is not None:
        with _CONFIG_CACHE_LOCK:
            _CONFIG_CACHE[str(written)] = (signature[0], signature[1], normalized)
    return written


def load_app_section(section_name: str, default: Any = None) -> Any:
    """读取一个配置段，返回一份独立副本。"""

    payload = load_app_config()
    if section_name not in CONFIG_SECTION_NAMES:
        return copy.deepcopy(default)
    if section_name not in payload:
        return copy.deepcopy(default)
    return copy.deepcopy(payload[section_name])


def save_app_section(section_name: str, section_payload: Any) -> Path:
    """只保存一个配置段，不覆盖其它段。"""

    if section_name not in CONFIG_SECTION_NAMES:
        raise ValueError(f"Unknown app config section: {section_name}")
    with _CONFIG_CACHE_LOCK:
        payload = load_app_config()
        next_payload = dict(payload)
        next_payload[section_name] = section_payload if isinstance(section_payload, dict) else {}
        return save_app_config(next_payload)
