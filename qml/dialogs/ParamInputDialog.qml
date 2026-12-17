import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/** 发送快捷指令前填写 {{param}} 占位符。 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1100

    property bool open: false
    property string token: ""
    property string commandLabel: ""
    property string template: ""
    property var params: []
    property var values: ({})

    signal accepted(string token, string valuesJson)
    signal rejected(string token)

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function openWith(opts) {
        opts = opts || {}
        token = opts.token || ""
        commandLabel = opts.commandLabel || qsTr("快捷指令")
        template = opts.template || ""
        params = opts.params || []
        var v = {}
        for (var i = 0; i < params.length; i++) {
            var p = params[i]
            var name = p.name || p.key || ("p" + i)
            v[name] = p.default !== undefined ? ("" + p.default)
                      : (p.default_value !== undefined ? ("" + p.default_value) : "")
        }
        values = v
        open = true
    }

    function previewText() {
        var t = template
        for (var k in values) {
            // 用宽松匹配 {{name...}} 风格的占位符，供预览使用
            var re = new RegExp("\\{\\{" + k + "(\\|[^}]*)?\\}\\}", "g")
            t = t.replace(re, values[k] || "")
            re = new RegExp("\\{" + k + "(:[^}]*)?\\}", "g")
            t = t.replace(re, values[k] || "")
        }
        return t
    }

    function browseMode(parameter) {
        var name = (parameter.name || parameter.key || "").toString().toLowerCase()
        var label = (parameter.label || parameter.placeholder || "").toString().toLowerCase()
        var kind = (parameter.kind || "").toString().toLowerCase()
        var normalized = name + " " + label
        if (kind === "directory" || kind === "dir" || kind === "folder")
            return "directory"
        if (kind === "file" || kind === "path" || kind === "apk")
            return "file"
        if (normalized.indexOf("apk") >= 0 || normalized.indexOf("file") >= 0
                || normalized.indexOf("文件") >= 0)
            return "file"
        if (normalized.indexOf("folder") >= 0 || normalized.indexOf("dir") >= 0
                || normalized.indexOf("目录") >= 0)
            return "directory"
        if ((normalized.indexOf("path") >= 0 || normalized.indexOf("路径") >= 0)
                && normalized.indexOf("remote") < 0 && normalized.indexOf("远程") < 0
                && normalized.indexOf("device") < 0 && normalized.indexOf("设备") < 0)
            return "file"
        return ""
    }

    function chooseParameter(parameter, editor) {
        var mode = browseMode(parameter)
        if (!mode || !App || !App.chooseParameterPath)
            return
        var selected = App.chooseParameterPath(editor.text || "", mode)
        if (selected)
            editor.text = selected
    }

    function doSubmit() {
        var tok = token
        var payload = JSON.stringify(values)
        open = false
        accepted(tok, payload)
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
        width: Math.min(Math.max(300, parent.width - Theme.space8), 460)
        height: Math.min(
                    Math.max(240, parent.height - Theme.space8),
                    col.implicitHeight + Theme.space5 * 2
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

        Flickable {
            id: paramFlick
            objectName: "paramInputFlick"
            anchors.fill: parent
            anchors.margins: Theme.space5
            contentWidth: Math.max(1, width - Theme.scrollGutter)
            contentHeight: col.implicitHeight + 4
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            flickableDirection: Flickable.VerticalFlick

            WheelHandler {
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onWheel: function (event) { root.scrollFlickByWheel(paramFlick, event) }
            }

            ColumnLayout {
                id: col
                width: paramFlick.contentWidth
                spacing: Theme.space3

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.space2
                    Text {
                        text: qsTr("填写参数")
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
                    text: qsTr("执行「%1」前，请先填写下面的参数。").arg(root.commandLabel)
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                }

                Text {
                    Layout.fillWidth: true
                    text: qsTr("预览：") + root.previewText()
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    font.family: "Consolas"
                    wrapMode: Text.WrapAnywhere
                    maximumLineCount: 4
                    elide: Text.ElideRight
                }

                Repeater {
                    model: root.params
                    delegate: RowLayout {
                        id: parameterRow
                        Layout.fillWidth: true
                        required property var modelData
                        required property int index
                        readonly property string paramName: modelData.name || modelData.key || ("p" + index)
                        readonly property string browseModeValue: root.browseMode(modelData)

                        AppTextField {
                            id: parameterEditor
                            Layout.fillWidth: true
                            label: parameterRow.modelData.label || parameterRow.modelData.placeholder || parameterRow.paramName
                            placeholder: parameterRow.modelData.placeholder || parameterRow.modelData.hint || ""
                            fontFamily: "Consolas"
                            text: root.values[parameterRow.paramName] || ""
                            onTextChanged: {
                                var v = Object.assign({}, root.values)
                                v[parameterRow.paramName] = text
                                root.values = v
                            }
                        }

                        AppButton {
                            visible: parameterRow.browseModeValue.length > 0
                            // 与输入板对齐，不包括上面的字段标签。
                            Layout.alignment: Qt.AlignBottom
                            Layout.preferredHeight: parameterEditor.plateHeight
                            Layout.minimumHeight: parameterEditor.plateHeight
                            Layout.maximumHeight: parameterEditor.plateHeight
                            type: "outlined"
                            size: "sm"
                            icon: parameterRow.browseModeValue === "directory" ? "folder-open" : "file"
                            text: parameterRow.browseModeValue === "directory" ? qsTr("选择目录") : qsTr("选择文件")
                            onClicked: root.chooseParameter(parameterRow.modelData, parameterEditor)
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: Theme.space2
                    Item { Layout.fillWidth: true }
                    AppButton {
                        type: "outlined"
                        text: qsTr("取消")
                        onClicked: root.doReject()
                    }
                    AppButton {
                        type: "filled"
                        text: qsTr("发送")
                        onClicked: root.doSubmit()
                    }
                }
            }

        }

        AppScrollBar {
            parent: card
            flickable: paramFlick
            anchors.top: paramFlick.top
            anchors.right: paramFlick.right
            anchors.bottom: paramFlick.bottom
            z: 2
        }
    }
}
