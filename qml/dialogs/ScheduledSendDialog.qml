import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 一次性定时发送，用时钟时间轴表示。
 * 单条命令：可以有一个或多个开始时间。
 * 多条命令：每条一个开始时间。
 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1186

    property bool open: false
    property string title: qsTr("定时发送")
    property string message: ""
    property bool allowMultipleTimes: false
    property var items: []
    property int clockTick: 0

    readonly property int rowH: 72
    readonly property int listNaturalH: Math.max(items.length, 1) * rowH
    readonly property int listMaxH: {
        var host = Math.max(320, root.height - Theme.space8 * 2)
        return Math.max(96, Math.min(Math.floor(host * 0.48), host - 220))
    }
    readonly property int listViewH: Math.min(listNaturalH, listMaxH)
    readonly property string purpose: items.length > 1
        ? qsTr("勾选的每条指令各设一个时刻。到点后按自己的命令顺序发送。")
        : qsTr("同一条指令可设多个时刻。到点后发送；循环或命令占用时会等到空闲。")

    signal accepted(string resultJson)
    signal rejected()

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    Timer {
        interval: 1000
        running: root.open
        repeat: true
        onTriggered: root.clockTick++
    }

    function pad2(n) {
        return (n < 10 ? "0" : "") + n
    }

    function formatDate(d) {
        return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate())
            + " " + pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds())
    }

    function datePart(d) {
        return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate())
    }

    function timePart(d) {
        return pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds())
    }

    function parseDate(text) {
        var raw = String(text || "").trim()
        if (!raw.length)
            return null
        var normalized = raw.replace("T", " ")
        var d = new Date(normalized.replace(/-/g, "/"))
        if (isNaN(d.getTime()))
            return null
        return d
    }

    function joinStamp(dateText, timeText) {
        return String(dateText || "").trim() + " " + String(timeText || "").trim()
    }

    function defaultStamp(offsetSec) {
        var d = new Date()
        d.setMilliseconds(0)
        d.setSeconds(d.getSeconds() + (offsetSec || 5))
        return d
    }

    function cloneItems(src) {
        var out = []
        var list = src || []
        for (var i = 0; i < list.length; i++) {
            var item = list[i] || {}
            var d = parseDate(item.time) || defaultStamp(5 + i)
            out.push({
                label: item.label || qsTr("快捷指令"),
                date: datePart(d),
                time: timePart(d)
            })
        }
        if (!out.length) {
            var first = defaultStamp(5)
            out.push({
                label: qsTr("快捷指令"),
                date: datePart(first),
                time: timePart(first)
            })
        }
        return out
    }

    function openWith(opts) {
        opts = opts || {}
        title = opts.title || qsTr("定时发送")
        message = opts.message || ""
        allowMultipleTimes = !!opts.allowMultipleTimes
        items = cloneItems(opts.items || [])
        clockTick = 0
        open = true
        Qt.callLater(function () {
            if (listFlick)
                listFlick.contentY = 0
            card.forceActiveFocus()
            var first = itemRepeater.itemAt(0)
            if (first && first.focusTime)
                first.focusTime()
        })
    }

    function currentStamps() {
        var stamps = []
        for (var i = 0; i < itemRepeater.count; i++) {
            var row = itemRepeater.itemAt(i)
            if (row)
                stamps.push(joinStamp(row.dateText, row.timeText))
            else if (items[i])
                stamps.push(joinStamp(items[i].date, items[i].time))
        }
        if (!stamps.length) {
            for (var j = 0; j < items.length; j++)
                stamps.push(joinStamp(items[j].date, items[j].time))
        }
        return stamps
    }

    function snapshotItems() {
        var snapshot = []
        var stamps = currentStamps()
        for (var i = 0; i < items.length; i++) {
            var d = parseDate(stamps[i])
            snapshot.push({
                label: (items[i] && items[i].label) || qsTr("快捷指令"),
                date: d ? datePart(d) : ((items[i] && items[i].date) || ""),
                time: d ? timePart(d) : ((items[i] && items[i].time) || "")
            })
        }
        return snapshot
    }

    function addTime(offsetSec) {
        var snapshot = snapshotItems()
        var last = snapshot.length ? parseDate(joinStamp(snapshot[snapshot.length - 1].date, snapshot[snapshot.length - 1].time)) : null
        var stamp = last ? new Date(last.getTime() + (offsetSec || 30) * 1000) : defaultStamp(offsetSec || 30)
        snapshot.push({
            label: qsTr("发送时间 %1").arg(snapshot.length + 1),
            date: datePart(stamp),
            time: timePart(stamp)
        })
        items = snapshot
    }

    function nudgeTime(index, offsetSec) {
        var snapshot = snapshotItems()
        if (index < 0 || index >= snapshot.length)
            return
        var current = parseDate(joinStamp(snapshot[index].date, snapshot[index].time)) || defaultStamp(5)
        var next = new Date(current.getTime() + offsetSec * 1000)
        snapshot[index].date = datePart(next)
        snapshot[index].time = timePart(next)
        items = snapshot
    }

    function removeTime(index) {
        if (items.length <= 1)
            return
        var snapshot = snapshotItems()
        snapshot.splice(index, 1)
        items = snapshot
    }

    function formatRelative(d) {
        var _ = clockTick
        if (!d)
            return qsTr("时间无效")
        var sec = Math.round((d.getTime() - Date.now()) / 1000)
        if (sec < -4)
            return qsTr("已过期")
        if (sec <= 0)
            return qsTr("即将发送")
        if (sec < 60)
            return qsTr("%1 秒后").arg(sec)
        if (sec < 3600)
            return qsTr("%1 分后").arg(Math.max(1, Math.round(sec / 60)))
        var hours = sec / 3600
        if (hours < 24)
            return qsTr("%1 小时后").arg(hours < 10 ? hours.toFixed(1).replace(/\.0$/, "") : Math.round(hours))
        return qsTr("%1 天后").arg(Math.max(1, Math.round(hours / 24)))
    }

    readonly property string schedulePreview: {
        var _ = clockTick
        var stamps = currentStamps()
        var earliest = null
        var valid = 0
        for (var i = 0; i < stamps.length; i++) {
            var d = parseDate(stamps[i])
            if (!d)
                continue
            valid++
            if (!earliest || d.getTime() < earliest.getTime())
                earliest = d
        }
        if (!valid)
            return qsTr("填写有效时间后可预览最早发送点")
        return qsTr("最早 %1 · %2 · %3 个时刻")
            .arg(timePart(earliest))
            .arg(formatRelative(earliest))
            .arg(stamps.length)
    }

    function closeAccept() {
        var times = []
        var stamps = currentStamps()
        var invalid = false
        for (var i = 0; i < stamps.length; i++) {
            var d = parseDate(stamps[i])
            var row = itemRepeater.itemAt(i)
            if (row)
                row.markError(!d)
            if (!d) {
                invalid = true
                continue
            }
            times.push(formatDate(d))
        }
        if (invalid || !times.length)
            return
        open = false
        accepted(JSON.stringify({ times: times }))
    }

    function closeReject() {
        open = false
        rejected()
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
        width: Math.min(Math.max(500, parent.width - Theme.space8), 640)
        height: Math.min(parent.height - Theme.space8,
                         Math.max(280, bodyCol.implicitHeight + Theme.space5 * 2))
        anchors.centerIn: parent
        radius: Theme.shapeMd + 2
        color: Theme.surfaceContainerLowest
        scale: root.open ? 1 : 0.96
        opacity: root.open ? 1 : 0
        border.width: 0
        clip: true
        focus: root.open

        Behavior on scale {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
        }

        Keys.onEscapePressed: root.closeReject()

        Column {
            id: bodyCol
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.space5
            width: parent.width - Theme.space5 * 2
            spacing: Theme.space4

            RowLayout {
                width: parent.width
                spacing: Theme.space3

                Column {
                    Layout.fillWidth: true
                    spacing: 4
                    Text {
                        width: parent.width
                        text: root.title
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontHeadline
                        font.weight: Font.Bold
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: root.purpose
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontCaption
                        wrapMode: Text.WordWrap
                        lineHeight: 1.3
                    }
                }
                AppBadge {
                    text: qsTr("%1 个时刻").arg(root.items.length)
                    tone: "primary"
                    variant: "subtle"
                    Layout.alignment: Qt.AlignTop
                }
                AppButton {
                    type: "text"
                    size: "sm"
                    icon: "close"
                    iconOnly: true
                    Layout.alignment: Qt.AlignTop
                    onClicked: root.closeReject()
                }
            }

            Column {
                width: parent.width
                spacing: Theme.space2

                RowLayout {
                    width: parent.width
                    spacing: Theme.space2
                    Text {
                        text: qsTr("发送时刻")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontCaption
                        font.weight: Font.DemiBold
                        Layout.fillWidth: true
                    }
                    AppChip {
                        visible: root.allowMultipleTimes
                        type: "assist"
                        text: qsTr("+30 秒")
                        onClicked: root.addTime(30)
                    }
                    AppChip {
                        visible: root.allowMultipleTimes
                        type: "assist"
                        text: qsTr("+1 分")
                        onClicked: root.addTime(60)
                    }
                    AppChip {
                        visible: root.allowMultipleTimes
                        type: "assist"
                        text: qsTr("+5 分")
                        onClicked: root.addTime(300)
                    }
                }

                Item {
                    width: parent.width
                    height: root.listViewH
                    clip: true

                    Flickable {
                        id: listFlick
                        anchors.fill: parent
                        contentWidth: Math.max(1, width)
                        contentHeight: listCol.implicitHeight
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        flickableDirection: Flickable.VerticalFlick
                        WheelHandler {
                            onWheel: function (event) {
                                root.scrollFlickByWheel(listFlick, event)
                            }
                        }

                        Column {
                            id: listCol
                            width: listFlick.width
                            spacing: 0

                            Repeater {
                                id: itemRepeater
                                model: root.items
                                delegate: Item {
                                    id: timeRow
                                    required property var modelData
                                    required property int index
                                    property alias dateText: dateField.text
                                    property alias timeText: timeField.text
                                    width: listCol.width
                                    height: root.rowH

                                    function focusTime() {
                                        timeField.forceActiveFocus()
                                        timeField.selectAll()
                                    }

                                    function markError(on) {
                                        dateField.error = !!on
                                        timeField.error = !!on
                                    }

                                    Rectangle {
                                        anchors.fill: parent
                                        anchors.leftMargin: -Theme.space1
                                        anchors.rightMargin: -Theme.space1
                                        radius: Theme.shapeSm
                                        color: timeHover.hovered ? Theme.itemHover : "transparent"
                                    }

                                    Rectangle {
                                        visible: timeRow.index < itemRepeater.count - 1
                                        width: 1
                                        x: 11
                                        y: 34
                                        height: parent.height - 26
                                        color: Theme.outlineVariant
                                        opacity: 0.7
                                    }

                                    RowLayout {
                                        anchors.fill: parent
                                        spacing: Theme.space3

                                        Rectangle {
                                            Layout.preferredWidth: 22
                                            Layout.preferredHeight: 22
                                            Layout.alignment: Qt.AlignTop
                                            Layout.topMargin: 12
                                            radius: 11
                                            color: Theme.secondaryContainer
                                            Text {
                                                anchors.centerIn: parent
                                                text: String(timeRow.index + 1)
                                                color: Theme.onSecondaryContainerColor
                                                font.pixelSize: Theme.fontCaption
                                                font.weight: Font.DemiBold
                                            }
                                        }

                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            Layout.alignment: Qt.AlignVCenter
                                            spacing: 6
                                            RowLayout {
                                                Layout.fillWidth: true
                                                spacing: Theme.space2
                                                Text {
                                                    Layout.fillWidth: true
                                                    text: timeRow.modelData.label || qsTr("快捷指令")
                                                    color: Theme.onSurfaceColor
                                                    font.pixelSize: Theme.fontBody
                                                    font.weight: Font.Medium
                                                    elide: Text.ElideRight
                                                }
                                                Text {
                                                    text: {
                                                        var d = root.parseDate(root.joinStamp(dateField.text, timeField.text))
                                                        return root.formatRelative(d)
                                                    }
                                                    color: {
                                                        var d = root.parseDate(root.joinStamp(dateField.text, timeField.text))
                                                        if (!d)
                                                            return Theme.danger
                                                        return Theme.onSurfaceVariantColor
                                                    }
                                                    font.pixelSize: Theme.fontCaption
                                                }
                                            }
                                            RowLayout {
                                                Layout.fillWidth: true
                                                spacing: Theme.space2
                                                AppTextField {
                                                    id: dateField
                                                    compact: true
                                                    showClear: false
                                                    fontFamily: "Consolas"
                                                    text: timeRow.modelData.date || ""
                                                    placeholder: "YYYY-MM-DD"
                                                    implicitWidth: 124
                                                    Layout.preferredWidth: 124
                                                    error: !root.parseDate(root.joinStamp(text, timeField.text))
                                                    onAccepted: timeField.forceActiveFocus()
                                                    onTextChanged: root.clockTick++
                                                }
                                                AppTextField {
                                                    id: timeField
                                                    compact: true
                                                    showClear: false
                                                    fontFamily: "Consolas"
                                                    text: timeRow.modelData.time || ""
                                                    placeholder: "HH:mm:ss"
                                                    implicitWidth: 96
                                                    Layout.preferredWidth: 96
                                                    error: !root.parseDate(root.joinStamp(dateField.text, text))
                                                    onAccepted: root.closeAccept()
                                                    onTextChanged: root.clockTick++
                                                }
                                                AppButton {
                                                    type: "text"
                                                    size: "sm"
                                                    text: "+30s"
                                                    onClicked: root.nudgeTime(timeRow.index, 30)
                                                }
                                                AppButton {
                                                    type: "text"
                                                    size: "sm"
                                                    text: "+1m"
                                                    onClicked: root.nudgeTime(timeRow.index, 60)
                                                }
                                                Item { Layout.fillWidth: true }
                                                AppButton {
                                                    visible: root.allowMultipleTimes && root.items.length > 1
                                                    type: "text"
                                                    size: "sm"
                                                    icon: "trash"
                                                    iconOnly: true
                                                    onClicked: root.removeTime(timeRow.index)
                                                }
                                            }
                                        }
                                    }

                                    HoverHandler { id: timeHover }
                                }
                            }
                        }
                    }

                    AppScrollBar {
                        flickable: listFlick
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: 1
                color: Theme.outlineVariant
                opacity: 0.55
            }

            RowLayout {
                width: parent.width
                spacing: Theme.space2
                Text {
                    Layout.fillWidth: true
                    text: root.schedulePreview
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    elide: Text.ElideRight
                }
                AppButton {
                    type: "outlined"
                    text: qsTr("取消")
                    onClicked: root.closeReject()
                }
                AppButton {
                    type: "filled"
                    icon: "clock"
                    text: qsTr("设置定时")
                    onClicked: root.closeAccept()
                }
            }
        }
    }
}
