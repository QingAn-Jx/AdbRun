import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 多选清单，例如自动化分组选择。
 * options: [{ id, label, checked? }]
 *
 * 尺寸规则（内容优先，沿用旧版选择弹窗）：
 *   - 列表较短时卡片贴合内容
 *   - 分组很多时列表滚动
 *   - 标题 / 全选 / 底栏始终完整可见，不被裁切
 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1130

    property bool open: false
    property string token: ""
    property string title: qsTr("请选择")
    property string message: ""
    property string confirmText: qsTr("确定")
    property string cancelText: qsTr("取消")
    property var options: []
    property var checkedMap: ({})

    readonly property int optionCount: options ? options.length : 0
    readonly property int rowH: 40
    readonly property int listPad: 8
    /** 当前选项的自然列表高度（此时还不滚动）。 */
    readonly property int listNaturalH: Math.max(optionCount, 1) * rowH + listPad * 2
    /** 开始滚动前的列表视口上限，小窗口要给外壳留位。 */
    readonly property int listMaxH: {
        var host = Math.max(320, root.height - Theme.space8 * 2)
        // 给标题 / 说明 / 按钮 / 边距预留约 220px
        return Math.max(120, Math.min(Math.floor(host * 0.42), host - 220))
    }
    readonly property int listViewH: Math.min(listNaturalH, listMaxH)

    signal accepted(string token, string selectedJson)
    signal rejected(string token)

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function openWith(opts) {
        opts = opts || {}
        token = opts.token || ""
        title = opts.title || qsTr("请选择")
        message = opts.message || ""
        confirmText = opts.confirmText || qsTr("确定")
        cancelText = opts.cancelText || qsTr("取消")
        options = opts.options || []
        var m = {}
        for (var i = 0; i < options.length; i++) {
            var o = options[i]
            var id = o.id !== undefined ? ("" + o.id) : ("" + i)
            m[id] = o.checked !== undefined ? !!o.checked : true
        }
        checkedMap = m
        open = true
        // 重新打开时把滚动位置归零
        Qt.callLater(function () {
            if (listFlick)
                listFlick.contentY = 0
        })
    }

    function setChecked(id, on) {
        var m = Object.assign({}, checkedMap)
        m[id] = !!on
        checkedMap = m
    }

    function doAccept() {
        var selected = []
        for (var i = 0; i < options.length; i++) {
            var o = options[i]
            var id = o.id !== undefined ? ("" + o.id) : ("" + i)
            if (checkedMap[id])
                selected.push(id)
        }
        var tok = token
        open = false
        accepted(tok, JSON.stringify(selected))
    }

    function doReject() {
        var tok = token
        open = false
        rejected(tok)
    }

    function selectAll(on) {
        var m = {}
        for (var i = 0; i < options.length; i++) {
            var o = options[i]
            var id = o.id !== undefined ? ("" + o.id) : ("" + i)
            m[id] = !!on
        }
        checkedMap = m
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
        // 宽度：选择器要舒服，也不得比宿主窗口更宽
        width: Math.min(Math.max(360, Math.min(440, root.width - Theme.space8 * 2)),
                        Math.max(300, root.width - Theme.space8 * 2))
        // 高度：由内容决定，不再强制留一块 280 以上的空白
        height: Math.min(
                    Math.max(200, root.height - Theme.space8 * 2),
                    bodyCol.implicitHeight + Theme.space5 * 2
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

        // 用 Column（不用 ColumnLayout 撑满），让高度跟随内容
        Column {
            id: bodyCol
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.space5
            spacing: Theme.space3
            width: parent.width - Theme.space5 * 2

            // ── 标题行 ──────────────────────────────────────────
            Item {
                width: parent.width
                height: Math.max(32, titleText.implicitHeight)

                Text {
                    id: titleText
                    anchors.left: parent.left
                    anchors.right: closeBtn.left
                    anchors.rightMargin: Theme.space2
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.title
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontHeadline
                    font.weight: Font.Bold
                    elide: Text.ElideRight
                }
                AppButton {
                    id: closeBtn
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    type: "text"
                    size: "sm"
                    icon: "close"
                    iconOnly: true
                    onClicked: root.doReject()
                }
            }

            // ── 说明 ─────────────────────────────────────────
            Text {
                width: parent.width
                visible: root.message.length > 0
                wrapMode: Text.WordWrap
                text: root.message
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontCaption
                lineHeight: 1.35
            }

            // ── 全选 / 清空 ───────────────────────────────────────
            Row {
                id: selectAllRow
                width: parent.width
                spacing: Theme.space2
                height: Theme.controlHeightSm

                AppButton {
                    type: "text"
                    size: "sm"
                    text: qsTr("全选")
                    height: parent.height
                    onClicked: root.selectAll(true)
                }
                AppButton {
                    type: "text"
                    size: "sm"
                    text: qsTr("清空")
                    height: parent.height
                    onClicked: root.selectAll(false)
                }
            }

            // ── 分组清单（视口高度固定，内部滚动）──
            Rectangle {
                id: listFrame
                width: parent.width
                height: root.listViewH
                radius: Theme.shapeSm
                color: Theme.isDark ? Theme.surfaceContainerHigh : Qt.rgba(0, 0, 0, 0.03)
                border.width: 0
                clip: true

                Flickable {
                    id: listFlick
                    objectName: "multiSelectFlick"
                    anchors.fill: parent
                    anchors.margins: root.listPad
                    anchors.rightMargin: Theme.scrollGutter
                    contentWidth: Math.max(1, width)
                    contentHeight: listCol.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    flickableDirection: Flickable.VerticalFlick
                    interactive: contentHeight > height + 1

                    WheelHandler {
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        onWheel: function (event) { root.scrollFlickByWheel(listFlick, event) }
                    }

                    Column {
                        id: listCol
                        width: listFlick.contentWidth
                        spacing: 0

                        Repeater {
                            model: root.options
                            delegate: Item {
                                id: rowRoot
                                required property var modelData
                                required property int index
                                readonly property string optId: modelData.id !== undefined
                                                                ? ("" + modelData.id) : ("" + index)
                                readonly property string optLabel: modelData.label || optId
                                width: listCol.width
                                height: root.rowH

                                Rectangle {
                                    anchors.fill: parent
                                    radius: Theme.shapeXs
                                    color: rowMa.containsMouse ? Theme.itemHover : "transparent"
                                }

                                // 复选框和文字当作一个控件（AppCheckBox 的 text）
                                AppCheckBox {
                                    id: check
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    anchors.leftMargin: 6
                                    anchors.rightMargin: 6
                                    text: rowRoot.optLabel
                                    controlled: true
                                    checked: !!root.checkedMap[rowRoot.optId]
                                    onToggled: function (v) {
                                        root.setChecked(rowRoot.optId, v)
                                    }
                                }

                                // 整行都能点（复选框自己也仍接收点击）
                                MouseArea {
                                    id: rowMa
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    z: -1
                                    onClicked: root.setChecked(rowRoot.optId,
                                                               !root.checkedMap[rowRoot.optId])
                                }
                            }
                        }

                        Item {
                            width: listCol.width
                            height: root.rowH
                            visible: root.optionCount === 0
                            Text {
                                anchors.centerIn: parent
                                text: qsTr("暂无可选分组")
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                            }
                        }
                    }
                }

                AppScrollBar {
                    flickable: listFlick
                    vertical: true
                    endInset: 4
                    z: 2
                }
            }

            // ── 底栏 ─────────────────────────────────────────
            Item {
                width: parent.width
                height: Theme.controlHeightMd

                Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Theme.space2

                    AppButton {
                        type: "outlined"
                        size: "md"
                        text: root.cancelText
                        onClicked: root.doReject()
                    }
                    AppButton {
                        type: "filled"
                        size: "md"
                        text: root.confirmText
                        onClicked: root.doAccept()
                    }
                }
            }
        }
    }
}
