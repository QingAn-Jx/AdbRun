import QtQuick

/**
 * 进度条：确定进度（0–1）或不确定时的柔和闪动。
 * 安静轨道加渐变填充，标签和百分比可选。
 */
Item {
    id: control
    /** 确定进度时为 0 到 1；不确定时忽略 */
    property real value: 0.45
    property bool indeterminate: false
    property string label: ""
    property bool showPercent: true
    /** primary | success | danger | warning，进度色调 */
    property string tone: "primary"
    /** 中性仪表变体：静态灰色填充，没有高光。 */
    property bool quiet: false
    property bool showSheen: true

    readonly property color fillColor: {
        if (quiet) return Theme.onSurfaceVariantColor
        if (tone === "success") return Theme.success
        if (tone === "danger") return Theme.danger
        if (tone === "warning") return Theme.warning
        if (tone === "info") return Theme.info
        return Theme.primary
    }
    // 填充上水平品牌渐变的较亮端
    readonly property color fillHi: {
        if (quiet)
            return fillColor
        return Qt.lighter(fillColor, Theme.isDark ? 1.18 : 1.22)
    }

    implicitWidth: 280
    implicitHeight: labelRow.visible ? 32 : 8
    // 放进布局时占满可用宽度，高度保持紧凑

    Column {
        anchors.fill: parent
        spacing: 6

        Item {
            id: labelRow
            width: parent.width
            height: 18
            visible: control.label.length > 0 || (control.showPercent && !control.indeterminate)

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
                visible: control.showPercent && !control.indeterminate
                text: Math.round(Math.max(0, Math.min(1, control.value)) * 100) + "%"
                color: control.fillColor
                font.pixelSize: Theme.fontCaption
                font.weight: Font.DemiBold
            }
        }

        Item {
            width: parent.width
            height: 7

            Rectangle {
                id: track
                anchors.fill: parent
                radius: height / 2
                color: Theme.isDark
                    ? Qt.rgba(1, 1, 1, 0.08)
                    : Qt.rgba(0, 0, 0, 0.055)
                border.width: 0
                clip: true

                // 确定进度的填充：水平品牌渐变
                Rectangle {
                    visible: !control.indeterminate
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(parent.width,
                                    Math.max(0, parent.width * Math.max(0, Math.min(1, control.value))))
                    height: parent.height
                    radius: height / 2
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop {
                            position: 0.0
                            color: control.quiet ? control.fillColor : control.fillHi
                        }
                        GradientStop {
                            position: 1.0
                            color: control.fillColor
                        }
                    }
                    Behavior on width {
                        enabled: !control.quiet && Theme.animationEnabled
                        NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
                    }

                    // 填充末端的柔和高光
                    Rectangle {
                        visible: control.showSheen && !control.quiet && parent.width > 12
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.min(22, parent.width * 0.35)
                        height: parent.height
                        radius: height / 2
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0.0; color: "transparent" }
                            GradientStop {
                                position: 1.0
                                color: Qt.rgba(1, 1, 1, Theme.isDark ? 0.18 : 0.28)
                            }
                        }
                    }
                }

                // 不确定进度的脉动条
                Rectangle {
                    id: pulse
                    visible: control.indeterminate
                    width: parent.width * 0.32
                    height: parent.height
                    radius: height / 2
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0.0; color: Qt.rgba(control.fillHi.r, control.fillHi.g, control.fillHi.b, 0.55) }
                        GradientStop { position: 0.5; color: control.fillColor }
                        GradientStop { position: 1.0; color: Qt.rgba(control.fillHi.r, control.fillHi.g, control.fillHi.b, 0.55) }
                    }
                    opacity: 0.95
                    x: control.indeterminate && !Theme.animationEnabled
                       ? (parent.width - width) / 2 : -width

                    SequentialAnimation on x {
                        running: !control.quiet && control.indeterminate && control.visible && Theme.animationEnabled
                        loops: Animation.Infinite
                        NumberAnimation {
                            from: -pulse.width
                            to: track.width
                            duration: 1200
                            easing.type: Easing.InOutCubic
                        }
                        PauseAnimation { duration: 120 }
                    }
                }
            }
        }
    }
}
