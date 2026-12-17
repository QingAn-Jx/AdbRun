import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 自动化工作台——原先的自检页。
 * 页头 · 命令条 · 进度 · 用例列表。
 */
Item {
    id: root

    readonly property var listModel: App && App.selfCheckModel ? App.selfCheckModel : null
    readonly property int itemCount: App && App.selfCheckItemCount !== undefined
                                     ? App.selfCheckItemCount : 0
    readonly property int enabledCount: App && App.selfCheckEnabledCount !== undefined
                                        ? App.selfCheckEnabledCount : 0
    readonly property bool running: App && App.selfCheckActive === true
    readonly property string statusText: App && App.selfCheckStatusText
                                         ? App.selfCheckStatusText : qsTr("就绪")
    readonly property int passedCount: App && App.selfCheckPassedCount !== undefined
                                       ? App.selfCheckPassedCount : 0
    readonly property int failedCount: App && App.selfCheckFailedCount !== undefined
                                       ? App.selfCheckFailedCount : 0
    readonly property var profileLabels: App && App.selfCheckProfileLabels
                                         ? App.selfCheckProfileLabels : []
    readonly property int profileIndex: App && App.selfCheckProfileIndex !== undefined
                                        ? App.selfCheckProfileIndex : 0
    readonly property bool canExport: App && App.selfCheckCanExport === true
    readonly property int runIndex: App && App.selfCheckRunIndex !== undefined
                                    ? App.selfCheckRunIndex : 0
    readonly property int runTotal: App && App.selfCheckRunTotal !== undefined
                                    ? App.selfCheckRunTotal : 0
    readonly property string runName: App && App.selfCheckRunName
                                      ? App.selfCheckRunName : ""
    readonly property bool allEnabled: itemCount > 0 && enabledCount >= itemCount
    readonly property int stripControlHeight: Theme.controlHeightSm + 2
    readonly property int progressDenom: {
        if (root.running && root.runTotal > 0)
            return root.runTotal
        return Math.max(1, root.enabledCount || root.itemCount)
    }
    readonly property real progress: {
        if (root.itemCount <= 0)
            return 0
        if (root.running && root.runTotal > 0)
            return Math.min(1, root.runIndex / root.runTotal)
        return Math.min(1, (root.passedCount + root.failedCount) / root.progressDenom)
    }
    readonly property string progressLabel: {
        if (root.running && root.runTotal > 0) {
            var name = root.runName.length ? (" · " + root.runName) : ""
            return qsTr("进度 %1 / %2").arg(root.runIndex).arg(root.runTotal) + name
        }
        if (root.passedCount + root.failedCount > 0)
            return qsTr("%1 通过 · %2 失败").arg(root.passedCount).arg(root.failedCount)
        return root.statusText
    }
    readonly property string profileName: {
        if (profileLabels && profileIndex >= 0 && profileIndex < profileLabels.length)
            return profileLabels[profileIndex]
        return qsTr("方案")
    }
    // 编辑浮层盖在列表上面，但 Qt 6 的 TapHandler 仍会把事件送到被盖住的项。
    // 任何模态打开时，忽略列表手势。
    readonly property bool modalOpen: App && App.modalDialogOpen === true

    // 自检项拖拽排序
    property string dragSourceId: ""
    property string dropTargetId: ""
    property string dropPlacement: "before"
    property bool dragging: dragSourceId.length > 0
    property real dragGhostY: 0

    function beginItemDrag(itemId, viewportY) {
        if (root.running)
            return
        listView.cancelFlick()
        root.dragSourceId = itemId
        root.dropTargetId = ""
        root.dropPlacement = "before"
        root.dragGhostY = viewportY
    }

    function updateItemDrag(viewportY, targetId, rowY, rowH) {
        if (!root.dragging)
            return
        root.dragGhostY = viewportY
        if (!targetId || targetId === root.dragSourceId) {
            root.dropTargetId = ""
            return
        }
        root.dropTargetId = targetId
        root.dropPlacement = (viewportY - rowY) < rowH * 0.5 ? "before" : "after"
    }

    function updateDropTargetAt(viewportY) {
        if (!root.dragging || listView.height <= 1)
            return
        var sampleY = Math.max(1, Math.min(listView.height - 1, viewportY))
        var contentPointY = sampleY + listView.contentY
        var targetIndex = listView.indexAt(listView.width * 0.5, contentPointY)
        if (targetIndex < 0)
            targetIndex = listView.indexAt(listView.width * 0.5, contentPointY - 2)
        if (targetIndex < 0)
            return
        var targetItem = listView.itemAtIndex(targetIndex)
        if (!targetItem)
            return
        var targetPoint = targetItem.mapToItem(listView, 0, 0)
        // itemAtIndex() 的类型是 QQuickItem；这个代理总会暴露 itemId。
        // qmllint disable missing-property
        var targetId = targetItem.itemId
        // qmllint enable missing-property
        root.updateItemDrag(
            viewportY, targetId, targetPoint.y, targetItem.height
        )
    }

    function dragScrollDelta() {
        if (!root.dragging || listView.contentHeight <= listView.height)
            return 0
        var edgeSize = Math.min(72, Math.max(40, listView.height * 0.14))
        if (root.dragGhostY < edgeSize) {
            var topRatio = Math.min(1, Math.max(0, (edgeSize - root.dragGhostY) / edgeSize))
            return -Math.max(2, 14 * topRatio)
        }
        if (root.dragGhostY > listView.height - edgeSize) {
            var bottomRatio = Math.min(
                1, Math.max(0, (root.dragGhostY - listView.height + edgeSize) / edgeSize)
            )
            return Math.max(2, 14 * bottomRatio)
        }
        return 0
    }

    function commitItemDrag() {
        if (!root.dragging)
            return
        var src = root.dragSourceId
        var tgt = root.dropTargetId
        var place = root.dropPlacement
        root.dragSourceId = ""
        root.dropTargetId = ""
        root.dropPlacement = "before"
        if (!src || !tgt || src === tgt)
            return
        if (App && App.reorderSelfCheckItem)
            App.reorderSelfCheckItem(src, tgt, place)
    }

    function cancelItemDrag() {
        root.dragSourceId = ""
        root.dropTargetId = ""
        root.dropPlacement = "before"
    }

    Timer {
        interval: 16
        repeat: true
        running: root.dragging && Math.abs(root.dragScrollDelta()) > 0.1
        onTriggered: {
            var minimumY = listView.originY
            var maximumY = minimumY + Math.max(0, listView.contentHeight - listView.height)
            var nextY = Math.max(
                minimumY,
                Math.min(maximumY, listView.contentY + root.dragScrollDelta())
            )
            if (Math.abs(nextY - listView.contentY) < 0.1)
                return
            listView.contentY = nextY
            root.updateDropTargetAt(root.dragGhostY)
        }
    }

    function statusTone(status) {
        if (status === "passed") return "success"
        if (status === "failed") return "danger"
        if (status === "running" || status === "retrying") return "info"
        if (status === "stopped") return "warning"
        return "neutral"
    }

    function statusLabel(status) {
        if (status === "passed") return qsTr("通过")
        if (status === "failed") return qsTr("失败")
        if (status === "running") return qsTr("执行中")
        if (status === "retrying") return qsTr("重试中")
        if (status === "stopped") return qsTr("已停止")
        return qsTr("待执行")
    }

    function rowPlate(status) {
        if (status === "running" || status === "retrying")
            return Theme.isDark ? Qt.rgba(Theme.info.r, Theme.info.g, Theme.info.b, 0.12)
                                : Qt.rgba(Theme.info.r, Theme.info.g, Theme.info.b, 0.07)
        if (status === "failed")
            return Theme.isDark ? Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b, 0.12)
                                : Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b, 0.06)
        if (status === "passed")
            return Theme.isDark ? Qt.rgba(Theme.success.r, Theme.success.g, Theme.success.b, 0.12)
                                : Qt.rgba(Theme.success.r, Theme.success.g, Theme.success.b, 0.06)
        if (status === "stopped")
            return Theme.isDark ? Qt.rgba(Theme.warning.r, Theme.warning.g, Theme.warning.b, 0.10)
                                : Qt.rgba(Theme.warning.r, Theme.warning.g, Theme.warning.b, 0.05)
        return "transparent"
    }

    PageShell {
        anchors.fill: parent

        PageHero {
            Layout.fillWidth: true
            title: qsTr("自动化")
            subtitle: qsTr("从快捷指令或 YAML/CSV 导入用例，复杂判定跑完再出 HTML 报告")
            icon: "play"
            iconTone: "primary"

            Row {
                spacing: 6
                StatPill {
                    label: qsTr("用例")
                    value: String(root.itemCount)
                    tone: "primary"
                    emphasized: root.itemCount > 0
                }
                StatPill {
                    label: qsTr("启用")
                    value: String(root.enabledCount)
                    tone: "info"
                    emphasized: root.enabledCount > 0
                }
                StatPill {
                    label: qsTr("通过")
                    value: String(root.passedCount)
                    tone: "success"
                    emphasized: root.passedCount > 0
                }
                StatPill {
                    label: qsTr("失败")
                    value: String(root.failedCount)
                    tone: "danger"
                    emphasized: root.failedCount > 0
                }
            }
        }

        // 命令条——窄宽度时 Flow 换行，而不是把按钮裁掉
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(56, stripInner.implicitHeight + 24)
            Layout.minimumHeight: 52

            Rectangle {
                id: stripPlate
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                anchors.topMargin: 8
                anchors.bottomMargin: 4
                radius: Theme.shapeSm + 2
                color: Theme.isDark ? Theme.surfaceContainerHigh : Qt.rgba(0, 0, 0, 0.03)
                border.width: 0
                clip: true

                Flow {
                    id: stripInner
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: 12
                    anchors.rightMargin: 10
                    spacing: 8

                    Row {
                        spacing: 8
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: qsTr("方案")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            font.weight: Font.Medium
                        }
                        AppComboBox {
                            id: profileCombo
                            width: Math.min(200, Math.max(120, stripPlate.width * 0.28))
                            compact: true
                            height: root.stripControlHeight
                            model: root.profileLabels
                            currentIndex: root.profileIndex
                            enabled: !root.running && root.profileLabels.length > 0
                            onActivated: function (i) {
                                if (App && App.setSelfCheckProfileIndex)
                                    App.setSelfCheckProfileIndex(i)
                            }
                        }
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        height: root.stripControlHeight
                        text: qsTr("新增用例")
                        icon: "plus"
                        enabled: !root.running
                        onClicked: if (App && App.addSelfCheckItem) App.addSelfCheckItem()
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        height: root.stripControlHeight
                        text: qsTr("加载指令")
                        icon: "list"
                        enabled: !root.running
                        onClicked: if (App && App.loadSelfCheckFromQuickCommands)
                                       App.loadSelfCheckFromQuickCommands()
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        height: root.stripControlHeight
                        text: qsTr("导入用例")
                        icon: "upload"
                        enabled: !root.running
                        onClicked: if (App && App.importSelfCheckCases) App.importSelfCheckCases()
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        height: root.stripControlHeight
                        text: qsTr("更多")
                        icon: "chevron-down"
                        enabled: !root.running
                        onClicked: moreMenu.openUnder(this)
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        height: root.stripControlHeight
                        text: root.allEnabled ? qsTr("全关") : qsTr("全选")
                        enabled: !root.running && root.itemCount > 0
                        onClicked: {
                            if (!App || !App.setAllSelfCheckItemsEnabled)
                                return
                            App.setAllSelfCheckItemsEnabled(!root.allEnabled)
                        }
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        height: root.stripControlHeight
                        text: qsTr("导出报告")
                        icon: "export"
                        enabled: root.canExport && !root.running
                        onClicked: if (App && App.exportSelfCheckReport) App.exportSelfCheckReport()
                    }

                    AppButton {
                        visible: root.running
                        type: "outlined"
                        size: "sm"
                        height: root.stripControlHeight
                        text: qsTr("停止")
                        icon: "stop"
                        onClicked: if (App && App.stopSelfCheck) App.stopSelfCheck()
                    }

                    AppButton {
                        type: "filled"
                        size: "sm"
                        height: root.stripControlHeight
                        text: root.running ? qsTr("执行中…") : qsTr("开始执行")
                        icon: root.running ? "activity" : "play"
                        enabled: root.running || root.enabledCount > 0
                        onClicked: {
                            if (root.running)
                                return
                            if (App && App.startSelfCheck)
                                App.startSelfCheck()
                        }
                    }
                }
            }
        }

        // 状态 / 进度条——运行时保持可见，当前用例一眼能看出来
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: root.running || (root.statusText && root.statusText !== qsTr("就绪"))
                                    || root.passedCount + root.failedCount > 0 ? 52 : 0
            visible: height > 0
            clip: true

            Behavior on Layout.preferredHeight {
                enabled: Theme.animationEnabled
                NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.leftMargin: 22
                anchors.rightMargin: 22
                spacing: 4

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    AppBadge {
                        dot: true
                        tone: root.running ? "info"
                              : (root.failedCount > 0 ? "danger"
                                 : (root.passedCount > 0 ? "success" : "neutral"))
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.running ? root.progressLabel : root.statusText
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontCaption
                        elide: Text.ElideRight
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Text {
                        visible: root.running && root.runTotal > 0
                        text: Math.round(root.progress * 100) + "%"
                        color: Theme.info
                        font.pixelSize: Theme.fontCaption
                        font.weight: Font.DemiBold
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Text {
                        visible: !root.running && root.passedCount + root.failedCount > 0
                        text: qsTr("%1 通过 · %2 失败").arg(root.passedCount).arg(root.failedCount)
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontCaption
                        Layout.alignment: Qt.AlignVCenter
                    }
                }

                // 运行中或已有部分结果时的细进度条
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.running ? 5 : 3
                    visible: root.running || root.progress > 0

                    Rectangle {
                        anchors.fill: parent
                        radius: 1.5
                        color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.06)
                    }
                    Rectangle {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: parent.width * root.progress
                        radius: 1.5
                        color: root.failedCount > 0 ? Theme.warning
                               : (root.running ? Theme.info : Theme.success)

                        Behavior on width {
                            enabled: Theme.animationEnabled
                            NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
                        }
                    }
                }
            }
        }

        // 列表卡片
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            Layout.bottomMargin: 12
            Layout.topMargin: 4

            Rectangle {
                anchors.fill: parent
                radius: Theme.shapeSm + 2
                color: Theme.isDark ? Theme.surfaceContainerHigh : Qt.rgba(0, 0, 0, 0.025)
                border.width: 0
                clip: true

                // 列头
                Item {
                    id: listHeader
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: root.itemCount > 0 ? 32 : 0
                    visible: height > 0

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 14
                        anchors.rightMargin: 14
                        spacing: 10

                        Item { Layout.preferredWidth: 22 }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("用例 / 命令")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.preferredWidth: 72
                            text: qsTr("状态")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            font.weight: Font.DemiBold
                            horizontalAlignment: Text.AlignHCenter
                        }
                        Item { Layout.preferredWidth: 28 }
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 1
                        color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(0, 0, 0, 0.04)
                    }
                }

                ListView {
                    id: listView
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: listHeader.bottom
                    anchors.bottom: parent.bottom
                    anchors.margins: 6
                    clip: true
                    spacing: 3
                    model: root.listModel
                    interactive: !root.dragging && !root.modalOpen
                    // 指针抓取属于源代理。自动滚动时让那个代理保持存活，
                    // 否则 ListView 会回收它并取消拖拽。
                    cacheBuffer: root.dragging ? Math.ceil(contentHeight) : 0
                    boundsBehavior: Flickable.StopAtBounds

                    delegate: Rectangle {
                        id: row
                        required property string itemId
                        required property string name
                        required property string command
                        required property int stepCount
                        required property string stepsSummary
                        // itemEnabled：模型角色（不是 Item.enabled）
                        required property bool itemEnabled
                        required property string status
                        required property string summary
                        required property string message
                        required property string description
                        required property int index

                        readonly property bool isDropTarget: root.dragging
                                                             && root.dropTargetId === itemId
                        readonly property bool isDragSource: root.dragging
                                                             && root.dragSourceId === itemId

                        width: listView.width
                        // 命令和失败信息里可能有显式换行。旧的固定 52/64px 高度
                        // 会让这些行画进下一个代理。
                        // 高度只从文字列取——不要穿过填满的 RowLayout 去绑定。
                        implicitHeight: Math.max(52, caseTextColumn.implicitHeight + 16)
                        height: implicitHeight
                        radius: Theme.shapeSm
                        opacity: row.isDragSource ? 0.45
                                 : (row.itemEnabled || root.running ? 1.0 : 0.5)
                        color: rowHover.hovered && row.status === "idle"
                               ? (Theme.isDark ? Qt.rgba(1, 1, 1, 0.04) : Qt.rgba(0, 0, 0, 0.03))
                               : root.rowPlate(row.status)
                        border.width: row.status === "idle" && !row.isDropTarget ? 0 : 1
                        border.color: {
                            if (row.isDropTarget)
                                return Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b,
                                               Theme.isDark ? 0.4 : 0.28)
                            if (row.status === "passed")
                                return Qt.rgba(Theme.success.r, Theme.success.g, Theme.success.b,
                                               Theme.isDark ? 0.28 : 0.16)
                            if (row.status === "failed")
                                return Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b,
                                               Theme.isDark ? 0.28 : 0.16)
                            if (row.status === "running" || row.status === "retrying")
                                return Qt.rgba(Theme.info.r, Theme.info.g, Theme.info.b,
                                               Theme.isDark ? 0.28 : 0.16)
                            return "transparent"
                        }

                        HoverHandler { id: rowHover }

                        onStatusChanged: {
                            if ((row.status === "running" || row.status === "retrying") && row.index >= 0)
                                Qt.callLater(listView.positionViewAtIndex, row.index, ListView.Contain)
                        }

                        // 放下指示线
                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            height: 2
                            radius: 1
                            visible: row.isDropTarget && root.dropPlacement === "before"
                            color: Theme.primary
                            z: 4
                        }
                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 2
                            radius: 1
                            visible: row.isDropTarget && root.dropPlacement === "after"
                            color: Theme.primary
                            z: 4
                        }

                        // 拖拽手柄
                        MouseArea {
                            id: itemDrag
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: root.running ? 0 : 16
                            visible: !root.running
                            enabled: !root.modalOpen
                            z: 5
                            cursorShape: Qt.SizeAllCursor
                            preventStealing: true
                            property real pressY: 0
                            property bool armed: false

                            onPressed: function (mouse) {
                                armed = true
                                pressY = mouse.y
                                mouse.accepted = true
                            }
                            onPositionChanged: function (mouse) {
                                if (!armed)
                                    return
                                if (!root.dragging && Math.abs(mouse.y - pressY) > 4) {
                                    var gp = mapToItem(listView, mouse.x, mouse.y)
                                    root.beginItemDrag(row.itemId, gp.y)
                                }
                                if (root.dragging) {
                                    var g = mapToItem(listView, mouse.x, mouse.y)
                                    root.dragGhostY = g.y
                                    root.updateDropTargetAt(g.y)
                                }
                            }
                            onReleased: function (mouse) {
                                armed = false
                                if (root.dragging)
                                    root.commitItemDrag()
                            }
                            onCanceled: {
                                armed = false
                                root.cancelItemDrag()
                            }

                            Column {
                                anchors.centerIn: parent
                                spacing: 2
                                opacity: rowHover.hovered || row.isDragSource ? 0.8 : 0.3
                                Repeater {
                                    model: 3
                                    Rectangle {
                                        width: 3
                                        height: 3
                                        radius: 1.5
                                        color: Theme.onSurfaceVariantColor
                                    }
                                }
                            }
                        }

                        TapHandler {
                            acceptedButtons: Qt.RightButton
                            enabled: !root.dragging && !root.modalOpen
                            onTapped: function (eventPoint) {
                                itemMenu.itemId = row.itemId
                                itemMenu.itemName = row.name
                                itemMenu.openAt(row, eventPoint.position.x, eventPoint.position.y)
                            }
                        }

                        TapHandler {
                            acceptedButtons: Qt.LeftButton
                            enabled: !root.dragging && !root.modalOpen
                            onDoubleTapped: {
                                var id = row.itemId
                                if (!root.running && id && App && App.editSelfCheckItem)
                                    App.editSelfCheckItem(id)
                            }
                        }

                        RowLayout {
                            id: caseRow
                            x: root.running ? 10 : 18
                            y: 8
                            width: parent.width - x - 8
                            spacing: 10

                            AppCheckBox {
                                controlled: true
                                checked: row.itemEnabled
                                enabled: !root.running
                                Layout.alignment: Qt.AlignVCenter
                                onToggled: function (v) {
                                    if (App && App.setSelfCheckItemEnabled)
                                        App.setSelfCheckItemEnabled(row.itemId, v)
                                }
                            }

                            // 序号胶囊
                            Text {
                                text: (row.index + 1) < 10
                                      ? ("0" + (row.index + 1))
                                      : String(row.index + 1)
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: 10
                                font.family: "Cascadia Mono, Consolas, monospace"
                                Layout.alignment: Qt.AlignVCenter
                                opacity: 0.7
                            }

                            ColumnLayout {
                                id: caseTextColumn
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignVCenter
                                spacing: 2
                                Text {
                                    Layout.fillWidth: true
                                    text: row.name
                                    color: Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontBody
                                    font.weight: Font.Medium
                                    wrapMode: Text.Wrap
                                    maximumLineCount: 2
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: {
                                        if (row.status === "failed" && row.message)
                                            return row.message
                                        if (row.summary && row.status !== "idle")
                                            return row.summary
                                        return row.stepsSummary || row.command || row.description || "—"
                                    }
                                    color: row.status === "failed"
                                           ? Theme.danger
                                           : Theme.onSurfaceVariantColor
                                    font.pixelSize: Theme.fontCaption
                                    font.family: "Cascadia Mono, Consolas, monospace"
                                    wrapMode: Text.WrapAnywhere
                                    maximumLineCount: 2
                                    elide: Text.ElideRight
                                }
                            }

                            AppBadge {
                                text: root.statusLabel(row.status)
                                tone: root.statusTone(row.status)
                                variant: row.status === "idle" ? "outline" : "subtle"
                                Layout.alignment: Qt.AlignVCenter
                                Layout.preferredWidth: 72
                            }

                            AppButton {
                                type: "text"
                                size: "sm"
                                icon: "edit"
                                implicitWidth: 28
                                implicitHeight: 28
                                opacity: rowHover.hovered && !root.running && !root.dragging && !root.modalOpen ? 1 : 0
                                enabled: !root.running && !root.modalOpen
                                Layout.alignment: Qt.AlignVCenter
                                onClicked: {
                                    var id = row.itemId
                                    if (id && App && App.editSelfCheckItem)
                                        App.editSelfCheckItem(id)
                                }
                            }
                        }
                    }
                }

                AppScrollBar {
                    anchors.top: listView.top
                    anchors.right: parent.right
                    anchors.bottom: listView.bottom
                    anchors.rightMargin: 2
                    flickable: listView
                    vertical: true
                }

                // 空状态
                Column {
                    anchors.centerIn: parent
                    spacing: 12
                    width: Math.min(360, parent.width - 48)
                    visible: !root.listModel || root.itemCount === 0
                    z: 2

                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 52
                        height: 52
                        radius: 26
                        color: Theme.surfaceContainerHigh
                        AppIcon {
                            anchors.centerIn: parent
                            name: "validate"
                            size: 24
                            color: Theme.onSurfaceVariantColor
                        }
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: qsTr("暂无用例")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontTitle
                        font.weight: Font.DemiBold
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        text: qsTr("可新增用例，也可从快捷指令或 YAML/CSV 导入。")
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontBody
                    }
                    Row {
                        anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 8
                        AppButton {
                            type: "filled"
                            size: "sm"
                            text: qsTr("新增用例")
                            icon: "plus"
                            enabled: !root.running
                            onClicked: if (App && App.addSelfCheckItem) App.addSelfCheckItem()
                        }
                        AppButton {
                            type: "tonal"
                            size: "sm"
                            text: qsTr("加载指令")
                            icon: "list"
                            enabled: !root.running
                            onClicked: if (App && App.loadSelfCheckFromQuickCommands)
                                           App.loadSelfCheckFromQuickCommands()
                        }
                        AppButton {
                            type: "outlined"
                            size: "sm"
                            text: qsTr("导入用例")
                            icon: "upload"
                            enabled: !root.running
                            onClicked: if (App && App.importSelfCheckCases) App.importSelfCheckCases()
                        }
                    }
                }
            }
        }
    }

    Connections {
        target: App
        function onSelfCheckProfileIndexChanged() {
            if (profileCombo.currentIndex !== root.profileIndex)
                profileCombo.currentIndex = root.profileIndex
        }
        function onSelfCheckProfileLabelsChanged() {
            profileCombo.model = root.profileLabels
            profileCombo.currentIndex = root.profileIndex
        }
    }

    AppMenu {
        id: moreMenu
        menuWidth: 196
        AppMenuItem {
            text: qsTr("新建方案")
            icon: "plus"
            enabled: !root.running
            closeTarget: moreMenu
            onTriggered: if (App && App.addSelfCheckProfile) App.addSelfCheckProfile()
        }
        AppMenuItem {
            text: qsTr("方案改名")
            icon: "edit"
            enabled: !root.running && root.profileLabels.length > 0
            closeTarget: moreMenu
            onTriggered: if (App && App.renameSelfCheckProfile) App.renameSelfCheckProfile()
        }
        AppMenuItem {
            text: qsTr("删除当前方案")
            icon: "trash"
            destructive: true
            enabled: !root.running && root.profileLabels.length > 1
            closeTarget: moreMenu
            onTriggered: if (App && App.deleteSelfCheckProfile) App.deleteSelfCheckProfile()
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: qsTr("刷新本地")
            icon: "refresh"
            enabled: !root.running
            closeTarget: moreMenu
            onTriggered: if (App && App.reloadSelfCheck) App.reloadSelfCheck()
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: qsTr("导出用例 YAML")
            icon: "download"
            enabled: !root.running
            closeTarget: moreMenu
            onTriggered: if (App && App.exportSelfCheckYaml) App.exportSelfCheckYaml()
        }
        AppMenuItem {
            text: qsTr("拖拽左侧握把可调整顺序")
            icon: "sort"
            enabled: false
            closeTarget: moreMenu
        }
    }

    AppMenu {
        id: itemMenu
        menuWidth: 168
        property string itemId: ""
        property string itemName: ""
        AppMenuItem {
            text: qsTr("编辑")
            icon: "edit"
            enabled: !root.running
            closeTarget: itemMenu
            onTriggered: if (App && App.editSelfCheckItem) App.editSelfCheckItem(itemMenu.itemId)
        }
        AppMenuItem {
            text: qsTr("复制用例")
            icon: "copy"
            enabled: !root.running
            closeTarget: itemMenu
            onTriggered: if (App && App.duplicateSelfCheckItem) App.duplicateSelfCheckItem(itemMenu.itemId)
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: qsTr("删除")
            icon: "trash"
            destructive: true
            enabled: !root.running
            closeTarget: itemMenu
            onTriggered: if (App && App.deleteSelfCheckItem) App.deleteSelfCheckItem(itemMenu.itemId)
        }
    }
}
