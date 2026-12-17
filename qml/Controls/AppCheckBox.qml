import QtQuick
import "../Components"

/**
 * 柔和复选框：MD3 容器加勾选标记，焦点光晕留有空隙。
 * 状态：默认 / 悬停 / 按下 / 选中 / 禁用 / 焦点
 */
Item {
    id: control
    property bool checked: false
    property bool partiallyChecked: false
    // 受控复选框只上报意图，由拥有者按自己的模型更新 checked。
    property bool controlled: false
    property string text: ""
    signal toggled(bool checked)

    property bool isHovered: false
    property bool isPressed: false
    property bool showFocusRing: false
    property bool _fromPointer: false

    readonly property bool interactive: enabled
    readonly property bool on: checked || partiallyChecked

    implicitWidth: row.implicitWidth
    implicitHeight: Math.max(32, row.implicitHeight)
    // 不要写死宽高，让 Layout 和父级自由决定尺寸

    activeFocusOnTab: enabled
    Accessible.role: Accessible.CheckBox
    Accessible.name: text
    Accessible.checked: checked
    Accessible.onPressAction: if (interactive) toggle()

    function toggle() {
        if (!interactive)
            return
        var nextChecked = partiallyChecked ? true : !checked
        if (!controlled) {
            partiallyChecked = false
            checked = nextChecked
        }
        toggled(nextChecked)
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

            // 方框外侧的柔和悬停光晕
            Rectangle {
                anchors.centerIn: box
                width: 32
                height: 32
                radius: Theme.shapeXs + 5
                color: control.on ? Theme.primary : Theme.onSurfaceColor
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
                radius: Theme.shapeXs
                pad: 4
                showRing: false
            }

            Rectangle {
                id: box
                anchors.centerIn: parent
                width: 20
                height: 20
                radius: Theme.shapeXs
                antialiasing: true
                smooth: true
                // 未选中：略微抬起的底板，让方框在卡片和列表上能看清。
                // 选中：主色填充，不画描边环。
                color: {
                    if (!control.enabled)
                        return Theme.isDark
                               ? Qt.lighter(Theme.surfaceContainerHighest, 1.08)
                               : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                                         Theme.onSurfaceColor.b, 0.10)
                    if (control.on)
                        return control.isPressed ? Qt.darker(Theme.primary, 1.06)
                             : (control.isHovered ? Qt.lighter(Theme.primary, 1.05) : Theme.primary)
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

                // 勾选标记
                Text {
                    anchors.centerIn: parent
                    text: control.partiallyChecked ? "−" : "✓"
                    visible: control.on
                    color: control.enabled ? Theme.onPrimaryColor
                         : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.38)
                    font.pixelSize: control.partiallyChecked ? 14 : 13
                    font.weight: Font.Bold
                    opacity: control.on ? 1 : 0
                    scale: control.on ? 1 : 0.6
                    Behavior on opacity {
                        enabled: Theme.animationEnabled
                        NumberAnimation { duration: 100 }
                    }
                    Behavior on scale {
                        enabled: Theme.animationEnabled
                        NumberAnimation { duration: 120; easing.type: Easing.OutCubic }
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
            control.toggle()
        }
    }

    Keys.onReturnPressed: if (interactive) toggle()
    Keys.onEnterPressed: if (interactive) toggle()
    Keys.onSpacePressed: if (interactive) toggle()
}
