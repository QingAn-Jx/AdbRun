import QtQuick
import "../Components"

/**
 * 柔和单选：外环加会动的内点。
 * 互斥组通过绑定 checked，并处理 onToggled。
 */
Item {
    id: control
    property bool checked: false
    property string text: ""
    property string value: ""
    signal toggled(bool checked)

    property bool isHovered: false
    property bool isPressed: false
    property bool showFocusRing: false
    property bool _fromPointer: false

    readonly property bool interactive: enabled

    implicitWidth: row.implicitWidth
    implicitHeight: Math.max(32, row.implicitHeight)
    width: implicitWidth
    height: implicitHeight

    activeFocusOnTab: enabled
    Accessible.role: Accessible.RadioButton
    Accessible.name: text
    Accessible.checked: checked
    Accessible.onPressAction: if (interactive) select()

    /**
     * 互斥组：从外部绑定 checked，并处理 onToggled。
     * 不要在这里先给 checked 赋值，否则会打断绑定。
     * 单独使用（没有绑定）时仍设置 checked，控件自己也能用。
     */
    function select() {
        if (!interactive || checked)
            return
        toggled(true)
        // 父级没有用绑定驱动 checked 时，采用本地选中状态
        if (!checked)
            checked = true
    }

    onActiveFocusChanged: {
        if (activeFocus) {
            showFocusRing = !_fromPointer
            _fromPointer = false
        } else {
            showFocusRing = false
        }
    }

    Row {
        id: row
        spacing: Theme.space3
        anchors.verticalCenter: parent.verticalCenter

        Item {
            width: 22
            height: 22
            anchors.verticalCenter: parent.verticalCenter

            Rectangle {
                anchors.centerIn: ring
                width: 32
                height: 32
                radius: 16
                color: control.checked ? Theme.primary : Theme.onSurfaceColor
                opacity: {
                    if (!control.interactive || !control.isHovered)
                        return 0
                    return control.isPressed ? Theme.statePressed : Theme.stateHover
                }
                Behavior on opacity {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: 90 }
                }
            }

            FocusGlow {
                active: control.showFocusRing && control.enabled
                radius: 11
                pad: 4
                showRing: false
            }

            // 柔和双圆单选：外底板加内孔，不画描边环
            Rectangle {
                id: ring
                anchors.centerIn: parent
                width: 20
                height: 20
                radius: 10
                antialiasing: true
                smooth: true
                color: {
                    if (!control.enabled)
                        return Theme.isDark
                               ? Qt.lighter(Theme.surfaceContainerHighest, 1.08)
                               : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                                         Theme.onSurfaceColor.b, 0.10)
                    if (control.checked)
                        return Theme.primary
                    if (Theme.isDark)
                        return control.isHovered
                               ? Qt.lighter(Theme.surfaceContainerHighest, 1.38)
                               : Qt.lighter(Theme.surfaceContainerHighest, 1.26)
                    if (control.isHovered)
                        return Theme.surfaceContainerHighest
                    return Theme.surfaceContainerHigh
                }
                border.width: 0
                scale: control.isPressed && control.interactive ? 0.92 : 1.0
                Behavior on color {
                    enabled: Theme.animationEnabled
                    ColorAnimation { duration: Theme.motionShortMs }
                }
                Behavior on scale {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: 90; easing.type: Easing.OutCubic }
                }

                // 未选中时是内孔；选中时收成实心，圆点叠在上面
                Rectangle {
                    anchors.centerIn: parent
                    width: control.checked ? 0 : 12
                    height: width
                    radius: width / 2
                    color: Theme.surfaceContainerLowest
                    visible: width > 0.5
                    Behavior on width {
                        enabled: Theme.animationEnabled
                        NumberAnimation { duration: 140; easing.type: Easing.OutCubic }
                    }
                }

                Rectangle {
                    anchors.centerIn: parent
                    width: control.checked ? 8 : 0
                    height: width
                    radius: width / 2
                    color: control.enabled ? Theme.onPrimaryColor
                         : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.38)
                    Behavior on width {
                        enabled: Theme.animationEnabled
                        NumberAnimation { duration: 140; easing.type: Easing.OutCubic }
                    }
                }
            }
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: control.text
            visible: text.length > 0
            color: control.enabled ? Theme.onSurfaceColor
                 : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.38)
            font.pixelSize: Theme.fontBody
            font.weight: control.checked ? Font.Medium : Font.Normal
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
            control.select()
        }
    }

    Keys.onReturnPressed: if (interactive) select()
    Keys.onEnterPressed: if (interactive) select()
    Keys.onSpacePressed: if (interactive) select()
}
