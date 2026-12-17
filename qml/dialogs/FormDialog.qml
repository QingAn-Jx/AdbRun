import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 动态键值表单，用于新增 / 编辑等表单场景。
 * fields: [{ key, label, value, placeholder, password? }]
 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1120

    property bool open: false
    property string token: ""
    property string title: qsTr("表单")
    property string message: ""
    property string confirmText: qsTr("保存")
    property string cancelText: qsTr("取消")
    property var fields: []
    property var values: ({})
    property bool allowEmpty: false

    signal accepted(string token, string valuesJson)
    signal rejected(string token)

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function openWith(opts) {
        opts = opts || {}
        token = opts.token || ""
        title = opts.title || qsTr("表单")
        message = opts.message || ""
        confirmText = opts.confirmText || qsTr("保存")
        cancelText = opts.cancelText || qsTr("取消")
        fields = opts.fields || []
        allowEmpty = !!opts.allowEmpty
        var v = {}
        for (var i = 0; i < fields.length; i++) {
            var f = fields[i]
            var k = f.key || ("f" + i)
            v[k] = f.value !== undefined ? ("" + f.value) : ""
        }
        values = v
        open = true
    }

    function doAccept() {
        var hasAny = false
        for (var k in values) {
            if (("" + values[k]).trim().length)
                hasAny = true
        }
        if (!hasAny && fields.length > 0 && !root.allowEmpty) {
            // 至少要有一个字段有内容
            return
        }
        var tok = token
        open = false
        accepted(tok, JSON.stringify(values))
    }

    function doReject() {
        var tok = token
        open = false
        rejected(tok)
    }

    function scrollFlickByWheel(flick, event) {
        if (!flick)
            return
        var dy = 0
        if (event.pixelDelta && event.pixelDelta.y !== 0)
            dy = -event.pixelDelta.y
        else if (event.angleDelta && event.angleDelta.y !== 0)
            dy = -(event.angleDelta.y / 120.0) * 48
        var maxY = Math.max(0, flick.contentHeight - flick.height)
        flick.contentY = Math.max(0, Math.min(maxY, flick.contentY + dy))
        event.accepted = true
    }

    MouseArea {
        anchors.fill: parent
        enabled: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        onClicked: { /* 吞掉点击 */ }
        onWheel: function (wheel) { wheel.accepted = true }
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
        width: Math.min(Math.max(300, parent.width - Theme.space8), 480)
        // 优先用内容高度，但不得超出视口
        height: Math.min(
                    Math.max(240, parent.height - Theme.space8),
                    Math.max(220, headerBlock.implicitHeight + footerBlock.implicitHeight
                             + Math.min(fieldCol.implicitHeight, parent.height * 0.55) + Theme.space5 * 2 + 16)
                )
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
            anchors.fill: parent
            anchors.margins: Theme.space5
            spacing: Theme.space3

            ColumnLayout {
                id: headerBlock
                Layout.fillWidth: true
                spacing: Theme.space2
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
                    visible: root.message.length > 0
                    text: root.message
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                }
            }

            Flickable {
                id: formFlick
                objectName: "formDialogFlick"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 80
                contentWidth: Math.max(1, width - Theme.scrollGutter)
                contentHeight: fieldCol.implicitHeight + 8
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                flickableDirection: Flickable.VerticalFlick

                WheelHandler {
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                    onWheel: function (event) { root.scrollFlickByWheel(formFlick, event) }
                }

                ColumnLayout {
                    id: fieldCol
                    width: formFlick.contentWidth
                    spacing: Theme.space2

                    Repeater {
                        model: root.fields
                        delegate: AppTextField {
                            Layout.fillWidth: true
                            required property var modelData
                            required property int index
                            readonly property string fieldKey: modelData.key || ("f" + index)
                            label: modelData.label || fieldKey
                            placeholder: modelData.placeholder || modelData.label || ""
                            echoPassword: !!modelData.password
                            text: root.values[fieldKey] || ""
                            onTextChanged: {
                                var v = Object.assign({}, root.values)
                                v[fieldKey] = text
                                root.values = v
                            }
                        }
                    }
                }

            }

            AppScrollBar {
                parent: formFlick.parent
                flickable: formFlick
                anchors.top: formFlick.top
                anchors.right: formFlick.right
                anchors.bottom: formFlick.bottom
                z: 2
            }

            RowLayout {
                id: footerBlock
                Layout.fillWidth: true
                Layout.preferredHeight: 36
                Item { Layout.fillWidth: true }
                AppButton {
                    type: "outlined"
                    text: root.cancelText
                    onClicked: root.doReject()
                }
                AppButton {
                    type: "filled"
                    text: root.confirmText
                    onClicked: root.doAccept()
                }
            }
        }
    }
}
