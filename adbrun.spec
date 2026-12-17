# -*- mode: python ; coding: utf-8 -*-
"""ADBRUN 的 PyInstaller 规格，QML 入口是 run_qml.py。

裁剪策略对齐 BeautifulCom：保留 QtQuick、Basic、GraphicalEffects，
去掉 WebEngine、Quick3D、多余的 Controls 样式和用不到的插件。
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules, copy_metadata

PROJECT_ROOT = Path.cwd()
ICON_PATH = PROJECT_ROOT / "favicon.ico"

# 业务数据（quick_commands、self_check 等）不能打进安装包。
# 安装包。用户从数据库下载，首次使用时写入本地 JSON。
datas = [
    (str(PROJECT_ROOT / "favicon.ico"), "."),
]
try:
    datas += copy_metadata("pywinpty")
except Exception:
    pass

binaries = collect_dynamic_libs("winpty")
# collect_dynamic_libs 只打包 DLL。ConPTY 需要 OpenConsole.exe 紧挨
# conpty.dll，Ctrl+C 和控制台控制事件才能传到子进程。WinPTY
# 后端需要 winpty-agent.exe 紧挨 winpty.dll。
try:
    import winpty as _winpty_pkg

    _winpty_dir = Path(_winpty_pkg.__file__).resolve().parent
    for _name in ("OpenConsole.exe", "winpty-agent.exe"):
        _src = _winpty_dir / _name
        if _src.is_file():
            binaries.append((str(_src), "winpty"))
except Exception:
    pass

QML_DIR = PROJECT_ROOT / "qml"
if QML_DIR.is_dir():
    datas.append((str(QML_DIR), "qml"))

ENTRY_SCRIPT = "run_qml.py"
HIDDENIMPORTS = [
    "winpty",
    "qml_theme",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickControls2",
    "PySide6.QtSvg",
    "PySide6.QtOpenGL",
    "PySide6.QtNetwork",
    "shiboken6",
]
HIDDENIMPORTS += collect_submodules("backend")
HIDDENIMPORTS += collect_submodules("winpty")

# 不要排除 PySide6.QtOpenGL，QtQuick 需要 Qt6OpenGL.dll。
excludes = [
    "OpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtTest",
    "PySide6.QtVirtualKeyboard",
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "numpy.testing",
]


def _drop_collected_item(item):
    parts = [str(part).replace("\\", "/") for part in item]
    joined = "\n".join(parts)
    filenames = [Path(part).name for part in parts]

    if "/PySide6/translations/" in joined:
        return True
    if any(part.endswith("/PySide6/opengl32sw.dll") for part in parts):
        return True

    # Qt6Quick 依赖 Qt6OpenGL.dll，不要丢掉。
    blocked_pyside_files = (
        "Qt6OpenGLWidgets",
        "Qt6Pdf",
        "Qt6PdfQuick",
        "Qt6Test",
        "Qt6VirtualKeyboard",
        "Qt6WebEngine",
        "Qt6WebEngineCore",
        "Qt6WebEngineWidgets",
        "Qt6WebView",
        "Qt6WebChannel",
        "Qt6WebChannelQuick",
        "Qt6Charts",
        "Qt6ChartsQml",
        "Qt6DataVisualization",
        "Qt6DataVisualizationQml",
        "Qt6Graphs",
        "Qt6Location",
        "Qt6Multimedia",
        "Qt6MultimediaQuick",
        "Qt6Positioning",
        "Qt6PositioningQuick",
        "Qt6RemoteObjects",
        "Qt6RemoteObjectsQml",
        "Qt6Scxml",
        "Qt6ScxmlQml",
        "Qt6Sensors",
        "Qt6SensorsQuick",
        "Qt6SpatialAudio",
        "Qt6StateMachine",
        "Qt6StateMachineQml",
        "Qt6TextToSpeech",
        "Qt6Quick3D",
        "Qt63D",
        "Qt6Labs",
        "Qt6QuickTimeline",
        "Qt6QuickVectorImage",
        "Qt6QuickControls2Imagine",
        "Qt6QuickControls2Fusion",
        "Qt6QuickControls2Material",
        "Qt6QuickControls2Universal",
        "Qt6QuickControls2Windows",
        "Qt6QuickControls2FluentWinUI3",
        "QtOpenGLWidgets",
        "QtPdf",
        "QtTest",
        "QtWebEngine",
    )
    if "/PySide6/" in joined and any(
        name.startswith(blocked_pyside_files) for name in filenames
    ):
        return True

    blocked_plugin_parts = (
        "/PySide6/plugins/generic/",
        "/PySide6/plugins/networkinformation/",
        "/PySide6/plugins/platforminputcontexts/",
        "/PySide6/plugins/multimedia/",
        "/PySide6/plugins/position/",
        "/PySide6/plugins/sensors/",
        "/PySide6/plugins/sqldrivers/",
        "/PySide6/plugins/webview/",
    )
    if any(part in joined for part in blocked_plugin_parts):
        return True

    blocked_platform_plugins = (
        "/PySide6/plugins/platforms/qdirect2d.dll",
        "/PySide6/plugins/platforms/qminimal.dll",
    )
    if any(any(path.endswith(part) for path in parts) for part in blocked_platform_plugins):
        return True

    blocked_image_plugins = (
        "/PySide6/plugins/imageformats/qicns.dll",
        "/PySide6/plugins/imageformats/qtiff.dll",
        "/PySide6/plugins/imageformats/qwebp.dll",
        "/PySide6/plugins/imageformats/qpdf.dll",
    )
    if any(any(path.endswith(part) for path in parts) for part in blocked_image_plugins):
        return True

    if "/PySide6/qml/" in joined:
        keep_prefixes = (
            "/PySide6/qml/QtQml",
            "/PySide6/qml/QtQuick",
            "/PySide6/qml/Qt",
            "/PySide6/qml/QML",
            "/PySide6/qml/Qt5Compat",
        )
        drop_sub = (
            "/PySide6/qml/QtQuick3D",
            "/PySide6/qml/QtQuick/VirtualKeyboard",
            "/PySide6/qml/QtQuick/Scene2D",
            "/PySide6/qml/QtQuick/Scene3D",
            "/PySide6/qml/QtQuick/Particles",
            "/PySide6/qml/QtQuick/Effects",
            "/PySide6/qml/QtQuick/Dialogs",
            "/PySide6/qml/QtWebEngine",
            "/PySide6/qml/QtWebView",
            "/PySide6/qml/QtCharts",
            "/PySide6/qml/QtDataVisualization",
            "/PySide6/qml/QtMultimedia",
            "/PySide6/qml/QtSensors",
            "/PySide6/qml/QtTest",
            "/PySide6/qml/Qt3D",
            "/PySide6/qml/QtGraphs",
            "/PySide6/qml/QtLocation",
            "/PySide6/qml/QtPositioning",
            "/PySide6/qml/QtTextToSpeech",
            "/PySide6/qml/QtWebSockets",
            "/PySide6/qml/QtWebChannel",
            "/PySide6/qml/QtRemoteObjects",
            "/PySide6/qml/QtScxml",
        )
        if any(p in joined for p in drop_sub):
            return True
        if not any(p in joined for p in keep_prefixes):
            return True

    return False


a = Analysis(
    [ENTRY_SCRIPT],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=HIDDENIMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
a.binaries = [item for item in a.binaries if not _drop_collected_item(item)]
a.datas = [item for item in a.datas if not _drop_collected_item(item)]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ADBRUN",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_PATH),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ADBRUN",
)
