import QtQuick
import "../Components"

/**
 * 胶囊 / 筛选块：assist | filter | suggestion | 类输入。
 * type: assist（中性）| filter（切换选中）| tonal
 */
Item {
    id: control
    property string text: ""
    /** qml/Icons/ 里的 SVG 图标名（优先使用） */
    property string icon: ""
    /** 旧的 Unicode 回退字符 */
    property string iconGlyph: ""
    /** assist | filter | tonal，胶囊类型 */
    property string type: "assist"
    property bool selected: false
    property bool autoToggle: true
    property bool closable: false
    signal clicked()
    signal closed()

    property bool isHovered: false
    property bool isPressed: false
    property bool showFocusRing: false
    property bool _fromPointer: false

    readonly property bool interactive: enabled
    readonly property bool isOn: type === "filter" && selected

    implicitWidth: Math.max(36, contentRow.implicitWidth + Theme.space3 * 2)
    implicitHeight: 32
    width: implicitWidth
    height: implicitHeight

    activeFocusOnTab: enabled
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.onPressAction: if (interactive) clicked()

    onActiveFocusChanged: {
        if (activeFocus) {
            showFocusRing = !_fromPointer
            _fromPointer = false
        } else {
            showFocusRing = false
        }
    }

    readonly property color _bg: {
        if (!enabled)
            return Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.08)
        if (type === "tonal" || isOn)
            return Theme.secondaryContainer
        // 对话框卡片上略微抬起的底板，不画细边。
        return Theme.isDark ? Theme.surfaceContainerHighest : Theme.surfaceContainerHigh
    }
    readonly property color _fg: {
        if (!enabled)
            return Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.38)
        if (type === "tonal" || isOn)
            return Theme.onSecondaryContainerColor
        return Theme.onSurfaceColor
    }

    FocusGlow {
        active: control.showFocusRing && control.enabled
        radius: Theme.shapeFull
        pad: 4
        showRing: false
    }

    Rectangle {
        id: bg
        anchors.fill: parent
        radius: Theme.shapeFull
        antialiasing: true
        smooth: true
        color: {
            if (!control.enabled)
                return control._bg
            if (control.isPressed)
                return Qt.darker(control._bg, 1.04)
            if (control.isHovered)
                return Qt.lighter(control._bg, 1.03)
            return control._bg
        }
        border.width: 0
        scale: control.isPressed && control.interactive ? 0.97 : 1.0
        Behavior on color {
            enabled: Theme.animationEnabled
            ColorAnimation { duration: Theme.motionShortMs }
        }
        Behavior on scale {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: 90; easing.type: Easing.OutCubic }
        }

        // 安静的状态层
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            color: Theme.onSurfaceColor
            opacity: {
                if (!control.interactive)
                    return 0
                if (control.isPressed)
                    return 0.06
                if (control.isHovered)
                    return 0.04
                return 0
            }
            Behavior on opacity {
                enabled: Theme.animationEnabled
                NumberAnimation { duration: 80 }
            }
        }

        Row {
            id: contentRow
            anchors.centerIn: parent
            spacing: Theme.space1

            // 筛选选中时，前面显示勾选
            AppIcon {
                visible: control.isOn
                anchors.verticalCenter: parent.verticalCenter
                name: "check"
                size: 12
                color: control._fg
            }
            AppIcon {
                visible: (control.icon.length > 0 || control.iconGlyph.length > 0) && !control.isOn
                anchors.verticalCenter: parent.verticalCenter
                name: control.icon
                glyph: control.iconGlyph
                size: 14
                color: control._fg
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: control.text
                color: control._fg
                font.pixelSize: Theme.fontCaption
                font.weight: control.isOn ? Font.DemiBold : Font.Medium
            }
            // 关闭操作
            Item {
                visible: control.closable && control.enabled
                width: 18
                height: 18
                anchors.verticalCenter: parent.verticalCenter
                Rectangle {
                    anchors.centerIn: parent
                    width: 16
                    height: 16
                    radius: 8
                    color: closeMa.containsMouse ? Theme.itemHover : "transparent"
                    Text {
                        anchors.centerIn: parent
                        text: "×"
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                    }
                }
                MouseArea {
                    id: closeMa
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: function (mouse) {
                        mouse.accepted = true
                        control.closed()
                    }
                }
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        enabled: control.interactive
        hoverEnabled: true
        cursorShape: control.interactive ? Qt.PointingHandCursor : Qt.ArrowCursor
        onEntered: control.isHovered = true
        onExited: {
            control.isHovered = false
            control.isPressed = false
        }
        onPressed: control.isPressed = true
        onReleased: control.isPressed = false
        onCanceled: {
            control.isPressed = false
            control.isHovered = false
        }
        onClicked: {
            control._fromPointer = true
            control.showFocusRing = false
            control.forceActiveFocus()
            if (control.type === "filter" && control.autoToggle)
                control.selected = !control.selected
            control.clicked()
        }
    }

    Keys.onReturnPressed: if (interactive) {
        if (type === "filter" && autoToggle) selected = !selected
        clicked()
    }
    Keys.onEnterPressed: if (interactive) {
        if (type === "filter" && autoToggle) selected = !selected
        clicked()
    }
    Keys.onSpacePressed: if (interactive) {
        if (type === "filter" && autoToggle) selected = !selected
        clicked()
    }
}
