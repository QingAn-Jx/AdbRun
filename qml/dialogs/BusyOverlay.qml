import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 阻断式忙碌覆盖层：转圈 + 标题 + 说明。
 * 用于重启 ADB 服务（要几秒，不是点一下就结束）。
 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1280

    property bool open: false
    property string title: qsTr("请稍候")
    property string message: ""

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
    }

    function showBusy(opts) {
        opts = opts || {}
        title = opts.title || qsTr("请稍候")
        message = opts.message || ""
        open = true
    }

    function hideBusy() {
        open = false
    }

    MouseArea {
        anchors.fill: parent
        enabled: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        onClicked: { /* 吞掉点击：这段工作不能取消 */ }
        onWheel: function (wheel) { wheel.accepted = true }
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.scrim
        opacity: root.open ? 1 : 0
        Behavior on opacity {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionShortMs }
        }
    }

    SoftShadow {
        source: card
        level: Theme.elevRaised
    }

    Rectangle {
        id: card
        width: Math.min(Math.max(300, parent.width - Theme.space8), 420)
        height: Math.min(parent.height - Theme.space8,
                         Math.max(168, col.implicitHeight + Theme.space5 * 2))
        anchors.centerIn: parent
        radius: Theme.shapeMd + 2
        color: Theme.surfaceContainerLowest
        scale: root.open ? 1 : 0.96
        opacity: root.open ? 1 : 0
        border.width: 0
        clip: true

        Behavior on scale {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
        }

        ColumnLayout {
            id: col
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.space5
            width: parent.width - Theme.space5 * 2
            spacing: Theme.space4

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.space3

                Item {
                    width: 28
                    height: 28
                    Layout.alignment: Qt.AlignVCenter

                    RotationAnimation on rotation {
                        running: root.open && Theme.animationEnabled
                        from: 0
                        to: 360
                        duration: 900
                        loops: Animation.Infinite
                    }
                    Rectangle {
                        anchors.fill: parent
                        radius: width / 2
                        color: "transparent"
                        border.width: 2
                        border.color: Theme.primary
                        opacity: 0.2
                    }
                    Canvas {
                        id: spinArc
                        anchors.fill: parent
                        onPaint: {
                            var ctx = getContext("2d")
                            ctx.reset()
                            var cx = width / 2, cy = height / 2
                            var r = Math.min(width, height) / 2 - 1.5
                            ctx.beginPath()
                            ctx.arc(cx, cy, r, -Math.PI / 2, Math.PI * 0.55, false)
                            ctx.strokeStyle = Theme.primary
                            ctx.lineWidth = 2
                            ctx.lineCap = "round"
                            ctx.stroke()
                        }
                        Connections {
                            target: Theme
                            function onChanged() { spinArc.requestPaint() }
                        }
                        Component.onCompleted: requestPaint()
                    }
                }

                Text {
                    text: root.title
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontHeadline
                    font.weight: Font.Bold
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                }
            }

            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                visible: root.message.length > 0
                text: root.message
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontCaption
                lineHeight: 1.4
            }

            AppProgressBar {
                Layout.fillWidth: true
                indeterminate: true
                showPercent: false
                label: ""
            }
        }
    }
}
