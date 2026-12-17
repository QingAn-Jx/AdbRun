import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import "../Controls"
import "../Components"

/**
 * 工作台标题栏 + 工作区菜单栏。
 *
 * 布局（从左到右）：
 *   面板开关 · 品牌  |  文字菜单栏  |  （弹性空白）  |  操作 · ─□×
 *
 * 导航读起来像经典桌面菜单条：
 *   纯文字标签，没有图标胶囊；空闲或选中时单项也没有底板/罩色——
 *   只有底部主色下划线，以及字重和墨色变化。
 * 自适应：紧凑时缩短间距；超紧凑仍显示文字（保持菜单感）。
 */
Item {
    id: root
    height: Theme.titleBarHeight
    property var targetWindow: null
    property real windowCornerRadius: 0
    property string currentPage: "terminal"

    signal pageRequested(string pageId)
    signal toggleDevicePanel()
    signal toggleTheme()

    readonly property bool maximized: {
        if (!targetWindow)
            return false
        var v = targetWindow.visibility
        return v === Window.Maximized || v === Window.FullScreen || v === 4 || v === 5
    }

    readonly property real captionBtnW: 46
    readonly property real rightChromeWidth: trailingHost.width + 8 + windowButtons.width
    readonly property real leftBudget: Math.max(160, width - rightChromeWidth - 12)

    // 左侧 + 导航这一簇的密度断点
    readonly property bool compact: leftBudget < 760
    readonly property bool ultraCompact: leftBudget < 560
    readonly property bool actionLabelsCompact: width < 1240

    readonly property int navH: 28
    readonly property int toolH: 28
    readonly property int navFontPx: Theme.fontCaption

    // 纯文字菜单标题——加图标会读成标签页/胶囊，而不是菜单栏。
    readonly property var navItems: [
        { id: "terminal",   label: qsTr("终端") },
        { id: "appearance", label: qsTr("外观") },
        { id: "automation", label: qsTr("自动化") },
        { id: "config",     label: qsTr("设置") }
    ]

    // ── 标题栏底板 ─────────────────────────────────────────────
    // 渐变打开时保持透明，画布晕染才能透过外壳。
    Rectangle {
        anchors.fill: parent
        color: Theme.gradientEnabled
               ? "transparent"
               : (Theme.isDark ? Theme.surfaceContainerLow : Theme.windowActiveBackground)
    }
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        z: 5
        visible: !Theme.gradientEnabled
        color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.05)
    }

    // 拖拽条——铺满高度，停在右侧外壳之前（菜单在它上面）
    MouseArea {
        id: dragArea
        z: 1
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: Math.max(48, parent.width - root.rightChromeWidth)
        acceptedButtons: Qt.LeftButton
        onPressed: {
            if (root.targetWindow)
                root.targetWindow.startSystemMove()
        }
        onDoubleClicked: {
            if (!root.targetWindow)
                return
            if (root.maximized)
                root.targetWindow.showNormal()
            else
                root.targetWindow.showMaximized()
        }
    }

    // ── 左侧工具 + 导航 ──────────────────────────────────────────
    // 不 clip：clip 会在预算临界把动作按钮 / 导航末项裁成半截；
    // 过窄时靠 compact / ultraCompact 收缩间距与品牌，而不是硬切。
    Item {
        id: leftHost
        z: 2
        anchors.left: parent.left
        anchors.leftMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        width: root.leftBudget
        height: Math.max(root.navH + 2, 30)
        clip: false

        Row {
            id: leftRow
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            spacing: root.compact ? 6 : 8
            height: root.navH

            // 面板开关
            TopBarIconButton {
                enabled: root.currentPage === "terminal"
                iconName: enabled && App.leftPanelVisible ? "chevron-left" : "menu"
                tip: enabled
                     ? (App.leftPanelVisible ? qsTr("收起设备面板") : qsTr("展开设备面板"))
                     : qsTr("设备面板在终端页可用")
                onClicked: root.toggleDevicePanel()
            }

            // 品牌标记
            Row {
                spacing: 6
                anchors.verticalCenter: parent.verticalCenter
                height: root.navH
                visible: !root.ultraCompact

                Rectangle {
                    width: 22
                    height: 22
                    radius: 6
                    color: Theme.primary
                    anchors.verticalCenter: parent.verticalCenter
                    Rectangle {
                        anchors.fill: parent
                        radius: parent.radius
                        gradient: Gradient {
                            GradientStop { position: 0.0; color: Theme.sheenLight }
                            GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0) }
                            GradientStop { position: 1.0; color: Theme.sheenShade }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        text: "A"
                        color: Theme.onPrimaryColor
                        font.pixelSize: 10
                        font.weight: Font.DemiBold
                    }
                }
                Text {
                    text: App.appName
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontLabel
                    font.weight: Font.DemiBold
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !root.compact
                }
            }

            // 安静的分隔线
            Rectangle {
                width: 1
                height: 14
                radius: 0.5
                color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(0, 0, 0, 0.08)
                anchors.verticalCenter: parent.verticalCenter
                visible: !root.ultraCompact
            }

            // ── 工作台菜单栏（文字栏目）────────────────────────────
            // 经典菜单条：纯文字，空闲透明，没有图标胶囊，
            // 选中也不加底板。激活 = 墨色字重 + 底部发丝线。
            // 悬停只给文字染色（单项后面不加圆角罩色）。
            Row {
                id: navRow
                anchors.verticalCenter: parent.verticalCenter
                spacing: root.compact ? 0 : 2
                height: root.navH

                Repeater {
                    id: navRepeater
                    model: root.navItems

                    delegate: Item {
                        id: navCell
                        property bool selected: root.currentPage === modelData.id
                        property bool hovered: navMa.containsMouse
                        property bool pressed: navMa.pressed

                        height: navRow.height
                        // 只有水平内边距——没有背景底板
                        width: Math.max(36, navLabel.implicitWidth + (root.compact ? 14 : 18))

                        Text {
                            id: navLabel
                            anchors.centerIn: parent
                            anchors.verticalCenterOffset: navCell.selected ? -1 : 0
                            text: modelData.label
                            color: {
                                if (navCell.selected)
                                    return Theme.onSurfaceColor
                                if (navCell.pressed)
                                    return Theme.onSurfaceColor
                                if (navCell.hovered)
                                    return Theme.onSurfaceColor
                                return Theme.onSurfaceVariantColor
                            }
                            font.pixelSize: root.navFontPx
                            font.weight: navCell.selected ? Font.DemiBold : Font.Medium
                            opacity: navCell.pressed ? 0.78 : 1.0
                        }

                        // 底部主色发丝线——唯一的激活标记
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter
                            anchors.bottom: parent.bottom
                            width: navCell.selected
                                   ? Math.max(12, Math.min(parent.width - 10, navLabel.implicitWidth))
                                   : 0
                            height: 2
                            radius: 1
                            color: Theme.accent
                            visible: navCell.selected
                            Behavior on width {
                                enabled: Theme.animationEnabled
                                NumberAnimation {
                                    duration: Theme.motionShortMs
                                    easing.type: Easing.OutCubic
                                }
                            }
                        }

                        MouseArea {
                            id: navMa
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.pageRequested(modelData.id)
                        }
                    }
                }
            }
        }
    }

    // ── 右侧一簇：操作 + 窗口按钮 ───────────────────
    Item {
        id: rightCluster
        z: 3
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: trailingHost.width + 8 + windowButtons.width

        Item {
            id: trailingHost
            anchors.right: windowButtons.left
            anchors.rightMargin: 6
            anchors.verticalCenter: parent.verticalCenter
            width: trailRow.implicitWidth
            height: root.toolH

            Row {
                id: trailRow
                spacing: 2
                height: root.toolH
                width: implicitWidth

                TopBarIconButton {
                    iconName: "theme"
                    tip: Theme.isDark ? qsTr("切换浅色") : qsTr("切换深色")
                    onClicked: root.toggleTheme()
                }
            }
        }

        // 标题栏按钮前的淡分隔线
        Rectangle {
            anchors.right: windowButtons.left
            anchors.rightMargin: 2
            anchors.verticalCenter: parent.verticalCenter
            width: 1
            height: 14
            color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(0, 0, 0, 0.08)
        }

        Row {
            id: windowButtons
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            spacing: 0

            WindowButton {
                kind: "min"
                height: root.height
                isMaximized: root.maximized
                onClicked: if (root.targetWindow) root.targetWindow.showMinimized()
            }
            WindowButton {
                kind: "max"
                height: root.height
                isMaximized: root.maximized
                onClicked: {
                    if (!root.targetWindow)
                        return
                    if (root.maximized)
                        root.targetWindow.showNormal()
                    else
                        root.targetWindow.showMaximized()
                }
            }
            WindowButton {
                kind: "close"
                height: root.height
                isMaximized: root.maximized
                topRightRadius: root.windowCornerRadius
                onClicked: if (root.targetWindow) root.targetWindow.close()
            }
        }
    }

    // ── 标题栏里用的紧凑图标按钮（本地组件）─────
    component TopBarIconButton: Item {
        id: ib
        property string iconName: ""
        property string tip: ""
        signal clicked()

        property bool isHovered: ib.enabled && ibMa.containsMouse
        property bool isPressed: ib.enabled && ibMa.pressed

        width: 28
        height: 28
        opacity: enabled ? 1 : 0.42
        anchors.verticalCenter: parent ? parent.verticalCenter : undefined

        Behavior on opacity {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionShortMs }
        }

        Rectangle {
            anchors.fill: parent
            radius: Theme.shapeXs
            color: {
                if (ib.isPressed)
                    return Theme.itemPress
                if (ib.isHovered)
                    return Theme.itemHover
                return "transparent"
            }
            Behavior on color {
                enabled: Theme.animationEnabled
                ColorAnimation { duration: Theme.motionShortMs }
            }
        }

        AppIcon {
            anchors.centerIn: parent
            name: ib.iconName
            size: 15
            color: ib.enabled
                   ? (ib.isHovered ? Theme.onSurfaceColor : Theme.onSurfaceVariantColor)
                   : Theme.onSurfaceVariantColor
        }

        MouseArea {
            id: ibMa
            anchors.fill: parent
            enabled: ib.enabled
            hoverEnabled: true
            cursorShape: ib.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: ib.clicked()
        }

        AppTooltip {
            target: ib
            text: ib.tip
            placement: "bottom"
            delayMs: 320
        }
    }
}
