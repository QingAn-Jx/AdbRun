import QtQuick
import "../Components"

/**
 * 接近 MD3 的开关：轨道加会动的滑块（大小和位置）。
 * 焦点用柔和的 FocusGlow，不用 2px 硬环。
 */
Item {
    id: control
    property bool checked: false
    property string text: ""
    signal toggled(bool checked)

    implicitWidth: row.implicitWidth
    // 宿主高 40px（轨道 32 加光晕空间）；行对齐时至少保持 controlHeightMd
    implicitHeight: Math.max(40, Theme.controlHeightMd)
    // 不要写死宽高，会和 Layout.preferred* 冲突

    activeFocusOnTab: enabled
    Accessible.role: Accessible.CheckBox
    Accessible.name: text
    Accessible.checked: checked
    Accessible.onPressAction: if (enabled) toggle()

    function toggle() {
        if (!enabled)
            return
        checked = !checked
        toggled(checked)
    }

    Row {
        id: row
        spacing: Theme.space3
        anchors.verticalCenter: parent.verticalCenter

        Item {
            // 给 40px 悬停光晕留位置，避免画到行外面
            width: 52
            height: 40

            Rectangle {
                id: track
                width: 52
                height: 32
                anchors.centerIn: parent
                radius: height / 2
                antialiasing: true
                // 关闭时只铺柔和轨道，不画轮廓线
                color: {
                    if (!control.enabled)
                        return Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.12)
                    return control.checked ? Theme.primary : Theme.surfaceContainerHighest
                }
                border.width: control.checked && control.enabled ? 0 : 1
                border.color: Theme.isDark ? Theme.cardOutline : Theme.outlineVariant
                Behavior on color {
                    enabled: Theme.animationEnabled
                    ColorAnimation { duration: Theme.motionShortMs }
                }
                // 打开态轨道也带一点缎面高光，和实心按钮材质一致
                Rectangle {
                    anchors.fill: parent
                    radius: parent.radius
                    visible: control.checked && control.enabled
                    antialiasing: true
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: Theme.sheenLight }
                        GradientStop { position: 0.45; color: Qt.rgba(1, 1, 1, 0) }
                        GradientStop { position: 1.0; color: Theme.sheenShade }
                    }
                }
            }

            // 滑块区域的悬停和按下光晕，限制在 40px 宿主内
            Rectangle {
                width: 40
                height: 40
                radius: 20
                antialiasing: true
                anchors.verticalCenter: track.verticalCenter
                x: thumb.x + thumb.width / 2 - width / 2
                color: control.checked ? Theme.primary : Theme.onSurfaceColor
                opacity: {
                    if (!control.enabled || !ma.containsMouse)
                        return 0
                    return ma.pressed ? Theme.statePressed : Theme.stateHover
                }
                z: 0
                Behavior on opacity {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: 80 }
                }
            }

            SoftShadow {
                source: thumb
                level: control.enabled ? 1 : 0
                compact: true
            }

            Rectangle {
                id: thumb
                width: control.checked ? 24 : 16
                height: width
                radius: width / 2
                antialiasing: true
                anchors.verticalCenter: track.verticalCenter
                // x 相对这个 Item（光晕宿主），不是相对轨道
                x: control.checked ? track.x + track.width - width - 4 : track.x + 8
                color: {
                    if (!control.enabled)
                        return control.checked ? Theme.surface
                             : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.38)
                    return control.checked ? Theme.onPrimaryColor : Theme.outline
                }
                // 打开时轻微抬起，看起来像浮起的滑块
                border.width: control.checked && control.enabled ? 0 : 0
                scale: ma.containsMouse && control.enabled
                       ? (ma.pressed ? 0.92 : 1.06)
                       : 1.0
                z: 1
                Behavior on x {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
                }
                Behavior on width {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
                }
                Behavior on color {
                    enabled: Theme.animationEnabled
                    ColorAnimation { duration: Theme.motionShortMs }
                }
                Behavior on scale {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: 100; easing.type: Easing.OutCubic }
                }
            }

            Item {
                anchors.fill: track
                FocusGlow {
                    active: control.activeFocus && control.enabled
                    radius: track.height / 2
                    pad: 3
                }
            }

            MouseArea {
                id: ma
                anchors.fill: parent
                enabled: control.enabled
                hoverEnabled: true
                cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                onClicked: {
                    control.forceActiveFocus()
                    control.toggle()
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
            MouseArea {
                anchors.fill: parent
                enabled: control.enabled
                cursorShape: Qt.PointingHandCursor
                onClicked: control.toggle()
            }
        }
    }

    Keys.onReturnPressed: if (enabled) toggle()
    Keys.onEnterPressed: if (enabled) toggle()
    Keys.onSpacePressed: if (enabled) toggle()
}
