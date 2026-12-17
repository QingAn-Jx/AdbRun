import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 左侧设备栏——卡片底板，顶栏高度与终端 / 快捷指令面板对齐。
 * 点击在线卡片设为默认目标；右键打开设备操作。
 *
 * 顶栏保留刷新图标（常用操作）。检测 ADB / 无线 / 重启放在 ⋯ 下面。
 * 空状态不再放第二个「刷新设备」按钮。
 */
Item {
    id: root
    property bool collapsed: false
    /** 侧栏宽度在动画时，宿主会关掉它。 */
    property bool shadowEnabled: true
    property int deviceCount: App ? App.deviceCount : 0
    signal toggleCollapsed()
    signal refreshRequested()
    signal detectRequested()

    /** 与 TerminalWorkspace / QuickCommandPanel 顶栏共用的外壳高度。 */
    readonly property int paneHeaderH: 40

    SoftShadow {
        source: plate
        level: Theme.elevCard
        radius: Theme.shapeMd
        visible: root.shadowEnabled && !root.collapsed && root.width > 8
        cacheShadow: root.shadowEnabled
    }

    Rectangle {
        id: plate
        anchors.fill: parent
        radius: Theme.shapeMd
        // 终端卡片是唯一的纯白高光面；侧栏低一档，三张卡片才有主次。
        color: Theme.isDark ? Theme.surfaceContainerLowest : Theme.surfaceContainerLow
        border.width: 0
        visible: true
        clip: true
        antialiasing: true

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            // ── 顶栏（与正文同一内容列——不再加更宽的外壳条）
            PaneHeader {
                plateRadius: plate.radius
                headerHeight: root.paneHeaderH
                title: qsTr("设备")
                // 侧边内边距与 ListView 对齐，顶栏文字和操作与行对齐
                contentLeftMargin: 10
                contentRightMargin: 6

                AppBadge {
                    text: root.deviceCount + qsTr(" 台")
                    tone: root.deviceCount > 0 ? "success" : "neutral"
                    variant: "outline"
                    Layout.alignment: Qt.AlignVCenter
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
                    onClicked: root.refreshRequested()
                    AppTooltip {
                        target: parent
                        placement: "bottom"
                        text: qsTr("刷新设备 (Ctrl+R)")
                        delayMs: 400
                    }
                }
                AppButton {
                    type: "text"
                    textColor: Theme.onSurfaceVariantColor
                    size: "sm"
                    icon: "more"
                    iconOnly: true
                    implicitWidth: 28
                    implicitHeight: 28
                    Layout.alignment: Qt.AlignVCenter
                    onClicked: headerMenu.toggleUnder(this)
                    AppTooltip {
                        target: parent
                        placement: "bottom"
                        text: qsTr("设备操作")
                        delayMs: 400
                    }
                }
            }

            // 默认目标用卡片上的「目标」徽章表示（不再加一条额外横条——
            // 横条会占高度，看起来像第二层工具栏）。

            // 正文铺满底板；行卡片与顶栏共用同一侧边内边距。
            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 8
                topMargin: 10
                leftMargin: 10
                rightMargin: 10
                bottomMargin: 10
                model: App && App.devicesModel ? App.devicesModel : null
                visible: count > 0

                delegate: Rectangle {
                    id: row
                    required property string serial
                    required property string state
                    required property string deviceModel
                    required property string product
                    required property string connection
                    required property string title
                    required property string meta
                    required property bool isTarget
                    required property bool online
                    required property int index

                    readonly property bool selected: row.isTarget
                    readonly property bool hovered: rowMa.containsMouse

                    width: list.width - list.leftMargin - list.rightMargin
                    height: col.implicitHeight + 18
                    radius: Theme.shapeSm
                    color: {
                        if (selected)
                            return Theme.secondaryContainer
                        if (hovered)
                            return Theme.itemHover
                        // 白底板上的安静行（沿用旧版设备卡片观感）
                        return Theme.isDark ? Theme.surfaceContainerLow
                                            : Theme.surfaceContainerLowest
                    }
                    border.width: 1
                    border.color: selected
                                  ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b,
                                            Theme.isDark ? 0.45 : 0.35)
                                  : (Theme.isDark
                                     ? Qt.rgba(1, 1, 1, 0.08)
                                     : Theme.outlineVariant)
                    antialiasing: true

                    Behavior on color {
                        enabled: Theme.animationEnabled
                        ColorAnimation { duration: Theme.motionShortMs }
                    }

                    // 选为默认目标时，左侧加一条强调色
                    Rectangle {
                        visible: row.selected
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.margins: 6
                        width: 3
                        radius: 1.5
                        color: Theme.primary
                    }

                    ColumnLayout {
                        id: col
                        width: parent.width - 28
                        x: 14
                        y: 10
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            AppBadge {
                                readonly property string s: (row.state || "").toLowerCase()
                                text: {
                                    if (s === "device")
                                        return qsTr("已连接")
                                    if (s === "offline")
                                        return qsTr("离线")
                                    if (s === "unauthorized")
                                        return qsTr("未授权")
                                    return row.state || qsTr("未知")
                                }
                                tone: {
                                    if (s === "device")
                                        return "success"
                                    if (s === "offline" || s === "unauthorized")
                                        return "danger"
                                    return "info"
                                }
                                variant: "subtle"
                                Layout.alignment: Qt.AlignVCenter
                            }
                            AppBadge {
                                visible: row.isTarget
                                text: qsTr("目标")
                                tone: "primary"
                                variant: "subtle"
                                Layout.alignment: Qt.AlignVCenter
                            }
                            Item { Layout.fillWidth: true }
                        }

                        Text {
                            text: row.title || row.deviceModel || row.product || row.serial
                            color: Theme.onSurfaceColor
                            font.pixelSize: Theme.fontBody
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Text {
                            text: row.meta || (row.serial + (row.product ? (" · " + row.product) : ""))
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }

                    MouseArea {
                        id: rowMa
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: row.online ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: function (mouse) {
                            if (mouse.button === Qt.RightButton) {
                                deviceMenu.openFor(row.serial, row.online, row)
                                return
                            }
                            if (row.online && App && App.setDefaultTargetDevice)
                                App.setDefaultTargetDevice(row.serial)
                        }
                    }

                    AppTooltip {
                        target: rowMa
                        placement: "right"
                        text: row.online
                              ? (row.isTarget
                                 ? qsTr("当前目标，指令会发往这台")
                                 : qsTr("点选后，后续 adb 指令发往这台"))
                              : qsTr("设备未在线")
                        delayMs: 500
                    }
                }
            }

            // 空状态放主要操作（侧边内边距与列表 / 顶栏一致）
            Column {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: list.count === 0
                spacing: 10
                topPadding: 40
                leftPadding: 10
                rightPadding: 10

                Item {
                    width: parent.width
                    height: 44
                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 44
                        height: 44
                        radius: 22
                        color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b,
                                       Theme.isDark ? 0.16 : 0.10)
                        AppIcon {
                            anchors.centerIn: parent
                            name: "cpu"
                            size: 20
                            color: Theme.primary
                        }
                    }
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    text: qsTr("暂无设备")
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                }
                Text {
                    width: parent.width - 28
                    anchors.horizontalCenter: parent.horizontalCenter
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: App && App.adbFound
                          ? qsTr("发送指令时会刷新；也可点上方刷新")
                          : qsTr("未检测到 ADB，用 ⋯ 菜单检测本机环境")
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                }
                Column {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 6
                    topPadding: 6
                    // 这里不再放第二个「刷新设备」——顶栏刷新图标负责这件事。
                    // 空状态只在需要时提供连接 / 检测。
                    AppButton {
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: !(App && App.adbFound)
                        type: "filled"
                        size: "sm"
                        icon: "search"
                        text: qsTr("检测 ADB")
                        onClicked: {
                            if (App && App.detectAdb)
                                App.detectAdb()
                            else
                                root.detectRequested()
                        }
                        AppTooltip {
                            target: parent
                            text: qsTr("检测本机 ADB 环境")
                            delayMs: 400
                        }
                    }
                    AppButton {
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: App && App.adbFound
                        type: "filled"
                        size: "sm"
                        icon: "wifi"
                        text: qsTr("无线连接…")
                        onClicked: {
                            if (App && App.connectWirelessDevice)
                                App.connectWirelessDevice()
                        }
                        AppTooltip {
                            target: parent
                            text: qsTr("通过 IP 连接无线设备")
                            delayMs: 400
                        }
                    }
                }
            }
        }
    }

    // 与终端和指令库共用根组件外沿描边，避免内容层盖住底板边框。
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

    // ── 顶栏菜单（面板级操作）─────────────────────────
    AppMenu {
        id: headerMenu
        menuWidth: 200
        AppMenuItem {
            text: qsTr("刷新设备")
            icon: "refresh"
            onTriggered: root.refreshRequested()
        }
        AppMenuItem {
            text: qsTr("检测 ADB")
            icon: "search"
            onTriggered: {
                if (App && App.detectAdb)
                    App.detectAdb()
            }
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: qsTr("无线连接…")
            icon: "wifi"
            onTriggered: {
                if (App && App.connectWirelessDevice)
                    App.connectWirelessDevice()
            }
        }
        AppMenuItem {
            text: qsTr("重启 ADB 服务")
            icon: "power"
            onTriggered: {
                if (App && App.restartAdbServer)
                    App.restartAdbServer()
            }
        }
    }

    // ── 单台设备右键菜单 ───────────────────────────────────
    AppMenu {
        id: deviceMenu
        menuWidth: 210
        property string serial: ""
        property bool online: false

        function openFor(s, isOnline, anchor) {
            serial = s || ""
            online = !!isOnline
            openUnder(anchor)
        }

        AppMenuItem {
            text: qsTr("设为默认目标")
            icon: "check"
            enabled: deviceMenu.online
            onTriggered: {
                if (App && App.setDefaultTargetDevice)
                    App.setDefaultTargetDevice(deviceMenu.serial)
            }
        }
        AppMenuItem {
            text: qsTr("复制序列号")
            icon: "copy"
            onTriggered: {
                if (App && App.copyDeviceSerial)
                    App.copyDeviceSerial(deviceMenu.serial)
            }
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: qsTr("打开 Shell")
            icon: "terminal"
            enabled: deviceMenu.online
            onTriggered: {
                if (App && App.openDeviceShell)
                    App.openDeviceShell(deviceMenu.serial)
            }
        }
        AppMenuItem {
            text: qsTr("安装 APK…")
            icon: "download"
            enabled: deviceMenu.online
            onTriggered: {
                if (App && App.installApkToDevice)
                    App.installApkToDevice(deviceMenu.serial)
            }
        }
        AppMenuItem {
            text: qsTr("推送文件…")
            icon: "upload"
            enabled: deviceMenu.online
            onTriggered: {
                if (App && App.pushFileToDevice)
                    App.pushFileToDevice(deviceMenu.serial)
            }
        }
        AppMenuItem {
            text: qsTr("截图并保存…")
            icon: "download"
            enabled: deviceMenu.online
            onTriggered: {
                if (App && App.pullScreenshotFromDevice)
                    App.pullScreenshotFromDevice(deviceMenu.serial)
            }
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: qsTr("断开连接")
            icon: "link"
            enabled: deviceMenu.online
            onTriggered: {
                if (App && App.disconnectDevice)
                    App.disconnectDevice(deviceMenu.serial)
            }
        }
        AppMenuItem {
            text: qsTr("重启设备")
            icon: "power"
            destructive: true
            enabled: deviceMenu.online
            onTriggered: {
                if (App && App.rebootDevice)
                    App.rebootDevice(deviceMenu.serial)
            }
        }
    }
}
