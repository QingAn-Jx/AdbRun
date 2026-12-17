import QtQuick
import "../Components"

/**
 * 模态对话框：遮罩 + 抬起的卡片。
 * 可调用 popup(title, message)，或先设属性再把 open 设为 true。
 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1.0 : 0.0
    z: 999

    property bool open: false
    property string title: ""
    property string message: ""
    property string confirmText: qsTr("确定")
    property string cancelText: qsTr("取消")
    property bool showCancel: true
    /** filled | danger，确认按钮样式 */
    property string confirmType: "filled"

    signal confirmed()
    signal cancelled()

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
    }

    // 打开时挡住背后内容的点击
    MouseArea {
        anchors.fill: parent
        enabled: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        onClicked: { /* 吃掉点击 */ }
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
        MouseArea {
            anchors.fill: parent
            enabled: root.open
            hoverEnabled: true
            acceptedButtons: Qt.AllButtons
            preventStealing: true
            onClicked: {
                root.cancelled()
                root.open = false
            }
            onWheel: function (wheel) { wheel.accepted = true }
        }
    }

    SoftShadow {
        source: card
        level: Theme.elevRaised
        compact: false
    }

    Rectangle {
        id: card
        width: Math.min(parent.width - Theme.space8, 420)
        implicitHeight: col.implicitHeight + Theme.space5 * 2
        anchors.centerIn: parent
        radius: Theme.shapeMd + 2
        color: Theme.surfaceContainerLowest
        // 柔和抬起的底板，层次靠 SoftShadow，不靠细描边
        border.width: 0
        antialiasing: true
        smooth: true

        scale: root.open ? 1.0 : 0.94
        opacity: root.open ? 1.0 : 0.0
        Behavior on scale {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
        }
        Behavior on opacity {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionShortMs }
        }

        Column {
            id: col
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.space5
            spacing: Theme.space4

            Text {
                width: parent.width
                text: root.title
                color: Theme.onSurfaceColor
                font.pixelSize: Theme.fontHeadline
                font.weight: Font.Bold
                wrapMode: Text.WordWrap
                visible: text.length > 0
            }

            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                text: root.message
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontBody
                lineHeight: 1.35
                visible: text.length > 0
            }

            Row {
                anchors.right: parent.right
                spacing: Theme.space3

                AppButton {
                    type: "outlined"
                    text: root.cancelText
                    visible: root.showCancel
                    onClicked: {
                        root.cancelled()
                        root.open = false
                    }
                }

                AppButton {
                    type: root.confirmType === "danger" ? "danger" : "filled"
                    text: root.confirmText
                    onClicked: {
                        root.confirmed()
                        root.open = false
                    }
                }
            }
        }
    }

    function popup(t, m) {
        root.title = t || ""
        root.message = m || ""
        root.confirmType = "filled"
        root.showCancel = true
        root.open = true
    }

    function popupDanger(t, m) {
        popup(t, m)
        root.confirmType = "danger"
    }
}
