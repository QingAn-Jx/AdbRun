"""通用桌面项目打包入口。

脚本刻意拆成两层：
1. 项目相关配置放在 ``build_release.toml`` 中。
2. 通用打包逻辑放在当前脚本中。

这样迁移到其他仓库时，通常只需要改配置文件，而不需要改脚本主体。
"""

from __future__ import annotations

import argparse
import ast
import importlib
import os
import shutil
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
import tempfile
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_FILE = PROJECT_ROOT / "build_release.toml"
DEFAULT_KEEP_LANGUAGES = ("en", "zh_CN")

INNO_SETUP_CANDIDATES = (
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
)


@dataclass(frozen=True)
class QtTrimRule:
    name: str
    markers: frozenset[str]
    targets: tuple[str, ...]


@dataclass(frozen=True)
class MetadataConfig:
    module: str = ""
    name_attr: str = "APP_NAME"
    version_attr: str = "APP_VERSION"


@dataclass(frozen=True)
class QtConfig:
    binding: str = ""
    runtime_root: str = ""
    translations_dir: str = ""
    keep_languages: tuple[str, ...] = DEFAULT_KEEP_LANGUAGES
    keep_virtual_keyboard: bool = False
    trim_rules: tuple[QtTrimRule, ...] = ()


@dataclass(frozen=True)
class BuildConfig:
    config_path: Path
    project_root: Path
    default_python_exe: str
    spec_file: Path
    installer_script: Path | None
    dist_dir: Path
    exe_path: Path
    installer_output: Path | None
    clean_paths: tuple[Path, ...]
    source_paths: tuple[Path, ...]
    app_name: str = ""
    app_version: str = ""
    metadata: MetadataConfig = MetadataConfig()
    qt: QtConfig = QtConfig()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="通过 TOML 配置构建 PyInstaller 桌面项目，并自动裁剪未使用的 Qt 运行库。"
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG_FILE),
        help="build_release.toml 的路径。",
    )
    parser.add_argument(
        "--python-exe",
        default="",
        help="用于运行 PyInstaller 的 Python 可执行文件。传入后会覆盖配置文件中的值。",
    )
    parser.add_argument(
        "--spec-file",
        default="",
        help="PyInstaller spec 文件路径。传入后会覆盖配置文件中的值。",
    )
    parser.add_argument(
        "--installer-script",
        default="",
        help="Inno Setup 脚本路径。传入后会覆盖配置文件中的值。",
    )
    parser.add_argument(
        "--dist-dir",
        default="",
        help="打包后的应用目录，例如 dist/MyApp。传入后会覆盖配置文件中的值。",
    )
    parser.add_argument(
        "--exe-path",
        default="",
        help="打包后的主程序路径，例如 dist/MyApp/MyApp.exe。传入后会覆盖配置文件中的值。",
    )
    parser.add_argument(
        "--installer-output",
        default="",
        help="安装包输出路径。传入后会覆盖配置文件中的值。",
    )
    parser.add_argument(
        "--skip-installer",
        action="store_true",
        help="只生成 dist 目录，跳过安装包步骤。",
    )
    parser.add_argument(
        "--no-clean",
        action="store_true",
        help="打包前不删除配置中的清理目录。",
    )
    parser.add_argument(
        "--keep-language",
        action="append",
        dest="keep_languages",
        default=[],
        help="额外保留的 Qt 翻译语言，例如 --keep-language ja。",
    )
    parser.add_argument(
        "--keep-virtual-keyboard",
        action="store_true",
        help="即使源码扫描未发现，也保留 Qt 虚拟键盘运行库。",
    )
    parser.add_argument(
        "--verify-startup",
        action="store_true",
        help="对打包后的 EXE 做一次离屏启动校验。",
    )
    return parser.parse_args()


def print_step(message: str) -> None:
    print(f"==> {message}", flush=True)


def as_clean_str(value: Any, *, default: str = "") -> str:
    if value is None:
        return default
    return str(value).strip()


def as_string_list(value: Any, *, default: tuple[str, ...] | None = None) -> list[str]:
    if value is None:
        return list(default or ())
    if not isinstance(value, list):
        raise ValueError(f"Expected a list of strings, got {type(value).__name__}")
    return [str(item).strip() for item in value if str(item).strip()]


def resolve_project_path(project_root: Path, raw_value: str) -> Path:
    candidate = Path(raw_value).expanduser()
    if not candidate.is_absolute():
        candidate = project_root / candidate
    return candidate.resolve()


def parse_qt_trim_rules(payload: Any) -> tuple[QtTrimRule, ...]:
    if payload is None:
        return ()
    if not isinstance(payload, list):
        raise ValueError("qt.trim_rules must be a list of tables")

    rules: list[QtTrimRule] = []
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"qt.trim_rules[{index}] must be a table")
        name = as_clean_str(item.get("name"), default=f"rule-{index}")
        markers = frozenset(as_string_list(item.get("markers")))
        targets = tuple(as_string_list(item.get("targets")))
        if not markers or not targets:
            raise ValueError(f"qt.trim_rules[{index}] requires non-empty markers and targets")
        rules.append(QtTrimRule(name=name, markers=markers, targets=targets))
    return tuple(rules)


def load_build_config(config_path: Path) -> BuildConfig:
    """从 build_release.toml 中读取并校验项目配置。"""
    if not config_path.is_file():
        raise FileNotFoundError(
            f"Build config not found: {config_path}\n"
            "Copy this script together with a build_release.toml file and edit the project-specific values."
        )

    with config_path.open("rb") as handle:
        payload = tomllib.load(handle)

    project_root = config_path.parent.resolve()
    project_section = payload.get("project", {})
    app_section = payload.get("app", {})
    metadata_section = payload.get("metadata", {})
    qt_section = payload.get("qt", {})

    if not isinstance(project_section, dict):
        raise ValueError("[project] must be a table")
    if not isinstance(app_section, dict):
        raise ValueError("[app] must be a table")
    if not isinstance(metadata_section, dict):
        raise ValueError("[metadata] must be a table")
    if not isinstance(qt_section, dict):
        raise ValueError("[qt] must be a table")

    spec_file = resolve_project_path(project_root, as_clean_str(project_section.get("spec_file")))
    dist_dir = resolve_project_path(project_root, as_clean_str(project_section.get("dist_dir")))
    exe_path = resolve_project_path(project_root, as_clean_str(project_section.get("exe_path")))

    installer_script_raw = as_clean_str(project_section.get("installer_script"))
    installer_script = resolve_project_path(project_root, installer_script_raw) if installer_script_raw else None

    installer_output_raw = as_clean_str(project_section.get("installer_output"))
    installer_output = resolve_project_path(project_root, installer_output_raw) if installer_output_raw else None

    clean_path_values = as_string_list(
        project_section.get("clean_paths"),
        default=("build", "dist", "installer-dist"),
    )
    clean_paths = tuple(resolve_project_path(project_root, path) for path in clean_path_values)

    source_path_values = as_string_list(project_section.get("source_paths"), default=("main.py",))
    source_paths = tuple(resolve_project_path(project_root, path) for path in source_path_values)

    qt_config = QtConfig(
        binding=as_clean_str(qt_section.get("binding")),
        runtime_root=as_clean_str(qt_section.get("runtime_root")),
        translations_dir=as_clean_str(qt_section.get("translations_dir")),
        keep_languages=tuple(
            as_string_list(qt_section.get("keep_languages"), default=DEFAULT_KEEP_LANGUAGES)
        ),
        keep_virtual_keyboard=bool(qt_section.get("keep_virtual_keyboard", False)),
        trim_rules=parse_qt_trim_rules(qt_section.get("trim_rules")),
    )

    return BuildConfig(
        config_path=config_path.resolve(),
        project_root=project_root,
        default_python_exe=as_clean_str(project_section.get("python_exe")),
        spec_file=spec_file,
        installer_script=installer_script,
        dist_dir=dist_dir,
        exe_path=exe_path,
        installer_output=installer_output,
        clean_paths=clean_paths,
        source_paths=source_paths,
        app_name=as_clean_str(app_section.get("name")),
        app_version=as_clean_str(app_section.get("version")),
        metadata=MetadataConfig(
            module=as_clean_str(metadata_section.get("module")),
            name_attr=as_clean_str(metadata_section.get("name_attr"), default="APP_NAME"),
            version_attr=as_clean_str(metadata_section.get("version_attr"), default="APP_VERSION"),
        ),
        qt=qt_config,
    )


def build_runtime_config(base_config: BuildConfig, args: argparse.Namespace) -> BuildConfig:
    """把命令行参数覆盖到 TOML 配置之上，得到本次构建的最终配置。"""
    spec_file = resolve_project_path(base_config.project_root, args.spec_file) if args.spec_file else base_config.spec_file
    dist_dir = resolve_project_path(base_config.project_root, args.dist_dir) if args.dist_dir else base_config.dist_dir
    exe_path = resolve_project_path(base_config.project_root, args.exe_path) if args.exe_path else base_config.exe_path

    installer_script = base_config.installer_script
    if args.installer_script:
        installer_script = resolve_project_path(base_config.project_root, args.installer_script)

    installer_output = base_config.installer_output
    if args.installer_output:
        installer_output = resolve_project_path(base_config.project_root, args.installer_output)

    keep_languages = tuple(dict.fromkeys(base_config.qt.keep_languages + tuple(args.keep_languages)))
    qt_config = QtConfig(
        binding=base_config.qt.binding,
        runtime_root=base_config.qt.runtime_root,
        translations_dir=base_config.qt.translations_dir,
        keep_languages=keep_languages,
        keep_virtual_keyboard=base_config.qt.keep_virtual_keyboard or args.keep_virtual_keyboard,
        trim_rules=base_config.qt.trim_rules,
    )

    return BuildConfig(
        config_path=base_config.config_path,
        project_root=base_config.project_root,
        default_python_exe=base_config.default_python_exe,
        spec_file=spec_file,
        installer_script=installer_script,
        dist_dir=dist_dir,
        exe_path=exe_path,
        installer_output=installer_output,
        clean_paths=base_config.clean_paths,
        source_paths=base_config.source_paths,
        app_name=base_config.app_name,
        app_version=base_config.app_version,
        metadata=base_config.metadata,
        qt=qt_config,
    )


def resolve_python_exe(explicit_path: str, configured_path: str, project_root: Path) -> Path:
    if explicit_path:
        candidate = resolve_project_path(project_root, explicit_path)
        if not candidate.is_file():
            raise FileNotFoundError(f"Python executable not found: {candidate}")
        return candidate

    if configured_path:
        candidate = resolve_project_path(project_root, configured_path)
        if candidate.is_file():
            return candidate

    return Path(sys.executable).resolve()


def run_command(command: list[str | os.PathLike[str]], *, cwd: Path) -> None:
    printable = " ".join(f'"{item}"' if " " in str(item) else str(item) for item in command)
    print(printable, flush=True)
    subprocess.run([str(item) for item in command], cwd=str(cwd), check=True)


def clean_outputs(paths: tuple[Path, ...], skip_clean: bool) -> None:
    if skip_clean:
        return
    for path in paths:
        if path.exists():
            shutil.rmtree(path)


def iter_python_files(source_path: Path) -> list[Path]:
    if source_path.is_file():
        return [source_path]
    if source_path.is_dir():
        return sorted(source_path.rglob("*.py"))
    return []


def discover_used_qt_modules(source_paths: tuple[Path, ...], binding: str) -> set[str]:
    """扫描源码中实际导入的 Qt 模块名称。

    这里的结果只用于 PyInstaller 完成后的“保守裁剪”：
    只要某个 Qt 模块在任意源码文件里被导入，就认为相关运行库不能删除。
    """
    if not binding:
        return set()

    used_modules: set[str] = set()
    prefix = f"{binding}."
    for source_path in source_paths:
        for python_file in iter_python_files(source_path):
            tree = ast.parse(python_file.read_text(encoding="utf-8-sig"), filename=str(python_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    if node.module == binding:
                        for alias in node.names:
                            if alias.name.startswith("Qt"):
                                used_modules.add(alias.name)
                    elif node.module.startswith(prefix):
                        used_modules.add(node.module.split(".", 1)[1])
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith(prefix):
                            used_modules.add(alias.name.split(".", 1)[1])
    return used_modules


def directory_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def remove_path_if_exists(path: Path) -> bool:
    if not path.exists():
        return False
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    return True


def cleanup_empty_directories(path: Path) -> None:
    current = path
    while current.exists() and current.is_dir():
        try:
            next(current.iterdir())
            break
        except StopIteration:
            current.rmdir()
            current = current.parent


def optimize_qt_runtime(
    build_config: BuildConfig,
    *,
    used_qt_modules: set[str],
) -> tuple[int, list[str]]:
    """按配置移除源码扫描结果中明显未使用的 Qt 运行库文件。"""
    if not build_config.qt.binding or not build_config.qt.runtime_root:
        return 0, []

    runtime_root = build_config.dist_dir / build_config.qt.runtime_root
    if not runtime_root.exists():
        return 0, []

    removed_items: list[str] = []
    before_bytes = directory_size_bytes(build_config.dist_dir)

    for rule in build_config.qt.trim_rules:
        if build_config.qt.keep_virtual_keyboard and rule.name.lower() == "virtualkeyboard":
            continue
        if used_qt_modules & rule.markers:
            continue
        for relative_target in rule.targets:
            target = runtime_root / relative_target
            cleanup_anchor = target.parent
            if remove_path_if_exists(target):
                removed_items.append(str(target.relative_to(build_config.dist_dir)))
                cleanup_empty_directories(cleanup_anchor)

    if build_config.qt.translations_dir:
        translations_dir = build_config.dist_dir / build_config.qt.translations_dir
        if translations_dir.is_dir():
            keep_files = {f"qt_{language}.qm" for language in build_config.qt.keep_languages}
            keep_files.update({f"qtbase_{language}.qm" for language in build_config.qt.keep_languages})
            for translation in translations_dir.iterdir():
                if translation.is_file() and translation.name not in keep_files:
                    translation.unlink()
                    removed_items.append(str(translation.relative_to(build_config.dist_dir)))
            cleanup_empty_directories(translations_dir)

    after_bytes = directory_size_bytes(build_config.dist_dir)
    return max(0, before_bytes - after_bytes), removed_items


def resolve_iscc_path() -> Path:
    for candidate in ("iscc.exe", "iscc"):
        tool = shutil.which(candidate)
        if tool:
            return Path(tool).resolve()
    for candidate in INNO_SETUP_CANDIDATES:
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError("Inno Setup compiler not found: iscc.exe")


def build_installer(app_name: str, app_version: str, installer_script: Path, project_root: Path) -> None:
    iscc = resolve_iscc_path()
    print_step("Building installer")
    run_command(
        [
            str(iscc),
            f"/DAppName={app_name}",
            f"/DAppVersion={app_version}",
            str(installer_script),
        ],
        cwd=project_root,
    )


def verify_startup(exe_path: Path) -> None:
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    logs_dir = Path(tempfile.mkdtemp(prefix="adbrun-startup-logs-"))
    env["ADBRUN_LOGS_DIR"] = str(logs_dir)
    process = subprocess.Popen([str(exe_path)], env=env)
    try:
        time.sleep(10)
        if process.poll() is not None:
            raise RuntimeError(f"Startup verification failed with exit code {process.returncode}")
        startup_logs = list(logs_dir.glob("adb_terminal_*.log")) if logs_dir.is_dir() else []
        if not startup_logs:
            raise RuntimeError("Startup verification failed: no session log was created.")
        prompt_detected = False
        for log_path in startup_logs:
            try:
                log_text = log_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "[shell exited:" in log_text or "Shell session exited" in log_text:
                raise RuntimeError(f"Shell startup verification failed, see log: {log_path}")
            if "prompt detected after" in log_text or "Shell bootstrap prompt detected" in log_text:
                prompt_detected = True
            if "Shell session readiness deadline exceeded" in log_text or "Shell session start timed out" in log_text:
                raise RuntimeError(f"Shell startup verification timed out, see log: {log_path}")
        if not prompt_detected:
            raise RuntimeError(
                f"Shell startup verification failed: prompt was not detected in {logs_dir}"
            )
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        shutil.rmtree(logs_dir, ignore_errors=True)


def format_mb(size_bytes: int) -> str:
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def render_artifact_path(
    path: Path | None,
    app_name: str,
    app_version: str,
) -> Path | None:
    """展开发布元数据里的占位符，不解释其它花括号。"""
    if path is None:
        return None
    rendered = str(path).replace("{name}", app_name).replace("{version}", app_version)
    return Path(rendered)


def resolve_app_metadata(build_config: BuildConfig) -> tuple[str, str]:
    """优先从配置读取应用名和版本号，不足时再尝试从元数据模块导入。"""
    app_name = build_config.app_name
    app_version = build_config.app_version

    if (app_name and app_version) or not build_config.metadata.module:
        return app_name, app_version

    sys.path.insert(0, str(build_config.project_root))
    module = importlib.import_module(build_config.metadata.module)

    if not app_name:
        app_name = as_clean_str(getattr(module, build_config.metadata.name_attr, ""))
    if not app_version:
        app_version = as_clean_str(getattr(module, build_config.metadata.version_attr, ""))
    return app_name, app_version


def main() -> int:
    args = parse_args()
    config_path = Path(args.config).expanduser().resolve()
    base_config = load_build_config(config_path)
    build_config = build_runtime_config(base_config, args)
    python_exe = resolve_python_exe(args.python_exe, build_config.default_python_exe, build_config.project_root)

    app_name, app_version = resolve_app_metadata(build_config)
    if not app_name or not app_version:
        raise ValueError(
            "App name/version are empty. Set [app].name/[app].version in build_release.toml "
            "or configure [metadata] to import them from your project."
        )
    installer_output = render_artifact_path(
        build_config.installer_output,
        app_name,
        app_version,
    )

    if not build_config.spec_file.is_file():
        raise FileNotFoundError(f"Spec file not found: {build_config.spec_file}")
    if not args.skip_installer:
        if build_config.installer_script is None:
            raise ValueError("Installer is enabled, but installer_script is empty in build_release.toml")
        if not build_config.installer_script.is_file():
            raise FileNotFoundError(f"Inno Setup script not found: {build_config.installer_script}")

    print_step(f"Using config: {build_config.config_path}")
    print_step("Detected Qt modules in source")
    used_qt_modules = discover_used_qt_modules(build_config.source_paths, build_config.qt.binding)
    print(", ".join(sorted(used_qt_modules)) or "(none)", flush=True)

    # 先清理旧产物，避免本次打包结果和上一次残留文件混在一起。
    clean_outputs(build_config.clean_paths, args.no_clean)

    print_step("Building PyInstaller distribution")
    run_command(
        [
            str(python_exe),
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            str(build_config.spec_file),
        ],
        cwd=build_config.project_root,
    )

    # 在 PyInstaller 完成后再裁剪，这样配置文件不用和 hook 细节强耦合。
    saved_bytes, removed_items = optimize_qt_runtime(build_config, used_qt_modules=used_qt_modules)
    print_step(f"Slimmed Qt runtime by {format_mb(saved_bytes)}")
    if removed_items:
        print(f"Removed {len(removed_items)} runtime items", flush=True)

    if args.verify_startup:
        print_step("Verifying startup")
        verify_startup(build_config.exe_path)

    if not args.skip_installer and build_config.installer_script is not None:
        build_installer(app_name, app_version, build_config.installer_script, build_config.project_root)

    dist_size = directory_size_bytes(build_config.dist_dir)
    print_step(f"{build_config.dist_dir} size: {format_mb(dist_size)}")
    if not args.skip_installer and installer_output and installer_output.is_file():
        installer_size = installer_output.stat().st_size
        print_step(f"Installer: {installer_output} ({format_mb(installer_size)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
