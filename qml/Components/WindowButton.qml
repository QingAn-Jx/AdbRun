import QtQuick

/**
 * 标题栏按钮：最小化 / 最大化|还原 / 关闭。
 * Fluent / Win 标题栏罩色（source-patterns §3.3）：
 *   悬停  浅色黑@约 10% / 深色白@约 10%  （alpha ≈ 26）
 *   按下  @约 20%                         （alpha ≈ 51）
 *   关闭  悬停 rgb(232,17,35) 白色字形；按下略亮的红
 * 点击区铺满高度；关闭按钮右上角带圆角，悬停沿窗口外壳走
 * （DWM / QML 圆角），而不是在圆弧上咬出一个方块。
 */
Item {
    id: control
    property string kind: "min"   // min | max | close
    property bool isMaximized: false
    /** 关闭按钮悬停的右上圆角（最大化或方角外壳时为 0）。 */
    property real topRightRadius: 0
    signal clicked()

    property bool isHovered: false
    property bool isPressed: false

    // 更宽的点击区对齐 Windows 标题栏密度；高度始终铺满标题栏
    width: 46
    height: parent ? parent.height : Theme.titleBarHeight

    // Fluent 关闭红——平台外壳色，不是品牌种子色
    readonly property color closeHover: Qt.rgba(232 / 255, 17 / 255, 35 / 255, 1)
    readonly property color closePress: Qt.rgba(241 / 255, 112 / 255, 122 / 255, 1)

    readonly property color glyphColor: {
        if (control.kind === "close" && (control.isHovered || control.isPressed))
            return "#FFFFFF"
        return Theme.onSurfaceColor
    }

    readonly property color bgColor: {
        if (!control.isHovered && !control.isPressed)
            return "transparent"
        if (control.kind === "close")
            return control.isPressed ? control.closePress : control.closeHover
        // 浅色：黑罩；深色：白罩——约 10% / 约 20%
        var a = control.isPressed ? 0.20 : 0.10
        if (Theme.isDark)
            return Qt.rgba(1, 1, 1, a)
        return Qt.rgba(0, 0, 0, a)
    }

    readonly property real _closeTr: {
        if (control.kind !== "close" || control.isMaximized)
            return 0
        return Math.max(0, control.topRightRadius)
    }

    Rectangle {
        anchors.fill: parent
        color: control.bgColor
        // Qt 6.7+ 分角圆角——只有关闭按钮的右上角跟随窗口圆弧
        topLeftRadius: 0
        topRightRadius: control._closeTr
        bottomLeftRadius: 0
        bottomRightRadius: 0
        Behavior on color {
            enabled: Theme.animationEnabled
            ColorAnimation { duration: 80 }
        }
    }

    // 字形盒居中放在铺满高度的点击区里
    Item {
        anchors.centerIn: parent
        width: 10
        height: 10

        // 最小化——居中短横
        Rectangle {
            visible: control.kind === "min"
            width: 10
            height: 1
            anchors.centerIn: parent
            color: control.glyphColor
        }

        // 最大化
        Rectangle {
            visible: control.kind === "max" && !control.isMaximized
            anchors.centerIn: parent
            width: 10
            height: 10
            color: "transparent"
            border.width: 1
            border.color: control.glyphColor
            radius: 0
        }

        // 还原——两个错开的框（内层填充与外壳一致）
        Item {
            visible: control.kind === "max" && control.isMaximized
            anchors.fill: parent
            Rectangle {
                x: 3
                y: 0
                width: 7
                height: 7
                color: "transparent"
                border.width: 1
                border.color: control.glyphColor
            }
            Rectangle {
                x: 0
                y: 3
                width: 7
                height: 7
                color: Theme.windowBackground
                border.width: 1
                border.color: control.glyphColor
            }
        }

        // 关闭的 X
        Item {
            visible: control.kind === "close"
            anchors.fill: parent
            Rectangle {
                width: 12
                height: 1
                radius: 0.5
                anchors.centerIn: parent
                rotation: 45
                color: control.glyphColor
            }
            Rectangle {
                width: 12
                height: 1
                radius: 0.5
                anchors.centerIn: parent
                rotation: -45
                color: control.glyphColor
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.ArrowCursor
        preventStealing: true
        onEntered: control.isHovered = true
        onExited: {
            control.isHovered = false
            control.isPressed = false
        }
        onPressed: function (mouse) {
            mouse.accepted = true
            control.isPressed = true
        }
        onReleased: control.isPressed = false
        onClicked: function (mouse) {
            mouse.accepted = true
            control.clicked()
        }
    }
}
