import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/** 通用确认：删除 / 清空 / 覆盖提示。 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1200

    property bool open: false
    property string token: ""
    property string title: qsTr("确认")
    property string message: ""
    property string confirmText: qsTr("确定")
    property string cancelText: qsTr("取消")
    property string confirmType: "danger"

    signal accepted(string token)
    signal rejected(string token)

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function ask(opts) {
        opts = opts || {}
        token = opts.token || ""
        title = opts.title || qsTr("确认")
        message = opts.message || ""
        confirmText = opts.confirmText || qsTr("确定")
        cancelText = opts.cancelText || qsTr("取消")
        confirmType = opts.confirmType || "danger"
        open = true
    }

    function closeAccept() {
        var t = token
        open = false
        accepted(t)
    }

    function closeReject() {
        var t = token
        open = false
        rejected(t)
    }

    MouseArea {
        anchors.fill: parent
        enabled: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        onClicked: { /* 吞掉点击 */ }
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.scrim
        opacity: root.open ? 1 : 0
    }

    SoftShadow {
        source: card
        level: Theme.elevRaised
    }

    Rectangle {
        id: card
        width: Math.min(Math.max(280, parent.width - Theme.space8), 400)
        height: Math.min(parent.height - Theme.space8,
                         Math.max(140, col.implicitHeight + Theme.space5 * 2))
        anchors.centerIn: parent
        radius: Theme.shapeMd + 2
        color: Theme.surfaceContainerLowest
        scale: root.open ? 1 : 0.94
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
            spacing: Theme.space3

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.space2
                Text {
                    text: root.title
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontHeadline
                    font.weight: Font.Bold
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                }
                AppButton {
                    type: "text"
                    size: "sm"
                    icon: "close"
                    iconOnly: true
                    onClicked: root.closeReject()
                }
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: root.message
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontBody
                lineHeight: 1.35
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: Theme.space2
                spacing: Theme.space2
                Item { Layout.fillWidth: true }
                AppButton {
                    type: "outlined"
                    text: root.cancelText
                    onClicked: root.closeReject()
                }
                AppButton {
                    type: root.confirmType
                    text: root.confirmText
                    onClicked: root.closeAccept()
                }
            }
        }
    }
}
