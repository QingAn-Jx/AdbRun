import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/** 两个主选项 + 取消，例如下载时选合并还是覆盖。 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1190

    property bool open: false
    property string token: ""
    property string title: qsTr("请选择")
    property string message: ""
    property string option1: qsTr("选项一")
    property string option2: qsTr("选项二")
    property string cancelText: qsTr("取消")
    property string option1Type: "filled"
    property string option2Type: "outlined"

    signal accepted(string token, string choice)
    signal rejected(string token)

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function ask(opts) {
        opts = opts || {}
        token = opts.token || ""
        title = opts.title || qsTr("请选择")
        message = opts.message || ""
        option1 = opts.option1 || qsTr("选项一")
        option2 = opts.option2 || qsTr("选项二")
        cancelText = opts.cancelText || qsTr("取消")
        option1Type = opts.option1Type || "filled"
        option2Type = opts.option2Type || "outlined"
        open = true
    }

    function pick(choice) {
        var t = token
        open = false
        accepted(t, choice)
    }

    function doReject() {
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
        width: Math.min(Math.max(280, parent.width - Theme.space8), 440)
        height: Math.min(parent.height - Theme.space8,
                         Math.max(160, col.implicitHeight + Theme.space5 * 2))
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
                    onClicked: root.doReject()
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
            ColumnLayout {
                Layout.fillWidth: true
                Layout.topMargin: Theme.space2
                spacing: Theme.space2
                AppButton {
                    Layout.fillWidth: true
                    type: root.option1Type
                    text: root.option1
                    onClicked: root.pick("option1")
                }
                AppButton {
                    Layout.fillWidth: true
                    type: root.option2Type
                    text: root.option2
                    onClicked: root.pick("option2")
                }
                AppButton {
                    Layout.fillWidth: true
                    type: "text"
                    text: root.cancelText
                    onClicked: root.doReject()
                }
            }
        }
    }
}
