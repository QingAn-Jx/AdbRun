import QtQuick
import QtQuick.Window
import "../Controls"

/**
 * 侧栏导航项——单层表面，没有嵌套图标芯片。
 *
 * 选中 = secondaryContainer（passion8 sidebar-accent ≈ primary@12%）+ 可选 3px 条。
 * 折叠 = 只留图标，仍是同一颗胶囊。
 * 两种模式共用布局，折叠时不重建子树；
 * 宽度 / 标签透明度随轨道一起过渡。
 *
 * 动效（舒适桌面）：
 *   - 悬停/按下颜色：短 OutQuad
 *   - 折叠几何：中等 OutCubic（跟上轨道宽度）
 *   - 选中指示：短 OutCubic 长出
 *   - 胶囊微按下缩放（不回弹）
 */
Item {
    id: control
    property string text: ""
    /** qml/Icons/ 里的 SVG 图标名（优先） */
    property string icon: ""
    /** icon 为空时的旧 Unicode 回退 */
    property string iconGlyph: ""
    property bool selected: false
    /** 壳层切换页面时抑制悬停/焦点色罩。 */
    property bool suppressHover: false
    /** 为 true 时：隐藏标签，图标居中（图标轨道）。 */
    property bool collapsed: false
    /**
     * 为 false 时跳过本地 3px primary 条（壳层画共享滑动轨道）。
     * 选中填充 / 颜色仍然生效。
     */
    property bool showLocalIndicator: true
    property bool isHovered: false
    property bool isPressed: false
    signal clicked()

    readonly property bool _hasIcon: icon.length > 0 || iconGlyph.length > 0

    // 桌面密度：比 controlHeightMd 略高，管理侧栏更透气
    height: Theme.controlHeightMd + 6
    width: parent ? parent.width : Theme.navWidth
    activeFocusOnTab: true

    // 提示挂在 Window contentItem 上——不会被 nav.clip 裁掉
    Item {
        id: tipHost
        parent: control.Window.window ? control.Window.window.contentItem : control
        z: 2000
        visible: control.collapsed && control.text.length > 0
                 && (control.isHovered || control.activeFocus)
                 && control.Window.window
        width: tipLabel.implicitWidth + 16
        height: tipLabel.implicitHeight + 10
        opacity: visible ? 1 : 0
        // 不用 Behavior——提示应立刻出现/消失（少卡顿）

        onVisibleChanged: if (visible) reposition()
        function reposition() {
            if (!control.Window.window)
                return
            var p = control.mapToItem(control.Window.window.contentItem,
                                      control.width + 8, (control.height - height) / 2)
            x = p.x
            y = p.y
        }

        Connections {
            target: control
            function onWidthChanged() { if (tipHost.visible) tipHost.reposition() }
            function onIsHoveredChanged() { if (tipHost.visible) tipHost.reposition() }
        }

        Rectangle {
            anchors.fill: parent
            radius: Theme.shapeXs
            color: Theme.surfaceContainerLowest
            border.width: 0
        }
        Text {
            id: tipLabel
            anchors.centerIn: parent
            text: control.text
            color: Theme.onSurfaceColor
            font.pixelSize: Theme.fontCaption
        }
    }

    // 只有一层表面——上面绝不再叠第二块图标芯片填充
    Rectangle {
        id: bg
        // 展开：带侧边距的全宽胶囊
        // 折叠：轨道里居中的固定方块
        width: control.collapsed ? Theme.controlHeightMd : parent.width - Theme.space3 * 2
        height: control.collapsed ? Theme.controlHeightMd : parent.height - 6
        x: control.collapsed ? Math.round((parent.width - width) / 2) : Theme.space3
        y: Math.round((parent.height - height) / 2)
        radius: Theme.shapeSm
        antialiasing: true
        smooth: true
        // 软图层抗锯齿，选中胶囊的圆角在 Win DPI 下不会出现阶梯
        layer.enabled: control.selected || control.isHovered || control.isPressed
        layer.smooth: true
        layer.samples: 4
        // 轻微按下内缩——有触感，但不回弹
        scale: control.isPressed && !control.selected ? 0.985 : 1.0
        transformOrigin: Item.Center
        color: {
            if (control.selected)
                return Theme.secondaryContainer
            if (control.isPressed)
                return Theme.itemPress
            if (!control.suppressHover && (control.isHovered || control.activeFocus))
                return Theme.itemHover
            return "transparent"
        }
        // 选中 = 只有 secondaryContainer 色罩（没有细线）
        border.width: 0

        Behavior on width {
            enabled: Theme.animationEnabled
            NumberAnimation {
                duration: Theme.motionMediumMs
                easing.type: Easing.OutCubic
            }
        }
        Behavior on height {
            enabled: Theme.animationEnabled
            NumberAnimation {
                duration: Theme.motionMediumMs
                easing.type: Easing.OutCubic
            }
        }
        Behavior on x {
            enabled: Theme.animationEnabled
            NumberAnimation {
                duration: Theme.motionMediumMs
                easing.type: Easing.OutCubic
            }
        }
        Behavior on color {
            enabled: Theme.animationEnabled && !control.suppressHover
            ColorAnimation {
                duration: Theme.motionShortMs
                easing.type: Easing.OutQuad
            }
        }
        Behavior on scale {
            enabled: Theme.animationEnabled
            NumberAnimation {
                duration: 90
                easing.type: Easing.OutCubic
            }
        }
    }

    // 本地 primary 指示——仅在展开且选中、且不用共享轨道条时
    Rectangle {
        id: indicator
        width: 3
        height: control.selected && !control.collapsed && control.showLocalIndicator ? 16 : 0
        radius: 1.5
        x: bg.x + 6
        anchors.verticalCenter: parent.verticalCenter
        color: Theme.primary
        opacity: control.selected && !control.collapsed && control.showLocalIndicator ? 1 : 0
        Behavior on height {
            enabled: Theme.animationEnabled
            NumberAnimation {
                duration: Theme.motionShortMs
                easing.type: Easing.OutCubic
            }
        }
        Behavior on opacity {
            enabled: Theme.animationEnabled
            NumberAnimation {
                duration: Theme.motionShortMs
                easing.type: Easing.OutCubic
            }
        }
        Behavior on x {
            enabled: Theme.animationEnabled
            NumberAnimation {
                duration: Theme.motionMediumMs
                easing.type: Easing.OutCubic
            }
        }
    }

    // 共用内容：图标始终在；折叠时标签淡出
    Item {
        id: contentRow
        anchors.fill: bg
        anchors.leftMargin: control.collapsed ? 0 : 14
        anchors.rightMargin: control.collapsed ? 0 : Theme.space3
        clip: true

        // 只有图标——后面没有 Rectangle 芯片
        Item {
            id: iconSlot
            anchors.verticalCenter: parent.verticalCenter
            x: control.collapsed ? Math.round((parent.width - width) / 2) : 0
            width: control.collapsed ? parent.width : 22
            height: 22

            Behavior on x {
                enabled: Theme.animationEnabled
                NumberAnimation {
                    duration: Theme.motionMediumMs
                    easing.type: Easing.OutCubic
                }
            }
            Behavior on width {
                enabled: Theme.animationEnabled
                NumberAnimation {
                    duration: Theme.motionMediumMs
                    easing.type: Easing.OutCubic
                }
            }

            AppIcon {
                anchors.centerIn: parent
                name: control.icon
                glyph: control._hasIcon ? control.iconGlyph
                                        : (control.text.length ? control.text.charAt(0) : "")
                size: 18
                color: control.selected ? Theme.primary : Theme.onSurfaceVariantColor
                Behavior on color {
                    enabled: Theme.animationEnabled
                    ColorAnimation {
                        duration: Theme.motionShortMs
                        easing.type: Easing.OutQuad
                    }
                }
            }
        }

        Text {
            id: labelText
            anchors.verticalCenter: parent.verticalCenter
            anchors.left: parent.left
            anchors.leftMargin: 30
            anchors.right: parent.right
            // 留在树里才能过渡透明度；消失后关掉命中测试
            // 淡出略长于几何变化，折叠不会显得太突然
            opacity: control.collapsed ? 0 : 1
            visible: opacity > 0.02
            text: control.text
            color: control.selected ? Theme.onSecondaryContainerColor : Theme.onSurfaceVariantColor
            font.pixelSize: Theme.fontBody
            font.weight: control.selected ? Font.DemiBold : Font.Normal
            elide: Text.ElideRight
            Behavior on opacity {
                enabled: Theme.animationEnabled
                NumberAnimation {
                    duration: Theme.motionMediumMs
                    easing.type: Easing.OutCubic
                }
            }
            Behavior on color {
                enabled: Theme.animationEnabled
                ColorAnimation {
                    duration: Theme.motionShortMs
                    easing.type: Easing.OutQuad
                }
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onEntered: control.isHovered = true
        onExited: {
            control.isHovered = false
            control.isPressed = false
        }
        onPressed: control.isPressed = true
        onReleased: control.isPressed = false
        onClicked: {
            control.clicked()
        }
    }

    Keys.onReturnPressed: if (enabled) clicked()
    Keys.onEnterPressed: if (enabled) clicked()
    Keys.onSpacePressed: if (enabled) clicked()
}
