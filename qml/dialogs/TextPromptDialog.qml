import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/** 单行文本输入：重命名分组 / 新建配置。 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1180

    property bool open: false
    property string token: ""
    property string title: qsTr("输入")
    property string message: ""
    property string label: ""
    property string placeholder: ""
    property string value: ""
    property string confirmText: qsTr("确定")
    property string cancelText: qsTr("取消")
    property string confirmType: "filled"
    property bool allowEmpty: false

    signal accepted(string token, string text)
    signal rejected(string token)

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function ask(opts) {
        opts = opts || {}
        token = opts.token || ""
        title = opts.title || qsTr("输入")
        message = opts.message || ""
        label = opts.label || ""
        placeholder = opts.placeholder || ""
        value = opts.value || ""
        confirmText = opts.confirmText || qsTr("确定")
        cancelText = opts.cancelText || qsTr("取消")
        confirmType = opts.confirmType || "filled"
        allowEmpty = !!opts.allowEmpty
        field.text = value
        field.error = false
        open = true
        Qt.callLater(function () {
            field.forceActiveFocus()
        })
    }

    function doAccept() {
        var t = (field.text || "").trim()
        if (!t.length && !root.allowEmpty) {
            field.error = true
            return
        }
        field.error = false
        var tok = token
        open = false
        accepted(tok, t)
    }

    function doReject() {
        var tok = token
        open = false
        rejected(tok)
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
        width: Math.min(Math.max(280, parent.width - Theme.space8), 420)
        height: Math.min(parent.height - Theme.space8,
                         Math.max(180, col.implicitHeight + Theme.space5 * 2))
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
                    onClicked: root.doReject()
                }
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                visible: root.message.length > 0
                text: root.message
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontBody
            }
            AppTextField {
                id: field
                Layout.fillWidth: true
                label: root.label
                placeholder: root.placeholder
                showClear: true
                onAccepted: root.doAccept()
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: Theme.space2
                spacing: Theme.space2
                Item { Layout.fillWidth: true }
                AppButton {
                    type: "outlined"
                    text: root.cancelText
                    onClicked: root.doReject()
                }
                AppButton {
                    type: root.confirmType
                    text: root.confirmText
                    onClicked: root.doAccept()
                }
            }
        }
    }
}
