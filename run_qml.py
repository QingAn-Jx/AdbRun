"""
ADBRUN 产品入口（QML 工作台）。

运行：
  python run_qml.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _app_root() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass))
        candidates.append(exe_dir)
        candidates.append(exe_dir / "_internal")
        for candidate in candidates:
            if (candidate / "qml" / "main.qml").exists():
                return candidate
        return exe_dir
    return ROOT


def main() -> int:
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    # 在 Windows 上把 Qt Quick 固定到 D3D11 RHI。这台机器上 Qt 6.11 的默认后端
    # 启动后不久会在 Qt6Qml.dll 里访问冲突，而 D3D11 仍保持原来的硬件渲染外观。
    # 保留可覆盖，方便本机排查和打包构建。
    os.environ.setdefault("QT_QUICK_BACKEND", "rhi")
    os.environ.setdefault("QSG_RHI_BACKEND", "d3d11")

    from PySide6.QtCore import QUrl, Qt, QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
    from PySide6.QtWidgets import QApplication

    from backend.app_controller import AppController
    from backend.automation_list_model import AutomationListModel
    from backend.device_list_model import DeviceListModel
    from backend.quick_command_list_model import QuickCommandListModel
    from backend.self_check_list_model import SelfCheckListModel
    from backend.terminal.paint_item import TerminalPaintItem
    from backend.terminal_host import TerminalHost
    from qml_theme import Theme, apply_win_shell, install_ui_font
    from terminal_app.app_meta import APP_ICON_PATH, APP_NAME, APP_VERSION
    from terminal_app.shell.controller import ShellController

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    try:
        from PySide6.QtQuick import QQuickWindow

        QQuickWindow.setDefaultAlphaBuffer(False)
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(f"{APP_NAME} (QML)")
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_NAME)
    app.setQuitOnLastWindowClosed(True)
    if APP_ICON_PATH.is_file():
        app.setWindowIcon(QIcon(str(APP_ICON_PATH)))

    install_ui_font(app)

    theme = Theme(app)
    controller = AppController(app)
    devices_model = DeviceListModel(app)
    quick_model = QuickCommandListModel(app)
    self_check_model = SelfCheckListModel(app)
    automation_model = AutomationListModel(app)
    shell = ShellController(app)
    terminal_host = TerminalHost(app)

    # 首次绘制前先套用终端配色。把默认槽色钉在外壳炭灰上，
    # 工作台打开时不再是一块深蓝空洞。
    try:
        terminal_host.apply_chrome_well(str(getattr(theme, "terminalWellHex", "") or ""))
    except Exception:
        pass
    terminal_host.apply_scheme_for_dark(bool(getattr(theme, "isDark", True)))

    controller.bind(
        shell,
        terminal_host,
        devices_model,
        quick_model,
        self_check_model=self_check_model,
        automation_model=automation_model,
    )

    # 立刻在工作线程上拉起 ConPTY，让第一条真实提示符尽快出现；
    # 画布会锁到那条提示符到达为止。
    try:
        controller.bootstrap(start_shell=True)
    except Exception as exc:
        print("bootstrap failed:", exc, file=sys.stderr)

    qmlRegisterType(TerminalPaintItem, "AdbRun.Terminal", 1, 0, "TerminalPaintItem")

    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("Theme", theme)
    ctx.setContextProperty("App", controller)
    ctx.setContextProperty("Terminal", terminal_host)

    base = _app_root()
    product_qml = base / "qml"
    engine.addImportPath(str(product_qml))
    engine.load(QUrl.fromLocalFile(str(product_qml / "main.qml")))
    if not engine.rootObjects():
        print("Failed to load", product_qml / "main.qml", file=sys.stderr)
        return 1

    root = engine.rootObjects()[0]
    apply_win_shell(root, theme, app)

    # 主题模式 / 种子色 → 终端槽色 + 配色方案
    def _sync_terminal_well():
        try:
            terminal_host.apply_chrome_well(
                str(getattr(theme, "terminalWellHex", "") or "")
            )
        except Exception:
            pass

    def _on_theme():
        _sync_terminal_well()
        is_dark = bool(getattr(theme, "isDark", True))
        controller.on_theme_changed(is_dark)

    try:
        if hasattr(theme, "isDarkChanged"):
            theme.isDarkChanged.connect(_on_theme)
        elif hasattr(theme, "modeChanged"):
            theme.modeChanged.connect(_on_theme)
        if hasattr(theme, "changed"):
            theme.changed.connect(_sync_terminal_well)
    except Exception:
        pass

    def _after_ui():
        try:
            controller.on_workspace_visibility()
        except Exception as exc:
            print("terminal prepare failed:", exc, file=sys.stderr)
        controller.notifyLayoutChanged()
        controller.focusTerminal()

    QTimer.singleShot(0, _after_ui)
    QTimer.singleShot(0, controller.startInitialShellSession)

    def _shutdown():
        try:
            controller.shutdown()
        except Exception as exc:
            print("shutdown failed:", exc, file=sys.stderr)

    app.aboutToQuit.connect(_shutdown)

    # 不要从 Python 连接 Window.closing：QQuickCloseEvent* 在 PySide 槽里
    # 无法转换（TypeError）。退出和收尾交给 QML main.qml 的 onClosing 与
    # aboutToQuit；工具终端没有任务栏入口。

    app._qml_engine = engine  # noqa: SLF001
    app._theme = theme  # noqa: SLF001
    app._controller = controller  # noqa: SLF001
    app._shell = shell  # noqa: SLF001
    app._terminal_host = terminal_host  # noqa: SLF001
    code = app.exec()
    _shutdown()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
