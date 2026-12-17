import QtQuick
import "../Components"

/**
 * 柔和连续滑块：细轨道、会呼吸的滑块，数值标签可选。
 * value 落在 [from, to]；stepSize 为 0 表示连续。
 */
Item {
    id: control
    property real from: 0
    property real to: 100
    property real value: 40
    property real stepSize: 0
    property bool showValue: true
    property string valueSuffix: ""
    property string label: ""

    property bool isHovered: false
    property bool isPressed: false
    property bool showFocusRing: false
    property bool _fromPointer: false

    readonly property real _range: Math.max(0.0001, to - from)
    readonly property real _ratio: Math.max(0, Math.min(1, (value - from) / _range))
    readonly property real displayValue: {
        if (stepSize > 0)
            return Math.round(value / stepSize) * stepSize
        return Math.round(value * 10) / 10
    }

    signal moved(real value)
    signal released(real value)

    implicitWidth: 280
    implicitHeight: {
        var h = trackArea.height + 8
        if (label.length)
            h += 20
        return h
    }
    width: implicitWidth
    height: implicitHeight

    activeFocusOnTab: enabled
    Accessible.role: Accessible.Slider
    Accessible.name: label.length ? label : qsTr("Slider")
    Accessible.description: qsTr("Value ") + Math.round(value)

    function setFromRatio(r) {
        r = Math.max(0, Math.min(1, r))
        var v = from + r * _range
        if (stepSize > 0) {
            v = Math.round(v / stepSize) * stepSize
            v = Math.max(from, Math.min(to, v))
        }
        if (value !== v) {
            value = v
            moved(value)
        }
    }

    function nudge(delta) {
        if (!enabled)
            return
        var step = stepSize > 0 ? stepSize : _range * 0.02
        var v = Math.max(from, Math.min(to, value + delta * step))
        if (value !== v) {
            value = v
            moved(value)
        }
    }

    onActiveFocusChanged: {
        if (activeFocus) {
            showFocusRing = !_fromPointer
            _fromPointer = false
        } else {
            showFocusRing = false
        }
    }

    Column {
        anchors.fill: parent
        spacing: 6

        Item {
            width: parent.width
            height: 16
            visible: control.label.length > 0 || control.showValue

            Text {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: control.label
                visible: text.length > 0
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontCaption
                font.weight: Font.DemiBold
            }
            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                visible: control.showValue
                text: control.displayValue + control.valueSuffix
                color: control.enabled ? Theme.primary : Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontCaption
                font.weight: Font.DemiBold
                Behavior on color {
                    enabled: Theme.animationEnabled
                    ColorAnimation { duration: Theme.motionShortMs }
                }
            }
        }

        Item {
            id: trackArea
            width: parent.width
            height: 28

            // 轨道
            Rectangle {
                id: rail
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                height: 4
                radius: 2
                antialiasing: true
                color: control.enabled
                       ? Theme.surfaceContainerHighest
                       : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.08)
                border.width: 0
            }

            // 已填充进度
            Rectangle {
                anchors.left: rail.left
                anchors.verticalCenter: rail.verticalCenter
                width: Math.max(0, rail.width * control._ratio)
                height: 4
                radius: 2
                antialiasing: true
                color: control.enabled ? Theme.primary
                     : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.22)
                Behavior on width {
                    enabled: Theme.animationEnabled && !control.isPressed
                    NumberAnimation { duration: 100; easing.type: Easing.OutCubic }
                }
            }

            // 滑块光晕
            Rectangle {
                anchors.verticalCenter: rail.verticalCenter
                x: thumb.x + thumb.width / 2 - width / 2
                width: 32
                height: 32
                radius: 16
                color: Theme.primary
                opacity: {
                    if (!control.enabled)
                        return 0
                    if (control.isPressed)
                        return Theme.statePressed
                    if (control.isHovered || control.showFocusRing)
                        return Theme.stateHover
                    return 0
                }
                Behavior on opacity {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: 90 }
                }
            }

            Item {
                id: thumbHost
                anchors.verticalCenter: rail.verticalCenter
                x: Math.max(0, Math.min(rail.width - width, rail.width * control._ratio - width / 2))
                width: control.isPressed ? 18 : (control.isHovered ? 17 : 16)
                height: width

                Behavior on width {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: 100; easing.type: Easing.OutCubic }
                }

                FocusGlow {
                    active: control.showFocusRing && control.enabled
                    radius: thumbHost.width / 2
                    pad: 5
                    showRing: false
                }

                Rectangle {
                    id: thumb
                    anchors.fill: parent
                    radius: width / 2
                    antialiasing: true
                    smooth: true
                    // 实心柔和滑块，不画环线，层次来自 SoftShadow 和光晕
                    color: control.enabled ? Theme.primary : Theme.outlineVariant
                    border.width: 0
                }
            }

            // 看不见的点击区域，比轨道更高
            MouseArea {
                anchors.fill: parent
                enabled: control.enabled
                hoverEnabled: true
                cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                preventStealing: true
                onEntered: control.isHovered = true
                onExited: {
                    if (!pressed)
                        control.isHovered = false
                }
                onPressed: function (mouse) {
                    control.isPressed = true
                    control._fromPointer = true
                    control.showFocusRing = false
                    control.forceActiveFocus()
                    control.setFromRatio(mouse.x / width)
                }
                onPositionChanged: function (mouse) {
                    if (pressed)
                        control.setFromRatio(mouse.x / width)
                }
                onReleased: {
                    control.isPressed = false
                    control.released(control.value)
                }
                onCanceled: control.isPressed = false
            }
        }
    }

    Keys.onPressed: function (event) {
        if (!enabled)
            return
        if (event.key === Qt.Key_Left || event.key === Qt.Key_Down) {
            nudge(-1)
            event.accepted = true
        } else if (event.key === Qt.Key_Right || event.key === Qt.Key_Up) {
            nudge(1)
            event.accepted = true
        } else if (event.key === Qt.Key_Home) {
            value = from
            moved(value)
            event.accepted = true
        } else if (event.key === Qt.Key_End) {
            value = to
            moved(value)
            event.accepted = true
        }
    }
}
