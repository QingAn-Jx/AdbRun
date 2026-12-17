import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 新建 / 编辑快捷指令：分组 · 名称 · 说明 · 命令 · 间隔。
 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1050

    property bool open: false
    property string token: ""
    property bool isEdit: false
    property string editId: ""

    // 表单字段：f* 是当前编辑值，只在点保存时整体发给后端。
    property string fGroup: "默认分组"
    property string fName: ""
    property string fDescription: ""
    property string fCommand: ""
    property int fIntervalMs: 0
    // 分组候选，以及“命令每一行对应一条说明”的分步数据。
    property var groupOptions: []
    property var stepDescriptions: []
    property string descriptionCommand: ""
    property var descriptionLines: []
    property bool descriptionsExpanded: false

    function collectDescriptions() {
        // 取步骤说明：展开状态下从行控件回收，否则直接用缓存的分步数组。
        if (!descriptionsExpanded)
            return stepDescriptions.slice()
        var result = []
        for (var i = 0; i < descriptionRepeater.count; i++)
            result.push(descriptionRepeater.itemAt(i).text)
        return result
    }

    function syncDescriptions() {
        // 命令改了以后按新行数重映射说明；remapStepDescriptions 会尽量保留能对上的旧说明。
        var values = collectDescriptions()
        stepDescriptions = App.remapStepDescriptions(descriptionCommand, values, fCommand)
        descriptionCommand = fCommand
        descriptionLines = fCommand.split("\n").filter(function (line) { return line.trim().length > 0 })
    }

    function commandEdited(text) {
        // 手动改命令：先把当前说明收好（后面还要按行数对齐），再收起分步编辑。
        stepDescriptions = collectDescriptions()
        descriptionsExpanded = false
        fCommand = text
    }

    // accepted 带 token + JSON 表单数据；rejected 只回 token，方便调用方对上是哪次弹窗。
    signal accepted(string token, string dataJson)
    signal rejected(string token)

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
    }

    function buildGroupModel(current) {
        // 分组下拉模型：默认分组固定在前面，去空去重；当前值不在候选里就补进去（编辑老数据用）。
        var opts = groupOptions && groupOptions.slice
                   ? groupOptions.slice()
                   : (groupOptions || [])
        var defaults = ["默认分组", "未分组"]
        for (var d = 0; d < defaults.length; d++) {
            if (opts.indexOf(defaults[d]) < 0)
                opts = [defaults[d]].concat(opts)
        }
        if (current && ("" + current).length && opts.indexOf(current) < 0)
            opts = opts.concat([current])
        var seen = {}
        var out = []
        for (var i = 0; i < opts.length; i++) {
            var g = ("" + opts[i]).trim()
            if (!g || seen[g])
                continue
            seen[g] = true
            out.push(g)
        }
        return out.length ? out : ["默认分组"]
    }

    function syncGroupCombo(groupName) {
        // 把分组名写进可编辑下拉：有 setEditText 就按文本回填（允许新分组），否则退回选索引。
        var g = (groupName && groupName.length) ? groupName : "默认分组"
        fGroup = g
        groupCombo.model = buildGroupModel(g)
        if (groupCombo.setEditText)
            groupCombo.setEditText(g, false)
        else {
            var idx = groupCombo.model.indexOf(g)
            groupCombo.currentIndex = idx >= 0 ? idx : 0
        }
    }

    function openWith(opts) {
        // 打开：isEdit 决定标题 / 按钮文案，编辑态回填原值；新建态给空表单。
        opts = opts || {}
        token = opts.token || ""
        isEdit = !!opts.isEdit
        editId = opts.id || ""
        groupOptions = opts.groups || []
        fName = opts.label || ""
        fDescription = opts.description || ""
        fCommand = opts.command || ""
        descriptionsExpanded = false
        stepDescriptions = opts.stepDescriptions || []
        descriptionCommand = fCommand
        descriptionLines = fCommand.split("\n").filter(function (line) { return line.trim().length > 0 })
        fIntervalMs = parseInt(opts.intervalMs || 0, 10) || 0
        intervalField.text = fIntervalMs > 0 ? ("" + fIntervalMs) : ""
        open = true
        Qt.callLater(function () {
            syncGroupCombo(opts.group || "默认分组")
            cmdInput.text = root.fCommand
            nameInput.forceActiveFocus()
        })
    }

    function doSave(configureLoop) {
        // 保存：先把控件里的值收进 f* 字段 → 名称和命令必填校验 → 打包 JSON emit。
        // configureLoop 为 true 表示按钮是“保存并设置循环”，多带一个标志位上后端。
        if (groupCombo.popupOpen)
            groupCombo.closePopup()
        if (groupCombo.editable)
            fGroup = (groupCombo.editText || "").trim() || "默认分组"
        else
            fGroup = (groupCombo.displayText || "").trim() || "默认分组"
        fName = (nameInput.text || "").trim()
        fDescription = (descInput.text || "").trim()
        fCommand = (cmdInput.text || "").replace(/\r\n/g, "\n")
        var iv = parseInt((intervalField.text || "0").trim(), 10)
        fIntervalMs = isNaN(iv) || iv < 0 ? 0 : iv

        if (!fName.length || !fCommand.trim().length) {
            nameInput.error = !fName.length
            cmdInput.error = !fCommand.trim().length
            return
        }
        nameInput.error = false
        cmdInput.error = false

        var payload = {
            "id": isEdit ? editId : "",
            "group": fGroup,
            "label": fName,
            "description": fDescription,
            "command": fCommand,
            "interval_ms": fIntervalMs,
            "configure_loop": configureLoop === true
        }
        payload.step_descriptions = collectDescriptions()
        payload.description_command = descriptionCommand
        var tok = token
        open = false
        accepted(tok, JSON.stringify(payload))
    }

    function doReject() {
        // 取消：不改任何数据，只把 token 带回去。
        var tok = token
        open = false
        rejected(tok)
    }

    function scrollFlickByWheel(flick, event) {
        // 滚轮手动转发：表单里都是输入控件，默认滚轮到不了外层 Flickable。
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

    onOpenChanged: {
        if (!open && groupCombo.popupOpen)
            groupCombo.closePopup()
    }

    // 背景遮罩：吃掉点击和滚轮，避免穿透到下面的指令列表。
    MouseArea {
        anchors.fill: parent
        enabled: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        onClicked: { /* 吞掉点击 */ }
        onWheel: function (wheel) { wheel.accepted = true }
    }

    // 半透明底板。
    Rectangle {
        anchors.fill: parent
        color: Theme.scrim
        opacity: root.open ? 1 : 0
    }

    SoftShadow {
        source: card
        level: Theme.elevRaised
        compact: false
    }

    // 主卡片：标题 · 表单区（滚动）· 底部按钮；高度按内容撑，最多到窗口高度。
    Rectangle {
        id: card
        width: Math.min(Math.max(360, parent.width - Theme.space8), 580)
        height: Math.min(
                    Math.max(360, parent.height - Theme.space8),
                    formCol.implicitHeight + footer.implicitHeight + Theme.space3 + Theme.space5 * 2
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
            id: formFlick
            objectName: "quickCommandEditFlick"
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: footer.top
            anchors.topMargin: Theme.space5
            anchors.leftMargin: Theme.space5
            anchors.rightMargin: Theme.space5
            anchors.bottomMargin: Theme.space3
            contentWidth: Math.max(1, width - Theme.scrollGutter)
            contentHeight: formCol.implicitHeight + 4
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            flickableDirection: Flickable.VerticalFlick

            WheelHandler {
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onWheel: function (event) { root.scrollFlickByWheel(formFlick, event) }
            }

            ColumnLayout {
                id: formCol
                width: formFlick.contentWidth
                spacing: Theme.space3

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.space2
                    Text {
                        text: root.isEdit ? qsTr("编辑快捷指令") : qsTr("新增快捷指令")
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
                    text: qsTr("支持参数占位：{{name}}、{{name|提示|默认值}}；路径取文件名：{{path#basename}}")
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                }

                AppComboBox {
                    id: groupCombo
                    Layout.fillWidth: true
                    label: qsTr("分组")
                    editable: true
                    placeholder: qsTr("分组名，可输入或点右侧选择")
                    helperText: qsTr("可手输新分组，或从列表选择已有")
                    model: ["默认分组"]
                    onEditTextEdited: root.fGroup = editText
                    onSelectionChanged: root.fGroup = editText || displayText
                }

                AppTextField {
                    id: nameInput
                    Layout.fillWidth: true
                    label: qsTr("名称")
                    placeholder: qsTr("请输入指令名称")
                    text: root.fName
                    onTextChanged: root.fName = text
                    onAccepted: descInput.forceActiveFocus()
                }

                AppTextField {
                    id: descInput
                    Layout.fillWidth: true
                    label: qsTr("描述")
                    placeholder: qsTr("可选说明")
                    text: root.fDescription
                    onTextChanged: root.fDescription = text
                    onAccepted: cmdInput.forceActiveFocus()
                }

                AppTextArea {
                    id: cmdInput
                    Layout.fillWidth: true
                    minLines: 6
                    label: qsTr("命令")
                    placeholder: qsTr("一行一条，例如：\nadb devices\nadb -i {{adb_ip}} shell ls\nadb -s {{device_serial}} shell getprop")
                    fontFamily: "Consolas"
                    helperText: qsTr("多行命令按行发送：上一行回到提示符后，再按下方间隔继续")
                    onTextEdited: root.commandEdited(text)
                }

                AppButton {
                    objectName: "editStepDescriptionsButton"
                    type: "text"
                    size: "sm"
                    text: root.descriptionsExpanded ? qsTr("收起步骤描述") : qsTr("编辑步骤描述")
                    icon: root.descriptionsExpanded ? "chevron-up" : "chevron-down"
                    contentColor: Theme.onSurfaceColor
                    onClicked: {
                        root.syncDescriptions()
                        root.descriptionsExpanded = !root.descriptionsExpanded
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    visible: root.descriptionsExpanded
                    spacing: Theme.space2
                    Repeater {
                        id: descriptionRepeater
                        model: root.descriptionsExpanded ? root.descriptionLines : []
                        AppTextField {
                            required property int index
                            required property var modelData
                            objectName: "editStepDescription_" + index
                            Layout.fillWidth: true
                            compact: true
                            showClear: false
                            label: qsTr("第 %1 步 · %2").arg(index + 1).arg(String(modelData).trim())
                            placeholder: qsTr("步骤描述，可留空")
                            text: String(root.stepDescriptions[index] || "").trim() || root.fName
                        }
                    }
                }

                AppTextField {
                    id: intervalField
                    Layout.fillWidth: true
                    label: qsTr("行间间隔 (ms)")
                    placeholder: qsTr("0 = 提示符就绪后立即下一行")
                    text: root.fIntervalMs > 0 ? ("" + root.fIntervalMs) : ""
                }

            }

        }

        RowLayout {
            id: footer
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: Theme.space5
            spacing: Theme.space2
            Item { Layout.fillWidth: true }
            AppButton {
                type: "outlined"
                text: qsTr("取消")
                onClicked: root.doReject()
            }
            AppButton {
                objectName: "saveAndConfigureLoopButton"
                type: "outlined"
                text: qsTr("保存并设置循环")
                enabled: root.fName.trim().length > 0 && root.fCommand.trim().length > 0
                onClicked: root.doSave(true)
            }
            AppButton {
                type: "filled"
                text: qsTr("保存")
                enabled: root.fName.trim().length > 0
                onClicked: root.doSave(false)
            }
        }

        AppScrollBar {
            parent: card
            flickable: formFlick
            anchors.top: formFlick.top
            anchors.right: formFlick.right
            anchors.bottom: formFlick.bottom
            z: 2
        }
    }
}
