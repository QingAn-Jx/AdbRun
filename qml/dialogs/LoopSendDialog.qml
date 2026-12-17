import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 每条命令的循环节奏。
 * 发送前把命令步骤和循环节奏一起改好。
 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1185

    property bool open: false
    property string title: qsTr("循环发送")
    property string message: ""
    property int loopCount: 100
    property string endMarker: ""
    property var entries: []
    property var sources: []
    property var deletedEntries: []
    property int nextEntryId: 0
    // 拖动排序用的临时状态：起点/落点索引、指针 Y、被拖的命令文本。
    property int dragFrom: -1
    property int dragTo: -1
    property real dragPointerY: 0
    property real dragStartY: 0
    property bool draggingStep: false
    property string dragCommand: ""

    // 列表高度：按步骤数算自然高度，但最多占卡片一半左右，剩下的留给轮次和底部按钮。
    readonly property int rowH: 100
    readonly property int listNaturalH: Math.max(entries.length, 1) * rowH
    readonly property int listMaxH: {
        var host = Math.max(320, root.height - Theme.space8 * 2)
        return Math.max(112, Math.min(Math.floor(host * 0.52), host - 248))
    }
    readonly property int listViewH: Math.min(listNaturalH, Math.max(rowH, listMaxH - addToolbar.implicitHeight - Theme.space2))
    readonly property string purpose: entries.length > 1
        ? qsTr("拖动左侧手柄调整顺序，也可用上下箭头微调。保存后同步到快捷指令的命令内容。轮次默认 100；填 0 一直循环。")
        : qsTr("这条命令回到提示符后再等，再发下一轮。次数表示每轮连续发几次。间隔 0 立刻继续；轮次默认 100，填 0 一直循环。")

    // accepted 的 JSON：{loopCount, endMarker, entries}；entries 每项带 command / description / intervalMs / repeatCount。
    signal accepted(string resultJson)
    signal rejected()

    // 下拉里显示的来源名，找不到就退回“指令”。
    function sourceLabel(sourceId) {
        for (var i = 0; i < sources.length; i++) {
            if (sources[i].id === sourceId)
                return sources[i].label
        }
        return qsTr("指令")
    }

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function cloneEntries(src) {
        // 复制一份 entries 并规整字段：repeatCount 夹在 1..99，intervalMs 不小于 0。
        var out = []
        var list = src || []
        for (var i = 0; i < list.length; i++) {
            var item = list[i] || {}
            var repeat = Math.floor(Number(item.repeatCount !== undefined ? item.repeatCount : 1) || 1)
            if (!isFinite(repeat) || repeat < 1)
                repeat = 1
            if (repeat > 99)
                repeat = 99
            out.push({
                id: item.id !== undefined ? ("" + item.id) : ("row-" + i),
                label: item.label || qsTr("指令"),
                sourceId: item.sourceId || "",
                isNew: !!item.isNew,
                command: item.command || "",
                description: item.description || "",
                intervalMs: Math.max(0, Math.floor(Number(item.intervalMs !== undefined ? item.intervalMs : 0) || 0)),
                repeatCount: repeat
            })
        }
        return out
    }

    function openWith(opts) {
        // 打开对话框：把外部传进来的步骤、轮次、结束标记灌进控件，并清掉上次的拖动/删除状态。
        opts = opts || {}
        title = opts.title || qsTr("循环发送")
        message = opts.message || ""
        var incomingCount = opts.loopCount !== undefined ? Number(opts.loopCount) : 100
        if (!isFinite(incomingCount) || incomingCount < 0)
            incomingCount = 100
        countField.text = String(Math.floor(incomingCount))
        markerField.text = String(opts.endMarker !== undefined ? opts.endMarker : "")
        countField.error = false
        deletedEntries = []
        cancelStepDrag()
        nextEntryId = 0
        sources = opts.sources || []
        sourceCombo.model = sources.map(function (source) { return {label: source.label, value: source.id} })
        sourceCombo.currentIndex = sources.length ? 0 : -1
        var incoming = opts.entries || []
        if (!incoming.length) {
            incoming = [{
                id: "single",
                label: opts.title || qsTr("指令"),
                command: "",
                intervalMs: opts.intervalMs !== undefined ? opts.intervalMs : 0,
                repeatCount: 1
            }]
        }
        entries = cloneEntries(incoming)
        open = true
        Qt.callLater(function () {
            if (listFlick)
                listFlick.contentY = 0
            root.syncRowFields()
            card.forceActiveFocus()
            var first = entryRepeater.itemAt(0)
            if (first && first.focusInterval)
                first.focusInterval()
        })
    }

    function parsedInt(text, fallback) {
        // 数字输入解析：去掉千分位逗号；空就退回默认值，非法返回 NaN 由调用方兜底。
        var raw = String(text || "").trim().replace(",", "")
        if (!raw.length)
            return fallback
        var n = Number(raw)
        if (!isFinite(n))
            return NaN
        return Math.max(0, Math.floor(n))
    }

    function harvestRows() {
        // 从行控件回收当前编辑值，提交前保证内存 entries 和界面一致。
        var out = []
        for (var i = 0; i < entries.length; i++) {
            var item = entries[i] || {}
            var row = entryRepeater.itemAt(i)
            var interval = parsedInt(row ? row.intervalText : item.intervalMs, 0)
            var repeat = parsedInt(row ? row.repeatText : item.repeatCount, 1)
            if (!isFinite(interval))
                interval = 0
            if (!isFinite(repeat) || repeat < 1)
                repeat = 1
            if (repeat > 99)
                repeat = 99
            out.push({
                id: item.id || ("row-" + i),
                label: item.label || "",
                sourceId: item.sourceId || "",
                isNew: !!item.isNew,
                command: row ? row.commandText : (item.command || ""),
                description: row ? row.descriptionText : (item.description || ""),
                intervalMs: interval,
                repeatCount: repeat
            })
        }
        return out
    }

    function syncRowFields() {
        // 反向同步：把 entries 里的值写回行控件（撤销删除、外部改数据后要回填）。
        for (var i = 0; i < entryRepeater.count; i++) {
            var row = entryRepeater.itemAt(i)
            if (!row || !entries[i])
                continue
            row.intervalText = String(entries[i].intervalMs)
            row.repeatText = String(entries[i].repeatCount || 1)
            row.commandText = String(entries[i].command || "")
            row.descriptionText = String(entries[i].description || "")
        }
        previewTick++
    }

    function moveEntry(from, delta) {
        // 按相对位移搬一步：先回收当前值，再 splice 重排，最后回填控件。
        var to = from + delta
        if (from < 0 || from >= entries.length || to < 0 || to >= entries.length || from === to)
            return
        var list = harvestRows()
        var item = list[from]
        list.splice(from, 1)
        list.splice(to, 0, item)
        entries = list
        Qt.callLater(root.syncRowFields)
    }

    function beginStepDrag(index, pointerY) {
        // 拖动排序三件套：begin 记起点（顺带存下命令文本供拖影显示）。
        dragFrom = index
        dragTo = index
        dragStartY = pointerY
        dragPointerY = pointerY
        dragCommand = harvestRows()[index].command
    }

    function updateStepDrag(pointerY) {
        // 移动中：超过系统拖动阈值才算真的在拖，落点按指针换算成行号。
        if (dragFrom < 0)
            return
        dragPointerY = pointerY
        if (!draggingStep && Math.abs(pointerY - dragStartY) >= Qt.styleHints.startDragDistance)
            draggingStep = true
        if (draggingStep)
            dragTo = Math.max(0, Math.min(entries.length - 1, Math.floor((pointerY + listFlick.contentY) / rowH)))
    }

    function finishStepDrag() {
        // 松手：只有真的拖过才重排，并把焦点落到新位置方便接着改。
        var from = dragFrom
        var to = dragTo
        var moved = draggingStep
        cancelStepDrag()
        if (moved) {
            moveEntry(from, to - from)
            Qt.callLater(function () { root.focusCommand(to) })
        }
    }

    function cancelStepDrag() {
        // Esc、取消或拖完都走这里：清掉临时状态，不做重排。
        draggingStep = false
        dragFrom = -1
        dragTo = -1
    }

    // 拖到列表上下边缘时自动滚（每 30ms 一步），否则长列表里拖不到远处。
    Timer {
        interval: 30
        repeat: true
        running: root.draggingStep
        onTriggered: {
            var direction = root.dragPointerY < 32 ? -1 : (root.dragPointerY > listFlick.height - 32 ? 1 : 0)
            if (direction) {
                listFlick.contentY = Math.max(0, Math.min(listFlick.contentHeight - listFlick.height,
                                                       listFlick.contentY + direction * 10))
                root.updateStepDrag(root.dragPointerY)
            }
        }
    }

    function focusCommand(index) {
        // 滚到目标行再把焦点给命令框；索引越界或行还没创建就静默跳过。
        var row = entryRepeater.itemAt(index)
        if (!row)
            return
        listFlick.contentY = Math.max(0, Math.min(row.y, listFlick.contentHeight - listFlick.height))
        row.focusCommand()
    }

    function addEntry() {
        // 加一步：来源取工具栏下拉，命令留空，新增行立即获得焦点。
        var source = sources[sourceCombo.currentIndex]
        if (!source)
            return
        var list = harvestRows()
        list.push({id: "new-" + (++nextEntryId), sourceId: source.id, isNew: true,
                   label: source.label + qsTr(" · 新增步骤"), command: "", description: source.label || "", intervalMs: 0, repeatCount: 1})
        entries = list
        Qt.callLater(function () {
            root.syncRowFields()
            root.focusCommand(root.entries.length - 1)
        })
    }

    function removeEntry(index) {
        // 删一步：记下原索引和内容，交给“撤销删除”用；不弹确认。
        var list = harvestRows()
        if (index < 0 || index >= list.length)
            return
        var removed = list.splice(index, 1)[0]
        deletedEntries = deletedEntries.concat([{index: index, entry: removed}])
        entries = list
        Qt.callLater(function () {
            root.syncRowFields()
            if (root.entries.length)
                root.focusCommand(Math.min(index, root.entries.length - 1))
            else
                addStepButton.forceActiveFocus()
        })
    }

    function undoDeletion() {
        // 撤销删除：后进先出，按原索引放回；索引越界就贴到末尾。
        if (!deletedEntries.length)
            return
        var stack = deletedEntries.slice()
        var removed = stack.pop()
        var list = harvestRows()
        var index = Math.min(removed.index, list.length)
        list.splice(index, 0, removed.entry)
        deletedEntries = stack
        entries = list
        Qt.callLater(function () {
            root.syncRowFields()
            root.focusCommand(index)
        })
    }

    onOpenChanged: {
        // 关闭时顺手收掉拖动状态和来源下拉，避免下次打开带着上次的弹层。
        if (!open) {
            cancelStepDrag()
            if (sourceCombo.popupOpen)
                sourceCombo.closePopup()
        }
    }

    function applyIntervalToAll(ms) {
        // 工具栏的“全部 0 / 500 / 1s”：一次改完所有行的间隔。
        var n = Math.max(0, Math.floor(Number(ms) || 0))
        for (var i = 0; i < entryRepeater.count; i++) {
            var row = entryRepeater.itemAt(i)
            if (row)
                row.intervalText = String(n)
        }
        previewTick++
    }

    function formatWait(ms) {
        // 间隔文案：0 显示“不等待”，整秒不带小数，其余用秒或毫秒。
        var n = Math.max(0, Math.floor(Number(ms) || 0))
        if (n === 0)
            return qsTr("不等待")
        if (n % 1000 === 0)
            return qsTr("%1 秒").arg(n / 1000)
        if (n >= 1000)
            return ((n / 1000).toFixed(1).replace(/\.0$/, "")) + qsTr(" 秒")
        return n + " ms"
    }

    function currentIntervalSum() {
        // 一轮里所有步骤的等待总和（间隔 × 次数），预览用。
        var sum = 0
        var count = entryRepeater.count
        if (!count)
            return 0
        for (var i = 0; i < count; i++) {
            var row = entryRepeater.itemAt(i)
            var raw = row ? row.intervalText : ((entries[i] && entries[i].intervalMs) || 0)
            var n = parsedInt(raw, 0)
            var repeatRaw = row ? row.repeatText : ((entries[i] && entries[i].repeatCount) || 1)
            var repeat = parsedInt(repeatRaw, 1)
            if (!isFinite(repeat) || repeat < 1)
                repeat = 1
            if (repeat > 99)
                repeat = 99
            if (isFinite(n))
                sum += n * repeat
        }
        return sum
    }

    // previewTick 由输入框和增删改操作自增，用来触发 loopPreview 重算（绑定里读一下保证依赖）。
    property int previewTick: 0
    function currentSendCount() {
        // 一轮实际发送次数：每行“次数”相加，比步骤数多时预览会单独标出来。
        var total = 0
        var count = Math.max(entries.length, entryRepeater.count)
        for (var i = 0; i < count; i++) {
            var row = entryRepeater.itemAt(i)
            var raw = row ? row.repeatText : ((entries[i] && entries[i].repeatCount) || 1)
            var n = parsedInt(raw, 1)
            if (!isFinite(n) || n < 1)
                n = 1
            if (n > 99)
                n = 99
            total += n
        }
        return total
    }

    readonly property string loopPreview: {
        // 一行预览：步数 / 发送次数 / 间隔合计 / 轮次，填了结束标志再带上它。
        var _ = previewTick
        var steps = entries.length
        var sends = currentSendCount()
        var wait = formatWait(currentIntervalSum())
        var count = parsedInt(countField.text, 100)
        var rounds = (!isFinite(count) || count === 0) ? qsTr("一直循环") : qsTr("%1 轮").arg(count)
        var marker = String(markerField.text || "").trim()
        var stepText = sends !== steps
                       ? qsTr("%1 步 / 每轮 %2 次").arg(steps).arg(sends)
                       : qsTr("%1 步").arg(steps)
        if (marker.length)
            return qsTr("%1 · 间隔合计 %2 · %3 · 遇「%4」停").arg(stepText).arg(wait).arg(rounds).arg(marker)
        return qsTr("%1 · 间隔合计 %2 · %3").arg(stepText).arg(wait).arg(rounds)
    }

    function closeAccept() {
        // 确定：校验轮次和各行的命令/间隔 → 回收行值 → emit accepted。
        // 空命令和带换行的命令都算错（多行命令在这里发出去会被拆成几次）。
        var count = parsedInt(countField.text, 100)
        countField.error = !isFinite(count)
        var rows = harvestRows()
        var invalid = countField.error
        for (var i = 0; i < entryRepeater.count; i++) {
            var row = entryRepeater.itemAt(i)
            if (!row)
                continue
            row.commandError = !String(row.commandText || "").trim().length || /[\r\n]/.test(row.commandText)
            if (row.commandError) {
                if (!invalid)
                    root.focusCommand(i)
                invalid = true
            }
            if (!isFinite(parsedInt(row.intervalText, 0)) || !isFinite(parsedInt(row.repeatText, 1)))
                invalid = true
        }
        if (invalid || !rows.length)
            return
        open = false
        accepted(JSON.stringify({
            entries: rows,
            loopCount: count,
            endMarker: String(markerField.text || "").trim()
        }))
    }

    function closeReject() {
        // 取消：直接关，不写回任何东西（下次打开还是外部传进来的原值）。
        open = false
        rejected()
    }

    function scrollFlickByWheel(flick, event) {
        // 滚轮手动转发：行里有输入框，默认滚轮会被输入控件吃掉。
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

    // 背景遮罩：吃掉点击和滚轮，避免操作穿透到下面的页面。
    MouseArea {
        anchors.fill: parent
        enabled: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        onClicked: { /* 吞掉点击 */ }
        onWheel: function (wheel) { wheel.accepted = true }
    }

    // 半透明底板，卡片浮在它上面。
    Rectangle {
        anchors.fill: parent
        color: Theme.scrim
        opacity: root.open ? 1 : 0
    }

    SoftShadow {
        source: card
        level: Theme.elevRaised
    }

    // 主卡片：标题 / 步骤列表 / 轮次与结束标志 / 底部按钮；高度按内容撑，最多到窗口高度。
    Rectangle {
        id: card
        width: Math.min(Math.max(560, parent.width - Theme.space8), 720)
        height: Math.min(parent.height - Theme.space8,
                         Math.max(300, bodyCol.implicitHeight + Theme.space5 * 2))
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

        Keys.onEscapePressed: {
            if (root.dragFrom >= 0)
                root.cancelStepDrag()
            else
                root.closeReject()
        }

        Column {
            id: bodyCol
            // 内容列：从上到下依次是标题、发送顺序工具栏、步骤列表、轮次区、底部按钮。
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
                    text: qsTr("%1 步").arg(root.entries.length)
                    tone: "primary"
                    variant: "subtle"
                    Layout.alignment: Qt.AlignTop
                }
                AppButton {
                    type: "text"
                    size: "sm"
                    icon: "close"
                    iconOnly: true
                    contentColor: Theme.onSurfaceVariantColor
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
                        text: qsTr("发送顺序")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontCaption
                        font.weight: Font.DemiBold
                    }
                    Text {
                        text: qsTr("拖动排序 · 描述、命令和间隔一起保存")
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontCaption
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                    }
                    AppChip {
                        type: "assist"
                        text: qsTr("全部 0")
                        onClicked: root.applyIntervalToAll(0)
                    }
                    AppChip {
                        type: "assist"
                        text: "500"
                        onClicked: root.applyIntervalToAll(500)
                    }
                    AppChip {
                        type: "assist"
                        text: "1s"
                        onClicked: root.applyIntervalToAll(1000)
                    }
                }

                RowLayout {
                    id: addToolbar
                    // 步骤工具栏：来源下拉（多来源才显示）、添加步骤、撤销删除。
                    width: parent.width
                    spacing: Theme.space2
                    AppComboBox {
                        id: sourceCombo
                        objectName: "loopSourceCombo"
                        visible: root.sources.length > 1
                        compact: true
                        Layout.preferredWidth: 220
                        Accessible.name: qsTr("新增步骤所属指令")
                    }
                    AppButton {
                        id: addStepButton
                        objectName: "addLoopStepButton"
                        type: "outlined"
                        size: "sm"
                        icon: "plus"
                        text: qsTr("添加步骤")
                        contentColor: Theme.onSurfaceColor
                        enabled: root.sources.length > 0
                        onClicked: root.addEntry()
                    }
                    Item { Layout.fillWidth: true }
                    AppButton {
                        objectName: "undoLoopDeleteButton"
                        type: "text"
                        size: "sm"
                        text: qsTr("撤销删除")
                        contentColor: enabled ? Theme.onSurfaceVariantColor
                                              : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.38)
                        enabled: root.deletedEntries.length > 0
                        onClicked: root.undoDeletion()
                    }
                }

                Item {
                    width: parent.width
                    height: root.listViewH
                    clip: true

                    Text {
                        anchors.centerIn: parent
                        visible: root.entries.length === 0
                        text: qsTr("还没有步骤，点击「添加步骤」或「撤销删除」")
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontBody
                    }

                    Flickable {
                        id: listFlick
                        // 步骤列表外层：拖动排序期间禁掉滚动（interactive），避免和手势打架。
                        objectName: "loopStepFlick"
                        anchors.fill: parent
                        contentWidth: Math.max(1, width)
                        contentHeight: listCol.implicitHeight
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        flickableDirection: Flickable.VerticalFlick
                        interactive: root.dragFrom < 0
                        WheelHandler {
                            onWheel: function (event) {
                                root.scrollFlickByWheel(listFlick, event)
                            }
                        }

                        Column {
                            id: listCol
                            width: Math.max(1, listFlick.width - Theme.scrollGutter - Theme.space2)
                            spacing: 0

                            Repeater {
                                id: entryRepeater
                                model: root.entries
                                // 每条步骤一行：拖动手柄 / 描述 / 命令 / 次数 / 间隔 / 删除。
                                // 行高固定 root.rowH，拖动时落点才能按 (y / rowH) 直接换算。
                                delegate: Item {
                                    id: stepRow
                                    required property var modelData
                                    required property int index
                                    property alias intervalText: intervalField.text
                                    property alias repeatText: repeatField.text
                                    property alias commandText: commandField.text
                                    property alias descriptionText: descriptionField.text
                                    property alias commandError: commandField.error
                                    width: listCol.width
                                    height: root.rowH
                                    opacity: root.draggingStep && root.dragFrom === index ? 0.45 : 1

                                    function focusInterval() {
                                        intervalField.forceActiveFocus()
                                        intervalField.selectAll()
                                    }

                                    function focusCommand() {
                                        commandField.forceActiveFocus()
                                    }

                                    Rectangle {
                                        anchors.fill: parent
                                        anchors.leftMargin: -Theme.space1
                                        anchors.rightMargin: -Theme.space1
                                        radius: Theme.shapeSm
                                        color: stepHover.hovered ? Theme.itemHover : "transparent"
                                    }

                                    Rectangle {
                                        visible: stepRow.index < entryRepeater.count - 1
                                        width: 1
                                        x: 47
                                        y: 34
                                        height: parent.height - 26
                                        color: Theme.outlineVariant
                                        opacity: 0.7
                                    }

                                    RowLayout {
                                        anchors.fill: parent
                                        spacing: Theme.space2

                                        Rectangle {
                                            id: dragHandle
                                            // 拖动手柄：按住上下拖换顺序，键盘上下箭头也能微调。
                                            objectName: "loopDragHandle_" + stepRow.index
                                            Layout.preferredWidth: 28
                                            Layout.preferredHeight: 36
                                            radius: Theme.shapeXs
                                            color: dragMouse.containsMouse || activeFocus ? Theme.itemHover : "transparent"
                                            border.width: activeFocus ? 1 : 0
                                            border.color: Theme.primary
                                            activeFocusOnTab: true
                                            Accessible.role: Accessible.Button
                                            Accessible.name: qsTr("拖动第 %1 步排序，或按上下键移动").arg(stepRow.index + 1)
                                            Keys.onUpPressed: root.moveEntry(stepRow.index, -1)
                                            Keys.onDownPressed: root.moveEntry(stepRow.index, 1)
                                            Grid {
                                                anchors.centerIn: parent
                                                columns: 2
                                                spacing: 3
                                                Repeater {
                                                    model: 6
                                                    Rectangle {
                                                        width: 3
                                                        height: 3
                                                        radius: 1.5
                                                        color: Theme.onSurfaceVariantColor
                                                    }
                                                }
                                            }
                                            MouseArea {
                                                id: dragMouse
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                preventStealing: true
                                                cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                                                onPressed: function (mouse) {
                                                    dragHandle.forceActiveFocus()
                                                    root.beginStepDrag(stepRow.index, mapToItem(listFlick, mouse.x, mouse.y).y)
                                                }
                                                onPositionChanged: function (mouse) {
                                                    if (pressed)
                                                        root.updateStepDrag(mapToItem(listFlick, mouse.x, mouse.y).y)
                                                }
                                                onReleased: root.finishStepDrag()
                                                onCanceled: root.cancelStepDrag()
                                            }
                                            AppTooltip { target: dragHandle; text: qsTr("拖动排序") }
                                        }

                                        Rectangle {
                                            Layout.preferredWidth: 22
                                            Layout.preferredHeight: 22
                                            Layout.alignment: Qt.AlignTop
                                            Layout.topMargin: 14
                                            radius: 11
                                            color: Theme.secondaryContainer
                                            Text {
                                                anchors.centerIn: parent
                                                text: String(stepRow.index + 1)
                                                color: Theme.onSecondaryContainerColor
                                                font.pixelSize: Theme.fontCaption
                                                font.weight: Font.DemiBold
                                            }
                                        }

                                        Column {
                                            Layout.fillWidth: true
                                            Layout.alignment: Qt.AlignVCenter
                                            Layout.minimumWidth: 120
                                            spacing: Theme.space1
                                            Text {
                                                width: parent.width
                                                text: root.sources.length > 1
                                                      ? qsTr("步骤描述 · %1").arg(root.sourceLabel(stepRow.modelData.sourceId))
                                                      : qsTr("步骤描述")
                                                color: Theme.onSurfaceVariantColor
                                                font.pixelSize: Theme.fontCaption
                                                elide: Text.ElideRight
                                            }
                                            AppTextField {
                                                id: descriptionField
                                                objectName: "loopDescriptionField_" + stepRow.index
                                                width: parent.width
                                                compact: true
                                                showClear: false
                                                text: stepRow.modelData.description || ""
                                                placeholder: qsTr("可选，例如：检查设备、重启服务")
                                                Accessible.name: qsTr("第 %1 步描述").arg(stepRow.index + 1)
                                                onAccepted: commandField.forceActiveFocus()
                                            }
                                            AppTextField {
                                                id: commandField
                                                objectName: "loopCommandField_" + stepRow.index
                                                width: parent.width
                                                text: stepRow.modelData.command || ""
                                                placeholder: qsTr("输入这一步的命令")
                                                compact: true
                                                showClear: false
                                                fontFamily: "Consolas"
                                                Accessible.name: qsTr("第 %1 步命令").arg(stepRow.index + 1)
                                                onTextChanged: error = false
                                                onAccepted: repeatField.forceActiveFocus()
                                            }
                                        }

                                        Column {
                                            Layout.alignment: Qt.AlignVCenter
                                            spacing: 2
                                            Text {
                                                text: qsTr("次数")
                                                color: Theme.onSurfaceVariantColor
                                                font.pixelSize: Theme.fontCaption
                                            }
                                            AppTextField {
                                                id: repeatField
                                                compact: true
                                                showClear: false
                                                text: String(stepRow.modelData.repeatCount !== undefined ? stepRow.modelData.repeatCount : 1)
                                                placeholder: "1"
                                                implicitWidth: 48
                                                Layout.preferredWidth: 48
                                                onAccepted: intervalField.forceActiveFocus()
                                                onTextChanged: root.previewTick++
                                            }
                                        }

                                        Column {
                                            Layout.alignment: Qt.AlignVCenter
                                            spacing: 2
                                            Text {
                                                text: qsTr("间隔 ms")
                                                color: Theme.onSurfaceVariantColor
                                                font.pixelSize: Theme.fontCaption
                                            }
                                            AppTextField {
                                                id: intervalField
                                                compact: true
                                                showClear: false
                                                text: String(stepRow.modelData.intervalMs !== undefined ? stepRow.modelData.intervalMs : 0)
                                                placeholder: "0"
                                                implicitWidth: 64
                                                Layout.preferredWidth: 64
                                                onAccepted: root.closeAccept()
                                                onTextChanged: root.previewTick++
                                            }
                                        }

                                        Column {
                                            Layout.alignment: Qt.AlignVCenter
                                            spacing: 0
                                            AppButton {
                                                type: "text"
                                                size: "sm"
                                                icon: "chevron-up"
                                                text: qsTr("上移")
                                                contentColor: !enabled ? Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.38)
                                                              : (isHovered ? Theme.onSurfaceColor : Theme.onSurfaceVariantColor)
                                                iconOnly: true
                                                enabled: stepRow.index > 0
                                                onClicked: root.moveEntry(stepRow.index, -1)
                                                AppTooltip {
                                                    target: parent
                                                    text: qsTr("上移，保存后同步")
                                                    delayMs: 400
                                                }
                                            }
                                            AppButton {
                                                type: "text"
                                                size: "sm"
                                                icon: "chevron-down"
                                                text: qsTr("下移")
                                                contentColor: !enabled ? Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.38)
                                                              : (isHovered ? Theme.onSurfaceColor : Theme.onSurfaceVariantColor)
                                                iconOnly: true
                                                enabled: stepRow.index < root.entries.length - 1
                                                onClicked: root.moveEntry(stepRow.index, 1)
                                                AppTooltip {
                                                    target: parent
                                                    text: qsTr("下移，保存后同步")
                                                    delayMs: 400
                                                }
                                            }
                                        }
                                        AppButton {
                                            objectName: "deleteLoopStepButton_" + stepRow.index
                                            type: "danger-outlined"
                                            size: "sm"
                                            icon: "trash"
                                            iconOnly: true
                                            text: qsTr("删除第 %1 步").arg(stepRow.index + 1)
                                            onClicked: root.removeEntry(stepRow.index)
                                            AppTooltip {
                                                target: parent
                                                text: qsTr("删除这一步，可撤销")
                                            }
                                        }
                                    }

                                    HoverHandler { id: stepHover }
                                }
                            }
                        }
                    }

                    AppScrollBar {
                        objectName: "loopStepScrollBar"
                        // 滚动条独占一条窄槽（listCol 已按 Theme.scrollGutter 让位），不压行内删除按钮。
                        flickable: listFlick
                    }

                    Rectangle {
                        // 拖动时的落点指示线，出现在“将要插入的位置”上方。
                        visible: root.draggingStep && root.dragTo !== root.dragFrom
                        x: 0
                        y: Math.max(0, Math.min(parent.height - height,
                            (root.dragTo + (root.dragTo > root.dragFrom ? 1 : 0)) * root.rowH - listFlick.contentY))
                        width: listCol.width
                        height: 2
                        color: Theme.primary
                        z: 101
                    }
                    Rectangle {
                        visible: root.draggingStep
                        x: Theme.space8
                        y: Math.max(0, Math.min(parent.height - height, root.dragPointerY - height / 2))
                        width: listCol.width - Theme.space8
                        height: 36
                        radius: Theme.shapeSm
                        color: Theme.surfaceContainerHigh
                        border.width: 1
                        border.color: Theme.primary
                        z: 102
                        Text {
                            anchors.fill: parent
                            anchors.margins: Theme.space2
                            text: qsTr("移动第 %1 步 · %2").arg(root.dragFrom + 1).arg(root.dragCommand)
                            color: Theme.onSurfaceColor
                            font.pixelSize: Theme.fontCaption
                            elide: Text.ElideRight
                        }
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: 1
                color: Theme.outlineVariant
                opacity: 0.55
            }

            Column {
                width: parent.width
                spacing: Theme.space3

                RowLayout {
                    width: parent.width
                    spacing: Theme.space3
                    AppTextField {
                        id: countField
                        // 轮次：0 = 一直循环；回车跳到结束标志。
                        compact: true
                        showClear: false
                        label: qsTr("轮次")
                        placeholder: qsTr("默认 100，0 = 一直循环")
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        onAccepted: markerField.forceActiveFocus()
                        onTextChanged: root.previewTick++
                    }
                    AppTextField {
                        id: markerField
                        // 结束标志：输出里出现这段文本就停；留空表示纯按轮次跑。
                        compact: true
                        label: qsTr("结束标志")
                        placeholder: qsTr("输出匹配则停，可留空")
                        Layout.fillWidth: true
                        Layout.preferredWidth: 2
                        onAccepted: root.closeAccept()
                        onTextChanged: root.previewTick++
                    }
                }

                Text {
                    width: parent.width
                    text: qsTr("描述、命令、顺序和间隔会同步到快捷指令；每步次数仅本次生效。删空某条指令会删除该指令。")
                    wrapMode: Text.WordWrap
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                }

                Text {
                    width: parent.width
                    text: root.loopPreview
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    elide: Text.ElideRight
                }
            }

            RowLayout {
                width: parent.width
                spacing: Theme.space2
                Item { Layout.fillWidth: true }
                AppButton {
                    type: "outlined"
                    text: qsTr("取消")
                    onClicked: root.closeReject()
                }
                AppButton {
                    type: "filled"
                    icon: "play"
                    // 底部主按钮：没有步骤时禁用，避免空循环。
                    objectName: "startLoopButton"
                    text: qsTr("保存并开始循环")
                    enabled: root.entries.length > 0
                    onClicked: root.closeAccept()
                }
            }
        }
    }
}
