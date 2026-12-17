import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import "Controls"
import "Components"
import "shell"
import "panels"

/**
 * ADBRUN 工作台外壳——布局沿用旧 Widgets 版工作台（旧窗口已移除）。
 * 单顶栏 · 主体 · 三块圆角面板 · 状态栏 · QML 对话框。
 */
Window {
    id: win
    width: 1280
    height: 780
    minimumWidth: 1100
    minimumHeight: 700
    visible: true
    title: App.appName + " v" + App.appVersion
    color: Theme.windowBackground
    flags: Qt.Window
           | Qt.FramelessWindowHint
           | Qt.WindowMinimizeButtonHint
           | Qt.WindowMaximizeButtonHint
           | Qt.WindowCloseButtonHint

    property bool systemCorners: false
    property int framePadRight: 0
    property int framePadBottom: 0
    readonly property bool isMaximized: visibility === Window.Maximized
                                        || visibility === Window.FullScreen
                                        || visibility === 4
                                        || visibility === 5
    readonly property real chromeRadius: (isMaximized || systemCorners) ? 0 : 8
    readonly property real cornerVisualRadius: isMaximized ? 0 : (systemCorners ? 8 : chromeRadius)

    readonly property int devicePanelWidth: 240
    readonly property int quickPanelMinWidth: 300
    property int quickPanelWidth: 300
    property bool quickPanelResizing: false
    /** 终端两侧栏完全收起；顶栏 / 标题按钮再打开。 */
    readonly property int collapsedSideW: 0

    readonly property var pageOrder: [
        "terminal", "appearance", "automation", "config"
    ]

    function pageIndexOf(pageId) {
        var id = pageId || "terminal"
        for (var i = 0; i < pageOrder.length; i++) {
            if (pageOrder[i] === id)
                return i
        }
        return 0
    }

    function clampQuickPanelWidth(w) {
        var minW = win.quickPanelMinWidth
        var leftW = (App && App.leftPanelVisible) ? (win.devicePanelWidth + 10) : 0
        var terminalMin = 360
        var hostW = (typeof terminalWorkbench !== "undefined" && terminalWorkbench.width > 1)
                    ? terminalWorkbench.width
                    : Math.max(minW, win.width - 20)
        var maxW = Math.max(minW, hostW - leftW - terminalMin)
        var n = Math.round(Number(w) || minW)
        if (n < minW)
            n = minW
        if (n > maxW)
            n = maxW
        return n
    }

    function applyQuickPanelWidth(w, persist) {
        var next = win.clampQuickPanelWidth(w)
        if (win.quickPanelWidth !== next)
            win.quickPanelWidth = next
        if (typeof rightRail !== "undefined" && App && App.rightPanelVisible)
            rightRail.railWidth = rightRail.openWidth
        if (persist && App && App.setQuickCommandPanelWidth)
            App.setQuickCommandPanelWidth(next)
        if (App && App.notifyLayoutChanged)
            App.notifyLayoutChanged()
    }

    onWidthChanged: {
        if (App && App.notifyLayoutChanged)
            App.notifyLayoutChanged()
        if (!win.quickPanelResizing)
            win.applyQuickPanelWidth(win.quickPanelWidth, false)
    }
    onHeightChanged: if (App && App.notifyLayoutChanged) App.notifyLayoutChanged()
    onXChanged: if (App && App.notifyLayoutChanged) App.notifyLayoutChanged()
    onYChanged: if (App && App.notifyLayoutChanged) App.notifyLayoutChanged()
    onVisibilityChanged: if (App && App.notifyLayoutChanged) App.notifyLayoutChanged()

    Component.onCompleted: {
        if (App && App.quickCommandPanelWidth)
            win.quickPanelWidth = win.clampQuickPanelWidth(App.quickCommandPanelWidth)
    }

    // 优先用不带类型化 CloseEvent 参数的信号处理——避开 PySide 对 QQuickCloseEvent* 偶发的元类型转换问题。
    onClosing: {
        Qt.quit()
    }

    function showToast(msg, level) {
        // 支持 "title||body"（优先）或 "title\nbody"，多行 toast 才能把状态图标钉在第一行，而不是卡在段落中间。
        var raw = msg ? String(msg) : ""
        var title = ""
        var body = raw
        var sep = raw.indexOf("||")
        if (sep >= 0) {
            title = raw.substring(0, sep).trim()
            body = raw.substring(sep + 2).trim()
        } else {
            var nl = raw.indexOf("\n")
            if (nl >= 0) {
                title = raw.substring(0, nl).trim()
                body = raw.substring(nl + 1).trim()
            }
        }
        if (title.length)
            appToast.showToast(body, level || "info", undefined, title)
        else
            appToast.showToast(body, level || "info")
    }

    function updateSelfCheckProgressToast() {
        if (!App || !App.selfCheckActive) {
            appToast.removeToast("self-check")
            return
        }
        var total = Math.max(0, Number(App.selfCheckRunTotal || 0))
        var completed = Math.max(
            0,
            Number(App.selfCheckPassedCount || 0) + Number(App.selfCheckFailedCount || 0)
        )
        var progress = total > 0 ? Math.min(1, completed / total) : 0
        var percent = Math.round(progress * 100)
        var message = total > 0
                    ? qsTr("已完成 %1 / %2 · %3%").arg(completed).arg(total).arg(percent)
                    : qsTr("正在准备执行… 0%")
        var currentName = App.selfCheckRunName ? String(App.selfCheckRunName) : ""
        if (currentName.length)
            message += " · " + currentName
        appToast.showProgressToast(
            "self-check", message, "info", qsTr("自动化执行中"), progress
        )
    }

    function _dlgOpen(loader) {
        return !!(loader && loader.item && loader.item.open)
    }

    function modalLayerOpen() {
        return win._dlgOpen(confirmDlg)
               || win._dlgOpen(promptDlg)
               || win._dlgOpen(choiceDlg)
               || win._dlgOpen(quickEditDlg)
               || win._dlgOpen(paramDlg)
               || win._dlgOpen(selfCheckItemDlg)
               || win._dlgOpen(formDlg)
               || win._dlgOpen(loopSendDlg)
               || win._dlgOpen(scheduledSendDlg)
               || win._dlgOpen(multiSelectDlg)
               || win._dlgOpen(updateProgressDlg)
               || win._dlgOpen(highlightDlg)
               || win._dlgOpen(busyOverlay)
    }

    function openLoopSendDialog(opts) {
        win._openWithDialog(loopSendDlg, opts || {})
    }

    function openScheduledSendDialog(opts) {
        win._openWithDialog(scheduledSendDlg, opts || {})
    }

    function openTerminalHighlightingDialog() {
        if (highlightDlg.item && highlightDlg.item.openDialog) {
            highlightDlg.item.openDialog()
            return
        }
        highlightDlg.pendingOpen = true
        highlightDlg.active = true
    }

    function refreshTerminalModalLayer() {
        if (App && App.setTerminalOverlayActive)
            App.setTerminalOverlayActive(modalLayerOpen())
    }

    function parseDialogJson(raw) {
        try {
            return JSON.parse(raw || "{}")
        } catch (e) {
            return {}
        }
    }

    function closeAllAppMenus() {
        var host = win.contentItem
        if (!host)
            return
        var kids = host.children
        for (var i = 0; i < kids.length; i++) {
            var c = kids[i]
            if (!c || c.objectName !== "AppMenuPopup")
                continue
            if (c.closeNow)
                c.closeNow()
            else if (c.close)
                c.close()
        }
    }

    function _openAskDialog(loader, opts) {
        win.closeAllAppMenus()
        if (loader.item) {
            loader.item.ask(opts)
            win.refreshTerminalModalLayer()
            return
        }
        loader.pending = opts
        loader.active = true
    }

    function _openWithDialog(loader, opts) {
        win.closeAllAppMenus()
        if (loader.item) {
            loader.item.openWith(opts)
            win.refreshTerminalModalLayer()
            return
        }
        loader.pending = opts
        loader.active = true
    }

    function _showUpdateProgress(opts) {
        if (updateProgressDlg.item) {
            updateProgressDlg.item.showProgress(opts)
            return
        }
        updateProgressDlg.pending = opts
        updateProgressDlg.active = true
    }

    // 次级页面首次访问后保持已编译，切页才跟手。
    // 以前第一次点击会在 UI 线程上编译页面，感觉慢半拍。
    property bool appearanceWarmed: false
    property bool automationWarmed: false
    property bool configWarmed: false

    function _warmNextMenuPage() {
        if (!appearanceWarmed) {
            appearanceWarmed = true
            return true
        }
        if (!automationWarmed) {
            automationWarmed = true
            return true
        }
        if (!configWarmed) {
            configWarmed = true
            return true
        }
        return false
    }

    Timer {
        id: menuWarmTimer
        interval: 90
        repeat: true
        running: true
        onTriggered: {
            interval = 180
            if (!win._warmNextMenuPage())
                running = false
        }
    }

    // 页面过渡索引与 App.workspacePage 保持同步
    property int workspaceIndex: pageIndexOf(App.workspacePage)
    Connections {
        target: Theme
        function onIsDarkChanged() {
            if (Terminal && Terminal.applyChromeWell)
                Terminal.applyChromeWell(Theme.terminalWellHex)
            if (App && App.onThemeChanged)
                App.onThemeChanged(Theme.isDark)
        }
        function onChanged() {
            if (Terminal && Terminal.applyChromeWell)
                Terminal.applyChromeWell(Theme.terminalWellHex)
        }
    }

    Connections {
        target: App
        function onWorkspacePageChanged() {
            win.workspaceIndex = win.pageIndexOf(App.workspacePage)
        }
        function onToastRequested(message, level) {
            win.showToast(message, level)
        }
        function onSelfCheckActiveChanged() {
            win.updateSelfCheckProgressToast()
        }
        function onSelfCheckRunIndexChanged() {
            win.updateSelfCheckProgressToast()
        }
        function onSelfCheckRunTotalChanged() {
            win.updateSelfCheckProgressToast()
        }
        function onSelfCheckRunNameChanged() {
            win.updateSelfCheckProgressToast()
        }
        function onSelfCheckPassedCountChanged() {
            win.updateSelfCheckProgressToast()
        }
        function onSelfCheckFailedCountChanged() {
            win.updateSelfCheckProgressToast()
        }
        function onLoopSendDialogRequested(json) {
            win.openLoopSendDialog(win.parseDialogJson(json))
        }
        function onScheduledSendDialogRequested(json) {
            win.openScheduledSendDialog(win.parseDialogJson(json))
        }
        function onBusyOverlayRequested(title, message) {
            win._openBusyOverlay({ title: title, message: message })
        }
        function onBusyOverlayClosed() {
            if (busyOverlay.item && busyOverlay.item.hideBusy)
                busyOverlay.item.hideBusy()
        }
    }

    function _openBusyOverlay(opts) {
        if (busyOverlay.item) {
            busyOverlay.item.showBusy(opts || {})
            return
        }
        busyOverlay.pending = opts || {}
        busyOverlay.active = true
    }

    // ── 对话框桥接线 ──────────────────────────────────────────────
    Connections {
        target: App && App.dialogs ? App.dialogs : null
        function onConfirmRequested(token, json) {
            var o = win.parseDialogJson(json)
            o.token = token
            win._openAskDialog(confirmDlg, o)
        }
        function onPromptRequested(token, json) {
            var o = win.parseDialogJson(json)
            o.token = token
            win._openAskDialog(promptDlg, o)
        }
        function onChoiceRequested(token, json) {
            var o = win.parseDialogJson(json)
            o.token = token
            win._openAskDialog(choiceDlg, o)
        }
        function onQuickCommandEditRequested(token, json) {
            var o = win.parseDialogJson(json)
            o.token = token
            win._openWithDialog(quickEditDlg, o)
        }
        function onParamInputRequested(token, json) {
            var o = win.parseDialogJson(json)
            o.token = token
            win._openWithDialog(paramDlg, o)
        }
        function onSelfCheckItemRequested(token, json) {
            var o = win.parseDialogJson(json)
            o.token = token
            win._openWithDialog(selfCheckItemDlg, o)
        }
        function onFormRequested(token, json) {
            var o = win.parseDialogJson(json)
            o.token = token
            win._openWithDialog(formDlg, o)
        }
        function onMultiSelectRequested(token, json) {
            var o = win.parseDialogJson(json)
            o.token = token
            win._openWithDialog(multiSelectDlg, o)
        }
    }

    // 更新下载进度（不阻塞）
    Connections {
        target: App
        function onUpdateDownloadShowRequested(title, message, canCancel, showInstallAction) {
            win._showUpdateProgress({
                title: title,
                message: message,
                progress: -1,
                canCancel: canCancel,
                showInstallAction: showInstallAction
            })
        }
        function onUpdateDownloadProgress(received, total) {
            if (updateProgressDlg.item)
                updateProgressDlg.item.setProgress(received, total)
        }
        function onUpdateDownloadFinished(ok, message) {
            if (updateProgressDlg.item)
                updateProgressDlg.item.finish(ok, message)
        }
    }

    // 全局快捷键挂在 Window 上，焦点在 TextInput/TextEdit 里也能用。
    Shortcut {
        sequences: ["Ctrl+R"]
        context: Qt.ApplicationShortcut
        onActivated: if (App && App.refreshDevices) App.refreshDevices()
    }
    Shortcut {
        sequences: ["Ctrl+L"]
        context: Qt.ApplicationShortcut
        onActivated: if (App && App.clearTerminal) App.clearTerminal()
    }
    // 终端查找——始终打开并聚焦。Esc 关闭。第二次 Ctrl+F 不能再关掉：
    // 画布以前会吞掉这个键，所以这条才是打开路径。
    Shortcut {
        sequences: ["Ctrl+F"]
        context: Qt.ApplicationShortcut
        onActivated: {
            if (!App || App.workspacePage !== "terminal")
                return
            if (!terminalWorkspace)
                return
            terminalWorkspace.openSearch()
        }
    }
    Shortcut {
        sequences: ["F3"]
        context: Qt.ApplicationShortcut
        onActivated: {
            if (App && App.workspacePage === "terminal" && terminalWorkspace)
                terminalWorkspace.findNext()
        }
    }
    Shortcut {
        sequences: ["Shift+F3"]
        context: Qt.ApplicationShortcut
        onActivated: {
            if (App && App.workspacePage === "terminal" && terminalWorkspace)
                terminalWorkspace.findPrev()
        }
    }
    // Escape：先关输入建议，再关查找，最后中断 / 停止。
    Shortcut {
        sequences: ["Escape"]
        context: Qt.ApplicationShortcut
        onActivated: {
            if (App && App.workspacePage === "terminal" && terminalWorkspace
                    && terminalWorkspace.dismissInputSuggestion())
                return
            if (terminalWorkspace && terminalWorkspace.searchOpen) {
                terminalWorkspace.closeSearch()
                return
            }
            if (App && App.canInterrupt) App.interruptCommand()
            else if (App && App.selfCheckActive) App.stopSelfCheck()
            else if (App && App.loopSendActive) App.stopLoopSend()
            else if (App && App.scheduledSendActive) App.cancelScheduledSend()
        }
    }

    Item {
        id: frame
        anchors.fill: parent
        anchors.rightMargin: win.framePadRight
        anchors.bottomMargin: win.framePadBottom

        Rectangle {
            anchors.fill: parent
            radius: win.chromeRadius
            color: Theme.gradientEnabled ? Theme.gradientBgMid : Theme.windowBackground
            border.width: 0
            antialiasing: radius > 0
            z: 0
        }

        AmbientWash {
            anchors.fill: parent
            z: 0
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0
            z: 1

            AdbTopBar {
                Layout.fillWidth: true
                targetWindow: win
                windowCornerRadius: win.cornerVisualRadius
                currentPage: App.workspacePage
                onPageRequested: function (pageId) { App.setWorkspacePage(pageId) }
                onToggleDevicePanel: App.toggleLeftPanel()
                onToggleTheme: Theme.setMode(Theme.isDark ? "light" : "dark")
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                // 主体画布垫在当前页下面。渐变光晕开着时保持透明，光球才能透出来。
                Rectangle {
                    anchors.fill: parent
                    color: Theme.gradientEnabled
                           ? "transparent"
                           : (Theme.isDark ? Theme.windowBackground : Theme.background)
                    z: 0
                }

                AppPageTransition {
                    id: pageHost
                    anchors.fill: parent
                    anchors.margins: 10
                    anchors.topMargin: 8
                    anchors.bottomMargin: 8
                    currentIndex: win.workspaceIndex
                    // 新页面立刻出现，再短淡入。
                    // 先出后进会让菜单等一拍。
                    animated: true
                    enterOnly: true
                    enterDrift: 4
                    enterScaleFrom: 1
                    z: 1

                    Item {
                        id: terminalWorkbench

                        Rectangle {
                            anchors.fill: parent
                            color: Theme.gradientEnabled
                                   ? "transparent"
                                   : (Theme.isDark ? Theme.windowBackground : Theme.background)
                        }

                        RowLayout {
                            anchors.fill: parent
                            // 沿用旧版观感：内边距收紧，卡片浮在画布上，留一道软缝
                            spacing: 0

                            // ── 左侧设备栏 ──────────
                            // 和指令库同一套做法：面板保持挂载，动画宽度并裁切。
                            // 不要切换 visible（那样展开 / 收起会像瞬间完成）。
                            Item {
                                id: leftRail
                                readonly property int openWidth: win.devicePanelWidth + 10
                                property real railWidth: App.leftPanelVisible ? openWidth : 0
                                Layout.preferredWidth: railWidth
                                Layout.fillHeight: true
                                Layout.minimumWidth: 0
                                Layout.maximumWidth: openWidth
                                clip: railWidth < openWidth - 1

                                Behavior on railWidth {
                                    enabled: Theme && Theme.animationEnabled
                                    NumberAnimation {
                                        duration: Theme ? Theme.motionMediumMs : 220
                                        easing.type: App.leftPanelVisible
                                                      ? Easing.OutCubic
                                                      : Easing.InCubic
                                    }
                                }

                                Connections {
                                    target: App
                                    function onLeftPanelVisibleChanged() {
                                        leftRail.railWidth = App.leftPanelVisible
                                                             ? leftRail.openWidth : 0
                                    }
                                }

                                Item {
                                    width: leftRail.openWidth
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    anchors.left: parent.left

                                    Item {
                                        anchors.left: parent.left
                                        width: win.devicePanelWidth
                                        anchors.top: parent.top
                                        anchors.bottom: parent.bottom

                                        Rectangle {
                                            anchors.fill: parent
                                            color: Theme.gradientEnabled
                                                   ? "transparent"
                                                   : (Theme.isDark ? Theme.windowBackground : Theme.background)
                                        }

                                        DevicePanel {
                                            anchors.fill: parent
                                            collapsed: false
                                            shadowEnabled: leftRail.railWidth >= leftRail.openWidth - 1
                                            deviceCount: App.deviceCount
                                            onRefreshRequested: App.refreshDevices()
                                            onToggleCollapsed: App.toggleLeftPanel()
                                        }
                                    }
                                }
                            }

                            TerminalWorkspace {
                                id: terminalWorkspace
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                onClearRequested: App.clearTerminal()
                                onRestartRequested: App.restartSession()
                                onToggleQuickPanel: App.toggleRightPanel()
                                onFocusRequested: App.focusTerminal()
                            }

                            // ── 右侧快捷指令栏 ──────────
                            // 面板保持挂载；动画宽度并裁切，不要切换 visible
                            // （销毁再创建会让指令库闪一下）。
                            Item {
                                id: rightRail
                                readonly property int openWidth: win.quickPanelWidth + 10
                                // 用真实属性驱动布局——Behavior 绑在 Layout.preferredWidth 上，
                                // 不同 Qt 版本表现不稳定。
                                property real railWidth: App.rightPanelVisible ? openWidth : 0
                                property bool resizing: false
                                Layout.preferredWidth: railWidth
                                Layout.fillHeight: true
                                Layout.minimumWidth: 0
                                Layout.maximumWidth: Math.max(openWidth, railWidth)
                                // 收起或展开时裁切侧栏，稳定后让面板阴影透进页面右下的空隙。
                                clip: !resizing && railWidth < openWidth - 1

                                Behavior on railWidth {
                                    enabled: Theme && Theme.animationEnabled && !rightRail.resizing
                                    NumberAnimation {
                                        // 两个方向时长相同。收起用 OutCubic 会在最后一段爬着关上；
                                        // InCubic 和展开对齐，开合才觉得一样长。
                                        duration: Theme ? Theme.motionMediumMs : 220
                                        easing.type: App.rightPanelVisible
                                                      ? Easing.OutCubic
                                                      : Easing.InCubic
                                    }
                                }

                                Connections {
                                    target: App
                                    function onRightPanelVisibleChanged() {
                                        rightRail.railWidth = App.rightPanelVisible
                                                              ? rightRail.openWidth : 0
                                    }
                                    function onQuickCommandPanelWidthChanged() {
                                        if (win.quickPanelResizing)
                                            return
                                        win.quickPanelWidth = win.clampQuickPanelWidth(
                                            App.quickCommandPanelWidth)
                                        if (App.rightPanelVisible)
                                            rightRail.railWidth = rightRail.openWidth
                                    }
                                }

                                // 内容固定尺寸、靠右停靠，收起时滑出去，而不是把整棵树压扁。
                                Item {
                                    width: rightRail.openWidth
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    anchors.right: parent.right

                                    Item {
                                        anchors.left: parent.left
                                        width: 10
                                        anchors.top: parent.top
                                        anchors.bottom: parent.bottom
                                        z: 2

                                        MouseArea {
                                            id: quickResizeHandle
                                            anchors.fill: parent
                                            enabled: App && App.rightPanelVisible
                                                     && rightRail.railWidth >= rightRail.openWidth - 1
                                            hoverEnabled: true
                                            cursorShape: enabled ? Qt.SizeHorCursor : Qt.ArrowCursor
                                            preventStealing: true
                                            property real grabX: 0
                                            property int grabW: 0
                                            onPressed: function (mouse) {
                                                grabX = mapToItem(terminalWorkbench, mouse.x, 0).x
                                                grabW = win.quickPanelWidth
                                                rightRail.resizing = true
                                                win.quickPanelResizing = true
                                            }
                                            onPositionChanged: function (mouse) {
                                                if (!pressed)
                                                    return
                                                var x = mapToItem(terminalWorkbench, mouse.x, 0).x
                                                win.applyQuickPanelWidth(grabW + (grabX - x), false)
                                            }
                                            onReleased: {
                                                rightRail.resizing = false
                                                win.quickPanelResizing = false
                                                win.applyQuickPanelWidth(win.quickPanelWidth, true)
                                            }
                                            onCanceled: {
                                                rightRail.resizing = false
                                                win.quickPanelResizing = false
                                                win.applyQuickPanelWidth(win.quickPanelWidth, true)
                                            }
                                        }

                                        Rectangle {
                                            width: 1
                                            height: parent.height * 0.28
                                            radius: 1
                                            anchors.horizontalCenter: parent.horizontalCenter
                                            anchors.verticalCenter: parent.verticalCenter
                                            color: Theme.primary
                                            opacity: (quickResizeHandle.containsMouse
                                                      || quickResizeHandle.pressed) ? 0.5 : 0
                                        }
                                    }

                                    Item {
                                        anchors.right: parent.right
                                        width: win.quickPanelWidth
                                        anchors.top: parent.top
                                        anchors.bottom: parent.bottom

                                        Rectangle {
                                            anchors.fill: parent
                                            color: Theme.gradientEnabled
                                                   ? "transparent"
                                                   : (Theme.isDark ? Theme.windowBackground : Theme.background)
                                        }

                                        QuickCommandPanel {
                                            anchors.fill: parent
                                            // 面板内容始终建好；关闭时由侧栏裁切。
                                            collapsed: false
                                            // 宽度动画期间 SoftShadow 很贵。
                                            shadowEnabled: !rightRail.resizing
                                                           && rightRail.railWidth >= rightRail.openWidth - 1
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Loader {
                        id: appearanceLoader
                        active: win.appearanceWarmed || win.workspaceIndex === 1
                        // 空闲预热是异步的；点到还没预热的页面则同步加载，
                        // 第一帧就是页面本身，而不是空栈。
                        asynchronous: win.workspaceIndex !== 1
                        source: "pages/AppearancePage.qml"
                        onActiveChanged: if (active) win.appearanceWarmed = true
                        onLoaded: if (item) item.anchors.fill = appearanceLoader
                    }
                    Loader {
                        id: automationLoader
                        active: win.automationWarmed || win.workspaceIndex === 2
                        asynchronous: win.workspaceIndex !== 2
                        source: "pages/SelfCheckPage.qml"
                        onActiveChanged: if (active) win.automationWarmed = true
                        onLoaded: if (item) item.anchors.fill = automationLoader
                    }
                    Loader {
                        id: configLoader
                        active: win.configWarmed || win.workspaceIndex === 3
                        asynchronous: win.workspaceIndex !== 3
                        source: "pages/ConfigPage.qml"
                        onActiveChanged: if (active) win.configWarmed = true
                        onLoaded: {
                            if (!item)
                                return
                            item.anchors.fill = configLoader
                            if (item.openHighlightRules)
                                item.openHighlightRules.connect(win.openTerminalHighlightingDialog)
                        }
                    }
                }
            }

            StatusBar {
                Layout.fillWidth: true
                commandText: App.currentCommand
                stateText: App.promptStatus
                contextText: App.statusMessage
                versionText: "v" + App.appVersion
                commandRunning: App.commandRunning
                canInterrupt: App.canInterrupt
                adbReady: App.adbFound
                onInterruptRequested: App.interruptCommand()
            }
        }

        ResizeHandles {
            anchors.fill: parent
            targetWindow: win
            edge: 5
            z: 20
        }
    }

    AppToast {
        id: appToast
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 36 + win.framePadBottom
        z: 100
    }

    // ── 模态对话框（首次使用时创建）──────────────────────────────
    Loader {
        id: confirmDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/ConfirmDialog.qml"
        onLoaded: {
            item.objectName = "confirmDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (token) {
                if (App && App.dialogs) App.dialogs.resolveConfirm(token, true)
            })
            item.rejected.connect(function (token) {
                if (App && App.dialogs) App.dialogs.resolveConfirm(token, false)
            })
            if (pending) {
                item.ask(pending)
                pending = null
            }
        }
    }
    Loader {
        id: promptDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/TextPromptDialog.qml"
        onLoaded: {
            item.objectName = "textPromptDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (token, text) {
                if (App && App.dialogs) App.dialogs.resolvePrompt(token, true, text)
            })
            item.rejected.connect(function (token) {
                if (App && App.dialogs) App.dialogs.resolvePrompt(token, false, "")
            })
            if (pending) {
                item.ask(pending)
                pending = null
            }
        }
    }
    Loader {
        id: choiceDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/ChoiceDialog.qml"
        onLoaded: {
            item.objectName = "choiceDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (token, choice) {
                if (App && App.dialogs) App.dialogs.resolveChoice(token, true, choice)
            })
            item.rejected.connect(function (token) {
                if (App && App.dialogs) App.dialogs.resolveChoice(token, false, "")
            })
            if (pending) {
                item.ask(pending)
                pending = null
            }
        }
    }
    Loader {
        id: quickEditDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/QuickCommandEditDialog.qml"
        onLoaded: {
            item.objectName = "quickCommandEditDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (token, dataJson) {
                if (App && App.dialogs) App.dialogs.resolveQuickCommandEdit(token, true, dataJson)
            })
            item.rejected.connect(function (token) {
                if (App && App.dialogs) App.dialogs.resolveQuickCommandEdit(token, false, "{}")
            })
            if (pending) {
                item.openWith(pending)
                pending = null
            }
        }
    }
    Loader {
        id: paramDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/ParamInputDialog.qml"
        onLoaded: {
            item.objectName = "paramInputDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (token, valuesJson) {
                if (App && App.dialogs) App.dialogs.resolveParamInput(token, true, valuesJson)
            })
            item.rejected.connect(function (token) {
                if (App && App.dialogs) App.dialogs.resolveParamInput(token, false, "{}")
            })
            if (pending) {
                item.openWith(pending)
                pending = null
            }
        }
    }
    Loader {
        id: selfCheckItemDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/SelfCheckItemDialog.qml"
        onLoaded: {
            item.objectName = "selfCheckItemDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (token, dataJson) {
                if (App && App.dialogs)
                    App.dialogs.resolveSelfCheckItem(token, true, dataJson)
            })
            item.rejected.connect(function (token) {
                if (App && App.dialogs)
                    App.dialogs.resolveSelfCheckItem(token, false, "{}")
            })
            if (pending) {
                item.openWith(pending)
                pending = null
            }
        }
    }
    Loader {
        id: loopSendDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/LoopSendDialog.qml"
        onLoaded: {
            item.objectName = "loopSendDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (resultJson) {
                if (App && App.confirmLoopSendPerCommand)
                    App.confirmLoopSendPerCommand(resultJson)
            })
            item.rejected.connect(function () {
                if (App && App.cancelLoopSendDialog)
                    App.cancelLoopSendDialog()
            })
            if (pending) {
                item.openWith(pending)
                pending = null
            }
        }
    }
    Loader {
        id: scheduledSendDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/ScheduledSendDialog.qml"
        onLoaded: {
            item.objectName = "scheduledSendDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (resultJson) {
                if (App && App.confirmScheduledSend)
                    App.confirmScheduledSend(resultJson)
            })
            item.rejected.connect(function () {
                if (App && App.cancelScheduledSendDialog)
                    App.cancelScheduledSendDialog()
            })
            if (pending) {
                item.openWith(pending)
                pending = null
            }
        }
    }
    Loader {
        id: formDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/FormDialog.qml"
        onLoaded: {
            item.objectName = "formDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (token, valuesJson) {
                if (App && App.dialogs)
                    App.dialogs.resolveForm(token, true, valuesJson)
            })
            item.rejected.connect(function (token) {
                if (App && App.dialogs)
                    App.dialogs.resolveForm(token, false, "{}")
            })
            if (pending) {
                item.openWith(pending)
                pending = null
            }
        }
    }
    Loader {
        id: multiSelectDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/MultiSelectDialog.qml"
        onLoaded: {
            item.objectName = "multiSelectDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.accepted.connect(function (token, selectedJson) {
                if (App && App.dialogs)
                    App.dialogs.resolveMultiSelect(token, true, selectedJson)
            })
            item.rejected.connect(function (token) {
                if (App && App.dialogs)
                    App.dialogs.resolveMultiSelect(token, false, "[]")
            })
            if (pending) {
                item.openWith(pending)
                pending = null
            }
        }
    }
    Loader {
        id: updateProgressDlg
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/UpdateProgressDialog.qml"
        onLoaded: {
            item.objectName = "updateProgressDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            item.cancelRequested.connect(function () {
                if (App && App.cancelUpdateDownload)
                    App.cancelUpdateDownload()
            })
            item.installRequested.connect(function () {
                item.close()
                if (App && App.installDownloadedUpdate)
                    App.installDownloadedUpdate()
            })
            if (pending) {
                item.showProgress(pending)
                pending = null
            }
        }
    }
    Loader {
        id: busyOverlay
        anchors.fill: parent
        active: false
        property var pending: null
        source: "dialogs/BusyOverlay.qml"
        onLoaded: {
            item.objectName = "busyOverlay"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            if (pending) {
                item.showBusy(pending)
                pending = null
            }
        }
    }
    Loader {
        id: highlightDlg
        anchors.fill: parent
        active: false
        property bool pendingOpen: false
        source: "dialogs/TerminalHighlightingDialog.qml"
        onLoaded: {
            item.objectName = "terminalHighlightingDialog"
            item.openChanged.connect(win.refreshTerminalModalLayer)
            if (pendingOpen) {
                pendingOpen = false
                item.openDialog()
            }
        }
    }
}
