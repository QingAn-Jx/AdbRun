import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 中央终端工作台——顶栏 · 查找条 · QML 终端。
 *
 * 查找条由 searchOpen 驱动。绝不要在 Layout 里把 visible 绑到 height——
 * 会在高度 0 处死锁（Layout 跳过该项 → 高度一直是 0）。
 */
Item {
    id: root
    signal clearRequested()
    signal restartRequested()
    signal toggleQuickPanel()
    signal focusRequested()

    property bool searchOpen: false
    property string searchQuery: ""
    property int searchCurrent: 0
    property int searchTotal: 0
    readonly property int findBarH: 40
    /** 暴露出来，窗口级 Ctrl+F 只在输入框聚焦时切换。 */
    readonly property bool searchFieldFocused: searchField ? searchField.fieldFocused : false

    function openSearch() {
        if (!searchOpen)
            searchOpen = true
        // 等 Layout 给查找条分到高度后再聚焦。
        Qt.callLater(function () {
            if (!searchField)
                return
            searchField.forceActiveFocus()
            if (searchField.text && searchField.text.length)
                searchField.selectAll()
        })
    }

    function dismissInputSuggestion() {
        return qmlTerminal ? qmlTerminal.dismissInputSuggestion() : false
    }

    function closeSearch() {
        if (!searchOpen && !searchQuery.length)
            return
        searchOpen = false
        searchQuery = ""
        searchCurrent = 0
        searchTotal = 0
        if (searchField)
            searchField.text = ""
        if (App && App.setTerminalFindQuery)
            App.setTerminalFindQuery("")
        root.focusRequested()
        if (App && App.focusTerminal)
            App.focusTerminal()
    }

    function toggleSearch() {
        if (searchOpen)
            closeSearch()
        else
            openSearch()
    }

    function applySearch(q) {
        searchQuery = q || ""
        if (!App || !App.setTerminalFindQuery)
            return
        var r = App.setTerminalFindQuery(searchQuery)
        if (r) {
            searchCurrent = Number(r.current || 0)
            searchTotal = Number(r.total || 0)
        } else {
            searchCurrent = 0
            searchTotal = 0
        }
    }

    function findNext() {
        if (!searchOpen) {
            openSearch()
            return
        }
        if (!App || !App.findNextTerminalMatch)
            return
        var r = App.findNextTerminalMatch()
        if (r) {
            searchCurrent = Number(r.current || 0)
            searchTotal = Number(r.total || 0)
        }
    }

    function findPrev() {
        if (!searchOpen) {
            openSearch()
            return
        }
        if (!App || !App.findPreviousTerminalMatch)
            return
        var r = App.findPreviousTerminalMatch()
        if (r) {
            searchCurrent = Number(r.current || 0)
            searchTotal = Number(r.total || 0)
        }
    }

    // 阴影负责抬升，面板轮廓统一由内容上层的边框绘制。
    SoftShadow {
        source: plate
        level: Theme.elevCard
        radius: Theme.shapeMd
    }

    Rectangle {
        id: plate
        anchors.fill: parent
        radius: Theme.shapeMd
        // 终端卡片：浅色纯白 / 深色抬起的表面
        color: Theme.surfaceContainerLowest
        border.width: 0
        // SoftShadow 已经跟着 plate.radius。这里用轴对齐裁剪
        // 会把卡片底角裁成直角。
        antialiasing: true

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            // ── 顶栏条——上圆角跟着底板半径 ─────
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                Layout.minimumHeight: 40

                // 标题条与终端内容保持明暗台阶，深浅主题共用语义色。
                Rectangle {
                    anchors.fill: parent
                    radius: plate.radius
                    color: Theme.surfaceToolbar
                    antialiasing: true
                }
                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: Math.ceil(plate.radius) + 1
                    color: Theme.surfaceToolbar
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 8
                    spacing: 6
                    z: 1

                    // 紧凑标题行（不要过大的图标芯片）
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                        spacing: 6

                        AppIcon {
                            Layout.alignment: Qt.AlignVCenter
                            name: "terminal"
                            size: 14
                            color: Theme.onSurfaceVariantColor
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            spacing: 0

                            Text {
                                Layout.fillWidth: true
                                text: App && App.defaultTargetSerial && App.deviceCount > 1
                                      ? qsTr("终端 · %1").arg(App.defaultTargetSerial)
                                      : qsTr("终端 · ADB Shell")
                                color: Theme.onSurfaceColor
                                font.pixelSize: Theme.fontLabel
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }
                            // 副标题保持稳定——每次提交都换成 currentCommand
                            // 会让顶栏“闪”出第二行。
                            Text {
                                Layout.fillWidth: true
                                text: App && App.defaultTargetSerial && App.deviceCount > 1
                                      ? qsTr("后续 adb 指令发往这台")
                                      : (App && App.adbPath
                                         ? App.adbPath
                                         : qsTr("交互式 Shell"))
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: 10
                                font.family: "Cascadia Mono, Consolas, monospace"
                                elide: Text.ElideMiddle
                                opacity: 0.85
                            }
                        }
                    }

                    AppBadge {
                        visible: App && !App.adbFound
                        text: qsTr("无 ADB")
                        tone: "warning"
                        variant: "subtle"
                        Layout.alignment: Qt.AlignVCenter
                    }
                    AppBadge {
                        visible: App && App.adbFound && App.deviceCount === 0
                        text: qsTr("无设备")
                        tone: "info"
                        variant: "subtle"
                        Layout.alignment: Qt.AlignVCenter
                    }
                    AppBadge {
                        visible: App && App.defaultTargetSerial
                                 && App.deviceCount > 1
                        text: qsTr("目标")
                        tone: "primary"
                        variant: "subtle"
                        Layout.alignment: Qt.AlignVCenter
                    }

                    AppButton {
                        visible: App && App.sendPrefix1Enabled
                        type: (App && App.sendPrefix1Active) ? "tonal" : "text"
                        textColor: Theme.onSurfaceVariantColor
                        size: "sm"
                        icon: "code"
                        iconOnly: true
                        implicitWidth: 28
                        implicitHeight: 28
                        Layout.alignment: Qt.AlignVCenter
                        Layout.minimumWidth: 28
                        Layout.minimumHeight: 28
                        onClicked: {
                            if (App && App.setSendPrefix1Active)
                                App.setSendPrefix1Active(!(App.sendPrefix1Active))
                        }
                        AppTooltip {
                            target: parent
                            placement: "bottom"
                            text: (App && App.sendPrefix1Active)
                                  ? qsTr("已开启：发送时带 %1").arg(App.sendPrefix1Text || "adb shell")
                                  : qsTr("点击开启：发送时带 %1").arg(App && App.sendPrefix1Text ? App.sendPrefix1Text : "adb shell")
                            delayMs: 400
                        }
                    }
                    AppButton {
                        visible: App && App.sendPrefix2Enabled
                        type: (App && App.sendPrefix2Active) ? "tonal" : "text"
                        textColor: Theme.onSurfaceVariantColor
                        size: "sm"
                        icon: "serial"
                        iconOnly: true
                        implicitWidth: 28
                        implicitHeight: 28
                        Layout.alignment: Qt.AlignVCenter
                        Layout.minimumWidth: 28
                        Layout.minimumHeight: 28
                        onClicked: {
                            if (App && App.setSendPrefix2Active)
                                App.setSendPrefix2Active(!(App.sendPrefix2Active))
                        }
                        AppTooltip {
                            target: parent
                            placement: "bottom"
                            text: (App && App.sendPrefix2Active)
                                  ? qsTr("已开启：发送时带 %1").arg(App.sendPrefix2Text || "adb shell")
                                  : qsTr("点击开启：发送时带 %1").arg(App && App.sendPrefix2Text ? App.sendPrefix2Text : "adb shell")
                            delayMs: 400
                        }
                    }
                    AppButton {
                        type: root.searchOpen ? "tonal" : "text"
                        textColor: Theme.onSurfaceVariantColor
                        size: "sm"
                        icon: "search"
                        iconOnly: true
                        implicitWidth: 28
                        implicitHeight: 28
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.toggleSearch()
                        AppTooltip {
                            target: parent
                            placement: "bottom"
                            text: root.searchOpen
                                  ? qsTr("关闭搜索 (Esc)")
                                  : qsTr("搜索输出 (Ctrl+F)")
                            delayMs: 400
                        }
                    }
                    AppButton {
                        type: "text"
                        textColor: Theme.onSurfaceVariantColor
                        size: "sm"
                        icon: "trash"
                        iconOnly: true
                        implicitWidth: 28
                        implicitHeight: 28
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.clearRequested()
                        AppTooltip {
                            target: parent
                            placement: "bottom"
                            text: qsTr("清空终端 (Ctrl+L)")
                            delayMs: 400
                        }
                    }
                    AppButton {
                        type: "text"
                        textColor: Theme.onSurfaceVariantColor
                        size: "sm"
                        icon: "refresh"
                        iconOnly: true
                        implicitWidth: 28
                        implicitHeight: 28
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.restartRequested()
                        AppTooltip {
                            target: parent
                            placement: "bottom"
                            text: qsTr("重启会话")
                            delayMs: 400
                        }
                    }
                    AppButton {
                        type: "text"
                        textColor: Theme.onSurfaceVariantColor
                        size: "sm"
                        icon: App && App.rightPanelVisible ? "chevron-right" : "chevron-left"
                        iconOnly: true
                        implicitWidth: 28
                        implicitHeight: 28
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.toggleQuickPanel()
                        AppTooltip {
                            target: parent
                            placement: "bottom"
                            text: App && App.rightPanelVisible
                                  ? qsTr("收起指令库")
                                  : qsTr("展开指令库")
                            delayMs: 400
                        }
                    }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    z: 2
                    // 普通发丝分隔线。原来这里是一条品牌色横向渐隐线，和左缘
                    // 光轨接成 L 形；去掉光轨后单独留着就成了一根突兀的色条，
                    // 还会在屏幕上沿压出一条横向阴影带。三块面板统一用发丝线。
                    color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.05)
                }
            }

            // 多设备目标条——点芯片，后续 adb 指令发到那台。
            // 单设备不需要额外外壳。
            Item {
                id: deviceStrip
                Layout.fillWidth: true
                Layout.preferredHeight: (App && App.deviceCount > 1) ? 40 : 0
                visible: height > 0
                clip: true

                // 与顶栏同属"机壳"，底色跟着走——
                // 露出卡片白底会在顶栏和屏幕之间插进一条白带。
                Rectangle {
                    anchors.fill: parent
                    color: Theme.surfaceToolbar
                }

                ListView {
                    id: deviceTabs
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    anchors.topMargin: 4
                    anchors.bottomMargin: 4
                    orientation: ListView.Horizontal
                    spacing: 6
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: App && App.devicesModel ? App.devicesModel : null

                    delegate: AppChip {
                        required property string serial
                        required property string title
                        required property bool isTarget
                        required property bool online

                        text: title || serial
                        type: "filter"
                        selected: isTarget
                        autoToggle: false
                        enabled: online
                        onClicked: {
                            if (online && App && App.setDefaultTargetDevice)
                                App.setDefaultTargetDevice(serial)
                        }
                    }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.05)
                }
            }

            // ── 查找条（顶栏 🔍 / Ctrl+F）─────────────────────
            // 打开时该项必须留在布局树里。不要用
            // `visible: height > 0`——Layout 会跳过不可见项，高度
            // 一直是 0，查找条就永远出不来。
            Item {
                id: findBar
                Layout.fillWidth: true
                Layout.preferredHeight: root.searchOpen ? root.findBarH : 0
                Layout.minimumHeight: root.searchOpen ? root.findBarH : 0
                Layout.maximumHeight: root.searchOpen ? root.findBarH : 0
                clip: true
                visible: root.searchOpen || height > 1
                z: 2

                // 键盘触发（Ctrl+F）。高度不做动画。

                Rectangle {
                    anchors.fill: parent
                    // 查找条是顶栏的第二行，底色跟着工具栏走
                    color: Theme.surfaceToolbar
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 8
                    spacing: 8
                    // 内容只在打开时有意义
                    enabled: root.searchOpen

                    AppIcon {
                        name: "search"
                        size: 14
                        color: Theme.onSurfaceVariantColor
                        Layout.alignment: Qt.AlignVCenter
                    }

                    AppTextField {
                        id: searchField
                        Layout.fillWidth: true
                        // compact 的 implicitHeight ≈ controlHeightSm + 4（焦点环）
                        Layout.alignment: Qt.AlignVCenter
                        Layout.maximumHeight: root.findBarH - 4
                        compact: true
                        placeholder: qsTr("搜索终端输出…")
                        text: root.searchQuery
                        showClear: true
                        fontFamily: "Consolas"
                        onTextChanged: {
                            if (text !== root.searchQuery)
                                root.applySearch(text)
                        }
                        onAccepted: root.findNext()
                        onCleared: root.applySearch("")
                        Keys.onPressed: function (event) {
                            if (event.key === Qt.Key_Escape) {
                                root.closeSearch()
                                event.accepted = true
                            } else if (event.key === Qt.Key_F3
                                       || (event.key === Qt.Key_G
                                           && (event.modifiers & Qt.ControlModifier))) {
                                if (event.modifiers & Qt.ShiftModifier)
                                    root.findPrev()
                                else
                                    root.findNext()
                                event.accepted = true
                            }
                        }

                    }

                    Text {
                        Layout.alignment: Qt.AlignVCenter
                        Layout.minimumWidth: 64
                        horizontalAlignment: Text.AlignHCenter
                        text: {
                            if (!root.searchQuery.length)
                                return qsTr("输入关键词")
                            if (root.searchTotal <= 0)
                                return qsTr("无匹配")
                            return root.searchCurrent + " / " + root.searchTotal
                        }
                        color: root.searchQuery.length && root.searchTotal <= 0
                               ? Theme.warning
                               : Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontCaption
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        icon: "chevron-up"
                        iconOnly: true
                        implicitWidth: 28
                        implicitHeight: 28
                        enabled: root.searchTotal > 0
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.findPrev()
                        AppTooltip {
                            target: parent
                            placement: "bottom"
                            text: qsTr("上一个 (Shift+F3)")
                            delayMs: 400
                        }
                    }
                    AppButton {
                        type: "text"
                        size: "sm"
                        icon: "chevron-down"
                        iconOnly: true
                        implicitWidth: 28
                        implicitHeight: 28
                        enabled: root.searchTotal > 0
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.findNext()
                        AppTooltip {
                            target: parent
                            placement: "bottom"
                            text: qsTr("下一个 (F3 / Enter)")
                            delayMs: 400
                        }
                    }
                    AppButton {
                        type: "text"
                        size: "sm"
                        icon: "close"
                        iconOnly: true
                        implicitWidth: 28
                        implicitHeight: 28
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.closeSearch()
                        AppTooltip {
                            target: parent
                            placement: "bottom"
                            text: qsTr("关闭 (Esc)")
                            delayMs: 400
                        }
                    }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(0, 0, 0, 0.04)
                }
            }

            // ── QML 终端表面 ─────────────────────────────
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                Rectangle {
                    id: terminalFrame
                    anchors.fill: parent
                    // 只圆卡片底角——这里用完整圆角会从槽的直角顶
                    // 透出两块更亮的“缺口”，贴在第一条提示旁边。
                    topLeftRadius: 0
                    topRightRadius: 0
                    bottomLeftRadius: plate.radius
                    bottomRightRadius: plate.radius
                    color: Theme.terminalWell
                    border.width: 0
                    antialiasing: true
                    // 这里不要裁剪：Item.clip 是矩形，会把画出的
                    // 终端画布底角裁成直角。

                    QmlTerminalView {
                        id: qmlTerminal
                        anchors.fill: parent
                        z: 1
                        onFindRequested: root.openSearch()
                        Component.onCompleted: Qt.callLater(qmlTerminal.focusInput)
                    }
                }
            }
        }
    }

    // 三个工作区面板统一使用同一宽度和同一对齐方式的外轮廓。
    Rectangle {
        anchors.fill: parent
        radius: Theme.shapeMd
        color: "transparent"
        border.width: 1
        border.color: Theme.cardOutline
        antialiasing: true
        z: 10
        enabled: false
    }

    // Ctrl+F / F3 挂在 Window（main.qml）上——焦点在嵌套的
    // TextInput / TextEdit 里时，这里的 Shortcuts 不可靠。
    Connections {
        target: App
        function onWorkspacePageChanged() {
            if (App && App.workspacePage === "terminal")
                Qt.callLater(qmlTerminal.focusInput)
            else {
                if (qmlTerminal && qmlTerminal._closeComplete)
                    qmlTerminal._closeComplete()
                if (root.searchOpen)
                    root.closeSearch()
            }
        }
    }
}
