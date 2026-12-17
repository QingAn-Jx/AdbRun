"""QML 的 App 门面——只暴露槽和属性；业务留在 terminal_app / backend 存储里。"""

from __future__ import annotations

import json
import os
import time
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any

from datetime import datetime, timedelta
from backend.command_correction import CommandCorrectionIndex

from PySide6.QtCore import QObject, Property, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog

from terminal_app.app_meta import APP_LOGS_DIR_PATH, APP_NAME, APP_VERSION, APP_USER_DATA_ROOT_PATH
from terminal_app.config.app_config import app_config_path, load_app_section, save_app_section, write_json_payload
from terminal_app.devices.adb import (
    AdbDevice,
    AdbStatus,
    apply_windows_registry_environment,
    detect_adb_status,
    friendly_adb_restart_message,
    read_windows_registry_path,
    restart_adb_daemon,
)
from terminal_app.session.log import SessionLogger
from terminal_app.shell.controller import DeviceRefreshWorker
from terminal_app.devices.command_prefix import (
    ADB_GLOBAL_OPTIONS_WITH_VALUE,
    ADB_HOST_COMMAND_TOKENS,
    COMMAND_PREFIX_NAMES_SETTINGS_KEY,
    DEFAULT_COMMAND_PREFIX_NAMES_TEXT,
    DEFAULT_SEND_PREFIX_1_TEXT,
    DEFAULT_SEND_PREFIX_2_TEXT,
    DEFAULT_TARGET_DEVICE_SETTINGS_KEY,
    SEND_PREFIX_1_ACTIVE_SETTINGS_KEY,
    SEND_PREFIX_1_ENABLED_SETTINGS_KEY,
    SEND_PREFIX_1_TEXT_SETTINGS_KEY,
    SEND_PREFIX_2_ACTIVE_SETTINGS_KEY,
    SEND_PREFIX_2_ENABLED_SETTINGS_KEY,
    SEND_PREFIX_2_TEXT_SETTINGS_KEY,
    build_command_prefix_re,
    format_command_prefix_names,
    parse_command_prefix_names,
)

from backend.dialog_bridge import DialogBridge
from backend.automation_runner import AutomationRunner
from backend.quick_command_store import (
    BUILTIN_PARAMETER_NAMES,
    PARAM_PLACEHOLDER_RE,
    QuickCommandStore,
    apply_parameter_transform,
    normalize_group_names,
    parameter_definitions_from_payload,
    parse_parameter_placeholder,
    remap_step_descriptions,
    substitute_parameters,
)
from backend.self_check_report import SelfCheckReportBuilder
from backend.self_check_runner import SelfCheckRunner
from backend.self_check_store import SelfCheckStore
from backend.power_keep_awake import disable_keep_awake, enable_keep_awake
from terminal_app.self_check.models import (
    SELF_CHECK_RESULT_TEXT,
    safe_text,
    self_check_item_steps,
    summarize_self_check_steps,
)
from terminal_app.self_check.yaml_io import (
    YAML_SUFFIXES,
    SelfCheckYamlError,
    dump_self_check_yaml,
    load_self_check_yaml,
)

CONFIG_BUNDLE_TYPE = "adbrun_config_bundle"
CONFIG_BUNDLE_VERSION = 1
TERMINAL_PASTE_CONFIRM_SETTINGS_KEY = "terminal_paste_confirm_enabled"
TAB_COMPLETE_INCLUDE_COMPOSITE_SETTINGS_KEY = "tab_complete_include_composite"
COMMAND_CORRECTION_SETTINGS_KEY = "command_correction_enabled"
KEEP_AWAKE_SETTINGS_KEY = "keep_awake_enabled"
ADB_IP_PLACEHOLDER_SETTINGS_KEY = "adb_ip_placeholder_value"
PARAMETER_LAST_BROWSE_DIRECTORY_SETTINGS_KEY = "parameter_browse_last_dir"
PARAMETER_FILE_BROWSE_DIRECTORY_SETTINGS_KEY = "parameter_file_browse_last_dir"
PARAMETER_DIRECTORY_BROWSE_DIRECTORY_SETTINGS_KEY = "parameter_directory_browse_last_dir"
TERMINAL_HIGHLIGHTING_SETTINGS_KEY = "terminal_highlighting"
# 左右侧栏的展开状态 / 宽度存在设置里，QML 壳每次启动读同一份键。
CONTEXT_SIDEBAR_EXPANDED_SETTINGS_KEY = "context_sidebar_expanded"
QUICK_COMMAND_SIDEBAR_EXPANDED_SETTINGS_KEY = "quick_command_sidebar_expanded"
QUICK_COMMAND_SIDEBAR_WIDTH_SETTINGS_KEY = "quick_command_sidebar_width"
QUICK_COMMAND_DRAG_SORT_SETTINGS_KEY = "quick_command_drag_sort_enabled"
QUICK_COMMAND_PANEL_MIN_WIDTH = 300


def _self_check_payload_has_command(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    if safe_text(payload.get("command")):
        return True
    steps = payload.get("steps")
    if not isinstance(steps, list):
        return False
    return any(
        isinstance(step, dict) and bool(safe_text(step.get("command")))
        for step in steps
    )
_EXPORT_CREDENTIAL_FIELD_NAMES = frozenset(
    {
        "password",
        "username",
        "account",
        "token",
        "access_token",
        "secret",
        "api_key",
        "admin_key",
        "ciphertext",
        "nonce",
        "tag",
        "salt",
    }
)

if TYPE_CHECKING:
    from backend.automation_list_model import AutomationListModel
    from backend.device_list_model import DeviceListModel
    from backend.quick_command_list_model import QuickCommandListModel
    from backend.self_check_list_model import SelfCheckListModel
    from backend.terminal_host import TerminalHost
    from terminal_app.shell.controller import ShellController


def _resolve_active_target_serial(
    online_serials: set[str],
    candidate: str,
) -> str:
    """点过的设备继续当目标。只有这个序列号不在了才丢掉。"""
    normalized = str(candidate or "").strip()
    if normalized in online_serials:
        return normalized
    if len(online_serials) == 1:
        return next(iter(online_serials))
    return ""


class AdbServerRestartWorker(QObject):
    """刷新当前 PATH，重新找 adb，再在 UI 线程外 kill/start-server。"""

    finished = Signal(bool, str, object, object)  # 成功、消息、设备、状态

    def __init__(self, search_path: str = "", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._search_path = search_path

    @Slot()
    def run(self) -> None:
        apply_windows_registry_environment()
        search_path = self._search_path or read_windows_registry_path()
        status = detect_adb_status(search_path, include_drive_scan=False)
        executable = str(status.path or "").strip()
        if not executable:
            self.finished.emit(
                False,
                "未找到 ADB，请先检测或把 platform-tools 加入 PATH",
                (),
                status,
            )
            return
        ok, message, devices = restart_adb_daemon(executable)
        self.finished.emit(ok, message, devices, status)


class AppController(QObject):
    """产品 QML 的上下文属性 `App`。"""

    workspacePageChanged = Signal()
    leftPanelVisibleChanged = Signal()
    rightPanelVisibleChanged = Signal()
    quickCommandPanelWidthChanged = Signal()
    statusMessageChanged = Signal()
    promptStatusChanged = Signal()
    commandRunningChanged = Signal()
    canInterruptChanged = Signal()
    currentCommandChanged = Signal()
    adbFoundChanged = Signal()
    adbPathChanged = Signal()
    deviceCountChanged = Signal()
    defaultTargetSerialChanged = Signal()
    quickCommandFilterChanged = Signal()
    quickCommandViewModeChanged = Signal()
    quickCommandDragSortEnabledChanged = Signal()
    quickCommandCountChanged = Signal()
    quickCommandSelectedCountChanged = Signal()
    terminalSchemeChanged = Signal()
    terminalSchemeLabelsChanged = Signal()
    configPathsChanged = Signal()
    terminalPasteConfirmChanged = Signal()
    tabCompleteIncludeCompositeChanged = Signal()
    commandCorrectionEnabledChanged = Signal()
    commandCorrectionLibraryChanged = Signal()
    keepAwakeEnabledChanged = Signal()
    adbIpPlaceholderChanged = Signal()
    commandPrefixNamesChanged = Signal()
    sendPrefix1EnabledChanged = Signal()
    sendPrefix1TextChanged = Signal()
    sendPrefix1ActiveChanged = Signal()
    sendPrefix2EnabledChanged = Signal()
    sendPrefix2TextChanged = Signal()
    sendPrefix2ActiveChanged = Signal()
    loopSendActiveChanged = Signal()
    loopSendProgressChanged = Signal()
    loopSendDialogRequested = Signal(str)
    scheduledSendActiveChanged = Signal()
    scheduledSendCountChanged = Signal()
    scheduledSendNextTextChanged = Signal()
    scheduledSendDialogRequested = Signal(str)
    queueLengthChanged = Signal()
    toastRequested = Signal(str, str)
    busyOverlayRequested = Signal(str, str)  # 参数：(title, message)
    busyOverlayClosed = Signal()

    def getDialogs(self):
        return self._dialogs

    dialogs = Property(QObject, getDialogs, constant=True)
    modalDialogOpenChanged = Signal()

    selfCheckProfileLabelsChanged = Signal()
    selfCheckProfileIndexChanged = Signal()
    selfCheckItemCountChanged = Signal()
    selfCheckEnabledCountChanged = Signal()
    selfCheckActiveChanged = Signal()
    selfCheckStatusTextChanged = Signal()
    selfCheckPassedCountChanged = Signal()
    selfCheckFailedCountChanged = Signal()
    selfCheckCanExportChanged = Signal()
    selfCheckRunIndexChanged = Signal()
    selfCheckRunTotalChanged = Signal()
    selfCheckRunNameChanged = Signal()
    automationActiveChanged = Signal()
    automationStatusTextChanged = Signal()
    automationSourceTitleChanged = Signal()
    automationSourceMetaChanged = Signal()
    automationCaseCountChanged = Signal()
    automationPassedCountChanged = Signal()
    automationFailedCountChanged = Signal()
    automationCanExportChanged = Signal()
    automationNoticeChanged = Signal()
    automationNoticeToneChanged = Signal()
    # 不阻塞的更新下载进度（QML UpdateProgressDialog）
    updateDownloadShowRequested = Signal(str, str, bool, bool)  # 参数：(title, message, can_cancel, show_install)
    updateDownloadProgress = Signal(int, int)  # 参数：(received, total)
    updateDownloadFinished = Signal(bool, str)  # 参数：(success, message)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._workspace_page = "terminal"
        self._modal_dialog_open = False
        self._left_panel_visible = self._load_bool_setting(
            CONTEXT_SIDEBAR_EXPANDED_SETTINGS_KEY, True
        )
        self._right_panel_visible = self._load_bool_setting(
            QUICK_COMMAND_SIDEBAR_EXPANDED_SETTINGS_KEY, True
        )
        self._quick_command_panel_width = self._load_int_setting(
            QUICK_COMMAND_SIDEBAR_WIDTH_SETTINGS_KEY,
            QUICK_COMMAND_PANEL_MIN_WIDTH,
            min_value=QUICK_COMMAND_PANEL_MIN_WIDTH,
            max_value=720,
        )
        # 离开终端页时记住侧栏状态。
        self._terminal_left_panel_visible = self._left_panel_visible
        self._terminal_right_panel_visible = self._right_panel_visible
        self._status_message = "ADB 待检测 · 等待 Shell"
        self._prompt_status = "等待 Shell"
        self._command_running = False
        self._can_interrupt = False
        self._current_command = "—"
        self._adb_found = False
        self._adb_path = ""
        self._device_count = 0
        # 存下来的序列号只是候选，要等第一次设备扫描确认它在线。
        # 一启动就暴露它，设备列表还是空的就会报出一个目标。
        self._default_target_serial = ""
        self._pending_default_target_serial = self._load_default_target_serial()
        self._shell = None
        self._terminal_host = None
        self._devices_model = None
        self._quick_model: QuickCommandListModel | None = None
        self._quick_store = QuickCommandStore(self)
        self._command_correction_index = None
        self._dismissed_command_corrections: set[str] = set()
        self._quick_store.changed.connect(self._invalidate_command_corrections)
        self._command_correction_enabled = self._load_bool_setting(COMMAND_CORRECTION_SETTINGS_KEY, True)
        self._quick_filter = ""
        self._quick_view_mode = "commands"  # 指令 | 历史 | 收藏
        self._quick_command_drag_sort_enabled = self._load_bool_setting(
            QUICK_COMMAND_DRAG_SORT_SETTINGS_KEY, True
        )
        self._tab_complete_include_composite = self._load_bool_setting(
            TAB_COMPLETE_INCLUDE_COMPOSITE_SETTINGS_KEY, False
        )
        self._quick_command_count = 0
        self._keep_awake_enabled = self._load_bool_setting(
            KEEP_AWAKE_SETTINGS_KEY, False
        )
        if self._keep_awake_enabled and not self._apply_keep_awake_state(True):
            self._keep_awake_enabled = False
            self._persist_bool_setting(KEEP_AWAKE_SETTINGS_KEY, False)
        self._adb_ip_placeholder_value = self._load_string_setting(
            ADB_IP_PLACEHOLDER_SETTINGS_KEY, ""
        ).strip()
        self._command_prefix_names_text = format_command_prefix_names(
            parse_command_prefix_names(
                self._load_string_setting(
                    COMMAND_PREFIX_NAMES_SETTINGS_KEY,
                    DEFAULT_COMMAND_PREFIX_NAMES_TEXT,
                )
            )
        )
        self._command_prefix_re = build_command_prefix_re(
            parse_command_prefix_names(self._command_prefix_names_text)
        )
        self._send_prefix_1_enabled = self._load_bool_setting(
            SEND_PREFIX_1_ENABLED_SETTINGS_KEY, False
        )
        self._send_prefix_1_text = self._normalize_send_prefix_text(
            self._load_string_setting(
                SEND_PREFIX_1_TEXT_SETTINGS_KEY,
                DEFAULT_SEND_PREFIX_1_TEXT,
            ),
            DEFAULT_SEND_PREFIX_1_TEXT,
        )
        self._send_prefix_1_active = self._load_bool_setting(
            SEND_PREFIX_1_ACTIVE_SETTINGS_KEY, False
        )
        self._send_prefix_2_enabled = self._load_bool_setting(
            SEND_PREFIX_2_ENABLED_SETTINGS_KEY, False
        )
        self._send_prefix_2_text = self._normalize_send_prefix_text(
            self._load_string_setting(
                SEND_PREFIX_2_TEXT_SETTINGS_KEY,
                DEFAULT_SEND_PREFIX_2_TEXT,
            ),
            DEFAULT_SEND_PREFIX_2_TEXT,
        )
        self._send_prefix_2_active = self._load_bool_setting(
            SEND_PREFIX_2_ACTIVE_SETTINGS_KEY, False
        )
        self._sync_send_prefix_active_state()
        self._command_queue: deque[str] = deque()
        self._queue_timer = QTimer(self)
        self._queue_timer.setSingleShot(True)
        self._queue_timer.timeout.connect(self._drain_command_queue)
        self._bootstrapped = False
        self._initial_shell_started = False
        self._shell_ready_watchdog = QTimer(self)
        self._shell_ready_watchdog.setSingleShot(True)
        self._shell_ready_watchdog.setInterval(250)
        self._shell_ready_watchdog.timeout.connect(self._on_shell_ready_timeout)
        # Ctrl+C 只给子进程发信号。再按一次就再发一次。
        # 重建 shell 走 restartSession()，绝不走中断路径：
        # logcat 刷屏停掉之后，内容必须还留在屏幕上。
        self._shell_start_trace_active = False
        self._shell_start_trace_output_seen = False
        self._shell_start_trace_started_at = 0.0
        self._shell_start_trace_restart = False
        self._layout_notify_timer = QTimer(self)
        self._layout_notify_timer.setSingleShot(True)
        # 侧栏收起大约 220ms。等栏宽稳住再通知，终端只在最终宽度重排一次，而不是每一帧都重排。
        self._layout_notify_timer.setInterval(240)
        self._layout_notify_timer.timeout.connect(self._flush_layout_notify)
        self._device_refresh_thread: QThread | None = None
        self._device_refresh_worker: DeviceRefreshWorker | None = None
        self._device_refresh_generation = 0
        self._device_refresh_pending = False
        self._device_refresh_silent = True
        self._device_refresh_silent_by_gen: dict[int, bool] = {}

        # 终端配色 + 自动化循环
        self._terminal_scheme = self._load_stored_terminal_scheme()
        self._terminal_scheme_labels: list[str] = []
        self._terminal_scheme_ids: list[str] = []
        # light / workbench 跟着外壳走。只有 graphite / matrix / … 算用户钉住的专用配色。
        self._scheme_user_pinned = self._is_specialty_terminal_scheme(
            self._terminal_scheme
        )
        self._loop_send_active = False
        self._loop_commands: list[str] = []
        self._loop_index = 0
        self._loop_round = 0
        self._loop_max_iterations = 0
        self._loop_interval_ms = 1000
        self._loop_last_interval_ms = 1000
        self._loop_last_count = 100
        self._loop_label = ""
        self._loop_timer = QTimer(self)
        self._loop_timer.setSingleShot(True)
        self._loop_timer.timeout.connect(self._loop_tick)
        self._loop_progress_text = ""
        self._loop_progress_timer = QTimer(self)
        self._loop_progress_timer.setInterval(100)
        self._loop_progress_timer.timeout.connect(self._refresh_loop_send_progress)
        self._loop_pending_stop = False
        self._pending_loop_commands: list[str] = []
        self._pending_loop_label = ""
        self._pending_loop_payloads: list[dict[str, Any]] = []
        self._pending_loop_entries: list[dict[str, Any]] = []
        self._pending_loop_show_command_interval = False
        self._loop_command_interval_ms = 0
        self._loop_last_command_interval_ms = 0
        self._loop_queue_items: list[tuple[str, int]] = []
        self._loop_next_delay_ms = 0
        self._loop_end_marker = ""
        self._loop_last_end_marker = ""
        self._loop_output_tail = ""
        self._loop_match_found = False
        self._loop_total_sent = 0
        self._load_loop_send_prefs()

        self._scheduled_tasks: list[dict[str, Any]] = []
        self._scheduled_next_id = 1
        self._scheduled_timer = QTimer(self)
        self._scheduled_timer.setSingleShot(True)
        self._scheduled_timer.timeout.connect(self._dispatch_due_scheduled_send)
        self._pending_scheduled_entries: list[dict[str, Any]] = []
        self._pending_scheduled_label = ""
        self._scheduled_last_datetime_iso = ""

        self.session_logger = SessionLogger(APP_LOGS_DIR_PATH, "qml01")
        self._retired_session_loggers: deque[SessionLogger] = deque()
        self._retired_session_loggers_by_id: dict[int, SessionLogger] = {}
        self._next_retired_session_log_sink_id = 1

        self._adb_restart_thread: QThread | None = None
        self._adb_restart_worker: AdbServerRestartWorker | None = None

        # 自检
        self._self_check_store = SelfCheckStore(self)
        self._self_check_runner = SelfCheckRunner(self)
        self._self_check_model: SelfCheckListModel | None = None
        self._self_check_profile_labels: list[str] = []
        self._self_check_profile_index = 0
        self._self_check_item_count = 0
        self._self_check_enabled_count = 0
        self._self_check_active = False
        self._self_check_status_text = "就绪"
        self._self_check_passed = 0
        self._self_check_failed = 0
        self._self_check_can_export = False
        self._self_check_run_index = 0
        self._self_check_run_total = 0
        self._self_check_run_name = ""

        # 自动化批量运行（CSV / 快捷指令驱动）
        self._automation_model: AutomationListModel | None = None
        self._automation_runner = AutomationRunner(self)
        self._automation_active = False
        self._automation_status_text = "先加载快捷指令或导入 CSV，再开始跑命令。"
        self._automation_source_title = ""
        self._automation_source_meta = ""
        self._automation_case_count = 0
        self._automation_passed = 0
        self._automation_failed = 0
        self._automation_can_export = False
        self._automation_notice = ""
        self._automation_notice_tone = "info"

        # QML 对话框桥（经事件循环同步等待）
        self._dialogs = DialogBridge(self)
        self._update_thread = None
        self._update_worker = None
        self._update_download_thread = None
        self._update_download_worker = None
        self._pending_update_info = None
        self._downloaded_installer_path = ""

        self._quick_store.changed.connect(self._rebuild_quick_command_model)
        self._quick_selected_count = 0
        self._self_check_store.changed.connect(self._rebuild_self_check_model)
        self._self_check_runner.activeChanged.connect(self._on_self_check_active_changed)
        self._self_check_runner.statusTextChanged.connect(self._on_self_check_status_changed)
        self._self_check_runner.progressChanged.connect(self._on_self_check_progress_changed)
        self._self_check_runner.itemUpdated.connect(self._on_self_check_item_updated)
        self._self_check_runner.finished.connect(self._on_self_check_finished)
        self._automation_runner.activeChanged.connect(self._on_automation_active_changed)
        self._automation_runner.statusTextChanged.connect(self._on_automation_status_changed)
        self._automation_runner.commandStarted.connect(self._on_automation_command_started)
        self._automation_runner.commandResult.connect(self._on_automation_command_result)
        self._automation_runner.finished.connect(self._on_automation_finished)
        self._automation_runner.errorOccurred.connect(self._on_automation_error)

    def bind(
        self,
        shell,
        terminal_host,
        devices_model,
        quick_model=None,
        self_check_model=None,
        automation_model=None,
    ) -> None:
        self._shell = shell
        self._terminal_host = terminal_host
        self._devices_model = devices_model
        if quick_model is not None:
            self._quick_model = quick_model
            try:
                quick_model.selectedCountChanged.connect(self._on_quick_selected_count_changed)
            except Exception:
                pass
        if self_check_model is not None:
            self._self_check_model = self_check_model
        if automation_model is not None:
            self._automation_model = automation_model

        terminal_host.ensure_terminal()
        terminal_host.commandSubmitted.connect(self._on_command_submitted)
        terminal_host.commandsPasted.connect(self._on_commands_pasted)
        terminal_host.interruptRequested.connect(self.interruptCommand)
        terminal_host.rawInputRequested.connect(self._on_raw_input)
        terminal_host.terminalResponseRequested.connect(self._on_terminal_response)
        terminal_host.terminalSizeChanged.connect(self._on_terminal_size_changed)

        shell.output_received.connect(self._on_output)
        shell.prompt_detected.connect(self._on_prompt)
        shell.replayed_command_echoed.connect(self._on_replayed_command_echoed)
        shell.session_finished.connect(self._on_session_finished)
        shell.session_error.connect(self._on_session_error)
        shell.startup_trace.connect(self._on_startup_trace)
        shell.adb_status_changed.connect(self._on_adb_status)
        shell.devices_changed.connect(self._on_devices)
        try:
            shell.retired_output_received.connect(self._append_retired_terminal_log_text)
            shell.retired_output_finished.connect(self._finish_retired_terminal_log)
        except Exception:
            pass

        self._self_check_runner.bind(shell, self._submit_self_check_command)
        self._automation_runner.bind(shell, self._submit_automation_command)

        self._refresh_scheme_catalog()
        self._apply_stored_terminal_highlighting()
        self._rebuild_quick_command_model()
        self._rebuild_self_check_model()

    def bootstrap(self, *, start_shell: bool = True) -> None:
        if self._bootstrapped:
            return
        self._bootstrapped = True
        if self._terminal_host is not None:
            self._terminal_host.set_workspace_visible(self._terminal_should_be_visible())
            self._apply_initial_terminal_scheme()
            self._apply_stored_terminal_highlighting()
        # 画布一直锁着，直到真正的 ConPTY 提示符出现。
        # 生成仍然马上开始，第一行提示符才不会慢。
        self._show_shell_connecting_state()
        if self._shell is not None:
            try:
                self._shell.warm_pty_runtime()
            except Exception:
                pass
        if start_shell:
            self.startInitialShellSession()

    @Slot(bool)
    def onThemeChanged(self, is_dark: bool) -> None:
        self.on_theme_changed(bool(is_dark))

    def on_theme_changed(self, is_dark: bool) -> None:
        if self._terminal_host is None:
            return
        # 界面的浅色 / 深色始终管着默认终端画布。
        # 专用配色只维持到下一次外壳主题切换。
        self._scheme_user_pinned = False
        self._terminal_host.apply_scheme_for_dark(bool(is_dark))
        applied = self._terminal_host.current_scheme()
        if self._terminal_scheme != applied:
            self._terminal_scheme = applied
            self._persist_terminal_scheme(applied)
            self.terminalSchemeChanged.emit()

    def on_workspace_visibility(self) -> None:
        if self._terminal_host is None:
            return
        self._terminal_host.set_workspace_visible(self._terminal_should_be_visible())

    def _terminal_should_be_visible(self) -> bool:
        return self._workspace_page == "terminal"

    def schedule_layout_sync(self) -> None:
        """面板折叠或外壳变化后，防抖同步几何。"""
        self._layout_notify_timer.start()

    def _flush_layout_notify(self) -> None:
        if self._terminal_host is not None:
            self._terminal_host.notify_layout_changed()

    def getAppName(self) -> str:
        return APP_NAME

    def getAppVersion(self) -> str:
        return APP_VERSION

    appName = Property(str, getAppName, constant=True)
    appVersion = Property(str, getAppVersion, constant=True)

    def getWorkspacePage(self) -> str:
        return self._workspace_page

    @Slot(str)
    def setWorkspacePage(self, page: str) -> None:
        page = (page or "terminal").strip() or "terminal"
        if page == "selfcheck":
            page = "automation"
        if self._workspace_page == page:
            return
        prev = self._workspace_page
        self._workspace_page = page
        self.workspacePageChanged.emit()
        labels = {
            "terminal": "终端",
            "appearance": "外观",
            "automation": "自动化",
            "selfcheck": "自动化",
            "config": "设置",
        }
        # 离开终端：页面过渡期间保持工作台外形。
        # 终端像素现在归 QML 管，切菜单只更新状态。
        if prev == "terminal" and page != "terminal":
            self._terminal_left_panel_visible = self._left_panel_visible
            self._terminal_right_panel_visible = self._right_panel_visible
            self.on_workspace_visibility()
        self.setStatusMessage(f"已切换到{labels.get(page, page)}")
        if page == "terminal":
            # 恢复上次离开终端时记住的侧栏。
            self.setLeftPanelVisible(bool(self._terminal_left_panel_visible))
            self.setRightPanelVisible(bool(self._terminal_right_panel_visible))
            QTimer.singleShot(0, self._return_to_terminal)
        else:
            self.on_workspace_visibility()

    workspacePage = Property(str, getWorkspacePage, setWorkspacePage, notify=workspacePageChanged)

    def getLeftPanelVisible(self) -> bool:
        return self._left_panel_visible

    @Slot(bool)
    def setLeftPanelVisible(self, visible: bool) -> None:
        visible = bool(visible)
        if self._left_panel_visible == visible:
            return
        self._left_panel_visible = visible
        if self._workspace_page == "terminal":
            self._terminal_left_panel_visible = visible
            self._persist_bool_setting(CONTEXT_SIDEBAR_EXPANDED_SETTINGS_KEY, visible)
        self.leftPanelVisibleChanged.emit()
        self.schedule_layout_sync()

    leftPanelVisible = Property(bool, getLeftPanelVisible, setLeftPanelVisible, notify=leftPanelVisibleChanged)

    def getRightPanelVisible(self) -> bool:
        return self._right_panel_visible

    @Slot(bool)
    def setRightPanelVisible(self, visible: bool) -> None:
        visible = bool(visible)
        if self._right_panel_visible == visible:
            return
        self._right_panel_visible = visible
        if self._workspace_page == "terminal":
            self._terminal_right_panel_visible = visible
            self._persist_bool_setting(QUICK_COMMAND_SIDEBAR_EXPANDED_SETTINGS_KEY, visible)
        self.rightPanelVisibleChanged.emit()
        self.schedule_layout_sync()

    rightPanelVisible = Property(bool, getRightPanelVisible, setRightPanelVisible, notify=rightPanelVisibleChanged)

    def getQuickCommandPanelWidth(self) -> int:
        return int(self._quick_command_panel_width)

    @Slot(int)
    def setQuickCommandPanelWidth(self, width: int) -> None:
        try:
            value = int(width)
        except (TypeError, ValueError):
            return
        value = max(QUICK_COMMAND_PANEL_MIN_WIDTH, min(720, value))
        if self._quick_command_panel_width == value:
            return
        self._quick_command_panel_width = value
        self._persist_int_setting(QUICK_COMMAND_SIDEBAR_WIDTH_SETTINGS_KEY, value)
        self.quickCommandPanelWidthChanged.emit()
        self.schedule_layout_sync()

    quickCommandPanelWidth = Property(
        int,
        getQuickCommandPanelWidth,
        setQuickCommandPanelWidth,
        notify=quickCommandPanelWidthChanged,
    )

    def getStatusMessage(self) -> str:
        return self._status_message

    def setStatusMessage(self, message: str) -> None:
        message = str(message or "")
        if self._status_message == message:
            return
        self._status_message = message
        self.statusMessageChanged.emit()

    statusMessage = Property(str, getStatusMessage, notify=statusMessageChanged)

    def getPromptStatus(self) -> str:
        return self._prompt_status

    def setPromptStatus(self, status: str) -> None:
        status = str(status or "")
        if self._prompt_status == status:
            return
        self._prompt_status = status
        self.promptStatusChanged.emit()

    promptStatus = Property(str, getPromptStatus, notify=promptStatusChanged)

    def getCurrentCommand(self) -> str:
        return self._current_command

    def setCurrentCommand(self, text: str) -> None:
        text = str(text or "").strip() or "—"
        if len(text) > 80:
            text = text[:77] + "…"
        if self._current_command == text:
            return
        self._current_command = text
        self.currentCommandChanged.emit()

    currentCommand = Property(str, getCurrentCommand, notify=currentCommandChanged)

    def getCommandRunning(self) -> bool:
        return self._command_running

    def _set_command_running(self, running: bool) -> None:
        running = bool(running)
        if self._command_running == running:
            self._set_can_interrupt(running or bool(self._command_queue))
            return
        self._command_running = running
        self.commandRunningChanged.emit()
        self._set_can_interrupt(running or bool(self._command_queue))

    commandRunning = Property(bool, getCommandRunning, notify=commandRunningChanged)

    def getCanInterrupt(self) -> bool:
        return self._can_interrupt

    def _set_can_interrupt(self, value: bool) -> None:
        value = bool(value)
        if self._can_interrupt == value:
            return
        self._can_interrupt = value
        self.canInterruptChanged.emit()

    canInterrupt = Property(bool, getCanInterrupt, notify=canInterruptChanged)

    def getAdbFound(self) -> bool:
        return self._adb_found

    adbFound = Property(bool, getAdbFound, notify=adbFoundChanged)

    def getAdbPath(self) -> str:
        return self._adb_path

    adbPath = Property(str, getAdbPath, notify=adbPathChanged)

    def getDeviceCount(self) -> int:
        return self._device_count

    deviceCount = Property(int, getDeviceCount, notify=deviceCountChanged)

    def getDefaultTargetSerial(self) -> str:
        return self._default_target_serial

    defaultTargetSerial = Property(
        str, getDefaultTargetSerial, notify=defaultTargetSerialChanged
    )

    def _set_default_target_serial_state(
        self,
        serial: str,
        *,
        persist: bool,
    ) -> None:
        normalized = str(serial or "").strip()
        preference_changed = self._pending_default_target_serial != normalized
        active_changed = self._default_target_serial != normalized
        self._pending_default_target_serial = normalized
        self._default_target_serial = normalized
        if persist and preference_changed:
            self._persist_default_target_serial(normalized)
        if active_changed:
            self.defaultTargetSerialChanged.emit()

    def getDevicesModel(self) -> QObject:
        return self._devices_model

    devicesModel = Property(QObject, getDevicesModel, constant=True)

    def getQuickCommandModel(self) -> QObject:
        return self._quick_model

    quickCommandModel = Property(QObject, getQuickCommandModel, constant=True)

    def getQuickCommandCount(self) -> int:
        return self._quick_command_count

    quickCommandCount = Property(int, getQuickCommandCount, notify=quickCommandCountChanged)

    def getQuickCommandSelectedCount(self) -> int:
        if self._quick_model is not None:
            return int(getattr(self._quick_model, "selectedCount", self._quick_selected_count) or 0)
        return self._quick_selected_count

    quickCommandSelectedCount = Property(
        int, getQuickCommandSelectedCount, notify=quickCommandSelectedCountChanged
    )

    def getQuickCommandFilter(self) -> str:
        return self._quick_filter

    @Slot(str)
    def setQuickCommandFilter(self, text: str) -> None:
        text = str(text or "")
        if self._quick_filter == text:
            return
        self._quick_filter = text
        self.quickCommandFilterChanged.emit()
        self._rebuild_quick_command_model()

    quickCommandFilter = Property(
        str, getQuickCommandFilter, setQuickCommandFilter, notify=quickCommandFilterChanged
    )

    def getQuickCommandViewMode(self) -> str:
        return self._quick_view_mode

    @Slot(str)
    def setQuickCommandViewMode(self, mode: str) -> None:
        mode = (mode or "commands").strip().lower()
        if mode in {"0", "command", "commands", "指令"}:
            mode = "commands"
        elif mode in {"1", "history", "历史"}:
            mode = "history"
        elif mode in {"2", "favorite", "favorites", "收藏"}:
            mode = "favorites"
        else:
            mode = "commands"
        if self._quick_view_mode == mode:
            return
        self._quick_view_mode = mode
        self.quickCommandViewModeChanged.emit()
        self._rebuild_quick_command_model()

    quickCommandViewMode = Property(
        str, getQuickCommandViewMode, setQuickCommandViewMode, notify=quickCommandViewModeChanged
    )

    @Slot(int)
    def setQuickCommandViewIndex(self, index: int) -> None:
        mapping = {0: "commands", 1: "history", 2: "favorites"}
        self.setQuickCommandViewMode(mapping.get(int(index), "commands"))

    def getQuickCommandDragSortEnabled(self) -> bool:
        return bool(self._quick_command_drag_sort_enabled)

    @Slot(bool)
    def setQuickCommandDragSortEnabled(self, enabled: bool) -> None:
        """打开或关闭指令库拖拽排序。不重建列表。"""
        enabled = bool(enabled)
        if self._quick_command_drag_sort_enabled == enabled:
            return
        self._quick_command_drag_sort_enabled = enabled
        self._persist_bool_setting(QUICK_COMMAND_DRAG_SORT_SETTINGS_KEY, enabled)
        self.quickCommandDragSortEnabledChanged.emit()

    @Slot()
    def toggleQuickCommandDragSortEnabled(self) -> None:
        self.setQuickCommandDragSortEnabled(not self._quick_command_drag_sort_enabled)

    quickCommandDragSortEnabled = Property(
        bool,
        getQuickCommandDragSortEnabled,
        setQuickCommandDragSortEnabled,
        notify=quickCommandDragSortEnabledChanged,
    )

    def getTerminalScheme(self) -> str:
        return self._terminal_scheme or "workbench"

    terminalScheme = Property(str, getTerminalScheme, notify=terminalSchemeChanged)

    def getTerminalSchemeLabels(self) -> list:
        return list(self._terminal_scheme_labels)

    terminalSchemeLabels = Property("QStringList", getTerminalSchemeLabels, notify=terminalSchemeLabelsChanged)

    def getConfigPath(self) -> str:
        try:
            return str(app_config_path())
        except Exception:
            return ""

    def getLogsPath(self) -> str:
        try:
            return str(APP_LOGS_DIR_PATH)
        except Exception:
            return ""

    def getUserDataPath(self) -> str:
        try:
            return str(APP_USER_DATA_ROOT_PATH)
        except Exception:
            return ""

    configPath = Property(str, getConfigPath, notify=configPathsChanged)
    logsPath = Property(str, getLogsPath, notify=configPathsChanged)
    userDataPath = Property(str, getUserDataPath, notify=configPathsChanged)

    def getTerminalPasteConfirmEnabled(self) -> bool:
        try:
            settings = load_app_section("settings", {})
            if isinstance(settings, dict):
                return bool(settings.get(TERMINAL_PASTE_CONFIRM_SETTINGS_KEY, False))
        except Exception:
            pass
        return False

    @Slot(bool)
    def setTerminalPasteConfirmEnabled(self, enabled: bool) -> None:
        try:
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            next_value = bool(enabled)
            if bool(settings.get(TERMINAL_PASTE_CONFIRM_SETTINGS_KEY, False)) == next_value:
                return
            settings[TERMINAL_PASTE_CONFIRM_SETTINGS_KEY] = next_value
            save_app_section("settings", settings)
            self.terminalPasteConfirmChanged.emit()
            self.toastRequested.emit(
                "已开启粘贴确认" if next_value else "已关闭粘贴确认",
                "success",
            )
        except Exception as exc:
            self.toastRequested.emit(f"保存粘贴确认失败：{exc}", "error")

    terminalPasteConfirmEnabled = Property(
        bool,
        getTerminalPasteConfirmEnabled,
        setTerminalPasteConfirmEnabled,
        notify=terminalPasteConfirmChanged,
    )

    def getTabCompleteIncludeComposite(self) -> bool:
        return bool(self._tab_complete_include_composite)

    def _invalidate_command_corrections(self) -> None:
        self._command_correction_index = None
        self.commandCorrectionLibraryChanged.emit()

    def getCommandCorrectionEnabled(self) -> bool:
        return self._command_correction_enabled

    @Slot(bool)
    def setCommandCorrectionEnabled(self, enabled: bool) -> None:
        if self._command_correction_enabled == bool(enabled):
            return
        self._command_correction_enabled = bool(enabled)
        self._persist_bool_setting(COMMAND_CORRECTION_SETTINGS_KEY, bool(enabled))
        self.commandCorrectionEnabledChanged.emit()

    commandCorrectionEnabled = Property(bool, getCommandCorrectionEnabled,
                                        setCommandCorrectionEnabled, notify=commandCorrectionEnabledChanged)

    @Slot(str, result="QVariant")
    def suggestCommandCorrection(self, draft: str):
        if not self._command_correction_enabled or draft.strip() in self._dismissed_command_corrections:
            return {}
        if self._command_correction_index is None:
            self._command_correction_index = CommandCorrectionIndex(self._quick_store.commands)
        return self._command_correction_index.suggest(draft)

    @Slot(str)
    def dismissCommandCorrection(self, draft: str) -> None:
        if draft.strip() and len(draft) <= 512:
            self._dismissed_command_corrections.add(draft.strip())

    @Slot(bool)
    def setTabCompleteIncludeComposite(self, enabled: bool) -> None:
        next_value = bool(enabled)
        if self._tab_complete_include_composite == next_value:
            return
        self._tab_complete_include_composite = next_value
        self._persist_bool_setting(TAB_COMPLETE_INCLUDE_COMPOSITE_SETTINGS_KEY, next_value)
        self.tabCompleteIncludeCompositeChanged.emit()
        self.toastRequested.emit(
            "Tab 补全已包含复合指令" if next_value else "Tab 补全仅匹配单条指令",
            "success",
        )

    tabCompleteIncludeComposite = Property(
        bool,
        getTabCompleteIncludeComposite,
        setTabCompleteIncludeComposite,
        notify=tabCompleteIncludeCompositeChanged,
    )

    def _apply_keep_awake_state(self, enabled: bool) -> bool:
        return enable_keep_awake() if enabled else disable_keep_awake()

    def getKeepAwakeEnabled(self) -> bool:
        return bool(self._keep_awake_enabled)

    @Slot(bool)
    def setKeepAwakeEnabled(self, enabled: bool) -> None:
        next_value = bool(enabled)
        if self._keep_awake_enabled == next_value:
            return
        if not self._apply_keep_awake_state(next_value):
            self.toastRequested.emit(
                "无法修改防休眠状态，请检查系统权限",
                "error",
            )
            return
        self._keep_awake_enabled = next_value
        self._persist_bool_setting(KEEP_AWAKE_SETTINGS_KEY, next_value)
        self.keepAwakeEnabledChanged.emit()
        self.toastRequested.emit(
            "已开启防休眠" if next_value else "已关闭防休眠",
            "success",
        )

    keepAwakeEnabled = Property(
        bool,
        getKeepAwakeEnabled,
        setKeepAwakeEnabled,
        notify=keepAwakeEnabledChanged,
    )

    def getAdbIpPlaceholder(self) -> str:
        return self._adb_ip_placeholder_value

    @Slot(str)
    def setAdbIpPlaceholder(self, value: str) -> None:
        next_value = str(value or "").strip()
        if self._adb_ip_placeholder_value == next_value:
            return
        self._adb_ip_placeholder_value = next_value
        self._persist_string_setting(ADB_IP_PLACEHOLDER_SETTINGS_KEY, next_value)
        self.adbIpPlaceholderChanged.emit()

    adbIpPlaceholder = Property(
        str,
        getAdbIpPlaceholder,
        setAdbIpPlaceholder,
        notify=adbIpPlaceholderChanged,
    )

    @staticmethod
    def _normalize_send_prefix_text(value: object | None, fallback: str) -> str:
        text = " ".join(str(value or "").strip().split())
        return text or str(fallback)

    def _sync_send_prefix_active_state(self) -> None:
        """藏起未启用的槽位；顶栏前缀最多只武装一个。"""
        if not self._send_prefix_1_enabled and self._send_prefix_1_active:
            self._send_prefix_1_active = False
            self._persist_bool_setting(SEND_PREFIX_1_ACTIVE_SETTINGS_KEY, False)
        if not self._send_prefix_2_enabled and self._send_prefix_2_active:
            self._send_prefix_2_active = False
            self._persist_bool_setting(SEND_PREFIX_2_ACTIVE_SETTINGS_KEY, False)
        if self._send_prefix_1_active and self._send_prefix_2_active:
            self._send_prefix_2_active = False
            self._persist_bool_setting(SEND_PREFIX_2_ACTIVE_SETTINGS_KEY, False)

    def getCommandPrefixNames(self) -> str:
        return self._command_prefix_names_text

    @Slot(str)
    def setCommandPrefixNames(self, value: str) -> None:
        next_value = format_command_prefix_names(parse_command_prefix_names(value))
        if self._command_prefix_names_text == next_value:
            return
        self._command_prefix_names_text = next_value
        self._command_prefix_re = build_command_prefix_re(
            parse_command_prefix_names(next_value)
        )
        self._persist_string_setting(COMMAND_PREFIX_NAMES_SETTINGS_KEY, next_value)
        self.commandPrefixNamesChanged.emit()

    commandPrefixNames = Property(
        str,
        getCommandPrefixNames,
        setCommandPrefixNames,
        notify=commandPrefixNamesChanged,
    )

    def getSendPrefix1Enabled(self) -> bool:
        return bool(self._send_prefix_1_enabled)

    @Slot(bool)
    def setSendPrefix1Enabled(self, enabled: bool) -> None:
        next_value = bool(enabled)
        if self._send_prefix_1_enabled == next_value:
            return
        self._send_prefix_1_enabled = next_value
        self._persist_bool_setting(SEND_PREFIX_1_ENABLED_SETTINGS_KEY, next_value)
        previous_active = bool(self._send_prefix_1_active)
        self._sync_send_prefix_active_state()
        self.sendPrefix1EnabledChanged.emit()
        if previous_active != bool(self._send_prefix_1_active):
            self.sendPrefix1ActiveChanged.emit()
        self.toastRequested.emit(
            "已显示终端快捷前缀 1" if next_value else "已隐藏终端快捷前缀 1",
            "success",
        )

    sendPrefix1Enabled = Property(
        bool,
        getSendPrefix1Enabled,
        setSendPrefix1Enabled,
        notify=sendPrefix1EnabledChanged,
    )

    def getSendPrefix1Text(self) -> str:
        return self._send_prefix_1_text

    @Slot(str)
    def setSendPrefix1Text(self, value: str) -> None:
        next_value = self._normalize_send_prefix_text(value, DEFAULT_SEND_PREFIX_1_TEXT)
        if self._send_prefix_1_text == next_value:
            return
        self._send_prefix_1_text = next_value
        self._persist_string_setting(SEND_PREFIX_1_TEXT_SETTINGS_KEY, next_value)
        self.sendPrefix1TextChanged.emit()

    sendPrefix1Text = Property(
        str,
        getSendPrefix1Text,
        setSendPrefix1Text,
        notify=sendPrefix1TextChanged,
    )

    def getSendPrefix1Active(self) -> bool:
        return bool(self._send_prefix_1_enabled and self._send_prefix_1_active)

    @Slot(bool)
    def setSendPrefix1Active(self, active: bool) -> None:
        next_value = bool(active) and bool(self._send_prefix_1_enabled)
        previous_one = bool(self._send_prefix_1_active)
        previous_two = bool(self._send_prefix_2_active)
        if previous_one == next_value:
            return
        self._send_prefix_1_active = next_value
        self._persist_bool_setting(SEND_PREFIX_1_ACTIVE_SETTINGS_KEY, next_value)
        if next_value and self._send_prefix_2_active:
            self._send_prefix_2_active = False
            self._persist_bool_setting(SEND_PREFIX_2_ACTIVE_SETTINGS_KEY, False)
        self.sendPrefix1ActiveChanged.emit()
        if previous_two != bool(self._send_prefix_2_active):
            self.sendPrefix2ActiveChanged.emit()

    sendPrefix1Active = Property(
        bool,
        getSendPrefix1Active,
        setSendPrefix1Active,
        notify=sendPrefix1ActiveChanged,
    )

    def getSendPrefix2Enabled(self) -> bool:
        return bool(self._send_prefix_2_enabled)

    @Slot(bool)
    def setSendPrefix2Enabled(self, enabled: bool) -> None:
        next_value = bool(enabled)
        if self._send_prefix_2_enabled == next_value:
            return
        self._send_prefix_2_enabled = next_value
        self._persist_bool_setting(SEND_PREFIX_2_ENABLED_SETTINGS_KEY, next_value)
        previous_active = bool(self._send_prefix_2_active)
        self._sync_send_prefix_active_state()
        self.sendPrefix2EnabledChanged.emit()
        if previous_active != bool(self._send_prefix_2_active):
            self.sendPrefix2ActiveChanged.emit()
        self.toastRequested.emit(
            "已显示终端快捷前缀 2" if next_value else "已隐藏终端快捷前缀 2",
            "success",
        )

    sendPrefix2Enabled = Property(
        bool,
        getSendPrefix2Enabled,
        setSendPrefix2Enabled,
        notify=sendPrefix2EnabledChanged,
    )

    def getSendPrefix2Text(self) -> str:
        return self._send_prefix_2_text

    @Slot(str)
    def setSendPrefix2Text(self, value: str) -> None:
        next_value = self._normalize_send_prefix_text(value, DEFAULT_SEND_PREFIX_2_TEXT)
        if self._send_prefix_2_text == next_value:
            return
        self._send_prefix_2_text = next_value
        self._persist_string_setting(SEND_PREFIX_2_TEXT_SETTINGS_KEY, next_value)
        self.sendPrefix2TextChanged.emit()

    sendPrefix2Text = Property(
        str,
        getSendPrefix2Text,
        setSendPrefix2Text,
        notify=sendPrefix2TextChanged,
    )

    def getSendPrefix2Active(self) -> bool:
        return bool(self._send_prefix_2_enabled and self._send_prefix_2_active)

    @Slot(bool)
    def setSendPrefix2Active(self, active: bool) -> None:
        next_value = bool(active) and bool(self._send_prefix_2_enabled)
        previous_one = bool(self._send_prefix_1_active)
        previous_two = bool(self._send_prefix_2_active)
        if previous_two == next_value:
            return
        self._send_prefix_2_active = next_value
        self._persist_bool_setting(SEND_PREFIX_2_ACTIVE_SETTINGS_KEY, next_value)
        if next_value and self._send_prefix_1_active:
            self._send_prefix_1_active = False
            self._persist_bool_setting(SEND_PREFIX_1_ACTIVE_SETTINGS_KEY, False)
        self.sendPrefix2ActiveChanged.emit()
        if previous_one != bool(self._send_prefix_1_active):
            self.sendPrefix1ActiveChanged.emit()

    sendPrefix2Active = Property(
        bool,
        getSendPrefix2Active,
        setSendPrefix2Active,
        notify=sendPrefix2ActiveChanged,
    )

    def _default_highlighting_config(self) -> dict[str, object]:
        from backend.terminal.engine import TerminalEngine

        return TerminalEngine.default_highlighting_config()

    def _normalize_highlighting_config(self, config: object | None) -> dict[str, object]:
        from backend.terminal.engine import TerminalEngine

        return TerminalEngine.normalize_highlighting_config(config)

    def current_terminal_highlighting_config(self) -> dict[str, object]:
        """从设置加载高亮，没有就回退到当前终端 / 默认值。"""
        stored: object | None = None
        try:
            settings = load_app_section("settings", {})
            if isinstance(settings, dict):
                stored = settings.get(TERMINAL_HIGHLIGHTING_SETTINGS_KEY)
        except Exception:
            stored = None
        if stored is not None:
            return self._normalize_highlighting_config(stored)
        if self._terminal_host is not None:
            try:
                return self._normalize_highlighting_config(
                    self._terminal_host.current_highlighting_config()
                )
            except Exception:
                pass
        return self._default_highlighting_config()

    def _apply_stored_terminal_highlighting(self) -> None:
        if self._terminal_host is None:
            return
        try:
            self._terminal_host.apply_highlighting_config(
                self.current_terminal_highlighting_config()
            )
        except Exception:
            pass

    def apply_terminal_highlighting_config(
        self, config: object | None, *, persist: bool = True
    ) -> dict[str, object]:
        normalized = self._normalize_highlighting_config(config)
        if self._terminal_host is not None:
            try:
                normalized = self._terminal_host.apply_highlighting_config(normalized)
            except Exception:
                pass
        if persist:
            try:
                settings = load_app_section("settings", {})
                if not isinstance(settings, dict):
                    settings = {}
                settings[TERMINAL_HIGHLIGHTING_SETTINGS_KEY] = normalized
                save_app_section("settings", settings)
            except Exception as exc:
                self.toastRequested.emit(f"保存高亮规则失败：{exc}", "error")
                return normalized
        return normalized

    @Slot(result="QVariant")
    def getTerminalHighlightingConfig(self):
        """QML：设置对话框用的完整高亮配置。"""
        return self.current_terminal_highlighting_config()

    @Slot(str, result=bool)
    def applyTerminalHighlightingConfigJson(self, config_json: str) -> bool:
        """QML：从 JSON 字符串应用并保存高亮。"""
        try:
            import json

            raw = json.loads(str(config_json or "{}"))
        except Exception as exc:
            self.toastRequested.emit(f"高亮配置无效：{exc}", "error")
            return False
        try:
            self.apply_terminal_highlighting_config(raw, persist=True)
            self.toastRequested.emit("已保存关键字高亮规则", "success")
            return True
        except Exception as exc:
            self.toastRequested.emit(f"应用高亮规则失败：{exc}", "error")
            return False

    @Slot(result="QVariant")
    def getTerminalHighlightingSchemeOptions(self):
        """QML：按配色取高亮色用的 [{id, label}, ...]。"""
        from backend.terminal.palette import TERMINAL_COLOR_SCHEMES

        return [
            {"id": name, "label": str(config.get("label") or name)}
            for name, config in TERMINAL_COLOR_SCHEMES.items()
        ]

    @Slot(result=str)
    def getDefaultTerminalHighlightingConfigJson(self) -> str:
        import json

        try:
            return json.dumps(self._default_highlighting_config(), ensure_ascii=False)
        except Exception:
            return "{}"

    def getLoopSendActive(self) -> bool:
        return self._loop_send_active

    loopSendActive = Property(bool, getLoopSendActive, notify=loopSendActiveChanged)

    def getLoopSendProgress(self) -> str:
        return self._loop_progress_text

    loopSendProgress = Property(str, getLoopSendProgress, notify=loopSendProgressChanged)

    def getScheduledSendActive(self) -> bool:
        return bool(self._scheduled_tasks)

    scheduledSendActive = Property(bool, getScheduledSendActive, notify=scheduledSendActiveChanged)

    def getScheduledSendCount(self) -> int:
        return len(self._scheduled_tasks)

    scheduledSendCount = Property(int, getScheduledSendCount, notify=scheduledSendCountChanged)

    def getScheduledSendNextText(self) -> str:
        if not self._scheduled_tasks:
            return ""
        next_task = min(
            self._scheduled_tasks,
            key=lambda task: (
                int(task.get("scheduled_epoch_ms", 0) or 0),
                int(task.get("task_id", 0) or 0),
            ),
        )
        label = str(next_task.get("label") or "快捷指令").strip() or "快捷指令"
        time_text = str(next_task.get("time_text") or "").strip()
        if time_text:
            return f"{label} · {time_text}"
        return label

    scheduledSendNextText = Property(str, getScheduledSendNextText, notify=scheduledSendNextTextChanged)

    def getQueueLength(self) -> int:
        return len(self._command_queue)

    queueLength = Property(int, getQueueLength, notify=queueLengthChanged)

    def _emit_queue_length(self) -> None:
        self.queueLengthChanged.emit()

    # ── 自检属性 ───────────────────────────────────────

    def getSelfCheckModel(self) -> QObject:
        return self._self_check_model

    selfCheckModel = Property(QObject, getSelfCheckModel, constant=True)

    def getSelfCheckProfileLabels(self) -> list:
        return list(self._self_check_profile_labels)

    selfCheckProfileLabels = Property(
        "QStringList", getSelfCheckProfileLabels, notify=selfCheckProfileLabelsChanged
    )

    def getSelfCheckProfileIndex(self) -> int:
        return self._self_check_profile_index

    @Slot(int)
    def setSelfCheckProfileIndex(self, index: int) -> None:
        self._run_after_qml_handler(lambda i=int(index): self._set_self_check_profile_index_now(i))

    def _set_self_check_profile_index_now(self, index: int) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，无法切换方案", "warning")
            return
        profiles = self._self_check_store.profiles()
        if not (0 <= int(index) < len(profiles)):
            return
        if self._self_check_profile_index == int(index):
            # 存储可能已经漂了，仍然应用一次。
            self._self_check_store.set_active_profile_index(int(index))
            return
        self._self_check_store.set_active_profile_index(int(index))
        # 模型经 store.changed 重建；索引在重建里刷新。

    selfCheckProfileIndex = Property(
        int, getSelfCheckProfileIndex, setSelfCheckProfileIndex, notify=selfCheckProfileIndexChanged
    )

    def getSelfCheckItemCount(self) -> int:
        return self._self_check_item_count

    selfCheckItemCount = Property(int, getSelfCheckItemCount, notify=selfCheckItemCountChanged)

    def getSelfCheckEnabledCount(self) -> int:
        return self._self_check_enabled_count

    selfCheckEnabledCount = Property(
        int, getSelfCheckEnabledCount, notify=selfCheckEnabledCountChanged
    )

    def getSelfCheckActive(self) -> bool:
        return self._self_check_active

    selfCheckActive = Property(bool, getSelfCheckActive, notify=selfCheckActiveChanged)

    def getSelfCheckStatusText(self) -> str:
        return self._self_check_status_text

    selfCheckStatusText = Property(str, getSelfCheckStatusText, notify=selfCheckStatusTextChanged)

    def getSelfCheckPassedCount(self) -> int:
        return self._self_check_passed

    selfCheckPassedCount = Property(int, getSelfCheckPassedCount, notify=selfCheckPassedCountChanged)

    def getSelfCheckFailedCount(self) -> int:
        return self._self_check_failed

    selfCheckFailedCount = Property(int, getSelfCheckFailedCount, notify=selfCheckFailedCountChanged)

    def getSelfCheckCanExport(self) -> bool:
        return self._self_check_can_export

    selfCheckCanExport = Property(bool, getSelfCheckCanExport, notify=selfCheckCanExportChanged)

    def getSelfCheckRunIndex(self) -> int:
        return self._self_check_run_index

    selfCheckRunIndex = Property(int, getSelfCheckRunIndex, notify=selfCheckRunIndexChanged)

    def getSelfCheckRunTotal(self) -> int:
        return self._self_check_run_total

    selfCheckRunTotal = Property(int, getSelfCheckRunTotal, notify=selfCheckRunTotalChanged)

    def getSelfCheckRunName(self) -> str:
        return self._self_check_run_name

    selfCheckRunName = Property(str, getSelfCheckRunName, notify=selfCheckRunNameChanged)

    # ── 自动化属性 ───────────────────────────────────────

    def getAutomationModel(self) -> QObject:
        return self._automation_model

    automationModel = Property(QObject, getAutomationModel, constant=True)

    def getAutomationActive(self) -> bool:
        return self._automation_active

    automationActive = Property(bool, getAutomationActive, notify=automationActiveChanged)

    def getAutomationStatusText(self) -> str:
        return self._automation_status_text

    automationStatusText = Property(
        str, getAutomationStatusText, notify=automationStatusTextChanged
    )

    def getAutomationSourceTitle(self) -> str:
        return self._automation_source_title

    automationSourceTitle = Property(
        str, getAutomationSourceTitle, notify=automationSourceTitleChanged
    )

    def getAutomationSourceMeta(self) -> str:
        return self._automation_source_meta

    automationSourceMeta = Property(
        str, getAutomationSourceMeta, notify=automationSourceMetaChanged
    )

    def getAutomationCaseCount(self) -> int:
        return self._automation_case_count

    automationCaseCount = Property(
        int, getAutomationCaseCount, notify=automationCaseCountChanged
    )

    def getAutomationPassedCount(self) -> int:
        return self._automation_passed

    automationPassedCount = Property(
        int, getAutomationPassedCount, notify=automationPassedCountChanged
    )

    def getAutomationFailedCount(self) -> int:
        return self._automation_failed

    automationFailedCount = Property(
        int, getAutomationFailedCount, notify=automationFailedCountChanged
    )

    def getAutomationCanExport(self) -> bool:
        return self._automation_can_export

    automationCanExport = Property(
        bool, getAutomationCanExport, notify=automationCanExportChanged
    )

    def getAutomationNotice(self) -> str:
        return self._automation_notice

    automationNotice = Property(str, getAutomationNotice, notify=automationNoticeChanged)

    def getAutomationNoticeTone(self) -> str:
        return self._automation_notice_tone

    automationNoticeTone = Property(
        str, getAutomationNoticeTone, notify=automationNoticeToneChanged
    )

    @Slot()
    def refreshDevices(self) -> None:
        if self._shell is None:
            return
        if not self._shell.cached_adb_status.path:
            try:
                self._shell.refresh_adb_status(
                    self._shell.compose_search_path(),
                    include_drive_scan=False,
                    force=True,
                )
            except Exception:
                pass
        if not self._shell.cached_adb_status.path:
            self.setStatusMessage("未找到 ADB，请先检测")
            self.toastRequested.emit("未找到 ADB 可执行文件", "warning")
            return
        self.setStatusMessage("正在刷新设备…")
        self._refresh_devices_async(silent=False)

    def _refresh_devices_async(self, *, silent: bool = True) -> None:
        """在 UI 线程外拉 `adb devices -l`。

        来自顶栏刷新、检测 / 重启之后，或发送命令时左侧栏还是空的那一次。
        不轮询。
        """
        if self._shell is None:
            return
        adb_path = self._shell.cached_adb_status.path
        if not adb_path:
            return
        self._device_refresh_silent = silent
        if self._device_refresh_thread is not None:
            self._device_refresh_pending = True
            return
        self._device_refresh_generation += 1
        generation = self._device_refresh_generation
        self._device_refresh_silent_by_gen[generation] = silent
        try:
            search_path = self._shell.compose_search_path()
        except Exception:
            search_path = ""
        worker = DeviceRefreshWorker(adb_path, search_path, generation=generation)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_background_device_refresh_finished)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._teardown_device_refresh)
        self._device_refresh_worker = worker
        self._device_refresh_thread = thread
        thread.start()

    def _on_background_device_refresh_finished(
        self,
        generation: int,
        devices: object,
        error: object = "",
    ) -> None:
        if generation != self._device_refresh_generation:
            return
        if self._shell is None:
            return
        message = str(error or "").strip()
        silent = self._device_refresh_silent_by_gen.pop(generation, self._device_refresh_silent)
        if message:
            if not silent:
                self.setStatusMessage(f"设备刷新失败: {message}")
                self.toastRequested.emit(message, "error")
            return
        incoming = tuple(devices or ())
        if silent and incoming == tuple(getattr(self._shell, "cached_devices", ()) or ()):
            count = len(incoming)
        else:
            try:
                self._shell.apply_device_list(incoming)
            except Exception:
                return
            count = len(incoming)
        count = len(devices or ())
        if not silent:
            if self._adb_found:
                self.setStatusMessage(f"设备 {count} 台 · {self._adb_path or 'adb'}")
            else:
                self.setStatusMessage(f"设备 {count} 台")

    def _teardown_device_refresh(self) -> None:
        self._device_refresh_thread = None
        self._device_refresh_worker = None
        if getattr(self, "_shutting_down", False):
            return
        if self._device_refresh_pending:
            self._device_refresh_pending = False
            self._refresh_devices_async(silent=self._device_refresh_silent)

    def _refresh_devices_if_rail_empty(self) -> None:
        """发送命令且侧栏为空时，静默跑一次 `adb devices`。"""
        if getattr(self, "_shutting_down", False):
            return
        if self._device_count > 0:
            return
        if self._shell is None or not self._shell.cached_adb_status.path:
            return
        self._refresh_devices_async(silent=True)

    def _refresh_devices_once(self) -> None:
        """adb 可用后做一次后台扫描。不轮询。"""
        if getattr(self, "_shutting_down", False):
            return
        if self._shell is None or not self._shell.cached_adb_status.path:
            return
        self._refresh_devices_async(silent=True)

    @Slot()
    def detectAdb(self) -> None:
        if self._shell is None:
            return
        self.setStatusMessage("正在检测 ADB…")
        try:
            search_path = self._shell.refresh_live_environment(rediscover_adb=True)
            status = self._shell.refresh_adb_status(
                search_path,
                include_drive_scan=True,
                force=True,
            )
            if status.found:
                # title||body → QML showToast 把图标钉在标题行
                self.toastRequested.emit(f"已找到 ADB||{status.path}", "success")
                self._refresh_devices_once()
            else:
                self.setStatusMessage("未找到 ADB")
                self.toastRequested.emit("未找到 ADB，请安装 Android SDK platform-tools", "warning")
        except Exception as exc:
            self.setStatusMessage(f"ADB 检测失败: {exc}")
            self.toastRequested.emit(str(exc), "error")

    @Slot(str)
    def setDefaultTargetDevice(self, serial: str) -> None:
        """点设备卡片：设为默认的 adb -s 目标（仅在线设备）。"""
        serial = (serial or "").strip()
        if not serial:
            return
        online = {
            str(row.get("serial") or "")
            for row in self._device_rows_from_shell()
            if str(row.get("state") or "").lower() == "device"
        }
        if serial not in online:
            self.toastRequested.emit("只能把在线设备设为默认目标", "warning")
            return
        if self._default_target_serial == serial:
            self.setStatusMessage(f"默认目标 · {serial}")
            self._refresh_status_context()
            QTimer.singleShot(0, self.focusTerminal)
            return
        self._set_default_target_serial_state(serial, persist=True)
        self._rebuild_devices_from_cache()
        self.setStatusMessage(f"默认目标 · {serial}")
        self.toastRequested.emit(f"之后的 adb 指令发往||{serial}", "success")
        QTimer.singleShot(0, self.focusTerminal)

    @Slot(str)
    def copyDeviceSerial(self, serial: str) -> None:
        serial = (serial or "").strip()
        if not serial:
            return
        from PySide6.QtGui import QGuiApplication

        clip = QGuiApplication.clipboard()
        if clip is not None:
            clip.setText(serial)
            self.toastRequested.emit(f"已复制序列号||{serial}", "success")

    @Slot(str)
    def openDeviceShell(self, serial: str) -> None:
        serial = (serial or "").strip()
        if not serial:
            return
        self.submitCommand(f'adb -s "{serial}" shell')

    @Slot(str)
    def rebootDevice(self, serial: str) -> None:
        serial = (serial or "").strip()
        if not serial:
            return
        if not self._dialogs.ask_confirm(
            title="重启设备",
            message=f"确定重启设备 {serial} 吗？",
            confirm_text="重启",
            cancel_text="取消",
            confirm_type="danger",
        ):
            return
        self.submitCommand(f'adb -s "{serial}" reboot')

    @Slot(str)
    def disconnectDevice(self, serial: str) -> None:
        serial = (serial or "").strip()
        if not serial:
            return
        # 无线序列号长得像 host:port；USB 序列号执行 disconnect 也基本是空操作。
        self.submitCommand(f'adb disconnect "{serial}"')
        QTimer.singleShot(400, self.refreshDevices)

    @Slot(str)
    def installApkToDevice(self, serial: str) -> None:
        serial = (serial or "").strip()
        if not serial:
            return
        path, _ = QFileDialog.getOpenFileName(
            None,
            "选择 APK",
            "",
            "Android Package (*.apk);;All Files (*.*)",
        )
        if not path:
            return
        self.submitCommand(f'adb -s "{serial}" install -r "{path}"')

    @Slot(str, str, result=str)
    def chooseParameterPath(self, current_value: str = "", mode: str = "file") -> str:
        """为快捷指令参数打开系统选择器，并返回路径。"""
        browse_mode = str(mode or "file").strip().lower()
        if browse_mode not in {"file", "directory"}:
            browse_mode = "file"
        current_text = str(current_value or "").strip()
        current = Path(current_text).expanduser() if current_text else None
        if current is not None and (current.is_file() or current.is_dir()):
            start_path = current
        elif current is not None and current.parent.is_dir():
            start_path = current.parent
        else:
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            key = (
                PARAMETER_DIRECTORY_BROWSE_DIRECTORY_SETTINGS_KEY
                if browse_mode == "directory"
                else PARAMETER_FILE_BROWSE_DIRECTORY_SETTINGS_KEY
            )
            stored = Path(str(settings.get(key) or settings.get(
                PARAMETER_LAST_BROWSE_DIRECTORY_SETTINGS_KEY, ""
            ))).expanduser()
            start_path = stored if stored.is_dir() else Path.home()

        if browse_mode == "directory":
            selected = QFileDialog.getExistingDirectory(
                None, "选择目录", str(start_path), QFileDialog.ShowDirsOnly
            )
        else:
            selected, _ = QFileDialog.getOpenFileName(
                None, "选择文件", str(start_path), "所有文件 (*.*)"
            )
        selected = str(selected or "").strip()
        if not selected:
            return ""
        selected_path = Path(selected).expanduser()
        directory = selected_path if browse_mode == "directory" else selected_path.parent
        if directory.is_dir():
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            settings[PARAMETER_LAST_BROWSE_DIRECTORY_SETTINGS_KEY] = str(directory)
            settings[
                PARAMETER_DIRECTORY_BROWSE_DIRECTORY_SETTINGS_KEY
                if browse_mode == "directory"
                else PARAMETER_FILE_BROWSE_DIRECTORY_SETTINGS_KEY
            ] = str(directory)
            save_app_section("settings", settings)
        return selected

    @Slot(str)
    def pushFileToDevice(self, serial: str) -> None:
        serial = (serial or "").strip()
        if not serial:
            return
        path, _ = QFileDialog.getOpenFileName(None, "选择要推送的文件", "", "All Files (*.*)")
        if not path:
            return
        name = Path(path).name
        self.submitCommand(f'adb -s "{serial}" push "{path}" /sdcard/{name}')

    @Slot(str)
    def pullScreenshotFromDevice(self, serial: str) -> None:
        serial = (serial or "").strip()
        if not serial:
            return
        dest, _ = QFileDialog.getSaveFileName(
            None,
            "保存截图",
            str(Path.home() / f"adb_screencap_{serial.replace(':', '_')}.png"),
            "PNG (*.png)",
        )
        if not dest:
            return
        remote = "/sdcard/adbrun_screencap.png"
        # 队列：截图 → 拉回 → 清理
        self._enqueue_commands(
            [
                f'adb -s "{serial}" shell screencap -p {remote}',
                f'adb -s "{serial}" pull {remote} "{dest}"',
                f'adb -s "{serial}" shell rm -f {remote}',
            ]
        )

    @Slot()
    def restartAdbServer(self) -> None:
        if self._shell is None:
            return
        if self._adb_restart_thread is not None:
            self.toastRequested.emit("上一轮 ADB 重启还没结束", "warning")
            return
        if self._command_running or self._loop_send_active:
            self.toastRequested.emit("请先等待当前命令或循环结束", "warning")
            return
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return

        worker = AdbServerRestartWorker()
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_adb_restart_finished)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._teardown_adb_restart)
        self._adb_restart_worker = worker
        self._adb_restart_thread = thread
        self.setStatusMessage("正在重启 ADB 服务…")
        self.busyOverlayRequested.emit(
            "正在重启 ADB 服务",
            "正在结束旧进程并重新拉起 adb，冷启动可能需要几秒。",
        )
        thread.start()

    @Slot()
    def connectWirelessDevice(self) -> None:
        """先问 host:port，再 adb connect。"""
        endpoint = self._dialogs.ask_prompt(
            title="无线连接",
            message="输入设备 IP:端口（需先 adb tcpip 5555）",
            placeholder="192.168.1.10:5555",
            value="",
        )
        endpoint = str(endpoint or "").strip()
        if not endpoint:
            return
        self.submitCommand(f'adb connect "{endpoint}"')
        QTimer.singleShot(600, self.refreshDevices)

    @Slot(str)
    def submitCommand(self, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        self._discard_terminal_input_draft()
        # 上一条命令还在跑时，侧栏动作仍可能被点到。
        # PTY 严格一次一条，回显、输出和提示符才都属于同一轮命令。
        if self._shell is not None and not self._shell.last_prompt:
            self.toastRequested.emit("Shell 还在连接，提示符出现后再发送", "warning")
            return
        if self._command_running:
            self._command_queue.append(text)
            self._emit_queue_length()
            self.setPromptStatus("队列中")
            self.setStatusMessage(f"命令已排队 · 等待当前命令完成 · {len(self._command_queue)} 条待发送")
            return
        # 注入路径（循环 / 定时 / 侧栏）不走 TerminalHost.submitInput，所以在这里画命令行。
        self._on_command_submitted(text, echo=True)
        # 侧栏注入后焦点留在终端。
        QTimer.singleShot(0, self.focusTerminal)

    def _discard_terminal_input_draft(self) -> None:
        if self._terminal_host is None:
            return
        try:
            self._terminal_host.discard_input_draft()
        except Exception:
            pass

    @Slot(str, result="QVariant")
    def completeQuickCommands(self, prefix: str):
        """按本地指令库做 Tab 补全（匹配 ``command`` 的前缀）。"""
        try:
            return self._quick_store.match_command_prefix(
                prefix,
                limit=12,
                include_composite=bool(self._tab_complete_include_composite),
            )
        except Exception:
            return []

    @Slot(str)
    def runQuickCommand(self, command_id: str) -> None:
        """解析指令库 / 历史条目并下发（需要时先弹参数框）。"""
        payload = self._quick_store.find_by_id(command_id)
        if payload is None:
            self.toastRequested.emit("找不到该快捷指令", "warning")
            return
        self._dispatch_quick_payload(payload)

    @Slot(str)
    def runQuickCommandGroup(self, group_name: str) -> None:
        """把一个分组里的指令库命令全部排队（批量发送）。"""
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        if self._automation_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        if self._loop_send_active:
            self.toastRequested.emit("循环发送中，请先停止", "warning")
            return
        group_name = str(group_name or "").strip()
        if not group_name:
            return
        items = [
            item
            for item in self._quick_store.commands
            if (str(item.get("group") or "").strip() or "默认分组") == group_name
        ]
        if not items:
            self.toastRequested.emit(f"分组「{group_name}」没有指令", "info")
            return
        # 逐条解析参数；用户取消某个对话框就中止剩下的。
        lines: list[str] = []
        for payload in items:
            resolved = self._resolve_quick_command_text(payload)
            if resolved is None:
                if lines:
                    self.toastRequested.emit(
                        f"已取消后续；将执行已确认的 {len(lines)} 行",
                        "warning",
                    )
                else:
                    self.toastRequested.emit("已取消批量发送", "info")
                break
            chunk = [
                line.strip()
                for line in resolved.replace("\r\n", "\n").split("\n")
                if line.strip()
            ]
            if not chunk:
                continue
            self._quick_store.record_usage(payload)
            self._quick_store.record_history(
                "\n".join(chunk),
                label=str(payload.get("label") or "").strip(),
                group=group_name,
                interval_ms=int(payload.get("interval_ms") or 0),
            )
            lines.extend(chunk)
        if not lines:
            return
        first, *rest = lines
        self._command_queue.extend(rest)
        self._emit_queue_length()
        self.submitCommand(first)
        self.setStatusMessage(f"批量发送 · {group_name} · 共 {len(lines)} 行")
        self.toastRequested.emit(
            f"批量发送「{group_name}」· {len(items)} 条指令 · {len(lines)} 行",
            "success",
        )

    @Slot(str)
    def toggleQuickGroup(self, group_name: str) -> None:
        if self._quick_model is None:
            return
        name = str(group_name or "").strip()
        if not name:
            return
        current = self._quick_model.visible_group_expanded(name, default=True)
        self._quick_model.set_group_expanded(name, not current)

    @Slot()
    def addQuickCommand(self) -> None:
        self._edit_or_add_quick_command(command_id="")

    @Slot(str)
    def editQuickCommand(self, command_id: str) -> None:
        self._edit_or_add_quick_command(command_id=command_id)

    @Slot(str, str, result=bool)
    def updateQuickCommandText(self, command_id: str, command_text: str) -> bool:
        """行内编辑命令正文（仅指令库条目）。"""
        command_id = str(command_id or "").strip()
        if not command_id:
            return False
        if self._quick_store.find_library_index(command_id) is None:
            return False
        payload = self._quick_store.find_by_id(command_id)
        if payload is None:
            return False
        next_text = str(command_text or "").replace("\r\n", "\n")
        if str(payload.get("command") or "").replace("\r\n", "\n") == next_text:
            return True
        if not next_text.strip():
            self.toastRequested.emit("命令内容不能为空", "warning")
            return False
        updated = dict(payload)
        updated["command"] = next_text
        saved = self._quick_store.upsert_command(updated)
        if saved is None:
            self.toastRequested.emit("保存命令失败", "error")
            return False
        return True

    @Slot(str)
    def deleteQuickCommand(self, command_id: str) -> None:
        command_id = str(command_id or "").strip()
        if not command_id:
            return
        payload = self._quick_store.find_by_id(command_id)
        if payload is None or self._quick_store.find_library_index(command_id) is None:
            self.toastRequested.emit("只能删除指令库中的条目", "warning")
            return
        label = str(payload.get("label") or command_id)
        if not self._confirm_delete(label):
            return
        if self._quick_store.delete_command(command_id):
            self.setStatusMessage(f"已删除「{label}」")
            self.toastRequested.emit(f"已删除「{label}」", "success")
        else:
            self.toastRequested.emit("删除失败", "error")

    @Slot(str)
    def toggleFavoriteQuickCommand(self, command_id: str) -> None:
        command_id = str(command_id or "").strip()
        if not command_id:
            return
        if self._quick_store.find_library_index(command_id) is None:
            self.toastRequested.emit("历史项请先加入指令库再收藏", "info")
            return
        favorited = self._quick_store.toggle_favorite(command_id)
        self.toastRequested.emit("已加入收藏" if favorited else "已取消收藏", "success")

    @Slot(str)
    def cloneQuickCommand(self, command_id: str) -> None:
        """在原指令后面复制一条指令库命令，然后打开编辑器。"""
        command_id = str(command_id or "").strip()
        if not command_id:
            self.toastRequested.emit("请先选中一条指令", "info")
            return
        if self._quick_store.find_library_index(command_id) is None:
            self.toastRequested.emit("只能克隆指令库中的条目", "warning")
            return
        cloned = self._quick_store.clone_command(command_id)
        if cloned is None:
            self.toastRequested.emit("克隆失败", "error")
            return
        clone_id = str(cloned.get("id") or "").strip()
        label = str(cloned.get("label") or "指令").strip() or "指令"
        self.setStatusMessage(f"已克隆「{label}」")
        self.toastRequested.emit(f"已克隆「{label}」，正在打开编辑", "success")
        if clone_id:
            QTimer.singleShot(0, lambda cid=clone_id: self.editQuickCommand(cid))

    @Slot(str, bool)
    def setQuickCommandSelected(self, command_id: str, selected: bool) -> None:
        if self._quick_model is None:
            return
        self._quick_model.set_selected(str(command_id or ""), bool(selected))

    @Slot(str)
    def toggleQuickCommandSelected(self, command_id: str) -> None:
        if self._quick_model is None:
            return
        self._quick_model.toggle_selected(str(command_id or ""))

    @Slot()
    def clearQuickCommandSelection(self) -> None:
        if self._quick_model is None:
            return
        self._quick_model.clear_selection()

    @Slot()
    def selectAllVisibleQuickCommands(self) -> None:
        if self._quick_model is None:
            return
        self._quick_model.select_all_visible()

    @Slot(str)
    def selectQuickCommandGroup(self, group_name: str) -> None:
        if self._quick_model is None:
            return
        self._quick_model.select_group(str(group_name or ""), True)

    @Slot()
    def runSelectedQuickCommands(self) -> None:
        """按勾选顺序把选中的命令排队。"""
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        if self._automation_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        if self._loop_send_active:
            self.toastRequested.emit("循环发送中，请先停止", "warning")
            return
        if self._quick_model is None:
            return
        ids = self._quick_model.selected_ids()
        if not ids:
            self.toastRequested.emit("请先勾选要执行的指令", "info")
            return
        lines: list[str] = []
        used_labels: list[str] = []
        for command_id in ids:
            payload = self._quick_store.find_by_id(command_id)
            if payload is None:
                continue
            resolved = self._resolve_quick_command_text(payload)
            if resolved is None:
                if lines:
                    self.toastRequested.emit(
                        f"已取消后续；将执行已确认的 {len(lines)} 行",
                        "warning",
                    )
                else:
                    self.toastRequested.emit("已取消顺序执行", "info")
                break
            chunk = [
                line.strip()
                for line in resolved.replace("\r\n", "\n").split("\n")
                if line.strip()
            ]
            if not chunk:
                continue
            self._quick_store.record_usage(payload)
            self._quick_store.record_history(
                "\n".join(chunk),
                label=str(payload.get("label") or "").strip(),
                group=str(payload.get("group") or "").strip(),
                interval_ms=int(payload.get("interval_ms") or 0),
            )
            lines.extend(chunk)
            used_labels.append(str(payload.get("label") or command_id))
        if not lines:
            return
        first, *rest = lines
        self._command_queue.extend(rest)
        self._emit_queue_length()
        self.submitCommand(first)
        self.setStatusMessage(f"顺序执行 · {len(used_labels)} 条 · 共 {len(lines)} 行")
        self.toastRequested.emit(
            f"顺序执行 {len(used_labels)} 条指令 · {len(lines)} 行",
            "success",
        )

    @Slot()
    def addQuickCommandGroup(self) -> None:
        name = self._dialogs.ask_prompt(
            title="新建分组",
            label="分组名称",
            placeholder="例如：设备连接",
            confirm_text="创建",
        )
        if name is None:
            return
        ok2, message = self._quick_store.add_group(name)
        if not ok2:
            self.toastRequested.emit(message or "新建分组失败", "warning")
            return
        self.toastRequested.emit(f"已新建分组「{str(name).strip()}」", "success")

    @Slot(str)
    def renameQuickCommandGroup(self, group_name: str) -> None:
        old = str(group_name or "").strip()
        if not old:
            return
        new_name = self._dialogs.ask_prompt(
            title="分组改名",
            label="新的分组名称",
            value=old,
            confirm_text="改名",
        )
        if new_name is None:
            return
        new_name = str(new_name or "").strip()
        if not new_name or new_name == old:
            return
        if new_name in self._quick_store.groups and new_name != old:
            if not self._dialogs.ask_confirm(
                title="重命名分组",
                message=f"目标分组已经存在。\n是否把「{old}」中的指令合并到「{new_name}」？",
                confirm_text="合并分组",
                cancel_text="取消",
                confirm_type="filled",
            ):
                return
        ok2, message = self._quick_store.rename_group(old, new_name)
        if not ok2:
            self.toastRequested.emit(message or "改名失败", "warning")
            return
        self.toastRequested.emit(f"分组已改为「{new_name}」", "success")

    @Slot(str)
    def deleteQuickCommandGroup(self, group_name: str) -> None:
        name = str(group_name or "").strip()
        if not name:
            return
        has_commands = any(
            str(item.get("group") or "").strip() == name for item in self._quick_store.commands
        )
        detail = (
            f"分组「{name}」下的指令也会一并删除。"
            if has_commands
            else f"空分组「{name}」将被删除。"
        )
        if not self._dialogs.ask_confirm(
            title="删除分组",
            message=f"删除后无法直接恢复。\n{detail}",
            confirm_text="删除分组",
            cancel_text="保留",
            confirm_type="danger",
        ):
            return
        ok2, message, deleted = self._quick_store.delete_group(name, delete_commands=True)
        if not ok2:
            self.toastRequested.emit(message or "删除失败", "error")
            return
        if deleted:
            self.toastRequested.emit(f"已删除分组「{name}」及 {deleted} 条指令", "success")
        else:
            self.toastRequested.emit(f"已删除分组「{name}」", "success")

    @Slot(str)
    def addQuickCommandToGroup(self, group_name: str) -> None:
        """打开新建对话框，并尽量带上指定分组（靠存储默认值尽力而为）。"""
        group = str(group_name or "").strip()
        # 复用编辑对话框；分组已知时先确保它存在，再打开新建。
        if group:
            self._quick_store.ensure_group(group)
            self._quick_store.save()
        self._edit_or_add_quick_command(command_id="", preferred_group=group)

    @Slot(str)
    def promoteHistoryToLibrary(self, history_id: str) -> None:
        saved = self._quick_store.promote_history_to_library(history_id)
        if saved is None:
            self.toastRequested.emit("找不到该历史记录", "warning")
            return
        label = str(saved.get("label") or "指令")
        self.toastRequested.emit(f"已加入指令库「{label}」", "success")
        self.setQuickCommandViewMode("commands")

    @Slot(str)
    def deleteHistoryCommand(self, history_id: str) -> None:
        if self._quick_store.delete_history(history_id):
            self.toastRequested.emit("已删除历史", "success")
        else:
            self.toastRequested.emit("删除失败", "warning")

    @Slot()
    def clearHistoryCommands(self) -> None:
        if not self._quick_store.history_commands:
            self.toastRequested.emit("历史已经是空的", "info")
            return
        if not self._dialogs.ask_confirm(
            title="清空历史命令",
            message="确定要清空所有历史命令吗？",
            confirm_text="清空历史",
            cancel_text="保留",
            confirm_type="danger",
        ):
            return
        count = self._quick_store.clear_history()
        self.toastRequested.emit(f"已清空 {count} 条历史", "success")

    @Slot()
    def clearFavoriteCommands(self) -> None:
        if not self._quick_store.favorite_command_ids:
            self.toastRequested.emit("收藏已经是空的", "info")
            return
        if not self._dialogs.ask_confirm(
            title="清空收藏",
            message="确定清空全部收藏吗？\n不会删除指令本身。",
            confirm_text="清空收藏",
            cancel_text="取消",
            confirm_type="danger",
        ):
            return
        count = self._quick_store.clear_favorites()
        self.toastRequested.emit(f"已清空 {count} 条收藏", "success")

    @Slot(bool)
    def expandAllQuickGroups(self, expanded: bool = True) -> None:
        if self._quick_model is None:
            return
        self._quick_model.set_all_groups_expanded(bool(expanded))

    @Slot(str, str, str)
    def reorderQuickCommand(self, source_id: str, target_id: str, placement: str = "before") -> None:
        """在指令库里拖放重排（指令视图，且没有筛选）。

        placement：``before`` | ``after`` | ``into``（into 把目标当作分组名）。
        """
        if self._quick_view_mode != "commands":
            self.toastRequested.emit("仅指令视图可拖拽排序", "info")
            return
        if self._quick_filter.strip():
            self.toastRequested.emit("筛选中无法重排，请先清空搜索", "warning")
            return
        source = str(source_id or "").strip()
        target = str(target_id or "").strip()
        place = str(placement or "before").strip().lower()
        if source.startswith("group:"):
            # 拖分组头 → 重排分组
            src_group = source[len("group:") :].strip()
            tgt_group = target[len("group:") :].strip() if target.startswith("group:") else target
            ok, message = self._quick_store.reorder_group(
                src_group, tgt_group, before=(place != "after")
            )
            if not ok and message:
                self.toastRequested.emit(message, "warning")
            return
        if target.startswith("group:") or place == "into":
            group_name = target[len("group:") :].strip() if target.startswith("group:") else target
            ok, message = self._quick_store.reorder_command(
                source, group_name, placement="into", target_group=group_name
            )
        else:
            ok, message = self._quick_store.reorder_command(source, target, placement=place)
        if not ok and message:
            self.toastRequested.emit(message, "warning")

    @Slot(str, str)
    def copyText(self, text: str, toast_message: str = "") -> None:
        text = str(text or "")
        if not text:
            self.toastRequested.emit("没有可复制的内容", "info")
            return
        try:
            from PySide6.QtWidgets import QApplication

            clipboard = QApplication.clipboard()
            if clipboard is None:
                raise RuntimeError("剪贴板不可用")
            clipboard.setText(text)
            msg = str(toast_message or "").strip() or "已复制"
            self.toastRequested.emit(msg, "success")
        except Exception as exc:
            self.toastRequested.emit(str(exc), "error")

    @Slot(int)
    def setTerminalSchemeByIndex(self, index: int) -> None:
        if not (0 <= int(index) < len(self._terminal_scheme_ids)):
            return
        self.setTerminalScheme(self._terminal_scheme_ids[int(index)])

    @Slot(str)
    def setTerminalScheme(self, scheme_name: str) -> None:
        scheme_name = str(scheme_name or "").strip()
        if not scheme_name:
            return
        applied = scheme_name
        if self._terminal_host is not None:
            applied = self._terminal_host.apply_scheme(scheme_name) or scheme_name
        specialty = self._is_specialty_terminal_scheme(applied)
        if self._terminal_scheme == applied and self._scheme_user_pinned == specialty:
            return
        self._terminal_scheme = applied
        self._scheme_user_pinned = specialty
        self._persist_terminal_scheme(applied)
        self.terminalSchemeChanged.emit()
        self.setStatusMessage(f"终端配色：{applied}")
        self.toastRequested.emit(f"已切换终端配色 · {applied}", "success")

    @Slot()
    def openLogsDir(self) -> None:
        self._open_path(APP_LOGS_DIR_PATH)

    @Slot()
    def openConfigDir(self) -> None:
        path = app_config_path().parent
        self._open_path(path)

    @Slot()
    def openUserDataDir(self) -> None:
        self._open_path(APP_USER_DATA_ROOT_PATH)

    @Slot()
    def importQuickCommands(self) -> None:
        parent = self._dialog_parent()
        selected, _ = QFileDialog.getOpenFileName(parent, "导入指令库", "", "JSON 文件 (*.json)")
        if not selected:
            return
        path = Path(selected)
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
            payload = self._quick_store.extract_import_payload(raw)
            self._quick_store.apply_payload(payload, preserve_local_metadata=False)
            count = len(self._quick_store.commands)
            self.setStatusMessage(f"已导入指令库 · {count} 条")
            self.toastRequested.emit(f"已导入 {count} 条指令", "success")
        except Exception as exc:
            self.toastRequested.emit(f"导入失败：{exc}", "error")

    @Slot()
    def exportQuickCommands(self) -> None:
        parent = self._dialog_parent()
        hint = f"{APP_NAME}_quick_commands.json"
        selected, _ = QFileDialog.getSaveFileName(parent, "导出指令库", hint, "JSON 文件 (*.json)")
        if not selected:
            return
        path = Path(selected)
        if not path.suffix:
            path = path.with_suffix(".json")
        try:
            payload = self._quick_store.current_payload()
            write_json_payload(path, payload)
            count = len(payload.get("commands", []))
            self.toastRequested.emit(f"已导出 {count} 条指令", "success")
            self.setStatusMessage(f"已导出到 {path.name}")
        except Exception as exc:
            self.toastRequested.emit(f"导出失败：{exc}", "error")

    @Slot()
    def importConfigBundle(self) -> None:
        parent = self._dialog_parent()
        selected, _ = QFileDialog.getOpenFileName(parent, "导入配置", "", "JSON 文件 (*.json)")
        if not selected:
            return
        path = Path(selected)
        try:
            from terminal_app.updates.service import parse_update_config_payload, save_update_config

            raw = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                raise ValueError("配置文件必须是 JSON 对象")

            applied: list[str] = []
            if isinstance(raw.get("quick_commands"), dict):
                self._quick_store.apply_payload(
                    self._quick_store.extract_import_payload(raw),
                    preserve_local_metadata=False,
                )
                applied.append("快捷指令")
            if isinstance(raw.get("settings"), dict):
                self._apply_imported_settings(dict(raw.get("settings") or {}))
                applied.append("界面设置")
            if "update_config" in raw:
                save_update_config(parse_update_config_payload(raw.get("update_config")))
                applied.append("在线更新")
            if isinstance(raw.get("self_check"), dict):
                self._self_check_store.apply_payload(dict(raw.get("self_check") or {}))
                applied.append("自动化方案")
            if not applied:
                save_update_config(parse_update_config_payload(raw))
                applied.append("在线更新")

            self.setStatusMessage(f"已导入配置 · {'、'.join(applied)}")
            self.toastRequested.emit(f"配置导入完成：{'、'.join(applied)}", "success")
        except Exception as exc:
            self.toastRequested.emit(f"导入配置失败：{exc}", "error")

    @Slot()
    def exportConfigBundle(self) -> None:
        parent = self._dialog_parent()
        hint = f"{APP_NAME}_config_bundle.json"
        selected, _ = QFileDialog.getSaveFileName(parent, "导出配置", hint, "JSON 文件 (*.json)")
        if not selected:
            return
        path = Path(selected)
        if not path.suffix:
            path = path.with_suffix(".json")
        try:
            from terminal_app.updates.service import load_update_config, update_config_to_payload

            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            payload = {
                "bundle_type": CONFIG_BUNDLE_TYPE,
                "bundle_version": CONFIG_BUNDLE_VERSION,
                "app_name": APP_NAME,
                "quick_commands": self._quick_store.current_payload(),
                "settings": self._sanitize_settings_for_export(settings),
                "update_config": update_config_to_payload(load_update_config()),
                "self_check": dict(getattr(self._self_check_store, "payload", {}) or {}),
            }
            write_json_payload(path, payload)
            self.setStatusMessage(f"已导出配置 · {path.name}")
            self.toastRequested.emit("完整配置已导出", "success")
        except Exception as exc:
            self.toastRequested.emit(f"导出配置失败：{exc}", "error")

    @Slot(int, int)
    def startLoopSend(self, interval_ms: int = 1000, max_rounds: int = 0) -> None:
        """循环当前命令队列加上一条命令，否则用 toast 提示怎么做。"""
        if self._loop_send_active:
            self.toastRequested.emit("循环已在运行，请先停止", "warning")
            return
        if self._command_running:
            self.toastRequested.emit("请先等待当前命令结束", "warning")
            return
        commands = list(self._command_queue)
        if not commands and self._current_command and self._current_command not in {"—", "Ctrl+C"}:
            commands = [self._current_command]
        if not commands:
            self.toastRequested.emit("请先在指令库执行一条指令，再开启循环", "info")
            return
        self._begin_loop_send(
            commands,
            interval_ms=interval_ms,
            command_interval_ms=0,
            max_iterations=max_rounds,
            label="循环发送",
        )

    @Slot(str)
    def configureLoopSendForCommand(self, command_id: str) -> None:
        """打开这一条的循环设置；勾选了多条就用整组选择。"""
        payloads = self._payloads_from_selection(
            command_id,
            empty_toast="找不到该快捷指令",
        )
        if payloads:
            self._configure_and_start_loop_send(payloads)

    @Slot()
    def configureLoopSendForSelection(self) -> None:
        """先打开设置，再按勾选顺序循环当前选中项。"""
        payloads = self._payloads_from_selection(
            "",
            empty_toast="请先勾选要循环的指令",
        )
        if payloads:
            self._configure_and_start_loop_send(payloads)

    @Slot(str)
    def configureLoopSendForGroup(self, group_name: str) -> None:
        payloads = self._payloads_from_group(group_name)
        if payloads:
            self._configure_and_start_loop_send(payloads)

    @Slot(str, int, int)
    def startLoopSendForCommand(self, command_id: str, interval_ms: int = 1000, max_rounds: int = 0) -> None:
        payload = self._quick_store.find_by_id(command_id)
        if payload is None:
            self.toastRequested.emit("找不到该快捷指令", "warning")
            return
        if self._loop_send_active or self._command_running:
            self.toastRequested.emit("当前有命令在执行，请先停止", "warning")
            return
        resolved = self._resolve_quick_command_text(payload)
        if resolved is None:
            return
        lines = [line.strip() for line in resolved.replace("\r\n", "\n").split("\n") if line.strip()]
        if not lines:
            self.toastRequested.emit("命令内容为空", "warning")
            return
        label = str(payload.get("label") or "快捷指令").strip() or "快捷指令"
        self._quick_store.record_usage(payload)
        self._begin_loop_send(
            lines,
            interval_ms=interval_ms,
            command_interval_ms=0,
            max_iterations=max_rounds,
            label=label,
        )

    @Slot(int, int)
    def confirmLoopSend(self, interval_ms: int = 1000, max_rounds: int = 0) -> None:
        self.confirmLoopSendEx(interval_ms, 0, max_rounds, "")

    @Slot(int, int, int, str)
    def confirmLoopSendEx(
        self,
        interval_ms: int = 1000,
        command_interval_ms: int = 0,
        max_rounds: int = 0,
        end_marker: str = "",
    ) -> None:
        commands = list(self._pending_loop_commands)
        label = self._pending_loop_label or "循环发送"
        payloads = list(self._pending_loop_payloads)
        self._clear_pending_loop_dialog()
        if not commands:
            self.toastRequested.emit("没有可循环的命令", "warning")
            return
        if self._loop_send_active or self._command_running:
            self.toastRequested.emit("当前有命令在执行，请先停止", "warning")
            return
        for payload in payloads:
            self._quick_store.record_usage(payload)
        self._persist_loop_send_prefs(interval_ms, command_interval_ms, max_rounds, end_marker)
        self._begin_loop_send(
            commands,
            interval_ms=interval_ms,
            command_interval_ms=command_interval_ms,
            max_iterations=max_rounds,
            label=label,
            end_marker=end_marker,
        )

    @Slot(str)
    def confirmLoopSendPerCommand(self, result_json: str) -> None:
        """展开后的每条命令后面带上明确间隔，再开始循环。"""
        try:
            payload = json.loads(str(result_json or "{}"))
        except Exception:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        pending_entries = list(self._pending_loop_entries)
        pending_payloads = list(self._pending_loop_payloads)
        label = self._pending_loop_label or "循环发送"
        self._clear_pending_loop_dialog()
        if not pending_entries:
            self.toastRequested.emit("没有可循环的命令", "warning")
            return
        if self._busy_for_loop_or_schedule():
            return

        interval_by_id: dict[str, int] = {}
        repeat_by_id: dict[str, int] = {}
        original_source_ids = {str(entry["sourceId"]) for entry in pending_entries}
        pending_entries = self._apply_loop_command_edits(pending_entries, payload.get("entries"))
        if pending_entries is None:
            return
        for row in payload.get("entries") or []:
            if not isinstance(row, dict):
                continue
            entry_id = str(row.get("id") or "").strip()
            if not entry_id:
                continue
            interval_by_id[entry_id] = self._safe_non_negative_int(row.get("intervalMs", 0))
            repeat_by_id[entry_id] = max(1, min(99, self._safe_non_negative_int(row.get("repeatCount", 1), 1)))

        materialized = self._materialize_loop_queue(
            pending_entries,
            interval_by_id,
            repeat_by_id=repeat_by_id,
        )
        if materialized is None:
            return
        queue_items, used_payloads = materialized
        if not queue_items:
            self.toastRequested.emit("命令内容为空", "warning")
            return

        loop_count = self._safe_non_negative_int(payload.get("loopCount", 100), 100)
        end_marker = str(payload.get("endMarker") or "").strip()
        fallback_interval = 0
        if queue_items:
            fallback_interval = int(queue_items[0][1] or 0)
        fallback_interval = fallback_interval or self._loop_last_interval_ms or 1000
        self._persist_loop_send_prefs(fallback_interval, 0, loop_count, end_marker)
        self._persist_loop_entry_intervals(
            pending_entries,
            interval_by_id,
            persist_commands=True,
            removed_source_ids=original_source_ids - {str(entry["sourceId"]) for entry in pending_entries},
        )
        for item in used_payloads or pending_payloads:
            self._quick_store.record_usage(item)
        self._begin_loop_send_queue_items(
            queue_items,
            label=label,
            max_iterations=loop_count,
            end_marker=end_marker,
        )

    @Slot()
    def cancelLoopSendDialog(self) -> None:
        self._clear_pending_loop_dialog()

    @Slot(str)
    def configureScheduledSendForCommand(self, command_id: str) -> None:
        payloads = self._payloads_from_selection(
            command_id,
            empty_toast="找不到该快捷指令",
        )
        if payloads:
            self._configure_scheduled_send(payloads)

    @Slot()
    def configureScheduledSendForSelection(self) -> None:
        payloads = self._payloads_from_selection(
            "",
            empty_toast="请先勾选要定时发送的指令",
        )
        if payloads:
            self._configure_scheduled_send(payloads)

    @Slot(str)
    def configureScheduledSendForGroup(self, group_name: str) -> None:
        payloads = self._payloads_from_group(group_name)
        if payloads:
            self._configure_scheduled_send(payloads)

    @Slot(str)
    def confirmScheduledSend(self, result_json: str) -> None:
        try:
            payload = json.loads(str(result_json or "{}"))
        except Exception:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        pending_entries = list(self._pending_scheduled_entries)
        task_label = self._pending_scheduled_label or "定时发送"
        self._clear_pending_scheduled_dialog()
        if not pending_entries:
            self.toastRequested.emit("没有可定时的命令", "warning")
            return

        times = [
            str(item or "").strip()
            for item in (payload.get("times") or [])
            if str(item or "").strip()
        ]
        scheduled_count = 0
        last_iso = ""
        if len(pending_entries) == 1:
            if not times:
                self.toastRequested.emit("请至少设置一个发送时间", "warning")
                return
            entry = pending_entries[0]
            queue_items = self._materialize_scheduled_queue(entry)
            if queue_items is None:
                return
            for time_text in times:
                if self._schedule_quick_command_dispatch(
                    list(queue_items),
                    scheduled_at_iso=time_text,
                    label=str(entry.get("label") or task_label),
                    payloads=[entry.get("payload")] if isinstance(entry.get("payload"), dict) else [],
                    silent=True,
                ):
                    scheduled_count += 1
                    last_iso = time_text
        else:
            for index, entry in enumerate(pending_entries):
                time_text = times[index] if index < len(times) else ""
                if not time_text:
                    continue
                queue_items = self._materialize_scheduled_queue(entry)
                if queue_items is None:
                    if scheduled_count:
                        self.toastRequested.emit(
                            f"已取消后续；将定时已确认的 {scheduled_count} 条",
                            "warning",
                        )
                    break
                if self._schedule_quick_command_dispatch(
                    list(queue_items),
                    scheduled_at_iso=time_text,
                    label=str(entry.get("label") or task_label),
                    payloads=[entry.get("payload")] if isinstance(entry.get("payload"), dict) else [],
                    silent=True,
                ):
                    scheduled_count += 1
                    last_iso = time_text

        if last_iso:
            self._scheduled_last_datetime_iso = last_iso
        if scheduled_count <= 0:
            self.toastRequested.emit("定时任务设置失败", "warning")
            return
        if scheduled_count < (len(times) if len(pending_entries) == 1 else len(pending_entries)):
            self.toastRequested.emit(
                f"已设置 {scheduled_count} 个定时任务，其余未成功",
                "warning",
            )
        else:
            self.toastRequested.emit(f"已设置 {scheduled_count} 个定时任务", "success")
        self.setStatusMessage(f"定时发送已加入 · {scheduled_count} 个任务")

    @Slot()
    def cancelScheduledSendDialog(self) -> None:
        self._clear_pending_scheduled_dialog()

    @Slot()
    def cancelScheduledSend(self) -> None:
        if not self._scheduled_tasks and not self._scheduled_timer.isActive():
            self.toastRequested.emit("当前没有定时任务", "info")
            return
        count = len(self._scheduled_tasks)
        self._clear_scheduled_send_state()
        self.setStatusMessage("定时发送已取消")
        self.toastRequested.emit(
            f"已取消 {count} 个定时任务" if count else "定时发送已取消",
            "info",
        )

    @Slot()
    def stopLoopSend(self) -> None:
        if not self._loop_send_active and not self._loop_timer.isActive():
            self.toastRequested.emit("当前没有循环任务", "info")
            return
        self._stop_loop_send(message="循环发送已停止")

    @Slot()
    def clearCommandQueue(self) -> None:
        self._command_queue.clear()
        self._queue_timer.stop()
        self._emit_queue_length()
        self.setStatusMessage("执行队列已清空")
        self.toastRequested.emit("队列已清空", "success")

    # ── 自动化槽 ────────────────────────────────────────────

    @Slot()
    def loadAutomationFromQuickCommands(self) -> None:
        """挑选快捷指令分组，展开成自动化用例。"""
        if self._automation_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        groups = self._automation_available_groups()
        if not groups:
            self._set_automation_notice("当前还没有可加载的快捷指令。", tone="error")
            self._set_automation_status("没有指令 · 先在右侧快捷指令里准备几条命令")
            return

        selected = self._prompt_automation_groups(groups)
        if selected is None:
            return
        if not selected:
            self._set_automation_notice("还没选择任何分组。", tone="error")
            self._set_automation_status("未选择分组 · 勾上至少一个分组后再加载")
            return

        test_cases, skipped = self._build_automation_cases_from_groups(selected)
        if not test_cases:
            self._set_automation_notice(
                "所选分组里的指令暂时都没法直接转成自动化命令。",
                tone="error",
            )
            self._set_automation_status("加载失败 · 多为参数缺默认值或命令为空")
            return

        selected_names = [self._display_group_name(name) for name in selected]
        preview = "、".join(selected_names[:3])
        if len(selected_names) > 3:
            preview = f"{preview} 等 {len(selected_names)} 组"
        skipped_text = f" · 跳过 {len(skipped)} 条需要补参数的指令" if skipped else ""
        self._apply_automation_cases(
            test_cases,
            source_title="快捷指令",
            source_meta=(
                f"来源分组：{preview}{skipped_text}。"
                "未设置 expected 时按命令执行完成记为 PASS。"
            ),
        )

    @Slot()
    def importAutomationCsv(self) -> None:
        if self._automation_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        parent = self._dialog_parent()
        path, _ = QFileDialog.getOpenFileName(
            parent,
            "选择 CSV 文件",
            "",
            "CSV 文件 (*.csv);;所有文件 (*.*)",
        )
        if not path:
            return
        import csv

        try:
            with open(path, encoding="utf-8-sig") as handle:
                reader = csv.DictReader(handle)
                fieldnames = [
                    str(name).strip() for name in (reader.fieldnames or []) if str(name).strip()
                ]
                rows = list(reader)
        except Exception as exc:
            self._set_automation_notice(f"读取 CSV 失败：{exc}", tone="error")
            self._set_automation_status("读取失败 · 检查文件编码和表头")
            return

        command_key, expected_key, description_key = self._resolve_automation_csv_keys(fieldnames)
        if not command_key or not expected_key:
            self._set_automation_notice(
                "CSV 缺少必需列：command / expected（或 命令 / 期望）",
                tone="error",
            )
            self._set_automation_status("列不完整 · 缺少命令或期望列")
            return

        test_cases: list[dict[str, str]] = []
        for row in rows:
            command = str(row.get(command_key, "") or "").strip()
            expected = str(row.get(expected_key, "") or "").strip()
            description = (
                str(row.get(description_key, "") or "").strip() if description_key else ""
            )
            if not any((command, expected, description)):
                continue
            test_cases.append(
                {
                    "description": description or f"指令 #{len(test_cases) + 1}",
                    "command": command,
                    "expected": expected,
                }
            )
        if not test_cases:
            self._set_automation_notice("CSV 里没有可执行的有效行。", tone="error")
            self._set_automation_status("没有命令 · 导入数据为空")
            return

        path_obj = Path(path)
        self._apply_automation_cases(
            test_cases,
            source_title=path_obj.name,
            source_meta="当前来源：外部 CSV，可直接编辑后执行。",
        )

    @Slot()
    def exportAutomationSampleCsv(self) -> None:
        parent = self._dialog_parent()
        from datetime import datetime

        path, _ = QFileDialog.getSaveFileName(
            parent,
            "导出示例 CSV",
            f"自动化示例_{datetime.now():%Y%m%d_%H%M%S}.csv",
            "CSV 文件 (*.csv);;所有文件 (*.*)",
        )
        if not path:
            return
        import csv

        sample_rows: list[dict[str, str]]
        if self._automation_model is not None and self._automation_model.count > 0:
            sample_rows = self._automation_model.sample_rows(24)
        else:
            groups = [name for name, _ in self._automation_available_groups()]
            sample_rows, _ = self._build_automation_cases_from_groups(groups)
            if not sample_rows:
                sample_rows = [
                    {
                        "description": "检查设备",
                        "command": "adb devices -l",
                        "expected": "device",
                    },
                    {
                        "description": "查看设备状态",
                        "command": "adb get-state",
                        "expected": "device",
                    },
                    {
                        "description": "查看屏幕分辨率",
                        "command": "adb shell wm size",
                        "expected": "Physical size",
                    },
                ]
            sample_rows = sample_rows[:24]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(["description", "command", "expected"])
                for row in sample_rows:
                    writer.writerow(
                        [row.get("description", ""), row.get("command", ""), row.get("expected", "")]
                    )
        except Exception as exc:
            self.toastRequested.emit(f"示例 CSV 导出失败：{exc}", "error")
            return
        self._set_automation_notice("示例 CSV 已导出。", tone="success")
        self._set_automation_status("已导出 · 示例 CSV 可直接照着改")
        self.toastRequested.emit("示例 CSV 已导出", "success")

    @Slot()
    def startAutomation(self) -> None:
        if self._automation_active:
            return
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        if self._loop_send_active:
            self.toastRequested.emit("循环发送中，请先停止", "warning")
            return
        if self._automation_model is None or self._automation_model.count <= 0:
            self.toastRequested.emit("请先加载指令或导入 CSV", "info")
            return
        cases = self._automation_model.cases_for_run()
        if not any(str(case.get("command") or "").strip() for case in cases):
            self.toastRequested.emit("没有可执行的命令行", "warning")
            return
        self._automation_model.prepare_run()
        self._set_automation_counts(0, 0)
        self._set_automation_can_export(False)
        self._set_automation_notice("", tone="info")
        ok, message = self._automation_runner.start(cases)
        if not ok:
            self._set_automation_notice(message, tone="error")
            self._set_automation_status(f"无法开始 · {message}")
            self.toastRequested.emit(message, "warning")
            return
        self.setStatusMessage(f"自动化执行 · 共 {len(cases)} 条")
        self.toastRequested.emit(f"自动化开始 · {len(cases)} 条", "success")

    @Slot()
    def stopAutomation(self) -> None:
        if not self._automation_active:
            self.toastRequested.emit("当前没有自动化任务", "info")
            return
        self._automation_runner.stop()
        self._set_automation_status("已停止 · 脚本和结果会保留在列表里")
        self.setStatusMessage("自动化已停止")
        self.toastRequested.emit("自动化已停止", "info")

    @Slot()
    def exportAutomationReport(self) -> None:
        if self._automation_model is None or self._automation_model.count <= 0:
            self.toastRequested.emit("没有可导出的结果", "info")
            return
        if not self._automation_can_export and (self._automation_passed + self._automation_failed) <= 0:
            self.toastRequested.emit("请先执行一轮后再导出", "info")
            return
        from datetime import datetime
        import csv

        parent = self._dialog_parent()
        path, _ = QFileDialog.getSaveFileName(
            parent,
            "导出报告",
            f"自动化测试报告_{datetime.now():%Y%m%d_%H%M%S}.csv",
            "CSV 文件 (*.csv);;所有文件 (*.*)",
        )
        if not path:
            return
        try:
            cases = self._automation_model.cases_for_run()
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(["#", "描述", "命令", "期望", "结果", "输出摘要"])
                for i, case in enumerate(cases):
                    model_index = self._automation_model.index(i, 0)
                    result = self._automation_model.data(
                        model_index, self._automation_model.ResultRole
                    )
                    output = self._automation_model.data(
                        model_index, self._automation_model.OutputRole
                    )
                    writer.writerow(
                        [
                            i + 1,
                            case.get("description", ""),
                            case.get("command", ""),
                            case.get("expected", ""),
                            result or "",
                            output or "",
                        ]
                    )
        except Exception as exc:
            self.toastRequested.emit(f"报告导出失败：{exc}", "error")
            return
        self._set_automation_notice("报告已经导出完成。", tone="success")
        self._set_automation_status(f"已导出 · {Path(path).name}")
        self.toastRequested.emit("报告已导出", "success")

    @Slot(int, str, str)
    def setAutomationCaseField(self, row: int, field: str, value: str) -> None:
        if self._automation_active:
            return
        if self._automation_model is None:
            return
        if self._automation_model.set_field(int(row), str(field or ""), str(value or "")):
            # 用例数保持稳定，不必再发一次信号。
            pass

    @Slot()
    def clearAutomationCases(self) -> None:
        if self._automation_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        if self._automation_model is not None:
            self._automation_model.clear()
        self._set_automation_case_count(0)
        self._set_automation_counts(0, 0)
        self._set_automation_can_export(False)
        self._set_automation_source("", "")
        self._set_automation_notice("", tone="info")
        self._set_automation_status("先加载快捷指令或导入 CSV，再开始跑命令。")

    @Slot()
    def interruptCommand(self) -> None:
        """停掉正在跑的子进程。保留 shell、提示符和回滚缓冲。"""
        if self._shell is None:
            return
        self._stop_loop_send(silent=True)
        if self._automation_active:
            try:
                self._automation_runner.stop()
            except Exception:
                pass
        if self._self_check_active:
            try:
                self._self_check_runner.stop()
            except Exception:
                pass
        self._command_queue.clear()
        self._queue_timer.stop()
        self._emit_queue_length()
        if not self._shell.is_shell_running() and not self._shell.is_shell_starting():
            self.setPromptStatus("Shell 未运行")
            self._set_command_running(False)
            self.setCurrentCommand("—")
            self.toastRequested.emit("Shell 未运行", "info")
            return
        self.setPromptStatus("正在中断")
        self.setStatusMessage("正在中断当前命令，终端内容保留")
        self._log_event("Ctrl+C sent; shell session kept.")
        if not self._shell.send_ctrl_c():
            self.setPromptStatus("发送中断失败")
            self.setStatusMessage("Ctrl+C 发送失败，终端未重启")
            self.toastRequested.emit("发送 Ctrl+C 失败，终端未重启", "warning")
            return
        # 提示符检测会清掉运行标记。子进程死得慢也不要重建会话——要留住的是日志流。

    @Slot()
    def toggleLeftPanel(self) -> None:
        self.setLeftPanelVisible(not self._left_panel_visible)

    @Slot()
    def toggleRightPanel(self) -> None:
        self.setRightPanelVisible(not self._right_panel_visible)

    @Slot()
    def restartSession(self) -> None:
        self._stop_loop_send(silent=True)
        self._clear_scheduled_send_state()
        if self._automation_active:
            try:
                self._automation_runner.stop()
            except Exception:
                pass
        self._command_queue.clear()
        self._queue_timer.stop()
        self._emit_queue_length()
        self.setCurrentCommand("—")
        if self._shell is not None:
            try:
                self._shell.refresh_live_environment(rediscover_adb=True)
                self._shell.refresh_adb_status(
                    self._shell.compose_search_path(),
                    include_drive_scan=False,
                    force=True,
                )
            except Exception:
                pass
        self._start_shell_session(restart=True)
        self.toastRequested.emit("会话已重启", "success")
        QTimer.singleShot(0, self.focusTerminal)

    @Slot()
    def reloadQuickCommands(self) -> None:
        self._quick_store.reload()
        self.setStatusMessage(f"指令库已刷新 · {len(self._quick_store.commands)} 条")

    # ── 自动化（自检引擎）槽 ────────────────────────

    @Slot()
    def startSelfCheck(self) -> None:
        self._run_after_qml_handler(self._start_self_check_now)

    def _start_self_check_now(self) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化已在运行", "warning")
            return
        if self._command_running or self._loop_send_active:
            self.toastRequested.emit("请先等待当前命令或循环结束", "warning")
            return
        if self._command_queue:
            self.toastRequested.emit("执行队列非空，请先清空或等待完成", "warning")
            return
        items = self._self_check_store.active_items()
        ok, message = self._self_check_runner.start(items)
        if not ok:
            self.toastRequested.emit(message or "无法开始执行", "warning")
            return
        self._self_check_passed = 0
        self._self_check_failed = 0
        self.selfCheckPassedCountChanged.emit()
        self.selfCheckFailedCountChanged.emit()
        self._on_self_check_progress_changed()
        self.setStatusMessage("自动化已开始")

    @Slot()
    def stopSelfCheck(self) -> None:
        self._run_after_qml_handler(self._stop_self_check_now)

    def _stop_self_check_now(self) -> None:
        if not self._self_check_active:
            self.toastRequested.emit("当前没有自动化任务", "info")
            return
        self._self_check_runner.stop()

    @Slot(str, bool)
    def setSelfCheckItemEnabled(self, item_id: str, enabled: bool) -> None:
        self._run_after_qml_handler(
            lambda iid=str(item_id or ""), on=bool(enabled): self._set_self_check_item_enabled_now(iid, on)
        )

    def _set_self_check_item_enabled_now(self, item_id: str, enabled: bool) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，无法修改启用状态", "warning")
            return
        item_id = str(item_id or "").strip()
        if not item_id:
            return
        if self._self_check_store.set_item_enabled(item_id, bool(enabled)):
            if self._self_check_model is not None:
                self._self_check_model.set_enabled(item_id, bool(enabled))
            # 计数经 store.changed → 重建刷新；模型翻转保持跟手。
            enabled_count = sum(
                1 for item in self._self_check_store.active_items() if item.get("enabled")
            )
            if self._self_check_enabled_count != enabled_count:
                self._self_check_enabled_count = enabled_count
                self.selfCheckEnabledCountChanged.emit()

    @Slot(bool)
    def setAllSelfCheckItemsEnabled(self, enabled: bool) -> None:
        """启用或关闭当前自检方案里的每一项。"""
        self._run_after_qml_handler(
            lambda on=bool(enabled): self._set_all_self_check_items_enabled_now(on)
        )

    def _set_all_self_check_items_enabled_now(self, enabled: bool) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，无法修改启用状态", "warning")
            return
        if not self._self_check_store.active_items():
            self.toastRequested.emit("当前方案没有用例", "info")
            return
        changed = self._self_check_store.set_all_items_enabled(bool(enabled))
        if changed:
            self.toastRequested.emit(
                f"已{'启用' if enabled else '关闭'} {changed} 项",
                "success",
            )
        else:
            self.toastRequested.emit("没有需要变更的项", "info")

    @Slot()
    def reloadSelfCheck(self) -> None:
        self._run_after_qml_handler(self._reload_self_check_now)

    def _reload_self_check_now(self) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        self._self_check_store.reload()
        count = len(self._self_check_store.active_items())
        self.setStatusMessage(f"自动化方案已刷新 · {count} 条")
        self.toastRequested.emit(f"已刷新 · {count} 条", "success")

    @Slot()
    def exportSelfCheckReport(self) -> None:
        self._run_after_qml_handler(self._export_self_check_report_now)

    def _export_self_check_report_now(self) -> None:
        if not self._self_check_runner.has_exportable_results():
            self.toastRequested.emit("还没有可导出的结果，请先跑一轮", "info")
            return
        profile = self._self_check_store.active_profile()
        if profile is None:
            self.toastRequested.emit("当前没有自动化方案", "warning")
            return
        parent = self._dialog_parent()
        default_name = f"automation-{Path.home().name}.html"
        try:
            builder = SelfCheckReportBuilder(profile, self._self_check_runner.results())
            default_path = str(builder.default_report_path())
        except Exception:
            default_path = str(Path.home() / default_name)
        selected, _ = QFileDialog.getSaveFileName(
            parent,
            "导出测试报告",
            default_path,
            "HTML 文件 (*.html)",
        )
        if not selected:
            return
        path = Path(selected)
        if path.suffix.lower() not in {".html", ".htm"}:
            path = path.with_suffix(".html")
        try:
            builder = SelfCheckReportBuilder(profile, self._self_check_runner.results())
            exported = builder.write_html(path)
            self.setStatusMessage(f"报告已导出 · {exported.name}")
            self.toastRequested.emit(f"已导出：{exported}", "success")
            self._open_html_file(exported)
        except Exception as exc:
            self.toastRequested.emit(f"导出失败：{exc}", "error")

    def _run_after_qml_handler(self, callback) -> None:
        """改场景之前先离开当前 QML 信号处理。

        嵌套的 ``QEventLoop.exec``（文件对话框、``DialogBridge.ask_*``），以及会隐藏、
        回收或重排发送者的属性 / 模型更新，都会在 ``onClicked`` / ``onToggled``
        调用栈还活着时销毁 QML 对象。推迟到下一轮事件循环，才能避开 Qt 6.11
        ``Qt6Qml.dll`` 的访问冲突（0xc0000005）。
        """
        QTimer.singleShot(0, callback)

    @Slot()
    def addSelfCheckItem(self) -> None:
        self._run_after_qml_handler(self._add_self_check_item_now)

    def _add_self_check_item_now(self) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        if self._modal_dialog_open or self._dialogs.has_pending():
            return
        if self._self_check_store.ensure_profile("自动化方案") is None:
            self.toastRequested.emit("无法创建方案", "error")
            return
        created = self._dialogs.ask_self_check_item(
            {
                "isEdit": False,
                "name": "",
                "description": "",
                "command": "",
                "enabled": True,
                "execution_count": 1,
                "step_interval_sec": 0,
                "retry": {"max_attempts": 1, "interval_ms": 0, "timeout_ms": 10000},
                "extractor": {"mode": "direct"},
                "rules": [{"source": "value", "operator": "contains", "expected": ""}],
            }
        )
        if created is None:
            return
        saved = self._self_check_store.upsert_item(created)
        if saved is None:
            self.toastRequested.emit("保存失败", "error")
            return
        self.setStatusMessage(f"已新增「{saved.get('name')}」")
        self.toastRequested.emit(f"已新增「{saved.get('name')}」", "success")

    @Slot(str)
    def editSelfCheckItem(self, item_id: str) -> None:
        item_id = str(item_id or "").strip()
        if not item_id:
            return
        self._run_after_qml_handler(lambda iid=item_id: self._edit_self_check_item_now(iid))

    def _edit_self_check_item_now(self, item_id: str) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        if self._modal_dialog_open or self._dialogs.has_pending():
            return
        existing = self._self_check_store.find_item(item_id)
        if existing is None:
            self.toastRequested.emit("找不到该用例", "warning")
            return
        payload = dict(existing) if isinstance(existing, dict) else {}
        payload["isEdit"] = True
        payload["id"] = item_id
        updated = self._dialogs.ask_self_check_item(payload)
        if updated is None:
            return
        if not _self_check_payload_has_command(updated):
            self.toastRequested.emit("保存内容为空，已保留原用例", "warning")
            return
        # 保留原来的 id
        updated["id"] = item_id
        saved = self._self_check_store.upsert_item(updated)
        if saved is None:
            self.toastRequested.emit("保存失败", "error")
            return
        self.setStatusMessage(f"已更新「{saved.get('name')}」")

    @Slot(str)
    def deleteSelfCheckItem(self, item_id: str) -> None:
        item_id = str(item_id or "").strip()
        if not item_id:
            return
        self._run_after_qml_handler(lambda iid=item_id: self._delete_self_check_item_now(iid))

    def _delete_self_check_item_now(self, item_id: str) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        existing = self._self_check_store.find_item(item_id)
        if existing is None:
            self.toastRequested.emit("找不到该用例", "warning")
            return
        label = str(existing.get("name") or item_id)
        if not self._confirm_delete_named("删除用例", label):
            return
        if self._self_check_store.delete_item(item_id):
            self.setStatusMessage(f"已删除「{label}」")
            self.toastRequested.emit(f"已删除「{label}」", "success")
        else:
            self.toastRequested.emit("删除失败", "error")

    @Slot()
    def addSelfCheckProfile(self) -> None:
        self._run_after_qml_handler(self._add_self_check_profile_now)

    def _add_self_check_profile_now(self) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        default_name = f"自动化方案 {len(self._self_check_store.profiles()) + 1}"
        name = self._dialogs.ask_prompt(
            title="新建自动化方案",
            label="方案名称",
            value=default_name,
            confirm_text="创建",
        )
        if name is None:
            return
        name = str(name or "").strip()
        if not name:
            self.toastRequested.emit("方案名称不能为空", "warning")
            return
        profile = self._self_check_store.add_profile(name)
        if profile is None:
            self.toastRequested.emit("创建失败", "error")
            return
        self.setStatusMessage(f"已新建方案「{profile.get('name')}」")
        self.toastRequested.emit(f"已新建「{profile.get('name')}」", "success")

    @Slot()
    def renameSelfCheckProfile(self) -> None:
        self._run_after_qml_handler(self._rename_self_check_profile_now)

    def _rename_self_check_profile_now(self) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        profile = self._self_check_store.active_profile()
        if profile is None:
            self.toastRequested.emit("没有可改名的方案", "info")
            return
        old = safe_text(profile.get("name")) or "方案"
        name = self._dialogs.ask_prompt(
            title="方案改名",
            label="新的方案名称",
            value=old,
            confirm_text="改名",
        )
        if name is None:
            return
        name = str(name or "").strip()
        if not name or name == old:
            return
        if self._self_check_store.rename_profile(safe_text(profile.get("id")), name):
            self.toastRequested.emit(f"方案已改名为「{name}」", "success")
        else:
            self.toastRequested.emit("改名失败", "error")

    @Slot()
    def deleteSelfCheckProfile(self) -> None:
        self._run_after_qml_handler(self._delete_self_check_profile_now)

    def _delete_self_check_profile_now(self) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        profiles = self._self_check_store.profiles()
        if len(profiles) <= 1:
            self.toastRequested.emit("至少保留一个方案", "warning")
            return
        profile = self._self_check_store.active_profile()
        if profile is None:
            return
        name = safe_text(profile.get("name")) or "方案"
        if not self._dialogs.ask_confirm(
            title="删除方案",
            message=f"确认删除方案「{name}」？\n方案内的用例会一并删除，且无法恢复。",
            confirm_text="删除",
            cancel_text="取消",
            confirm_type="danger",
        ):
            return
        if self._self_check_store.delete_profile(safe_text(profile.get("id"))):
            self.toastRequested.emit(f"已删除方案「{name}」", "success")
        else:
            self.toastRequested.emit("删除失败", "error")

    @Slot(str)
    def duplicateSelfCheckItem(self, item_id: str) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        created = self._self_check_store.duplicate_item(item_id)
        if created is None:
            self.toastRequested.emit("复制失败", "error")
            return
        self.toastRequested.emit(f"已复制「{safe_text(created.get('name'))}」", "success")

    @Slot(str, str, str)
    def reorderSelfCheckItem(self, source_id: str, target_id: str, placement: str = "before") -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，无法调整顺序", "warning")
            return
        before = str(placement or "before").strip().lower() != "after"
        if not self._self_check_store.reorder_item(source_id, target_id, before=before):
            self.toastRequested.emit("调整顺序失败", "warning")

    @Slot()
    def loadSelfCheckFromQuickCommands(self) -> None:
        """把选中的快捷指令分组展开进当前自动化方案。"""
        self._run_after_qml_handler(self._load_self_check_from_quick_commands_now)

    def _load_self_check_from_quick_commands_now(self) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        groups = self._automation_available_groups()
        if not groups:
            self.toastRequested.emit("当前还没有可加载的快捷指令", "warning")
            return
        selected = self._prompt_automation_groups(groups)
        if selected is None:
            return
        if not selected:
            self.toastRequested.emit("还没选择任何分组", "warning")
            return
        test_cases, skipped = self._build_automation_cases_from_groups(selected)
        if not test_cases:
            self.toastRequested.emit("所选分组里暂时没有能直接转成用例的指令", "warning")
            return
        created = self._append_self_check_cases(test_cases)
        skipped_text = f" · 跳过 {len(skipped)} 条缺默认参数" if skipped else ""
        self.setStatusMessage(f"已从快捷指令加入 {len(created)} 条{skipped_text}")
        self.toastRequested.emit(
            f"已加入 {len(created)} 条用例{skipped_text}",
            "success",
        )

    @Slot()
    def importSelfCheckCases(self) -> None:
        """从 YAML 主格式导入自检用例，CSV 仍保留作兼容。"""
        self._run_after_qml_handler(self._import_self_check_cases_now)

    def _import_self_check_cases_now(self) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        parent = self._dialog_parent()
        path, _ = QFileDialog.getOpenFileName(
            parent,
            "导入用例",
            "",
            "YAML/CSV 文件 (*.yaml *.yml *.csv);;YAML 文件 (*.yaml *.yml);;CSV 文件 (*.csv);;所有文件 (*.*)",
        )
        if not path:
            return
        path_obj = Path(path)
        if path_obj.suffix.lower() == ".csv":
            self._import_self_check_csv_path(path_obj)
        else:
            self._import_self_check_yaml_path(path_obj)

    @Slot()
    def importSelfCheckCsv(self) -> None:
        self._run_after_qml_handler(self._import_self_check_csv_now)

    def _import_self_check_csv_now(self) -> None:
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return
        parent = self._dialog_parent()
        path, _ = QFileDialog.getOpenFileName(
            parent,
            "导入 CSV",
            "",
            "CSV 文件 (*.csv);;所有文件 (*.*)",
        )
        if not path:
            return
        import csv

        try:
            with open(path, encoding="utf-8-sig") as handle:
                reader = csv.DictReader(handle)
                fieldnames = [
                    str(name).strip() for name in (reader.fieldnames or []) if str(name).strip()
                ]
                rows = list(reader)
        except Exception as exc:
            self.toastRequested.emit(f"读取 CSV 失败：{exc}", "error")
            return

        command_key, expected_key, description_key = self._resolve_automation_csv_keys(fieldnames)
        if not command_key:
            self.toastRequested.emit("CSV 缺少命令列（command / 命令）", "error")
            return

        test_cases: list[dict[str, str]] = []
        for row in rows:
            command = str(row.get(command_key, "") or "").strip()
            expected = str(row.get(expected_key, "") or "").strip() if expected_key else ""
            description = (
                str(row.get(description_key, "") or "").strip() if description_key else ""
            )
            if not any((command, expected, description)):
                continue
            test_cases.append(
                {
                    "description": description or f"用例 #{len(test_cases) + 1}",
                    "command": command,
                    "expected": expected,
                }
            )
        if not test_cases:
            self.toastRequested.emit("CSV 里没有可导入的有效行", "warning")
            return
        created = self._replace_self_check_cases(test_cases)
        if not created:
            return
        self.setStatusMessage(f"已用 {Path(path).name} 覆盖当前本地方案 · {len(created)} 条")
        self.toastRequested.emit(
            f"已覆盖当前本地方案 · {len(created)} 条\n远端方案未更新",
            "success",
        )

    @Slot()
    def exportSelfCheckYaml(self) -> None:
        parent = self._dialog_parent()
        path, _ = QFileDialog.getSaveFileName(
            parent,
            "导出用例 YAML",
            f"自动化用例_{datetime.now():%Y%m%d_%H%M%S}.yaml",
            "YAML 文件 (*.yaml *.yml);;所有文件 (*.*)",
        )
        if not path:
            return
        path_obj = Path(path)
        if path_obj.suffix.lower() not in YAML_SUFFIXES:
            path_obj = path_obj.with_suffix(".yaml")
        try:
            yaml_text = dump_self_check_yaml(self._self_check_store.active_profile())
            path_obj.write_text(yaml_text, encoding="utf-8")
        except ImportError as exc:
            self.toastRequested.emit(str(exc), "error")
            return
        except Exception as exc:
            self.toastRequested.emit(f"用例 YAML 导出失败：{exc}", "error")
            return
        self.setStatusMessage(f"已导出用例 YAML · {path_obj.name}")
        self.toastRequested.emit("用例 YAML 已导出", "success")

    @Slot()
    def exportSelfCheckSampleYaml(self) -> None:
        self.exportSelfCheckYaml()

    @Slot()
    def exportSelfCheckSampleCsv(self) -> None:
        parent = self._dialog_parent()
        path, _ = QFileDialog.getSaveFileName(
            parent,
            "导出示例 CSV",
            f"自动化示例_{datetime.now():%Y%m%d_%H%M%S}.csv",
            "CSV 文件 (*.csv);;所有文件 (*.*)",
        )
        if not path:
            return
        import csv

        items = self._self_check_store.active_items()
        sample_rows: list[dict[str, str]] = []
        for item in items[:24]:
            rules = item.get("rules") if isinstance(item.get("rules"), list) else []
            expected = ""
            if rules:
                expected = str(rules[0].get("expected") or "").strip()
            sample_rows.append(
                {
                    "description": str(item.get("name") or item.get("description") or ""),
                    "command": str(item.get("command") or ""),
                    "expected": expected,
                }
            )
        if not sample_rows:
            groups = [name for name, _ in self._automation_available_groups()]
            sample_rows, _ = self._build_automation_cases_from_groups(groups)
            sample_rows = sample_rows[:24]
        if not sample_rows:
            sample_rows = [
                {
                    "description": "检查设备",
                    "command": "adb devices -l",
                    "expected": "device",
                },
                {
                    "description": "查看设备状态",
                    "command": "adb get-state",
                    "expected": "device",
                },
            ]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(["description", "command", "expected"])
                for row in sample_rows:
                    writer.writerow(
                        [row.get("description", ""), row.get("command", ""), row.get("expected", "")]
                    )
        except Exception as exc:
            self.toastRequested.emit(f"示例 CSV 导出失败：{exc}", "error")
            return
        self.toastRequested.emit("示例 CSV 已导出", "success")

    def _import_self_check_yaml_path(self, path: Path) -> list[dict[str, Any]]:
        try:
            payloads = load_self_check_yaml(path)
        except ImportError as exc:
            self.toastRequested.emit(str(exc), "error")
            return []
        except SelfCheckYamlError as exc:
            self.toastRequested.emit(str(exc), "error")
            return []
        except Exception as exc:
            self.toastRequested.emit(f"读取 YAML 失败：{exc}", "error")
            return []
        created = self._replace_self_check_items(payloads)
        if not created:
            return []
        self.setStatusMessage(f"已用 {path.name} 覆盖当前本地方案 · {len(created)} 条")
        self.toastRequested.emit(
            f"已导入 YAML 并覆盖当前本地方案 · {len(created)} 条\n远端方案未更新",
            "success",
        )
        return created

    def _import_self_check_csv_path(self, path: Path) -> list[dict[str, Any]]:
        import csv

        try:
            with path.open(encoding="utf-8-sig") as handle:
                reader = csv.DictReader(handle)
                fieldnames = [
                    str(name).strip() for name in (reader.fieldnames or []) if str(name).strip()
                ]
                rows = list(reader)
        except Exception as exc:
            self.toastRequested.emit(f"读取 CSV 失败：{exc}", "error")
            return []

        command_key, expected_key, description_key = self._resolve_automation_csv_keys(fieldnames)
        if not command_key:
            self.toastRequested.emit("CSV 缺少命令列（command / 命令）", "error")
            return []

        test_cases: list[dict[str, str]] = []
        for row in rows:
            command = str(row.get(command_key, "") or "").strip()
            expected = str(row.get(expected_key, "") or "").strip() if expected_key else ""
            description = str(row.get(description_key, "") or "").strip() if description_key else ""
            if not any((command, expected, description)):
                continue
            test_cases.append(
                {
                    "description": description or f"用例 #{len(test_cases) + 1}",
                    "command": command,
                    "expected": expected,
                }
            )
        if not test_cases:
            self.toastRequested.emit("CSV 里没有可导入的有效行", "warning")
            return []
        created = self._replace_self_check_cases(test_cases)
        if not created:
            return []
        self.setStatusMessage(f"已用 {path.name} 覆盖当前本地方案 · {len(created)} 条")
        self.toastRequested.emit(
            f"已导入 CSV 并覆盖当前本地方案 · {len(created)} 条\n远端方案未更新",
            "success",
        )
        return created

    def _replace_self_check_items(self, payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if self._self_check_store.ensure_profile("自动化方案") is None:
            self.toastRequested.emit("无法创建方案", "error")
            return []
        valid_payloads = [payload for payload in payloads if isinstance(payload, dict)]
        if not valid_payloads:
            self.toastRequested.emit("没有可导入的用例", "warning")
            return []
        return self._self_check_store.replace_items(valid_payloads)

    def _case_to_self_check_item(self, case: dict[str, str]) -> dict[str, Any]:
        expected = str(case.get("expected") or "").strip()
        name = str(case.get("description") or "").strip() or "未命名用例"
        item: dict[str, Any] = {
            "name": name,
            "description": name,
            "command": str(case.get("command") or "").strip(),
            "enabled": True,
            "execution_count": 1,
            "step_interval_sec": 0,
            "retry": {"max_attempts": 1, "interval_ms": 0, "timeout_ms": 10000},
            "extractor": {"mode": "direct"},
            "rules": [],
        }
        if expected:
            item["rules"] = [
                {
                    "source": "output",
                    "operator": "contains",
                    "expected": expected,
                }
            ]
        item["steps"] = [
            {
                "name": "步骤 1",
                "command": item["command"],
                "extractor": item["extractor"],
                "rules": item["rules"],
            }
        ]
        return item

    def _append_self_check_cases(self, cases: list[dict[str, str]]) -> list[dict[str, Any]]:
        if self._self_check_store.ensure_profile("自动化方案") is None:
            self.toastRequested.emit("无法创建方案", "error")
            return []
        payloads = [self._case_to_self_check_item(case) for case in cases if case.get("command")]
        if not payloads:
            self.toastRequested.emit("没有可导入的命令", "warning")
            return []
        return self._self_check_store.append_items(payloads)

    def _replace_self_check_cases(self, cases: list[dict[str, str]]) -> list[dict[str, Any]]:
        if self._self_check_store.ensure_profile("自动化方案") is None:
            self.toastRequested.emit("无法创建方案", "error")
            return []
        payloads = [self._case_to_self_check_item(case) for case in cases if case.get("command")]
        if not payloads:
            self.toastRequested.emit("没有可导入的命令", "warning")
            return []
        return self._self_check_store.replace_items(payloads)

    @Slot()
    def clearTerminal(self) -> None:
        if self._terminal_host is not None:
            # 还在刷的大流量命令，清空之后仍会继续追加输出。
            # 这种状态下留着外壳提示符，每一帧进来都会把提示符再往下顶一行。
            # 改等命令结束后发出的真正提示符。
            preserve_prompt = not self._command_running
            try:
                preserve_prompt = preserve_prompt and not bool(
                    getattr(self._terminal_host, "inputLocked", False)
                )
            except Exception:
                pass
            self._terminal_host.clear_terminal(preserve_prompt=preserve_prompt)
        self.setStatusMessage("终端已清空")
        QTimer.singleShot(0, self.focusTerminal)

    def getModalDialogOpen(self) -> bool:
        return self._modal_dialog_open

    modalDialogOpen = Property(bool, getModalDialogOpen, notify=modalDialogOpenChanged)

    @Slot(bool)
    def setTerminalOverlayActive(self, active: bool) -> None:
        """记下模态遮罩，被盖住的页面才能忽略指针处理。"""
        next_active = bool(active)
        if self._modal_dialog_open == next_active:
            return
        self._modal_dialog_open = next_active
        self.modalDialogOpenChanged.emit()

    @Slot()
    def focusTerminal(self) -> None:
        if self._terminal_host is not None and self._terminal_should_be_visible():
            self._terminal_host.focus_terminal()

    @Slot(str, result="QVariant")
    def setTerminalFindQuery(self, query: str):
        """在终端输出里查找。返回 {current, total} 给 QML 搜索条。"""
        if self._terminal_host is None:
            return {"current": 0, "total": 0}
        text = str(query or "")
        if not text.strip():
            self._terminal_host.clear_find_query()
            return {"current": 0, "total": 0}
        cur, total = self._terminal_host.set_find_query(text)
        return {"current": int(cur), "total": int(total)}

    @Slot(result="QVariant")
    def findNextTerminalMatch(self):
        if self._terminal_host is None:
            return {"current": 0, "total": 0}
        cur, total = self._terminal_host.find_next_match()
        return {"current": int(cur), "total": int(total)}

    @Slot(result="QVariant")
    def findPreviousTerminalMatch(self):
        if self._terminal_host is None:
            return {"current": 0, "total": 0}
        cur, total = self._terminal_host.find_previous_match()
        return {"current": int(cur), "total": int(total)}

    @Slot()
    def notifyLayoutChanged(self) -> None:
        self.schedule_layout_sync()

    def shutdown(self) -> None:
        if getattr(self, "_shutting_down", False):
            return
        self._shutting_down = True
        try:
            self._quick_store.flush_pending_save()
        except Exception:
            pass
        try:
            # 防休眠请求挂在进程线程上；控制器关闭时一定要放开。
            disable_keep_awake()
        except Exception:
            pass
        self._stop_loop_send(silent=True)
        self._clear_scheduled_send_state()
        try:
            self._automation_runner.stop()
        except Exception:
            pass
        try:
            self._self_check_runner.stop()
        except Exception:
            pass
        self._command_queue.clear()
        self._queue_timer.stop()
        self._layout_notify_timer.stop()
        self._shell_ready_watchdog.stop()
        self._device_refresh_pending = False
        worker = self._device_refresh_worker
        if worker is not None:
            try:
                worker.cancel()
            except Exception:
                pass
        self._emit_queue_length()
        for thread in (
            self._adb_restart_thread,
            self._device_refresh_thread,
        ):
            if thread is not None:
                try:
                    thread.quit()
                    thread.wait(800)
                except Exception:
                    pass
        if self._shell is not None:
            try:
                self._shell.stop_shell(wait=True)
            except Exception:
                try:
                    self._shell.stop_shell(wait=False)
                except Exception:
                    pass
        if self._terminal_host is not None:
            try:
                self._terminal_host.shutdown()
            except Exception:
                try:
                    self._terminal_host.detach()
                except Exception:
                    pass
        self._close_session_log()

    def _return_to_terminal(self) -> None:
        host = self._terminal_host
        if host is None:
            return
        host.set_workspace_visible(self._terminal_should_be_visible())
        self.schedule_layout_sync()
        QTimer.singleShot(0, self.focusTerminal)

    def _reattach_terminal(self) -> None:
        self._return_to_terminal()

    @Slot()
    def startInitialShellSession(self) -> None:
        """Qt 事件循环转起来之后的第一次 PTY 生成。"""
        if self._initial_shell_started:
            return
        self._initial_shell_started = True
        self._start_shell_session()

    def _local_startup_prompt_text(self) -> str:
        if self._shell is None:
            return "C:\\>" if os.name == "nt" else "$ "
        try:
            return self._shell.startup_prompt_text()
        except Exception:
            return "C:\\>" if os.name == "nt" else "$ "

    def _show_shell_connecting_state(self, *, restart: bool = False) -> None:
        """画布锁到 ConPTY 打出真正的提示符。不要伪造 C:\\>。"""
        if self._terminal_host is None:
            return
        try:
            self._terminal_host.discard_input_draft()
            if restart:
                self._terminal_host.clear_terminal(preserve_prompt=False)
            message = (
                "正在重启 Shell 会话…\n提示符就绪后会自动出现。"
                if restart
                else "正在启动 Shell 会话…\n提示符就绪后会自动出现。"
            )
            self._terminal_host.show_transient_placeholder(message)
            self._terminal_host.lock_input()
        except Exception:
            pass
        self.setPromptStatus("等待 Shell")
        self.setCurrentCommand("—")
        self._set_command_running(False)
        self.setStatusMessage("正在连接 Shell…")

    def _show_local_startup_prompt(self) -> None:
        self._show_shell_connecting_state()

    def _start_shell_session(self, *, restart: bool = False) -> None:
        if self._shell is None or self._terminal_host is None:
            return
        self._shell_start_trace_active = True
        self._shell_start_trace_output_seen = False
        self._shell_start_trace_started_at = time.monotonic()
        self._shell_start_trace_restart = bool(restart)
        self._shell_ready_pending_logged = False
        self._shell_ready_watchdog.stop()
        self._show_shell_connecting_state(restart=restart)
        try:
            cols, rows = self._terminal_host.terminal_size()
            self._shell.set_terminal_size(cols, rows)
        except Exception:
            pass
        try:
            self._log_event(f"Shell bootstrap requested (restart={restart}).")
            if restart:
                self._rotate_session_log("Shell session restart requested. Closing current log.")
                working_directory = self._shell.detach_active_shell_for_restart(
                    self._preserve_current_session_log()
                )
                self._start_new_session_log()
                self._log_event("Shell session started after manual restart.")
                self._shell.start_shell(working_directory=working_directory)
            else:
                self.session_logger.ensure()
                self._log_event("Shell session started.")
                self._shell.start_shell()
            self._log_event(
                "Shell bootstrap dispatched "
                f"(starting={self._shell.is_shell_starting()}, running={self._shell.is_shell_running()})."
            )
            self._shell_ready_watchdog.start()
        except Exception as exc:
            self._shell_start_trace_active = False
            self.setStatusMessage(f"Shell 启动失败: {exc}")
            self.toastRequested.emit(str(exc), "error")

    def _on_shell_ready_timeout(self) -> None:
        """继续等真正的提示符；不要用伪造的本地提示符解锁。"""
        if self._shell is None:
            return
        if self._shell.last_prompt and (
            self._shell.is_shell_running() or not self._shell_start_trace_active
        ):
            self._shell_ready_watchdog.stop()
            self._shell_start_trace_active = False
            return
        elapsed_ms = (
            int((time.monotonic() - self._shell_start_trace_started_at) * 1000)
            if self._shell_start_trace_started_at
            else 0
        )
        connecting = self._shell.is_shell_starting() or self._shell.is_shell_running()
        if connecting:
            self.setStatusMessage("正在连接 Shell…")
            if not self._shell_ready_pending_logged:
                self._log_event(
                    "Shell bootstrap still pending "
                    f"(elapsed_ms={elapsed_ms}, starting={self._shell.is_shell_starting()}, "
                    f"running={self._shell.is_shell_running()}, output_seen={self._shell_start_trace_output_seen}, "
                    f"restart={self._shell_start_trace_restart}, last_prompt={bool(self._shell.last_prompt)})."
                )
                self._shell_ready_pending_logged = True
            self._shell_ready_watchdog.start()
            return
        # 打包后的 ConPTY 导入 / 生成常常有一小段空闲。等到真正的截止时间，再告诉用户失败。
        if self._shell_start_trace_active and elapsed_ms < 30000:
            self.setStatusMessage("正在连接 Shell…")
            self._shell_ready_watchdog.start()
            return
        self.setStatusMessage("Shell 未连上，可点「重启会话」")
        self.toastRequested.emit("Shell 未连上，可点「重启会话」", "warning")
        self._log_event(
            "Shell session start timed out "
            f"(elapsed_ms={elapsed_ms}, starting={self._shell.is_shell_starting()}, "
            f"running={self._shell.is_shell_running()}, output_seen={self._shell_start_trace_output_seen}, "
            f"restart={self._shell_start_trace_restart}, last_prompt={bool(self._shell.last_prompt)})."
        )
        self._shell_start_trace_active = False
        self._shell_ready_watchdog.stop()

    def _trace_shell_bootstrap_output(self, text: str) -> None:
        if not self._shell_start_trace_active or self._shell_start_trace_output_seen:
            return
        self._shell_start_trace_output_seen = True
        snippet = " ".join(str(text or "").replace("\r", "\n").replace("\n", "\\n").split())
        if len(snippet) > 180:
            snippet = f"{snippet[:180]}..."
        elapsed_ms = int((time.monotonic() - self._shell_start_trace_started_at) * 1000) if self._shell_start_trace_started_at else 0
        self._log_event(
            f"Shell bootstrap first output after {elapsed_ms} ms: {snippet or '[empty]'}"
        )

    def _log_event(self, message: str) -> None:
        try:
            self.session_logger.append_event(message)
            self.session_logger.flush(force=True)
        except Exception:
            pass

    def _log_command_text(self, command: str) -> None:
        try:
            self.session_logger.append_command(command)
            self.session_logger.flush()
        except Exception:
            pass

    def _append_terminal_log_text(self, text: str) -> None:
        try:
            self.session_logger.append_terminal_text(text)
        except Exception:
            pass

    def _rotate_session_log(self, event: str) -> None:
        try:
            self.session_logger.append_event(event)
            self.session_logger.flush(force=True)
        except Exception:
            pass

    def _preserve_current_session_log(self) -> int:
        try:
            self.session_logger.flush(force=True)
        except Exception:
            pass
        sink_id = self._allocate_retired_session_log_sink_id()
        self._retired_session_loggers.append(self.session_logger)
        self._retired_session_loggers_by_id[sink_id] = self.session_logger
        return sink_id

    def _allocate_retired_session_log_sink_id(self) -> int:
        max_sink_id = 2_147_483_647
        start_id = self._next_retired_session_log_sink_id
        sink_id = start_id
        while sink_id in self._retired_session_loggers_by_id:
            sink_id += 1
            if sink_id > max_sink_id:
                sink_id = 1
            if sink_id == start_id:
                raise RuntimeError("No available retired session log sink id.")
        self._next_retired_session_log_sink_id = 1 if sink_id >= max_sink_id else sink_id + 1
        return sink_id

    def _start_new_session_log(self) -> None:
        self.session_logger = SessionLogger(APP_LOGS_DIR_PATH, "qml01")
        self.session_logger.ensure()

    def _close_session_log(self) -> None:
        try:
            self.session_logger.flush(force=True)
            self.session_logger.close()
        except Exception:
            pass
        while self._retired_session_loggers:
            logger = self._retired_session_loggers.popleft()
            try:
                logger.close()
            except Exception:
                pass
        self._retired_session_loggers_by_id.clear()

    def _append_retired_terminal_log_text(self, sink_id: int, text: str) -> None:
        if not text:
            return
        try:
            logger = self._retired_session_loggers_by_id.get(int(sink_id))
        except (TypeError, ValueError):
            return
        if logger is None:
            return
        try:
            logger.append_terminal_text(text)
            logger.flush(force=True)
        except Exception:
            return

    def _finish_retired_terminal_log(self, sink_id: int) -> None:
        try:
            normalized = int(sink_id)
        except (TypeError, ValueError):
            return
        logger = self._retired_session_loggers_by_id.pop(normalized, None)
        if logger is None:
            return
        try:
            logger.close()
        except Exception:
            pass
        try:
            self._retired_session_loggers.remove(logger)
        except ValueError:
            pass

    def _on_adb_restart_finished(
        self,
        ok: bool,
        message: str,
        devices: object,
        status: object,
    ) -> None:
        self.busyOverlayClosed.emit()
        text = friendly_adb_restart_message(ok, str(message or "").strip())
        if self._shell is not None:
            try:
                self._shell.cached_registry_path = read_windows_registry_path()
            except Exception:
                pass
            if isinstance(status, AdbStatus):
                try:
                    self._shell.apply_detection_result(
                        status,
                        tuple(devices or ()) if ok else (),
                        update_devices=bool(ok),
                    )
                except Exception:
                    if ok and devices is not None:
                        try:
                            self._shell.apply_device_list(tuple(devices or ()))
                        except Exception:
                            pass
            elif ok and devices is not None:
                try:
                    self._shell.apply_device_list(tuple(devices or ()))
                except Exception:
                    pass
        if ok:
            self.setStatusMessage(text or "ADB 服务已重启")
            self.toastRequested.emit(text or "ADB 服务已重启", "success")
            self._log_event(text or "ADB server restarted")
            self._refresh_devices_once()
        else:
            self.setStatusMessage(text or "ADB 服务重启失败")
            self.toastRequested.emit(text or "ADB 服务重启失败", "error")
            self._log_event(text or "ADB server restart failed")

    def _teardown_adb_restart(self) -> None:
        self._adb_restart_thread = None
        self._adb_restart_worker = None
        self.busyOverlayClosed.emit()

    def _refresh_status_context(self) -> None:
        if self._command_running:
            return
        if self._scheduled_tasks:
            next_text = self.getScheduledSendNextText()
            count = len(self._scheduled_tasks)
            prefix = f"定时 {count} 个"
            if next_text:
                self.setStatusMessage(f"{prefix} · 下一条 {next_text}")
            else:
                self.setStatusMessage(prefix)
            return
        if self._adb_found:
            short = self._adb_path
            if len(short) > 48:
                short = "…" + short[-46:]
            target = self._active_target_serial()
            if target:
                self.setStatusMessage(f"目标 {target} · 设备 {self._device_count} 台 · {short}")
            else:
                self.setStatusMessage(f"设备 {self._device_count} 台 · {short}")
        else:
            self.setStatusMessage("ADB 未找到 · 可点检测")

    def _unlock_terminal_input(self) -> None:
        """提交路径中止或失败时，解开 QML 终端的输入锁。"""
        if self._terminal_host is None:
            return
        try:
            self._terminal_host.set_prompt_ready()
        except Exception:
            pass

    def _set_terminal_raw_input_enabled(self, enabled: bool) -> None:
        if self._terminal_host is None:
            return
        try:
            self._terminal_host.setRawInputEnabled(bool(enabled))
        except Exception:
            pass

    def _on_command_submitted(self, command: str, echo: bool = False) -> None:
        # 这个信号之前 TerminalHost 已经 lock_input() 了；每条退出路径
        # 要么等到提示符解锁，要么调用 _unlock_terminal_input。
        if self._shell is None:
            self._unlock_terminal_input()
            return
        if not self._shell.last_prompt:
            if command.strip():
                self.toastRequested.emit("Shell 还在连接，提示符出现后再发送", "warning")
            self.setPromptStatus("等待 Shell")
            self.setStatusMessage("正在连接 Shell…")
            self._set_command_running(False)
            try:
                if self._terminal_host is not None:
                    self._terminal_host.lock_input()
            except Exception:
                pass
            return
        if self._self_check_active:
            self.toastRequested.emit("自动化运行中，请先停止再手动输入", "warning")
            self._unlock_terminal_input()
            return
        # 空行 / 空白：仍然发送，CMD/PTY 才会回一个新提示符。
        # 提前返回会让 input_locked=True，界面看起来像卡死。
        raw = command if command is not None else ""
        stripped = raw.strip()
        typed = stripped
        if stripped:
            prepared = self._prepare_command_for_dispatch(stripped)
            if prepared is None:
                if self._command_queue:
                    self._command_queue.clear()
                    self._emit_queue_length()
                    self.toastRequested.emit("已取消后续待发命令", "info")
                self.setPromptStatus("就绪")
                self._set_command_running(False)
                self.setCurrentCommand("—")
                self._unlock_terminal_input()
                return
            command = prepared
        else:
            command = ""
        if command:
            self._refresh_devices_if_rail_empty()
        if self._terminal_host is not None:
            try:
                if typed:
                    self._terminal_host.ensure_terminal().add_history_entry(typed)
                self._terminal_host.note_command_volume(command)
            except Exception:
                pass
            try:
                self._terminal_host.lock_input()
            except Exception:
                pass
            if echo and command:
                try:
                    self._terminal_host.echo_injected_command(command)
                except Exception:
                    pass
        self.setPromptStatus("执行中" if command else "就绪")
        self.setCurrentCommand(command if command else "—")
        self._set_command_running(True)
        if command:
            self._log_command_text(command)
        try:
            self._shell.send_command(
                command,
                working_directory=self._shell.current_working_directory(),
            )
            self._set_terminal_raw_input_enabled(self._shell.is_pty_session())
        except Exception as exc:
            self.setPromptStatus("发送失败")
            self._set_command_running(False)
            self.setCurrentCommand("—")
            self._unlock_terminal_input()
            self.toastRequested.emit(str(exc), "error")

    def _on_raw_input(self, text: str) -> None:
        if self._shell is None or not text:
            return
        # 管道只传字节，没有终端键盘语义。
        # 只有真正的 PTY 才能安全翻译方向键序列。
        if not self._shell.is_pty_session():
            return
        try:
            self._shell.send_raw_input(text)
        except Exception:
            pass

    def _on_terminal_response(self, text: str) -> None:
        """终端自身的 DA/DSR 应答不算用户键入，不能触发命令行回放判断。"""
        if self._shell is None or not text:
            return
        if not self._shell.is_pty_session():
            return
        try:
            self._shell.send_raw_input(text, track_typeahead=False)
        except Exception:
            pass

    def _on_commands_pasted(self, commands: object) -> None:
        lines = [str(c).strip() for c in (commands or []) if str(c).strip()]
        if not lines:
            return
        if self.getTerminalPasteConfirmEnabled() and len(lines) > 1:
            preview = "\n".join(lines[:8])
            if len(lines) > 8:
                preview += f"\n... 还有 {len(lines) - 8} 条"
            if not self._dialogs.ask_confirm(
                title="确认粘贴命令",
                message=f"即将发送 {len(lines)} 条命令：\n{preview}",
                confirm_text="发送",
                cancel_text="取消",
                confirm_type="filled",
            ):
                return
        self._enqueue_commands(lines)

    def _on_terminal_size_changed(self, columns: int, rows: int) -> None:
        if self._shell is None:
            return
        try:
            self._shell.set_terminal_size(int(columns), int(rows))
        except Exception:
            pass

    def _on_output(self, text: str) -> None:
        if not text:
            return
        self._trace_shell_bootstrap_output(text)
        self._check_loop_send_end_marker(text)
        self._append_terminal_log_text(text)
        if self._terminal_host is None:
            return
        # 嵌入视图藏起来时仍可以缓冲文本，等用户回来再显示。
        try:
            self._terminal_host.append_text(text)
        except Exception:
            pass

    def _on_replayed_command_echoed(self, command: str) -> None:
        """CMD 回放了历史命令：交给宿主在正确位置补画，而不是按 PTY 坐标落字。"""
        if self._terminal_host is None or not command:
            return
        try:
            self._terminal_host.echo_replayed_command(command)
        except Exception:
            pass

    def _on_startup_trace(self, message: str) -> None:
        self._log_event(f"[startup] {message}")

    def _on_prompt(self, prompt_text: str) -> None:
        if self._terminal_host is None:
            return
        self._shell_ready_watchdog.stop()
        if self._shell_start_trace_active:
            elapsed_ms = int((time.monotonic() - self._shell_start_trace_started_at) * 1000) if self._shell_start_trace_started_at else 0
            self._log_event(
                f"Shell bootstrap prompt detected after {elapsed_ms} ms: {prompt_text!r}"
            )
            self._shell_start_trace_active = False
        draft = ""
        try:
            draft = str(getattr(self._terminal_host, "inputText", "") or "")
        except Exception:
            draft = ""
        try:
            self._terminal_host.show_prompt(prompt_text or "")
        except Exception:
            pass
        if draft:
            try:
                self._terminal_host.setInputText(draft)
            except Exception:
                pass
        # 自检 / 自动化运行时，提示符周期归它们管。
        if self._self_check_active:
            self.setPromptStatus("自动化中")
            self._set_command_running(True)
            return
        if self._automation_active:
            self.setPromptStatus("自动化中")
            self._set_command_running(True)
            return
        if self._command_queue:
            self.setPromptStatus("队列中")
            self._set_command_running(True)
            try:
                self._terminal_host.lock_input()
            except Exception:
                pass
            # 提示符检测已经把 PTY 串行化了；让出一轮，等 UI 状态稳住，再发下一条排队命令。
            self._queue_timer.start(0)
            return
        if self._loop_send_active:
            if self._loop_match_found:
                self._stop_loop_send(message=f"检测到结束标志 · {self._loop_label}")
                self.setPromptStatus("就绪")
                self.setCurrentCommand("—")
                self._set_command_running(False)
                self._refresh_status_context()
                return
            if self._loop_pending_stop:
                self._stop_loop_send(message=f"循环完成 · {self._loop_label}")
                self.setPromptStatus("就绪")
                self.setCurrentCommand("—")
                self._set_command_running(False)
                self._refresh_status_context()
                return
            # 命令结束了；按配置的间隔等一下，再发下一条。
            self.setPromptStatus("循环等待")
            self._set_command_running(False)
            try:
                self._terminal_host.lock_input()
            except Exception:
                pass
            self._loop_timer.start(max(0, int(self._loop_next_delay_ms)))
            self._refresh_loop_send_progress()
            return
        self.setPromptStatus("就绪")
        self.setCurrentCommand("—")
        self._set_command_running(False)
        self._refresh_status_context()

    def _on_session_finished(self, exit_code: int) -> None:
        self._stop_loop_send(silent=True)
        self._clear_scheduled_send_state()
        if self._automation_active:
            try:
                self._automation_runner.stop()
            except Exception:
                pass
        self._command_queue.clear()
        self._queue_timer.stop()
        self._emit_queue_length()
        self.setPromptStatus("Shell 已结束")
        self.setCurrentCommand("—")
        self._set_command_running(False)
        self.setStatusMessage(f"Shell 退出码 {exit_code}")
        self._log_event(f"Shell session exited, exit_code={exit_code}")

    def _on_session_error(self, message: str) -> None:
        msg = str(message or "Shell 错误")
        self.setStatusMessage(msg)
        # 不要每次出错都把 commandRunning 强制成 false（PTY 查询等也会报错）。
        self.toastRequested.emit(msg, "error")

    def _on_adb_status(self, status: object) -> None:
        found = False
        path = ""
        if isinstance(status, AdbStatus):
            found = bool(status.found)
            path = status.path or ""
        elif status is not None:
            found = bool(getattr(status, "found", False))
            path = getattr(status, "path", None) or ""
        if self._adb_found != found:
            self._adb_found = found
            self.adbFoundChanged.emit()
        if self._adb_path != path:
            self._adb_path = path
            self.adbPathChanged.emit()
        self._refresh_status_context()

    def _on_devices(self, devices: object) -> None:
        rows = self._device_rows_from_seq(devices)
        self._apply_device_rows(rows)

    def _device_rows_from_shell(self) -> list[dict]:
        if self._shell is None:
            return []
        return self._device_rows_from_seq(getattr(self._shell, "cached_devices", ()) or ())

    def _rebuild_devices_from_cache(self) -> None:
        self._apply_device_rows(self._device_rows_from_shell())

    def _device_rows_from_seq(self, devices: object) -> list[dict]:
        rows: list[dict] = []
        seq = devices if devices is not None else ()
        try:
            for dev in seq:
                if isinstance(dev, AdbDevice):
                    serial = str(dev.serial or "")
                    state = str(dev.state or "")
                    model = str(dev.model or "")
                    product = str(dev.product or "")
                    connection = str(dev.connection or "")
                    device_name = str(dev.device or "")
                elif isinstance(dev, dict):
                    serial = str(dev.get("serial", ""))
                    state = str(dev.get("state", ""))
                    model = str(dev.get("model") or "")
                    product = str(dev.get("product") or "")
                    connection = str(dev.get("connection") or "")
                    device_name = str(dev.get("device") or "")
                else:
                    serial = str(getattr(dev, "serial", "") or "")
                    state = str(getattr(dev, "state", "") or "")
                    model = str(getattr(dev, "model", "") or "")
                    product = str(getattr(dev, "product", "") or "")
                    connection = str(getattr(dev, "connection", "") or "")
                    device_name = str(getattr(dev, "device", "") or "")

                online = state.strip().lower() == "device"
                title = (model or product or device_name or serial).strip() or serial
                meta_parts = [serial]
                if connection:
                    meta_parts.append(connection)
                if product and product not in {serial, model}:
                    meta_parts.append(product)
                rows.append({
                    "serial": serial,
                    "state": state,
                    "model": model,
                    "product": product,
                    "connection": connection,
                    "online": online,
                    "title": title,
                    "meta": " · ".join(p for p in meta_parts if p),
                    "isTarget": False,
                })
        except TypeError:
            rows = []
        return rows

    def _apply_device_rows(self, rows: list[dict]) -> None:
        online_serials = {
            str(r.get("serial") or "")
            for r in rows
            if str(r.get("state") or "").strip().lower() == "device"
        }
        candidate = (
            self._default_target_serial
            or self._pending_default_target_serial
            or ""
        ).strip()
        target = _resolve_active_target_serial(online_serials, candidate)
        # 刷新不能清掉仍在线的选择。只有选中的序列号真的变了，或已经从总线上掉了，才写入。
        self._set_default_target_serial_state(
            target,
            persist=target != candidate,
        )

        for row in rows:
            row["isTarget"] = bool(target) and row.get("serial") == target

        if self._devices_model is not None:
            self._devices_model.reset_devices(rows)
        count = len(rows)
        if self._device_count != count:
            self._device_count = count
            self.deviceCountChanged.emit()
        self._refresh_status_context()

    # ── 快捷指令 ──────────────────────────────────────────────

    def _rebuild_quick_command_model(self) -> None:
        if self._quick_model is None:
            return
        store = self._quick_store
        mode = self._quick_view_mode
        needle = self._quick_filter.strip().lower()

        if mode == "history":
            items = list(store.history_commands)
            total = len(items)
            if needle:
                items = [item for item in items if self._item_matches_filter(item, needle)]
            rows = self._flat_history_rows(items)
        elif mode == "favorites":
            fav_ids = set(store.favorite_command_ids)
            items = [
                item
                for item in store.commands
                if str(item.get("id") or "").strip() in fav_ids
            ]
            total = len(items)
            if needle:
                items = [item for item in items if self._item_matches_filter(item, needle)]
            rows = [
                self._command_row(
                    item,
                    str(item.get("group") or "").strip() or "默认分组",
                )
                for item in items
            ]
        else:
            items = list(store.commands)
            total = len(items)
            if needle:
                items = [item for item in items if self._item_matches_filter(item, needle)]
            rows = self._flat_command_rows(
                items,
                groups=store.groups,
                include_empty_groups=not bool(needle),
            )

        self._quick_model.reset_rows(rows, command_count=total if not needle else len(items))
        if self._quick_command_count != total:
            self._quick_command_count = total
            self.quickCommandCountChanged.emit()

    @staticmethod
    def _item_matches_filter(item: dict[str, Any], needle: str) -> bool:
        haystacks = (
            str(item.get("label", "")),
            str(item.get("description", "")),
            str(item.get("command", "")),
            str(item.get("group", "")),
        )
        blob = " ".join(haystacks).lower()
        return needle in blob

    def _flat_command_rows(
        self,
        items: list[dict[str, Any]],
        *,
        groups: list[str] | None = None,
        include_empty_groups: bool = False,
    ) -> list[dict[str, Any]]:
        by_group: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            group = str(item.get("group", "")).strip() or "默认分组"
            by_group.setdefault(group, []).append(item)

        ordered_groups: list[str] = []
        seen: set[str] = set()
        for name in groups or []:
            name = str(name).strip()
            if (
                name
                and name not in seen
                and (include_empty_groups or name in by_group)
            ):
                ordered_groups.append(name)
                seen.add(name)
        for name in by_group:
            if name not in seen:
                ordered_groups.append(name)
                seen.add(name)

        rows: list[dict[str, Any]] = []
        model = self._quick_model
        for group_name in ordered_groups:
            group_items = by_group.get(group_name, [])
            if not group_items and not include_empty_groups:
                continue
            if self._quick_filter.strip():
                expanded = True
            elif model is not None:
                # 给第一个分组种上展开状态，第一次点击切换的才是用户看见的样子，而不是藏着的默认值。
                default_expanded = group_name == ordered_groups[0]
                expanded = model.ensure_group_expanded(
                    group_name, default=default_expanded
                )
            else:
                expanded = group_name == ordered_groups[0]
            rows.append(
                {
                    "itemId": f"group:{group_name}",
                    "name": group_name,
                    "command": "",
                    "group": group_name,
                    "isGroup": True,
                    "description": "",
                    "groupCount": len(group_items),
                    "expanded": expanded,
                    "parameterized": False,
                    "intervalMs": 0,
                    "favorite": False,
                }
            )
            for item in group_items:
                row = self._command_row(item, group_name)
                row["expanded"] = expanded
                rows.append(row)
        return rows

    def _flat_history_rows(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for item in items:
            rows.append(
                self._command_row(
                    item,
                    str(item.get("group", "")).strip() or "历史",
                    is_history=True,
                )
            )
        return rows

    def _command_row(
        self,
        item: dict[str, Any],
        group_name: str,
        *,
        is_history: bool = False,
    ) -> dict[str, Any]:
        command_text = str(item.get("command", "")).replace("\r\n", "\n")
        parameterized = bool(parameter_definitions_from_payload(item))
        command_id = str(item.get("id") or "")
        return {
            "itemId": command_id,
            "name": str(item.get("label") or "").strip() or command_text.split("\n", 1)[0][:40],
            "command": command_text,
            "group": group_name,
            "isGroup": False,
            "description": str(item.get("description") or ""),
            "groupCount": 0,
            "expanded": True,
            "parameterized": parameterized,
            "intervalMs": int(item.get("interval_ms") or 0),
            "favorite": (not is_history) and self._quick_store.is_favorite(command_id),
            "isHistory": bool(is_history),
        }

    def _on_quick_selected_count_changed(self) -> None:
        count = 0
        if self._quick_model is not None:
            count = int(getattr(self._quick_model, "selectedCount", 0) or 0)
        if self._quick_selected_count == count:
            return
        self._quick_selected_count = count
        self.quickCommandSelectedCountChanged.emit()

    def _dispatch_quick_payload(self, payload: dict[str, Any]) -> None:
        resolved = self._resolve_quick_command_text(payload)
        if resolved is None:
            return
        lines = [line.strip() for line in resolved.replace("\r\n", "\n").split("\n") if line.strip()]
        if not lines:
            self.toastRequested.emit("命令内容为空", "warning")
            return

        label = str(payload.get("label") or "").strip()
        group = str(payload.get("group") or "").strip()
        interval_ms = int(payload.get("interval_ms") or 0)

        # 给这条指令库条目记下用量 / 历史。
        self._quick_store.record_usage(payload)
        self._quick_store.record_history(
            "\n".join(lines),
            label=label,
            group=group,
            interval_ms=interval_ms,
        )

        first, *rest = lines
        self._command_queue.extend(rest)
        self._emit_queue_length()
        self.submitCommand(first)
        if rest:
            self.setStatusMessage(f"快捷指令排队 {len(rest)} 条后续命令")

    def _resolve_quick_command_text(self, payload: dict[str, Any]) -> str | None:
        command_text = str(payload.get("command", "")).replace("\r\n", "\n").strip()
        parameters = parameter_definitions_from_payload(payload)
        if not parameters:
            return command_text

        param_list = []
        for item in parameters:
            if not isinstance(item, dict):
                continue
            param_list.append({
                "name": str(item.get("name") or "").strip(),
                "label": str(item.get("label") or item.get("placeholder") or item.get("name") or "").strip(),
                "placeholder": str(item.get("placeholder") or item.get("hint") or "").strip(),
                "default": str(item.get("default") or item.get("default_value") or ""),
                "kind": str(item.get("kind") or "").strip(),
            })
        values = self._dialogs.ask_param_input({
            "commandLabel": str(payload.get("label") or "快捷指令").strip() or "快捷指令",
            "template": command_text,
            "params": param_list,
        })
        if values is None:
            return None
        return substitute_parameters(command_text, parameters, values)

    @Slot(str, "QVariantList", str, result="QVariantList")
    def remapStepDescriptions(self, old_command: str, descriptions: list, new_command: str) -> list:
        return remap_step_descriptions(old_command, descriptions, new_command)

    def _edit_or_add_quick_command(self, *, command_id: str = "", preferred_group: str = "") -> None:
        existing = None
        if command_id:
            existing = self._quick_store.find_by_id(command_id)
            if existing is None or self._quick_store.find_library_index(command_id) is None:
                # 只有历史：预填成一条新的指令库条目
                existing = self._quick_store.find_by_id(command_id)
                command_id = ""

        groups = list(self._quick_store.groups)
        group_value = str((existing or {}).get("group", "")).strip()
        if not group_value and preferred_group:
            group_value = str(preferred_group).strip()
        result = self._dialogs.ask_quick_command_edit({
            "isEdit": bool(command_id),
            "id": command_id or "",
            "groups": groups,
            "label": str((existing or {}).get("label", "")),
            "description": str((existing or {}).get("description", "")),
            "stepDescriptions": list((existing or {}).get("step_descriptions") or []),
            "command": str((existing or {}).get("command", "")),
            "group": group_value,
            "intervalMs": int((existing or {}).get("interval_ms") or 0),
        })
        if result is None:
            return
        label_text = str(result.get("label") or "").strip()
        description_text = str(result.get("description") or "").strip()
        command_text = str(result.get("command") or "").replace("\r\n", "\n")
        group_text = str(result.get("group") or "").strip()
        interval_ms = int(result.get("interval_ms") or 0)
        if not label_text or not command_text.strip():
            return
        payload: dict[str, Any] = {
            "label": label_text,
            "description": description_text or "",
            "command": command_text,
            "group": group_text or "",
            "interval_ms": int(interval_ms or 0),
        }
        payload["step_descriptions"] = remap_step_descriptions(
            str(result.get("description_command", (existing or {}).get("command", ""))),
            result.get("step_descriptions", (existing or {}).get("step_descriptions", [])),
            command_text,
        )
        if command_id:
            payload["id"] = command_id
            if existing and existing.get("parameters"):
                payload["parameters"] = existing.get("parameters")
            if (
                existing
                and existing.get("loop_intervals")
                and str(existing.get("command") or "") == command_text
            ):
                payload["loop_intervals"] = existing.get("loop_intervals")
        saved = self._quick_store.upsert_command(payload)
        if saved is None:
            self.toastRequested.emit("保存失败，请检查名称与命令", "error")
            return
        self.setStatusMessage(f"已保存「{saved.get('label')}」")
        self.toastRequested.emit(f"已保存「{saved.get('label')}」", "success")

        if result.get("configure_loop") is True:
            # 直接用刚保存的这一条，不管旁边无关的复选框选了什么。
            QTimer.singleShot(0, lambda: self._configure_and_start_loop_send([saved]))

    def _confirm_delete(self, label: str) -> bool:
        return self._confirm_delete_named("删除快捷指令", label)

    def _confirm_delete_named(self, title: str, label: str) -> bool:
        return self._dialogs.ask_confirm(
            title=title,
            message=f"确定删除「{label}」？\n删除后无法撤销（除非重新下载或导入）。",
            confirm_text="删除",
            cancel_text="取消",
            confirm_type="danger",
        )

    def _set_self_check_can_export(self, value: bool) -> None:
        value = bool(value)
        if self._self_check_can_export == value:
            return
        self._self_check_can_export = value
        self.selfCheckCanExportChanged.emit()

    @Slot()
    def checkForUpdates(self) -> None:
        """后台检查远端清单里有没有更新的安装包。"""
        if self._update_thread is not None or self._update_download_thread is not None:
            self.toastRequested.emit("正在检查或下载更新…", "info")
            return
        try:
            from terminal_app.updates.service import UpdateCheckWorker, load_update_config
        except Exception as exc:
            self.toastRequested.emit(f"更新模块不可用: {exc}", "error")
            return
        config = load_update_config()
        if not str(getattr(config, "manifest_url", "") or "").strip():
            self.toastRequested.emit(
                "未配置在线更新地址（settings → update_config.manifest_url）",
                "warning",
            )
            return
        worker = UpdateCheckWorker(APP_VERSION, config)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_update_check_finished)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._teardown_update_check)
        self._update_worker = worker
        self._update_thread = thread
        self.setStatusMessage("正在检查更新…")
        self.toastRequested.emit("正在检查更新…", "info")
        thread.start()

    def _on_update_check_finished(self, ok: bool, has_update: bool, info: object, message: str) -> None:
        text_msg = str(message or "").strip()
        if not ok:
            self.setStatusMessage("检查更新失败")
            self.toastRequested.emit(text_msg or "检查更新失败", "error")
            return
        if has_update and info is not None:
            version = str(getattr(info, "version", "") or "")
            notes = str(getattr(info, "notes", "") or "")
            detail = f"发现新版本 v{version}" if version else (text_msg or "发现新版本")
            if notes:
                detail = f"{detail}\n{notes[:240]}"
            self.setStatusMessage(detail.split("\n")[0])
            if not self._dialogs.ask_confirm(
                title="发现新版本",
                message=detail + "\n\n确认后开始下载安装包，下载完成可选择退出并安装。",
                confirm_text="下载更新",
                cancel_text="稍后再说",
                confirm_type="filled",
            ):
                return
            self._start_update_download(info)
            return
        self.setStatusMessage(text_msg or "已是最新版本")
        self.toastRequested.emit(text_msg or "已是最新版本", "info")

    def _start_update_download(self, update_info: object) -> None:
        if self._update_download_thread is not None:
            return
        try:
            from terminal_app.updates.service import UpdateDownloadWorker, load_update_config
        except Exception as exc:
            self.toastRequested.emit(f"更新模块不可用: {exc}", "error")
            return
        config = load_update_config()
        version = str(getattr(update_info, "version", "") or "")
        self._pending_update_info = update_info
        self._downloaded_installer_path = ""
        self.updateDownloadShowRequested.emit(
            "下载更新",
            f"正在下载 v{version} 安装包…" if version else "正在下载安装包…",
            True,
            True,
        )
        worker = UpdateDownloadWorker(update_info, config)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._on_update_download_progress)
        worker.finished.connect(self._on_update_download_finished)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._teardown_update_download)
        self._update_download_worker = worker
        self._update_download_thread = thread
        self.setStatusMessage("正在下载更新…")
        thread.start()

    def _on_update_download_progress(self, received: int, total: int) -> None:
        self.updateDownloadProgress.emit(int(received or 0), int(total or 0))

    def _on_update_download_finished(
        self, ok: bool, message: str, payload: object, cancelled: bool
    ) -> None:
        text = str(message or "").strip()
        if ok:
            path = str(payload) if isinstance(payload, str) else ""
            self._downloaded_installer_path = path
            finish_msg = text or (f"已下载到：\n{path}" if path else "下载完成")
            self.setStatusMessage("更新包下载完成")
            self.updateDownloadFinished.emit(True, finish_msg)
            return
        if cancelled:
            self.setStatusMessage("更新下载已取消")
            self.updateDownloadFinished.emit(False, "下载已取消")
            self.toastRequested.emit("更新下载已取消", "info")
            return
        self.setStatusMessage("更新下载失败")
        self.updateDownloadFinished.emit(False, text or "下载失败")
        self.toastRequested.emit(text or "更新下载失败", "error")

    @Slot()
    def cancelUpdateDownload(self) -> None:
        worker = self._update_download_worker
        if worker is not None:
            try:
                worker.cancel()
            except Exception:
                pass

    @Slot()
    def installDownloadedUpdate(self) -> None:
        path = str(self._downloaded_installer_path or "").strip()
        if not path:
            self.toastRequested.emit("没有可安装的更新包", "warning")
            return
        try:
            from terminal_app.updates.service import launch_installer_after_exit

            launch_installer_after_exit(path)
        except Exception as exc:
            self.toastRequested.emit(f"启动安装器失败：{exc}", "error")
            return
        try:
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None:
                app.quit()
        except Exception:
            pass

    def _teardown_update_check(self) -> None:
        self._update_thread = None
        self._update_worker = None

    def _teardown_update_download(self) -> None:
        self._update_download_thread = None
        self._update_download_worker = None

    def _dialog_parent(self):
        try:
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None:
                return app.activeWindow()
        except Exception:
            pass
        return None

    def _open_path(self, path: Path | str) -> None:
        target = Path(path)
        try:
            target.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        if not target.exists():
            self.toastRequested.emit(f"路径不存在：{target}", "warning")
            return
        ok = QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))
        if not ok:
            self.toastRequested.emit(f"无法打开：{target}", "error")

    def _open_html_file(self, path: Path | str) -> None:
        target = Path(path)
        if not target.is_file():
            self.toastRequested.emit(f"报告不存在：{target}", "warning")
            return
        ok = QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))
        if not ok:
            self.toastRequested.emit(f"无法打开报告：{target}", "error")

    @staticmethod
    def _is_specialty_terminal_scheme(scheme_name: str | None) -> bool:
        key = str(scheme_name or "").strip().lower()
        return bool(key) and key not in {"light", "workbench"}

    def _load_stored_terminal_scheme(self) -> str:
        try:
            settings = load_app_section("settings", {})
            if isinstance(settings, dict):
                return str(settings.get("terminal_color_scheme") or "").strip()
        except Exception:
            pass
        return ""

    def _persist_terminal_scheme(self, scheme_name: str) -> None:
        try:
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            settings["terminal_color_scheme"] = str(scheme_name)
            save_app_section("settings", settings)
        except Exception:
            pass

    def _refresh_scheme_catalog(self) -> None:
        pairs: list[tuple[str, str]] = []
        if self._terminal_host is not None:
            pairs = self._terminal_host.available_schemes()
        if not pairs:
            pairs = [
                ("workbench", "工作台"),
                ("light", "浅色"),
                ("graphite", "石墨"),
                ("amber", "琥珀"),
            ]
        self._terminal_scheme_ids = [name for name, _ in pairs]
        self._terminal_scheme_labels = [f"{label} ({name})" for name, label in pairs]
        self.terminalSchemeLabelsChanged.emit()

    def _apply_initial_terminal_scheme(self) -> None:
        if self._terminal_host is None:
            return
        self._refresh_scheme_catalog()
        if self._scheme_user_pinned and self._terminal_scheme:
            applied = self._terminal_host.apply_scheme(self._terminal_scheme)
            self._terminal_scheme = applied or self._terminal_scheme
        else:
            # 交给 run_qml 的主题映射；当前配色仍然记下来。
            try:
                self._terminal_scheme = self._terminal_host.current_scheme()
            except Exception:
                self._terminal_scheme = "workbench"
        self.terminalSchemeChanged.emit()

    def _load_loop_send_prefs(self) -> None:
        try:
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                return
            self._loop_last_interval_ms = max(
                0, int(settings.get("loop_send_interval_ms") or 1000)
            )
            self._loop_last_command_interval_ms = max(
                0, int(settings.get("loop_send_command_interval_ms") or 0)
            )
            raw_count = settings.get("loop_send_count")
            if raw_count in (None, ""):
                self._loop_last_count = 100
            else:
                self._loop_last_count = max(0, int(raw_count))
            self._loop_last_end_marker = str(settings.get("loop_send_end_marker") or "")
        except Exception:
            self._loop_last_interval_ms = 1000
            self._loop_last_command_interval_ms = 0
            self._loop_last_count = 100
            self._loop_last_end_marker = ""

    def _persist_loop_send_prefs(
        self,
        interval_ms: int,
        command_interval_ms: int,
        loop_count: int,
        end_marker: str = "",
    ) -> None:
        self._loop_last_interval_ms = max(0, int(interval_ms))
        self._loop_last_command_interval_ms = max(0, int(command_interval_ms))
        self._loop_last_count = max(0, int(loop_count))
        self._loop_last_end_marker = str(end_marker or "")
        try:
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            settings["loop_send_interval_ms"] = self._loop_last_interval_ms
            settings["loop_send_command_interval_ms"] = self._loop_last_command_interval_ms
            settings["loop_send_count"] = self._loop_last_count
            settings["loop_send_end_marker"] = self._loop_last_end_marker
            save_app_section("settings", settings)
        except Exception:
            pass

    def _safe_non_negative_int(self, value: Any, default: int = 0) -> int:
        try:
            return max(0, int(value if value not in (None, "") else default))
        except (TypeError, ValueError, OverflowError):
            return max(0, int(default))

    def _busy_for_loop_or_schedule(self, *, toast: bool = True) -> bool:
        if self._loop_send_active or self._command_running:
            if toast:
                self.toastRequested.emit("当前有命令在执行，请先停止", "warning")
            return True
        if self._self_check_active:
            if toast:
                self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return True
        if self._automation_active:
            if toast:
                self.toastRequested.emit("自动化运行中，请先停止", "warning")
            return True
        return False

    def _clear_pending_loop_dialog(self) -> None:
        self._pending_loop_commands = []
        self._pending_loop_label = ""
        self._pending_loop_payloads = []
        self._pending_loop_entries = []
        self._pending_loop_show_command_interval = False

    def _clear_pending_scheduled_dialog(self) -> None:
        self._pending_scheduled_entries = []
        self._pending_scheduled_label = ""

    def _payloads_from_ids(self, ids: list[str]) -> list[dict[str, Any]]:
        payloads: list[dict[str, Any]] = []
        seen: set[str] = set()
        for command_id in ids:
            needle = str(command_id or "").strip()
            if not needle or needle in seen:
                continue
            payload = self._quick_store.find_by_id(needle)
            if payload is None:
                continue
            payloads.append(payload)
            seen.add(needle)
        return payloads

    def _payloads_from_selection(
        self,
        command_id: str = "",
        *,
        empty_toast: str = "",
    ) -> list[dict[str, Any]]:
        selected_ids: list[str] = []
        if self._quick_model is not None:
            selected_ids = [
                str(item_id or "").strip()
                for item_id in self._quick_model.selected_ids()
                if str(item_id or "").strip()
            ]
        needle = str(command_id or "").strip()
        if selected_ids and (not needle or needle in selected_ids):
            payloads = self._payloads_from_ids(selected_ids)
            if payloads:
                return payloads
        if needle:
            payload = self._quick_store.find_by_id(needle)
            if payload is not None:
                return [payload]
        if empty_toast:
            self.toastRequested.emit(empty_toast, "info" if not needle else "warning")
        return []

    def _payloads_from_group(self, group_name: str) -> list[dict[str, Any]]:
        name = str(group_name or "").strip()
        if not name:
            return []
        payloads = [
            dict(item)
            for item in self._quick_store.commands
            if (str(item.get("group") or "").strip() or "默认分组") == name
        ]
        if not payloads:
            self.toastRequested.emit(f"分组「{name}」没有指令", "info")
        return payloads

    def _command_template_lines(self, payload: dict[str, Any]) -> list[str]:
        return [
            line.strip()
            for line in str(payload.get("command") or "").replace("\r\n", "\n").split("\n")
            if line.strip()
        ]

    def _apply_loop_command_edits(
        self,
        entries: list[dict[str, Any]],
        rows: Any,
    ) -> list[dict[str, Any]] | None:
        """按循环用的同一顺序，把每个来源的步骤存下来。"""
        if not isinstance(rows, list) or not rows:
            self.toastRequested.emit("请至少保留一步命令", "warning")
            return None
        originals = {str(entry["id"]): entry for entry in entries}
        sources = {str(entry["sourceId"]): entry["payload"] for entry in entries}
        updated: list[dict[str, Any]] = []
        grouped: dict[str, list[dict[str, Any]]] = {}
        seen: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                self.toastRequested.emit("循环步骤数据无效", "warning")
                return None
            entry_id = str(row.get("id") or "").strip()
            original = originals.get(entry_id)
            source_id = str(original["sourceId"] if original else row.get("sourceId") or "")
            if (not entry_id or entry_id in seen or source_id not in sources
                    or (original is None and row.get("isNew") is not True)):
                self.toastRequested.emit("循环步骤来源无效，请重新打开设置", "warning")
                return None
            seen.add(entry_id)
            entry = dict(original) if original else {
                "id": entry_id, "sourceId": source_id, "isNew": True,
            }
            command = str(row.get("command", entry.get("command", "")) or "").strip()
            if not command or "\n" in command or "\r" in command:
                self.toastRequested.emit("每一步需填写一条非空命令", "warning")
                return None
            entry["command"] = command
            entry["description"] = str(row.get("description", entry.get("description", "")) or "").strip()
            updated.append(entry)
            grouped.setdefault(source_id, []).append(entry)

        for source_id, source_entries in grouped.items():
            source = dict(sources[source_id])
            original_ids = [entry["id"] for entry in entries if str(entry["sourceId"]) == source_id]
            if [entry["id"] for entry in source_entries] == original_ids:
                # 只改文字时，保留编辑器里已有的空行。
                rebuilt = str(source.get("command") or "").replace("\r\n", "\n").split("\n")
                positions = [index for index, line in enumerate(rebuilt) if line.strip()]
                for position, entry in zip(positions, source_entries):
                    if rebuilt[position].strip() != entry["command"]:
                        rebuilt[position] = entry["command"]
            else:
                rebuilt = [entry["command"] for entry in source_entries]
            next_command = "\n".join(rebuilt)
            changed = next_command != str(source.get("command") or "")
            source["command"] = next_command
            source["step_descriptions"] = [entry["description"] for entry in source_entries]
            for index, entry in enumerate(source_entries):
                entry["lineIndex"] = index
            for entry in source_entries:
                entry["payload"] = source
                entry["commandEdited"] = changed
        return updated

    def _materialize_loop_queue(
        self,
        entries: list[dict[str, Any]],
        interval_by_id: dict[str, int],
        repeat_by_id: dict[str, int] | None = None,
    ) -> tuple[list[tuple[str, int]], list[dict[str, Any]]] | None:
        queue_items: list[tuple[str, int]] = []
        used_payloads: list[dict[str, Any]] = []
        seen_payload_ids: set[str] = set()
        resolved_cache: dict[str, str | None] = {}
        for entry in entries:
            entry_id = str(entry.get("id") or "").strip()
            interval_ms = interval_by_id.get(
                entry_id,
                self._safe_non_negative_int(entry.get("intervalMs", 0)),
            )
            source_payload = entry.get("payload")
            source_id = str(entry.get("sourceId") or (source_payload or {}).get("id") or "")
            command = str(entry.get("command") or "").strip()
            if isinstance(source_payload, dict) and parameter_definitions_from_payload(source_payload):
                if source_id not in resolved_cache:
                    resolved_cache[source_id] = self._resolve_quick_command_text(source_payload)
                resolved = resolved_cache[source_id]
                if resolved is None:
                    # 保存结构改动和发送是同一次确认。
                    # 取消任何一个参数对话框，所有来源都必须原样留下。
                    return None
                line_index = self._safe_non_negative_int(entry.get("lineIndex", 0))
                lines = [
                    line.strip()
                    for line in str(resolved).replace("\r\n", "\n").split("\n")
                    if line.strip()
                ]
                if line_index < len(lines):
                    command = lines[line_index]
                elif lines:
                    command = lines[0]
            if not command:
                continue
            if repeat_by_id and entry_id in repeat_by_id:
                repeats = max(1, min(99, int(repeat_by_id[entry_id])))
            else:
                repeats = max(1, min(99, self._safe_non_negative_int(entry.get("repeatCount", 1), 1)))
            for _ in range(repeats):
                queue_items.append((command, interval_ms))
            if isinstance(source_payload, dict) and source_id and source_id not in seen_payload_ids:
                used_payloads.append(source_payload)
                seen_payload_ids.add(source_id)
        return queue_items, used_payloads

    def _materialize_scheduled_queue(
        self,
        entry: dict[str, Any],
    ) -> list[tuple[str, int]] | None:
        payload = entry.get("payload")
        queue_items = [
            (str(command).strip(), self._safe_non_negative_int(interval_ms))
            for command, interval_ms in (entry.get("queue_items") or [])
            if str(command).strip()
        ]
        if not isinstance(payload, dict) or not parameter_definitions_from_payload(payload):
            return queue_items
        resolved = self._resolve_quick_command_text(payload)
        if resolved is None:
            return None
        interval_ms = self._safe_non_negative_int(payload.get("interval_ms", 0))
        if queue_items:
            interval_ms = self._safe_non_negative_int(queue_items[0][1])
        return [
            (line.strip(), interval_ms)
            for line in str(resolved).replace("\r\n", "\n").split("\n")
            if line.strip()
        ]

    def _default_loop_interval_ms(self, payload: dict[str, Any] | None = None) -> int:
        """每条命令自己存的间隔，包括 0（马上继续）。

        不要回退到上一轮会话的全局间隔——那样每一行重新打开都会变成同一个数。
        """
        if payload is None:
            return 0
        return self._safe_non_negative_int(payload.get("interval_ms", 0))

    def _loop_intervals_for_payload(self, payload: dict[str, Any], line_count: int) -> list[int]:
        count = max(0, int(line_count))
        fallback = self._default_loop_interval_ms(payload)
        stored = payload.get("loop_intervals")
        values: list[int] = []
        for index in range(count):
            if isinstance(stored, list) and index < len(stored):
                values.append(self._safe_non_negative_int(stored[index], fallback))
            else:
                values.append(fallback)
        return values

    def _dialog_loop_count(self) -> int:
        # 每次新设置从 100 开始；0 仍是明确的不限次数。
        return 100

    def _expand_payloads_to_loop_entries(
        self,
        payloads: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]] | None:
        entries: list[dict[str, Any]] = []
        used_payloads: list[dict[str, Any]] = []
        labels: list[str] = []
        for payload_index, payload in enumerate(payloads):
            chunk = self._command_template_lines(payload)
            if not chunk:
                continue
            used_payloads.append(payload)
            label = str(payload.get("label") or "快捷指令").strip() or "快捷指令"
            labels.append(label)
            intervals = self._loop_intervals_for_payload(payload, len(chunk))
            descriptions = list(payload.get("step_descriptions") or [])
            source_id = str(payload.get("id") or payload_index)
            for line_index, command in enumerate(chunk):
                suffix = f" · 第 {line_index + 1} 行" if len(chunk) > 1 else ""
                entries.append(
                    {
                        "id": f"{source_id}:{line_index}",
                        "label": f"{label}{suffix}",
                        "command": command,
                        "description": (str(descriptions[line_index] or "").strip() if line_index < len(descriptions) else "")
                                       or label,
                        "intervalMs": intervals[line_index],
                        "sourceId": source_id,
                        "lineIndex": line_index,
                        "payload": payload,
                    }
                )
        return entries, used_payloads, labels

    def _persist_loop_entry_intervals(
        self,
        entries: list[dict[str, Any]],
        interval_by_id: dict[str, int],
        *,
        persist_commands: bool = False,
        removed_source_ids: set[str] | None = None,
    ) -> None:
        grouped: dict[str, list[tuple[int, int]]] = {}
        edited_commands: dict[str, str] = {}
        edited_descriptions: dict[str, list[str]] = {}
        for entry in entries:
            source_id = str(entry.get("sourceId") or "").strip()
            if not source_id:
                continue
            entry_id = str(entry.get("id") or "").strip()
            interval_ms = interval_by_id.get(
                entry_id,
                self._safe_non_negative_int(entry.get("intervalMs", 0)),
            )
            line_index = self._safe_non_negative_int(entry.get("lineIndex", 0))
            grouped.setdefault(source_id, []).append((line_index, interval_ms))
            if persist_commands and entry.get("commandEdited"):
                edited_commands[source_id] = str(entry["payload"]["command"])
            if persist_commands:
                edited_descriptions[source_id] = list(entry["payload"].get("step_descriptions") or [])
        changed = False
        for source_id in removed_source_ids or ():
            if self._quick_store.delete_command(source_id):
                changed = True
        for source_id, pairs in grouped.items():
            index = self._quick_store.find_library_index(source_id)
            if index is None:
                continue
            current = dict(self._quick_store.commands[index])
            pairs.sort(key=lambda item: item[0])
            intervals = [interval for _line, interval in pairs]
            next_interval = intervals[0] if intervals else 0
            next_lines = intervals if len(intervals) > 1 else None
            same_interval = self._safe_non_negative_int(current.get("interval_ms", 0)) == next_interval
            same_lines = list(current.get("loop_intervals") or []) == list(next_lines or [])
            next_command = edited_commands.get(source_id, str(current.get("command") or ""))
            same_command = next_command == str(current.get("command") or "")
            next_descriptions = edited_descriptions.get(source_id, list(current.get("step_descriptions") or []))
            if not any(next_descriptions):
                next_descriptions = []
            same_descriptions = next_descriptions == list(current.get("step_descriptions") or [])
            if same_interval and same_lines and same_command and same_descriptions:
                continue
            current["command"] = next_command
            current["step_descriptions"] = next_descriptions
            current["interval_ms"] = next_interval
            if next_lines:
                current["loop_intervals"] = next_lines
            else:
                current.pop("loop_intervals", None)
            if self._quick_store.upsert_command(current) is not None:
                changed = True
        if changed:
            message = "已保存步骤描述、命令和默认间隔" if persist_commands else "已把本次间隔保存为指令默认值"
            self.toastRequested.emit(message, "success")

    def _configure_and_start_loop_send(self, payloads: list[dict[str, Any]]) -> None:
        if self._busy_for_loop_or_schedule():
            return
        if not payloads:
            return
        expanded = self._expand_payloads_to_loop_entries(payloads)
        if expanded is None:
            return
        entries, used_payloads, labels = expanded
        if not entries:
            self.toastRequested.emit("命令内容为空", "warning")
            return

        multi_command = len(entries) > 1
        if len(labels) == 1 and not multi_command:
            title = f"循环发送 · {labels[0]}"
            message = (
                "将循环发送该指令。回到提示符后再按这条指令自己的间隔继续。"
                "轮次默认 100；填 0 表示一直循环。结束标志可选：终端输出里出现这段文字就自动停。"
            )
            task_label = labels[0]
        elif len(labels) == 1:
            title = f"循环发送 · {labels[0]}"
            message = (
                f"该指令会拆成 {len(entries)} 条实际命令。"
                "每一条都可以单独设间隔，执行完这条、回到提示符后再等对应毫秒。"
                "轮次默认 100；填 0 表示一直循环。"
            )
            task_label = labels[0]
        else:
            preview = "、".join(labels[:4])
            extra = f" 等 {len(labels)} 条" if len(labels) > 4 else ""
            title = f"循环发送 · {len(labels)} 条指令"
            message = (
                f"将按选择顺序循环发送：{preview}{extra}，共 {len(entries)} 条实际命令。"
                "每一条都可以单独设间隔，精确控制这条结束后等多久再发下一条。"
                "轮次默认 100；填 0 表示一直循环。"
            )
            task_label = f"{len(labels)} 条指令"

        self._pending_loop_commands = [str(item.get("command") or "") for item in entries]
        self._pending_loop_label = task_label
        self._pending_loop_payloads = used_payloads
        self._pending_loop_entries = entries
        self._pending_loop_show_command_interval = multi_command
        self.loopSendDialogRequested.emit(json.dumps({
            "title": title,
            "message": message,
            "intervalMs": int(self._loop_last_interval_ms),
            "commandIntervalMs": int(self._loop_last_command_interval_ms),
            "loopCount": int(self._dialog_loop_count()),
            "endMarker": str(self._loop_last_end_marker or ""),
            "showCommandInterval": multi_command,
            "perCommand": True,
            "sources": [
                {"id": str(item.get("id") or index), "label": str(item.get("label") or "指令")}
                for index, item in enumerate(used_payloads)
            ],
            "entries": [
                {
                    "id": item["id"],
                    "label": item["label"],
                    "description": item["description"],
                    "sourceId": item["sourceId"],
                    "command": item["command"],
                    "intervalMs": int(item["intervalMs"]),
                }
                for item in entries
            ],
        }, ensure_ascii=False))

    def _begin_loop_send(
        self,
        commands: list[str],
        *,
        interval_ms: int,
        max_iterations: int,
        label: str,
        command_interval_ms: int = 0,
        end_marker: str = "",
    ) -> None:
        normalized = [str(cmd).strip() for cmd in commands if str(cmd).strip()]
        if not normalized:
            return
        interval_ms = max(0, int(interval_ms))
        command_interval_ms = max(0, int(command_interval_ms))
        if len(normalized) == 1:
            queue_items = [(normalized[0], interval_ms)]
        else:
            queue_items = [
                (command, command_interval_ms if index < len(normalized) - 1 else interval_ms)
                for index, command in enumerate(normalized)
            ]
        self._begin_loop_send_queue_items(
            queue_items,
            label=label,
            max_iterations=max_iterations,
            end_marker=end_marker,
        )

    def _begin_loop_send_queue_items(
        self,
        queue_items: list[tuple[str, int]],
        *,
        label: str,
        max_iterations: int = 0,
        end_marker: str = "",
    ) -> None:
        normalized = [
            (str(command).strip(), max(0, int(interval_ms)))
            for command, interval_ms in queue_items
            if str(command).strip()
        ]
        if not normalized:
            return
        self._command_queue.clear()
        self._queue_timer.stop()
        self._emit_queue_length()
        self._loop_queue_items = normalized
        self._loop_commands = [command for command, _interval in normalized]
        self._loop_index = 0
        self._loop_round = 0
        self._loop_max_iterations = max(0, int(max_iterations))
        self._loop_interval_ms = normalized[-1][1] if normalized else 0
        self._loop_command_interval_ms = normalized[0][1] if len(normalized) > 1 else 0
        self._loop_next_delay_ms = 0
        self._loop_end_marker = str(end_marker or "").strip()
        self._loop_output_tail = ""
        self._loop_match_found = False
        self._loop_total_sent = 0
        self._loop_pending_stop = False
        self._loop_label = label or "循环发送"
        self._loop_send_active = True
        self._loop_progress_timer.start()
        self.loopSendActiveChanged.emit()
        rounds = (
            "不限次数"
            if self._loop_max_iterations <= 0
            else f"{self._loop_max_iterations} 轮"
        )
        marker_text = f" · 结束标志「{self._loop_end_marker}」" if self._loop_end_marker else ""
        unique_intervals = sorted({interval for _command, interval in normalized})
        if len(unique_intervals) == 1:
            rhythm = f"间隔 {unique_intervals[0]} ms"
        else:
            preview = " / ".join(f"{value} ms" for value in unique_intervals[:4])
            extra = f" 等 {len(unique_intervals)} 种" if len(unique_intervals) > 4 else ""
            rhythm = f"逐条间隔 {preview}{extra}"
        self.setStatusMessage(
            f"循环发送已开始 · {self._loop_label} · {rhythm} · {rounds}{marker_text}"
        )
        self.toastRequested.emit(f"循环发送：{self._loop_label}", "success")
        self._log_event(
            f"Loop send started: {self._loop_label}; commands={len(normalized)}; "
            f"intervals={unique_intervals}; rounds={rounds}"
        )
        self._loop_fire_current()

    def _loop_fire_current(self) -> None:
        if not self._loop_send_active:
            return
        if self._loop_match_found:
            self._stop_loop_send(message=f"检测到结束标志 · {self._loop_label}")
            return
        queue_items = self._loop_queue_items or [
            (command, self._loop_interval_ms) for command in self._loop_commands
        ]
        if not queue_items:
            return
        if self._loop_index >= len(queue_items):
            self._loop_index = 0
        if self._loop_index == 0:
            notice = f"\r\n-------- 🔁 第{self._loop_round + 1}轮开始 --------\r\n"
            self._append_terminal_log_text(notice)
            if self._terminal_host is not None:
                # 本地反馈不能进入设备输出的标记检测。
                self._terminal_host.append_text(notice)
        cmd, interval_ms = queue_items[self._loop_index]
        next_index = self._loop_index + 1
        finished_round = next_index >= len(queue_items)
        if finished_round:
            self._loop_index = 0
            self._loop_round += 1
            self._loop_next_delay_ms = interval_ms
            self._loop_pending_stop = (
                self._loop_max_iterations > 0 and self._loop_round >= self._loop_max_iterations
            )
            if self._loop_pending_stop:
                self._loop_next_delay_ms = 0
        else:
            self._loop_index = next_index
            self._loop_next_delay_ms = interval_ms
            self._loop_pending_stop = False
        self._loop_total_sent += 1
        self.submitCommand(cmd)
        self._refresh_loop_send_progress()

    def _refresh_loop_send_progress(self) -> None:
        text = ""
        count = len(self._loop_queue_items or self._loop_commands)
        if self._loop_send_active and count and self._loop_total_sent:
            round_number, step = divmod(self._loop_total_sent - 1, count)
            prefix = f"第{round_number + 1}轮 · 第{step + 1}/{count}条"
            if self._loop_timer.isActive():
                remaining_ms = max(0, self._loop_timer.remainingTime())
                remaining_seconds = ((remaining_ms + 99) // 100) / 10
                detail = f"等待 {self._loop_next_delay_ms} ms · 剩余 {remaining_seconds:.1f} 秒"
            elif self._command_running:
                detail = ("执行中 · 结束后完成循环" if self._loop_pending_stop
                          else f"执行中 · 结束后等 {self._loop_next_delay_ms} ms")
            else:
                detail = "等待终端就绪"
            text = f"{prefix} · {detail}"
        if text != self._loop_progress_text:
            self._loop_progress_text = text
            self.loopSendProgressChanged.emit()

    def _loop_tick(self) -> None:
        if not self._loop_send_active:
            return
        if self._loop_match_found:
            self._stop_loop_send(message=f"检测到结束标志 · {self._loop_label}")
            return
        if self._loop_pending_stop:
            self._stop_loop_send(message=f"循环完成 · {self._loop_label}")
            return
        if self._command_running:
            return
        self._loop_fire_current()

    def _check_loop_send_end_marker(self, text: str) -> None:
        if not self._loop_send_active or self._loop_match_found:
            return
        marker = self._loop_end_marker
        if not marker or not text:
            return
        combined = f"{self._loop_output_tail}{text}"
        if marker in combined:
            self._loop_match_found = True
            self._loop_pending_stop = True
            self._loop_timer.stop()
            if not self._command_running:
                self._stop_loop_send(message=f"检测到结束标志 · {self._loop_label}")
                return
        tail_length = max(len(marker) - 1, 0)
        self._loop_output_tail = combined[-tail_length:] if tail_length else ""

    def _stop_loop_send(self, *, message: str = "", silent: bool = False) -> None:
        was_active = self._loop_send_active or self._loop_timer.isActive()
        sent_count = self._loop_total_sent
        label = self._loop_label
        self._loop_timer.stop()
        self._loop_progress_timer.stop()
        self._loop_send_active = False
        self._loop_commands = []
        self._loop_queue_items = []
        self._loop_index = 0
        self._loop_round = 0
        self._loop_pending_stop = False
        self._loop_end_marker = ""
        self._loop_output_tail = ""
        self._loop_match_found = False
        self._loop_total_sent = 0
        self._loop_next_delay_ms = 0
        self._refresh_loop_send_progress()
        self.loopSendActiveChanged.emit()
        if was_active and not silent:
            detail = message or "循环发送已停止"
            if sent_count:
                detail = f"{detail} · 已发送 {sent_count} 条"
            self.setStatusMessage(detail)
            if message:
                self.toastRequested.emit(message, "info")
            self._log_event(f"Loop send stopped: {label}; sent={sent_count}; {detail}")
        if was_active and not self._command_running:
            self._unlock_terminal_input()
        if was_active and self._scheduled_tasks:
            self._reschedule_scheduled_timer()

    def _emit_scheduled_send_changed(self) -> None:
        self.scheduledSendActiveChanged.emit()
        self.scheduledSendCountChanged.emit()
        self.scheduledSendNextTextChanged.emit()

    def _clear_scheduled_send_state(self) -> None:
        self._scheduled_timer.stop()
        had_tasks = bool(self._scheduled_tasks)
        self._scheduled_tasks = []
        if had_tasks:
            self._emit_scheduled_send_changed()

    def _parse_scheduled_datetime(self, value: str) -> datetime | None:
        text = str(value or "").strip()
        if not text:
            return None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            return None

    def _format_scheduled_datetime(self, value: datetime) -> str:
        return value.strftime("%Y-%m-%d %H:%M:%S")

    def _default_scheduled_datetime(self, offset_seconds: int = 5) -> datetime:
        last = self._parse_scheduled_datetime(self._scheduled_last_datetime_iso)
        now = datetime.now().replace(microsecond=0)
        if last is not None and last > now:
            return last + timedelta(seconds=max(0, int(offset_seconds)))
        return now + timedelta(seconds=max(1, int(offset_seconds)))

    def _configure_scheduled_send(self, payloads: list[dict[str, Any]]) -> None:
        if not payloads:
            return
        entries: list[dict[str, Any]] = []
        labels: list[str] = []
        for payload in payloads:
            chunk = self._command_template_lines(payload)
            if not chunk:
                continue
            interval_ms = self._safe_non_negative_int(payload.get("interval_ms", 0))
            label = str(payload.get("label") or "快捷指令").strip() or "快捷指令"
            labels.append(label)
            entries.append(
                {
                    "label": label,
                    "queue_items": [(command, interval_ms) for command in chunk],
                    "payload": payload,
                }
            )
        if not entries:
            self.toastRequested.emit("命令内容为空", "warning")
            return

        total_commands = sum(len(entry["queue_items"]) for entry in entries)
        if len(labels) == 1:
            title = f"定时发送 · {labels[0]}"
            message = f"到点后发送该指令，共 {total_commands} 条实际命令。单条可添加多个开始时间。"
            task_label = labels[0]
        else:
            preview = "、".join(labels[:4])
            extra = f" 等 {len(labels)} 条" if len(labels) > 4 else ""
            title = f"定时发送 · {len(labels)} 条指令"
            message = (
                f"每条指令单独设置开始时间：{preview}{extra}。"
                f"到点后各自按自己的命令顺序发送，共 {total_commands} 条实际命令。"
            )
            task_label = f"{len(labels)} 条指令"

        dialog_items = []
        for index, entry in enumerate(entries):
            when = self._default_scheduled_datetime(5 + index)
            dialog_items.append(
                {
                    "label": entry["label"],
                    "time": self._format_scheduled_datetime(when),
                }
            )
        self._pending_scheduled_entries = entries
        self._pending_scheduled_label = task_label
        self.scheduledSendDialogRequested.emit(json.dumps({
            "title": title,
            "message": message,
            "allowMultipleTimes": len(entries) == 1,
            "items": dialog_items,
        }, ensure_ascii=False))

    def _schedule_quick_command_dispatch(
        self,
        queue_items: list[tuple[str, int]],
        *,
        scheduled_at_iso: str,
        label: str,
        payloads: list[dict[str, Any]],
        silent: bool = False,
    ) -> bool:
        normalized = [
            (str(command).strip(), self._safe_non_negative_int(interval_ms))
            for command, interval_ms in queue_items
            if str(command).strip()
        ]
        if not normalized:
            return False
        when = self._parse_scheduled_datetime(scheduled_at_iso)
        if when is None:
            return False
        time_text = self._format_scheduled_datetime(when)
        task_label = str(label or "快捷指令").strip() or "快捷指令"
        self._scheduled_tasks.append(
            {
                "task_id": self._scheduled_next_id,
                "scheduled_epoch_ms": int(when.timestamp() * 1000),
                "queue_items": normalized,
                "payloads": [item for item in payloads if isinstance(item, dict)],
                "label": task_label,
                "time_text": time_text,
                "waiting_for_loop_release": False,
            }
        )
        self._scheduled_next_id += 1
        self._log_event(f"Scheduled send queued: {task_label}; at={time_text}")
        if not silent:
            self.toastRequested.emit(f"定时任务已加入 · {task_label}", "success")
        self._reschedule_scheduled_timer()
        return True

    def _reschedule_scheduled_timer(self) -> None:
        if not self._scheduled_tasks:
            self._scheduled_timer.stop()
            self._emit_scheduled_send_changed()
            return
        self._scheduled_tasks.sort(
            key=lambda task: (
                int(task.get("scheduled_epoch_ms", 0) or 0),
                int(task.get("task_id", 0) or 0),
            )
        )
        next_task = self._scheduled_tasks[0]
        delay_ms = max(
            0,
            int(next_task.get("scheduled_epoch_ms", 0) or 0) - int(datetime.now().timestamp() * 1000),
        )
        self._scheduled_timer.start(delay_ms)
        self._emit_scheduled_send_changed()

    def _dispatch_due_scheduled_send(self) -> None:
        if not self._scheduled_tasks:
            self._reschedule_scheduled_timer()
            return
        self._scheduled_tasks.sort(
            key=lambda task: (
                int(task.get("scheduled_epoch_ms", 0) or 0),
                int(task.get("task_id", 0) or 0),
            )
        )
        next_task = self._scheduled_tasks[0]
        due_epoch_ms = int(next_task.get("scheduled_epoch_ms", 0) or 0)
        now_epoch_ms = int(datetime.now().timestamp() * 1000)
        if due_epoch_ms > now_epoch_ms:
            self._reschedule_scheduled_timer()
            return
        if self._loop_send_active or self._loop_timer.isActive():
            if not bool(next_task.get("waiting_for_loop_release", False)):
                next_task["waiting_for_loop_release"] = True
                self.setStatusMessage(
                    f"定时任务已到点，等待循环结束 · {next_task.get('label') or '快捷指令'}"
                )
            self._scheduled_timer.start(250)
            self._emit_scheduled_send_changed()
            return
        if self._self_check_active or self._automation_active:
            self._scheduled_timer.start(250)
            self._emit_scheduled_send_changed()
            return
        if self._command_running:
            self._scheduled_timer.start(120)
            self._emit_scheduled_send_changed()
            return

        task = self._scheduled_tasks.pop(0)
        queue_items = list(task.get("queue_items") or [])
        payloads = list(task.get("payloads") or [])
        label = str(task.get("label") or "定时发送")
        if not queue_items:
            self._reschedule_scheduled_timer()
            return
        lines = [str(command).strip() for command, _interval in queue_items if str(command).strip()]
        if not lines:
            self._reschedule_scheduled_timer()
            return
        for payload in payloads:
            if isinstance(payload, dict):
                self._quick_store.record_usage(payload)
        first, *rest = lines
        if rest:
            self._command_queue.extend(rest)
            self._emit_queue_length()
        self.submitCommand(first)
        self.setStatusMessage(f"定时发送已开始 · {label}")
        self.toastRequested.emit(f"定时发送：{label}", "success")
        self._log_event(f"Scheduled send started: {label}; commands={len(lines)}")
        self._reschedule_scheduled_timer()

    def _drain_command_queue(self) -> None:
        if not self._command_queue:
            self._emit_queue_length()
            return
        next_cmd = self._command_queue.popleft()
        self._emit_queue_length()
        # 这里已经是串行下发点。再调公开的 submitCommand() 会看到 commandRunning=True，
        # 把同一条命令再排进队列。
        self._on_command_submitted(next_cmd, echo=True)
        QTimer.singleShot(0, self.focusTerminal)

    def _enqueue_commands(self, commands: list[str]) -> None:
        """把多行 adb 动作排队（第一条马上跑，其余等提示符）。"""
        lines = [str(c).strip() for c in (commands or []) if str(c).strip()]
        if not lines:
            return
        first, *rest = lines
        if rest:
            self._command_queue.extend(rest)
            self._emit_queue_length()
        self.submitCommand(first)

    def _sanitize_settings_for_export(self, payload: dict[str, Any]) -> dict[str, Any]:
        sanitized: dict[str, Any] = {}
        for key, value in payload.items():
            key_text = str(key)
            if key_text.casefold() in _EXPORT_CREDENTIAL_FIELD_NAMES:
                continue
            if isinstance(value, dict):
                nested = self._sanitize_settings_for_export(value)
                if nested:
                    sanitized[key_text] = nested
                continue
            sanitized[key_text] = value
        return sanitized

    def _apply_imported_settings(self, incoming: dict[str, Any]) -> None:
        existing = load_app_section("settings", {})
        if not isinstance(existing, dict):
            existing = {}
        previous_paste_confirm = bool(
            existing.get(TERMINAL_PASTE_CONFIRM_SETTINGS_KEY, False)
        )
        previous_keep_awake = self._keep_awake_enabled
        previous_adb_ip_placeholder = self._adb_ip_placeholder_value
        previous_command_prefix_names = self._command_prefix_names_text
        previous_send_prefix_1_enabled = self._send_prefix_1_enabled
        previous_send_prefix_1_text = self._send_prefix_1_text
        previous_send_prefix_1_active = self._send_prefix_1_active
        previous_send_prefix_2_enabled = self._send_prefix_2_enabled
        previous_send_prefix_2_text = self._send_prefix_2_text
        previous_send_prefix_2_active = self._send_prefix_2_active
        merged = dict(existing)
        for key, value in incoming.items():
            key_text = str(key)
            merged[key_text] = value
        save_app_section("settings", merged)
        if str(merged.get("terminal_color_scheme") or "").strip():
            self.setTerminalScheme(str(merged.get("terminal_color_scheme") or "").strip())
        if bool(merged.get(TERMINAL_PASTE_CONFIRM_SETTINGS_KEY, False)) != previous_paste_confirm:
            self.terminalPasteConfirmChanged.emit()
        next_tab_complete_composite = bool(
            merged.get(TAB_COMPLETE_INCLUDE_COMPOSITE_SETTINGS_KEY, False)
        )
        next_correction_enabled = bool(merged.get(COMMAND_CORRECTION_SETTINGS_KEY, True))
        if next_correction_enabled != self._command_correction_enabled:
            self._command_correction_enabled = next_correction_enabled
            self.commandCorrectionEnabledChanged.emit()
        if next_tab_complete_composite != self._tab_complete_include_composite:
            self._tab_complete_include_composite = next_tab_complete_composite
            self.tabCompleteIncludeCompositeChanged.emit()
        next_keep_awake = bool(merged.get(KEEP_AWAKE_SETTINGS_KEY, False))
        if next_keep_awake != previous_keep_awake:
            if self._apply_keep_awake_state(next_keep_awake):
                self._keep_awake_enabled = next_keep_awake
                self.keepAwakeEnabledChanged.emit()
            else:
                merged[KEEP_AWAKE_SETTINGS_KEY] = previous_keep_awake
                save_app_section("settings", merged)
                self.toastRequested.emit("导入配置时无法修改防休眠状态", "error")
        next_adb_ip_placeholder = str(
            merged.get(ADB_IP_PLACEHOLDER_SETTINGS_KEY) or ""
        ).strip()
        self._adb_ip_placeholder_value = next_adb_ip_placeholder
        if next_adb_ip_placeholder != previous_adb_ip_placeholder:
            self.adbIpPlaceholderChanged.emit()
        next_command_prefix_names = format_command_prefix_names(
            parse_command_prefix_names(
                merged.get(COMMAND_PREFIX_NAMES_SETTINGS_KEY, DEFAULT_COMMAND_PREFIX_NAMES_TEXT)
            )
        )
        self._command_prefix_names_text = next_command_prefix_names
        self._command_prefix_re = build_command_prefix_re(
            parse_command_prefix_names(next_command_prefix_names)
        )
        if next_command_prefix_names != previous_command_prefix_names:
            self.commandPrefixNamesChanged.emit()
        self._send_prefix_1_enabled = bool(
            merged.get(SEND_PREFIX_1_ENABLED_SETTINGS_KEY, False)
        )
        self._send_prefix_1_text = self._normalize_send_prefix_text(
            merged.get(SEND_PREFIX_1_TEXT_SETTINGS_KEY, DEFAULT_SEND_PREFIX_1_TEXT),
            DEFAULT_SEND_PREFIX_1_TEXT,
        )
        self._send_prefix_1_active = bool(
            merged.get(SEND_PREFIX_1_ACTIVE_SETTINGS_KEY, False)
        )
        self._send_prefix_2_enabled = bool(
            merged.get(SEND_PREFIX_2_ENABLED_SETTINGS_KEY, False)
        )
        self._send_prefix_2_text = self._normalize_send_prefix_text(
            merged.get(SEND_PREFIX_2_TEXT_SETTINGS_KEY, DEFAULT_SEND_PREFIX_2_TEXT),
            DEFAULT_SEND_PREFIX_2_TEXT,
        )
        self._send_prefix_2_active = bool(
            merged.get(SEND_PREFIX_2_ACTIVE_SETTINGS_KEY, False)
        )
        self._sync_send_prefix_active_state()
        if self._send_prefix_1_enabled != previous_send_prefix_1_enabled:
            self.sendPrefix1EnabledChanged.emit()
        if self._send_prefix_1_text != previous_send_prefix_1_text:
            self.sendPrefix1TextChanged.emit()
        if self._send_prefix_1_active != previous_send_prefix_1_active:
            self.sendPrefix1ActiveChanged.emit()
        if self._send_prefix_2_enabled != previous_send_prefix_2_enabled:
            self.sendPrefix2EnabledChanged.emit()
        if self._send_prefix_2_text != previous_send_prefix_2_text:
            self.sendPrefix2TextChanged.emit()
        if self._send_prefix_2_active != previous_send_prefix_2_active:
            self.sendPrefix2ActiveChanged.emit()
        if CONTEXT_SIDEBAR_EXPANDED_SETTINGS_KEY in merged:
            visible = bool(merged.get(CONTEXT_SIDEBAR_EXPANDED_SETTINGS_KEY, True))
            self._terminal_left_panel_visible = visible
            self.setLeftPanelVisible(visible)
        if QUICK_COMMAND_SIDEBAR_EXPANDED_SETTINGS_KEY in merged:
            visible = bool(merged.get(QUICK_COMMAND_SIDEBAR_EXPANDED_SETTINGS_KEY, True))
            self._terminal_right_panel_visible = visible
            self.setRightPanelVisible(visible)
        if QUICK_COMMAND_DRAG_SORT_SETTINGS_KEY in merged:
            self.setQuickCommandDragSortEnabled(
                bool(merged.get(QUICK_COMMAND_DRAG_SORT_SETTINGS_KEY, True))
            )
        if QUICK_COMMAND_SIDEBAR_WIDTH_SETTINGS_KEY in merged:
            self.setQuickCommandPanelWidth(
                merged.get(QUICK_COMMAND_SIDEBAR_WIDTH_SETTINGS_KEY)
            )
        if TERMINAL_HIGHLIGHTING_SETTINGS_KEY in merged:
            try:
                self.apply_terminal_highlighting_config(
                    merged.get(TERMINAL_HIGHLIGHTING_SETTINGS_KEY),
                    persist=False,
                )
            except Exception:
                pass

    def _load_bool_setting(self, key: str, default: bool = True) -> bool:
        try:
            settings = load_app_section("settings", {})
            if isinstance(settings, dict) and key in settings:
                return bool(settings.get(key))
        except Exception:
            pass
        return bool(default)

    def _persist_bool_setting(self, key: str, value: bool) -> None:
        try:
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            next_value = bool(value)
            if key in settings and bool(settings.get(key)) == next_value:
                return
            settings[key] = next_value
            save_app_section("settings", settings)
        except Exception:
            pass

    def _load_string_setting(self, key: str, default: str = "") -> str:
        try:
            settings = load_app_section("settings", {})
            if isinstance(settings, dict) and key in settings:
                return str(settings.get(key) or default)
        except Exception:
            pass
        return str(default)

    def _persist_string_setting(self, key: str, value: str) -> None:
        try:
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            next_value = str(value)
            if str(settings.get(key) or "") == next_value:
                return
            settings[key] = next_value
            save_app_section("settings", settings)
        except Exception:
            pass

    def _load_int_setting(
        self,
        key: str,
        default: int,
        *,
        min_value: int | None = None,
        max_value: int | None = None,
    ) -> int:
        value = int(default)
        try:
            settings = load_app_section("settings", {})
            if isinstance(settings, dict) and key in settings:
                value = int(settings.get(key))
        except (TypeError, ValueError):
            value = int(default)
        except Exception:
            value = int(default)
        if min_value is not None:
            value = max(int(min_value), value)
        if max_value is not None:
            value = min(int(max_value), value)
        return value

    def _persist_int_setting(self, key: str, value: int) -> None:
        try:
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            next_value = int(value)
            if key in settings:
                try:
                    if int(settings.get(key)) == next_value:
                        return
                except (TypeError, ValueError):
                    pass
            settings[key] = next_value
            save_app_section("settings", settings)
        except Exception:
            pass

    def _load_default_target_serial(self) -> str:
        try:
            settings = load_app_section("settings", {})
            if isinstance(settings, dict):
                return str(settings.get(DEFAULT_TARGET_DEVICE_SETTINGS_KEY) or "").strip()
        except Exception:
            pass
        return ""

    def _persist_default_target_serial(self, serial: str) -> None:
        try:
            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            settings[DEFAULT_TARGET_DEVICE_SETTINGS_KEY] = str(serial or "")
            save_app_section("settings", settings)
        except Exception:
            pass

    def _adb_command_tokens(self, command: str) -> list[str]:
        match = self._command_prefix_re.match(command)
        if match is None:
            return []
        suffix = (match.group("suffix") or "").strip()
        if not suffix:
            return []
        try:
            import shlex

            return shlex.split(suffix, posix=False)
        except ValueError:
            return suffix.split()

    def _adb_command_requires_target(self, command: str) -> bool:
        if self._command_prefix_re.match(command) is None:
            return False
        tokens = self._adb_command_tokens(command)
        if not tokens:
            return False
        index = 0
        while index < len(tokens):
            token = tokens[index]
            lowered = token.lower()
            if lowered in {"-s", "-t", "-i"}:
                return False
            if lowered in {"-h", "--help"}:
                return False
            if lowered in {"-a", "-d", "-e"}:
                index += 1
                continue
            if lowered in ADB_GLOBAL_OPTIONS_WITH_VALUE:
                index += 2
                continue
            if token.startswith("-"):
                index += 1
                continue
            return lowered not in ADB_HOST_COMMAND_TOKENS
        return False

    def _apply_target_to_adb_command(self, command: str, serial: str) -> str:
        match = self._command_prefix_re.match(command)
        if match is None or not serial or not self._adb_command_requires_target(command):
            return command
        prefix = match.group("prefix")
        suffix = match.group("suffix") or ""
        return f'{prefix} -s "{serial}"{suffix}'

    @staticmethod
    def _split_wireless_endpoint(value: str) -> tuple[str, str]:
        endpoint = str(value or "").strip().strip("\"'")
        if not endpoint:
            return "", ""
        if endpoint.startswith("[") and "]" in endpoint:
            host, _, rest = endpoint[1:].partition("]")
            port = rest[1:].strip() if rest.startswith(":") else ""
            return host.strip(), port
        if ":" in endpoint:
            host, port = endpoint.rsplit(":", 1)
            if host.strip() and port.strip().isdigit():
                return host.strip(), port.strip()
        return endpoint, ""

    def _current_target_serial_for_placeholders(self) -> str:
        return self._active_target_serial()

    def _builtin_command_placeholder_values(self) -> dict[str, str]:
        target_serial = self._current_target_serial_for_placeholders()
        target_host, target_port = (
            self._split_wireless_endpoint(target_serial)
            if ":" in target_serial
            else ("", "")
        )
        target_endpoint = target_serial if target_host and target_port else ""

        configured_endpoint = (self._adb_ip_placeholder_value or "").strip()
        configured_host, configured_port = self._split_wireless_endpoint(configured_endpoint)

        preferred_endpoint = configured_endpoint or target_endpoint
        preferred_host = configured_host or target_host
        preferred_port = configured_port or target_port
        return {
            "adb_endpoint": preferred_endpoint,
            "wireless_endpoint": preferred_endpoint,
            "device_endpoint": target_endpoint,
            "target_endpoint": target_endpoint,
            "adb_ip": preferred_host,
            "wireless_ip": preferred_host,
            "device_ip": target_host,
            "target_ip": target_host,
            "adb_port": preferred_port,
            "wireless_port": preferred_port,
            "device_port": target_port,
            "target_port": target_port,
            "adb_serial": target_serial,
            "adb_target": target_serial,
            "device_serial": target_serial,
            "target_serial": target_serial,
        }

    def _resolve_builtin_command_placeholders(self, command: str) -> str | None:
        if "{{" not in command:
            return command
        values = self._builtin_command_placeholder_values()
        missing_names: list[str] = []

        def replace(match) -> str:
            parsed = parse_parameter_placeholder(match.group(1))
            if parsed is None:
                return match.group(0)
            name = str(parsed.get("name") or "").strip()
            key = name.casefold()
            if key not in BUILTIN_PARAMETER_NAMES:
                return match.group(0)
            value = str(values.get(key) or "").strip()
            if not value:
                if name not in missing_names:
                    missing_names.append(name)
                return match.group(0)
            return apply_parameter_transform(value, parsed.get("transform", ""))

        resolved = PARAM_PLACEHOLDER_RE.sub(replace, command)
        if missing_names:
            names = "、".join(missing_names)
            self.toastRequested.emit(
                f"无法解析占位符 {names}，请先选择默认设备；IP 类占位符也可在设置里填写无线 ADB IP",
                "warning",
            )
            return None
        return resolved

    def _command_already_has_send_prefix(self, command: str, prefix: str) -> bool:
        stripped = str(command or "").strip()
        prefix_text = str(prefix or "").strip()
        if not stripped or not prefix_text:
            return False
        if stripped.casefold() == prefix_text.casefold():
            return True
        if stripped.casefold().startswith(prefix_text.casefold() + " "):
            return True
        return False

    def _active_send_prefix_text(self) -> str:
        if self._send_prefix_1_enabled and self._send_prefix_1_active:
            return str(self._send_prefix_1_text or "").strip()
        if self._send_prefix_2_enabled and self._send_prefix_2_active:
            return str(self._send_prefix_2_text or "").strip()
        return ""

    def _maybe_apply_send_prefix(self, command: str) -> str:
        """在前面加上已武装的顶栏前缀。历史仍保存用户敲下的那一行。"""
        prefix = self._active_send_prefix_text()
        stripped = str(command or "").strip()
        if not prefix or not stripped:
            return command
        if self._command_already_has_send_prefix(stripped, prefix):
            return command
        if self._command_prefix_re.match(stripped) is not None:
            return command
        return f"{prefix} {stripped}"

    def _prepare_command_for_dispatch(
        self,
        command: str,
        *,
        apply_send_prefix: bool = True,
    ) -> str | None:
        resolved = self._resolve_builtin_command_placeholders(command)
        if resolved is None:
            return None
        prefixed = self._maybe_apply_send_prefix(resolved) if apply_send_prefix else resolved
        return self._maybe_apply_default_target(prefixed)

    def _listed_device_count(self) -> int:
        """adb 当前列出多少台设备，含离线和未授权。"""
        return len(self._device_rows_from_shell())

    def _online_device_serials(self) -> list[str]:
        serials: list[str] = []
        for row in self._device_rows_from_shell():
            if str(row.get("state") or "").lower() != "device":
                continue
            serial = str(row.get("serial") or "").strip()
            if serial:
                serials.append(serial)
        return serials

    def _should_inject_device_serial(self) -> bool:
        """只有列出不止一台设备时才钉上 -s。

        只接一台时，它本来就是 adb 的隐式目标；再注入 -s 只会把命令弄乱。
        多台时，调用方仍先点一张卡片，我们再钉上那个序列号。
        """
        return self._listed_device_count() > 1

    def _active_target_serial(self) -> str:
        """adb -s 用的序列号：点过的卡片，否则就是唯一在线的那台。"""
        serial = (self._default_target_serial or "").strip()
        if serial:
            return serial
        pending = (self._pending_default_target_serial or "").strip()
        online = self._online_device_serials()
        if pending and pending in online:
            return pending
        if len(online) == 1:
            return online[0]
        return ""

    def _maybe_apply_default_target(self, command: str) -> str:
        """只在多设备会话里注入 -s。"""
        if not self._adb_command_requires_target(command):
            return command
        if not self._should_inject_device_serial():
            return command
        serial = self._active_target_serial()
        if not serial:
            self.toastRequested.emit(
                "多设备下请先点左侧设备，再发送指令",
                "warning",
            )
            return command
        return self._apply_target_to_adb_command(command, serial)

    # ── 自检内部 ─────────────────────────────────────────

    def _submit_self_check_command(self, command: str) -> None:
        """提交一条自检命令，不走普通队列路径。"""
        if self._shell is None:
            raise RuntimeError("Shell 未就绪")
        if not self._shell.last_prompt:
            raise RuntimeError("Shell 还在连接，提示符出现后再执行")
        command = (command or "").strip()
        if not command:
            raise RuntimeError("空命令")
        prepared = self._prepare_command_for_dispatch(command, apply_send_prefix=False)
        if prepared is None:
            raise RuntimeError("无法解析设备占位符")
        command = prepared
        self._set_terminal_raw_input_enabled(False)
        self._discard_terminal_input_draft()
        if self._terminal_host is not None:
            try:
                self._terminal_host.lock_input()
                self._terminal_host.echo_injected_command(command)
            except Exception:
                pass
        self.setPromptStatus("自动化中")
        self.setCurrentCommand(command)
        self._set_command_running(True)
        self._log_command_text(command)
        self._shell.send_command(
            command,
            working_directory=self._shell.current_working_directory(),
        )

    def _submit_automation_command(self, command: str) -> None:
        """提交一条自动化命令，不走普通队列路径。"""
        if self._shell is None:
            raise RuntimeError("Shell 未就绪")
        if not self._shell.last_prompt:
            raise RuntimeError("Shell 还在连接，提示符出现后再执行")
        command = (command or "").strip()
        if not command:
            raise RuntimeError("空命令")
        prepared = self._prepare_command_for_dispatch(command, apply_send_prefix=False)
        if prepared is None:
            raise RuntimeError("无法解析设备占位符")
        command = prepared
        self._set_terminal_raw_input_enabled(False)
        self._discard_terminal_input_draft()
        if self._terminal_host is not None:
            try:
                self._terminal_host.lock_input()
                self._terminal_host.echo_injected_command(command)
            except Exception:
                pass
        self.setPromptStatus("自动化中")
        self.setCurrentCommand(command)
        self._set_command_running(True)
        self._log_command_text(command)
        self._shell.send_command(
            command,
            working_directory=self._shell.current_working_directory(),
        )

    # ── 自动化辅助 ──────────────────────────────────────────

    def _set_automation_status(self, text: str) -> None:
        text = str(text or "")
        if self._automation_status_text == text:
            return
        self._automation_status_text = text
        self.automationStatusTextChanged.emit()

    def _set_automation_notice(self, text: str, *, tone: str = "info") -> None:
        text = str(text or "")
        tone = str(tone or "info")
        if self._automation_notice != text:
            self._automation_notice = text
            self.automationNoticeChanged.emit()
        if self._automation_notice_tone != tone:
            self._automation_notice_tone = tone
            self.automationNoticeToneChanged.emit()

    def _set_automation_source(self, title: str, meta: str) -> None:
        title = str(title or "")
        meta = str(meta or "")
        if self._automation_source_title != title:
            self._automation_source_title = title
            self.automationSourceTitleChanged.emit()
        if self._automation_source_meta != meta:
            self._automation_source_meta = meta
            self.automationSourceMetaChanged.emit()

    def _set_automation_case_count(self, count: int) -> None:
        count = max(0, int(count))
        if self._automation_case_count == count:
            return
        self._automation_case_count = count
        self.automationCaseCountChanged.emit()

    def _set_automation_counts(self, passed: int, failed: int) -> None:
        passed = max(0, int(passed))
        failed = max(0, int(failed))
        if self._automation_passed != passed:
            self._automation_passed = passed
            self.automationPassedCountChanged.emit()
        if self._automation_failed != failed:
            self._automation_failed = failed
            self.automationFailedCountChanged.emit()

    def _set_automation_can_export(self, value: bool) -> None:
        value = bool(value)
        if self._automation_can_export == value:
            return
        self._automation_can_export = value
        self.automationCanExportChanged.emit()

    def _on_automation_active_changed(self) -> None:
        active = bool(self._automation_runner.active)
        if self._automation_active == active:
            return
        self._automation_active = active
        self.automationActiveChanged.emit()
        if active:
            self._set_command_running(True)

    def _on_automation_status_changed(self) -> None:
        self._set_automation_status(self._automation_runner.getStatusText())

    def _on_automation_command_started(self, row_index: int, command: str) -> None:
        if self._automation_model is not None:
            self._automation_model.mark_running(int(row_index))
        self.setCurrentCommand(str(command or "") or "—")
        self.setPromptStatus("自动化中")
        self._set_command_running(True)

    def _on_automation_command_result(self, row_index: int, passed: bool, output_text: str) -> None:
        if self._automation_model is not None:
            self._automation_model.mark_result(int(row_index), bool(passed), str(output_text or ""))
        self._set_automation_counts(
            self._automation_runner.getPassCount(),
            self._automation_runner.getFailCount(),
        )

    def _on_automation_finished(self, stopped: bool) -> None:
        self._set_automation_counts(
            self._automation_runner.getPassCount(),
            self._automation_runner.getFailCount(),
        )
        completed = self._automation_passed + self._automation_failed
        self._set_automation_can_export(completed > 0)
        if stopped:
            self._set_automation_status("已停止 · 脚本和结果会保留在列表里")
            self.setStatusMessage("自动化已停止")
        else:
            self._set_automation_status(
                f"已完成 · PASS {self._automation_passed} · FAIL {self._automation_failed}"
            )
            self.setStatusMessage(
                f"自动化完成 · PASS {self._automation_passed} · FAIL {self._automation_failed}"
            )
            self.toastRequested.emit(
                f"自动化完成 · PASS {self._automation_passed} · FAIL {self._automation_failed}",
                "success" if self._automation_failed == 0 else "warning",
            )
        self.setPromptStatus("就绪")
        self.setCurrentCommand("—")
        self._set_command_running(False)
        self._refresh_status_context()

    def _on_automation_error(self, message: str) -> None:
        msg = str(message or "自动化异常")
        self._set_automation_notice(msg, tone="error")
        self._set_automation_status(f"执行异常 · {msg}")
        self.toastRequested.emit(msg, "error")

    def _apply_automation_cases(
        self,
        test_cases: list[dict[str, str]],
        *,
        source_title: str,
        source_meta: str,
    ) -> None:
        if self._automation_model is not None:
            self._automation_model.reset_cases(test_cases)
        self._set_automation_case_count(len(test_cases))
        self._set_automation_counts(0, 0)
        self._set_automation_can_export(False)
        self._set_automation_source(source_title, source_meta)
        self._set_automation_notice("", tone="info")
        self._set_automation_status("就绪 · 测试源已准备好，可以开始执行")
        self.setStatusMessage(f"自动化已加载 {len(test_cases)} 条命令")
        self.toastRequested.emit(f"已加载 {len(test_cases)} 条自动化命令", "success")

    @staticmethod
    def _display_group_name(group_name: str) -> str:
        normalized = str(group_name or "").strip()
        return normalized or "未分组"

    def _automation_available_groups(self) -> list[tuple[str, int]]:
        commands = list(self._quick_store.commands or [])
        counts: dict[str, int] = {}
        for payload in commands:
            if not isinstance(payload, dict):
                continue
            group_name = str(payload.get("group", "")).strip()
            counts[group_name] = counts.get(group_name, 0) + 1
        ordered = normalize_group_names(list(self._quick_store.groups or []), commands)
        groups: list[tuple[str, int]] = []
        seen: set[str] = set()
        for group_name in ordered:
            normalized = str(group_name or "").strip()
            if normalized in seen or normalized not in counts:
                continue
            seen.add(normalized)
            groups.append((normalized, counts[normalized]))
        if "" in counts:
            groups.append(("", counts[""]))
            seen.add("")
        for group_name, count in counts.items():
            if group_name in seen:
                continue
            groups.append((group_name, count))
        return groups

    def _prompt_automation_groups(self, groups: list[tuple[str, int]]) -> list[str] | None:
        """返回选中的分组名；取消则返回 None。"""
        options: list[dict[str, Any]] = []
        for group_name, count in groups:
            options.append(
                {
                    "id": str(group_name),
                    "label": f"{self._display_group_name(group_name)}  ·  {count} 条",
                    "checked": True,
                }
            )
        return self._dialogs.ask_multi_select(
            {
                "title": "加载快捷指令",
                "message": (
                    "选择要加载的分组。会按当前快捷指令顺序生成用例；"
                    "带默认值的参数会自动填入，没有默认值的命令会先跳过。"
                ),
                "confirmText": "加入当前方案",
                "cancelText": "取消",
                "options": options,
            }
        )

    def _expand_quick_command_for_automation(
        self, payload: dict[str, Any]
    ) -> tuple[str | None, list[str]]:
        command_text = str(payload.get("command", "") or "").replace("\r\n", "\n").strip()
        if not command_text:
            return "", []

        explicit_definitions = {
            str(definition.get("name", "")).strip(): definition
            for definition in parameter_definitions_from_payload(payload)
            if isinstance(definition, dict) and str(definition.get("name", "")).strip()
        }
        missing_labels: list[str] = []

        def replace(match) -> str:
            raw = match.group(1)
            parsed = parse_parameter_placeholder(raw)
            if parsed is None:
                return match.group(0)
            name = str(parsed.get("name", "")).strip()
            if not name:
                return match.group(0)
            if name.casefold() in BUILTIN_PARAMETER_NAMES:
                return match.group(0)
            merged = dict(parsed)
            merged.update(explicit_definitions.get(name, {}))
            default_value = str(merged.get("default", "") or "").strip()
            if default_value:
                return default_value
            label = str(merged.get("label") or merged.get("placeholder") or name).strip() or name
            if label not in missing_labels:
                missing_labels.append(label)
            return match.group(0)

        expanded = PARAM_PLACEHOLDER_RE.sub(replace, command_text)
        if missing_labels:
            return None, missing_labels
        return expanded.strip(), []

    def _build_automation_cases_from_groups(
        self, selected_groups: list[str]
    ) -> tuple[list[dict[str, str]], list[str]]:
        selected_group_set = set(selected_groups)
        test_cases: list[dict[str, str]] = []
        skipped: list[str] = []

        for payload in self._quick_store.commands or []:
            if not isinstance(payload, dict):
                continue
            group_name = str(payload.get("group", "")).strip()
            if group_name not in selected_group_set:
                continue

            expanded, missing_labels = self._expand_quick_command_for_automation(payload)
            label = str(payload.get("label", "")).strip() or "快捷指令"
            display_name = (
                f"{self._display_group_name(group_name)} · {label}" if group_name else label
            )

            if expanded is None:
                missing_text = "、".join(missing_labels)
                skipped.append(f"{display_name}（缺少默认参数：{missing_text}）")
                continue

            command_lines = [line.strip() for line in expanded.split("\n") if line.strip()]
            if not command_lines:
                skipped.append(f"{display_name}（命令内容为空）")
                continue

            total_lines = len(command_lines)
            for index, line in enumerate(command_lines, start=1):
                description = (
                    display_name if total_lines == 1 else f"{display_name} {index}/{total_lines}"
                )
                test_cases.append(
                    {
                        "description": description,
                        "command": line,
                        "expected": "",
                    }
                )
        return test_cases, skipped

    @staticmethod
    def _resolve_automation_csv_keys(
        fieldnames: list[str],
    ) -> tuple[str | None, str | None, str | None]:
        exact = {name: name for name in fieldnames}
        lowered = {name.lower(): name for name in fieldnames}
        command_key = exact.get("命令") or lowered.get("command")
        expected_key = exact.get("期望") or lowered.get("expected")
        description_key = exact.get("描述") or lowered.get("description")
        return command_key, expected_key, description_key

    def _rebuild_self_check_model(self) -> None:
        store = self._self_check_store
        profiles = store.profiles()
        labels = store.profile_labels()
        active_id = store.active_profile_id()
        index = 0
        for i, profile in enumerate(profiles):
            if safe_text(profile.get("id")) == active_id:
                index = i
                break

        if labels != self._self_check_profile_labels:
            self._self_check_profile_labels = list(labels)
            self.selfCheckProfileLabelsChanged.emit()
        if index != self._self_check_profile_index:
            self._self_check_profile_index = index
            self.selfCheckProfileIndexChanged.emit()

        items = store.active_items()
        # 空闲时重建，保留正在显示的结果。
        existing: dict[str, dict[str, Any]] = {}
        if self._self_check_model is not None:
            try:
                for row_i in range(self._self_check_model.rowCount()):
                    idx = self._self_check_model.index(row_i, 0)
                    item_id = str(
                        self._self_check_model.data(idx, self._self_check_model.ItemIdRole) or ""
                    )
                    if item_id:
                        existing[item_id] = {
                            "status": self._self_check_model.data(
                                idx, self._self_check_model.StatusRole
                            ),
                            "summary": self._self_check_model.data(
                                idx, self._self_check_model.SummaryRole
                            ),
                            "message": self._self_check_model.data(
                                idx, self._self_check_model.MessageRole
                            ),
                        }
            except Exception:
                existing = {}

        rows: list[dict[str, Any]] = []
        enabled_count = 0
        for item in items:
            item_id = safe_text(item.get("id"))
            enabled = bool(item.get("enabled", True))
            if enabled:
                enabled_count += 1
            prev = existing.get(item_id, {})
            status = str(prev.get("status") or "idle")
            summary = str(prev.get("summary") or SELF_CHECK_RESULT_TEXT.get(status, "待执行"))
            message = str(prev.get("message") or "")
            rows.append(
                {
                    "itemId": item_id,
                    "name": safe_text(item.get("name")) or item_id or "检查项",
                    "command": safe_text(item.get("command")),
                    "enabled": enabled,
                    "status": status,
                    "summary": summary,
                    "message": message,
                    "description": safe_text(item.get("description")),
                    "stepCount": len(self_check_item_steps(item)),
                    "stepsSummary": summarize_self_check_steps(item),
                }
            )

        if self._self_check_model is not None:
            self._self_check_model.reset_items(rows)

        if self._self_check_item_count != len(rows):
            self._self_check_item_count = len(rows)
            self.selfCheckItemCountChanged.emit()
        if self._self_check_enabled_count != enabled_count:
            self._self_check_enabled_count = enabled_count
            self.selfCheckEnabledCountChanged.emit()

    def _on_self_check_active_changed(self) -> None:
        active = bool(self._self_check_runner.getActive())
        if self._self_check_active != active:
            self._self_check_active = active
            self.selfCheckActiveChanged.emit()
        self._on_self_check_progress_changed()

    def _on_self_check_status_changed(self) -> None:
        text = str(self._self_check_runner.getStatusText() or "")
        if self._self_check_status_text != text:
            self._self_check_status_text = text
            self.selfCheckStatusTextChanged.emit()
        if text:
            self.setStatusMessage(text)

    def _on_self_check_progress_changed(self) -> None:
        index, total = self._self_check_runner.run_progress()
        name = self._self_check_runner.current_name()
        if self._self_check_run_index != index:
            self._self_check_run_index = index
            self.selfCheckRunIndexChanged.emit()
        if self._self_check_run_total != total:
            self._self_check_run_total = total
            self.selfCheckRunTotalChanged.emit()
        if self._self_check_run_name != name:
            self._self_check_run_name = name
            self.selfCheckRunNameChanged.emit()

    def _on_self_check_item_updated(
        self, item_id: str, status: str, summary: str, message: str
    ) -> None:
        if self._self_check_model is not None:
            self._self_check_model.update_result(
                item_id,
                status=status,
                summary=summary or SELF_CHECK_RESULT_TEXT.get(status, status),
                message=message,
            )
        passed, failed, _total = self._self_check_runner.summary_counts()
        if self._self_check_passed != passed:
            self._self_check_passed = passed
            self.selfCheckPassedCountChanged.emit()
        if self._self_check_failed != failed:
            self._self_check_failed = failed
            self.selfCheckFailedCountChanged.emit()
        self._set_self_check_can_export(self._self_check_runner.has_exportable_results())

    def _on_self_check_finished(self, stopped: bool) -> None:
        passed, failed, total = self._self_check_runner.summary_counts()
        self._self_check_passed = passed
        self._self_check_failed = failed
        self.selfCheckPassedCountChanged.emit()
        self.selfCheckFailedCountChanged.emit()
        self._set_self_check_can_export(self._self_check_runner.has_exportable_results())
        # 顺手在 logs 下自动存一份。
        auto_path = None
        try:
            profile = self._self_check_store.active_profile()
            if profile is not None and self._self_check_runner.has_exportable_results():
                builder = SelfCheckReportBuilder(profile, self._self_check_runner.results())
                auto_path = builder.write_html()
        except Exception:
            auto_path = None
        if stopped:
            self.toastRequested.emit(
                f"自动化已停止 · 通过 {passed} / 失败 {failed}",
                "warning",
            )
        else:
            level = "success" if failed == 0 else "warning"
            msg = f"自动化完成 · 共 {total} · 通过 {passed} · 失败 {failed}"
            if auto_path is not None:
                msg = f"{msg}\n报告：{auto_path.name}"
            self.toastRequested.emit(msg, level)
        if auto_path is not None:
            self._open_html_file(auto_path)
        self.setPromptStatus("就绪")
        self.setCurrentCommand("—")
        self._set_command_running(False)
        self._unlock_terminal_input()
        self._refresh_status_context()
