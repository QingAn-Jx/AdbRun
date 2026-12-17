import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import "../Controls"
import "../Components"

/**
 * 右侧指令库——结构沿用旧 Widgets 版指令树（已移除）：
 * 顶栏 · 分段视图 · 搜索 · 多选行 · 批量条 · 完整菜单。
 */
Item {
    id: root
    property bool collapsed: false
    /** 为 false 时关掉 SoftShadow（宿主侧栏正在改宽度时用）。 */
    property bool shadowEnabled: true
    property int viewIndex: 0
    signal toggleCollapsed()

    readonly property int commandCount: App && App.quickCommandCount !== undefined
                                        ? App.quickCommandCount : 0
    readonly property int selectedCount: App && App.quickCommandSelectedCount !== undefined
                                         ? App.quickCommandSelectedCount : 0
    readonly property var listModel: App && App.quickCommandModel ? App.quickCommandModel : null
    readonly property bool isHistory: viewIndex === 1
    readonly property bool isFavorites: viewIndex === 2
    readonly property bool isCommands: viewIndex === 0
    readonly property bool busy: (App && App.commandRunning)
                                 || (App && App.loopSendActive)
                                 || (App && App.selfCheckActive)

    function viewModeForIndex(i) {
        if (i === 1) return "history"
        if (i === 2) return "favorites"
        return "commands"
    }

    function runItem(itemId) {
        if (App && App.runQuickCommand)
            App.runQuickCommand(itemId)
    }

    function editItem(itemId) {
        if (App && App.editQuickCommand)
            App.editQuickCommand(itemId)
    }

    function deleteItem(itemId) {
        if (App && App.deleteQuickCommand)
            App.deleteQuickCommand(itemId)
    }

    function toggleFavorite(itemId) {
        if (App && App.toggleFavoriteQuickCommand)
            App.toggleFavoriteQuickCommand(itemId)
    }

    function cloneItem(itemId) {
        if (App && App.cloneQuickCommand)
            App.cloneQuickCommand(itemId)
    }

    function scheduleItem(itemId) {
        var useSelection = root.selectedCount > 1
                            && (!itemId || root.itemIsSelected(itemId))
        if (useSelection && App && App.configureScheduledSendForSelection)
            App.configureScheduledSendForSelection()
        else if (App && App.configureScheduledSendForCommand)
            App.configureScheduledSendForCommand(itemId)
    }

    function loopItem(itemId) {
        var useSelection = root.selectedCount > 1
                            && (!itemId || root.itemIsSelected(itemId))
        if (useSelection && App && App.configureLoopSendForSelection)
            App.configureLoopSendForSelection()
        else if (App && App.configureLoopSendForCommand)
            App.configureLoopSendForCommand(itemId)
        else if (App && App.startLoopSendForCommand)
            App.startLoopSendForCommand(itemId, 1000, 0)
    }

    function itemIsSelected(itemId) {
        if (!itemId || !root.listModel)
            return false
        if (root.listModel.is_selected)
            return !!root.listModel.is_selected(itemId)
        if (!root.listModel.selected_ids)
            return false
        var ids = root.listModel.selected_ids()
        if (!ids)
            return false
        for (var i = 0; i < ids.length; i++) {
            if (("" + ids[i]) === ("" + itemId))
                return true
        }
        return false
    }

    function toggleSelect(itemId) {
        if (App && App.toggleQuickCommandSelected)
            App.toggleQuickCommandSelected(itemId)
    }

    function setSelect(itemId, on) {
        if (App && App.setQuickCommandSelected)
            App.setQuickCommandSelected(itemId, on)
    }

    /** 单选高亮（与多选复选框无关）。 */
    property string activeItemId: ""

    function selectItem(itemId) {
        // 只做视觉焦点——多选仍走复选框 / 批量条
        root.activeItemId = itemId || ""
    }

    function commitInlineCommand(itemId, text) {
        if (!itemId)
            return false
        if (App && App.updateQuickCommandText)
            return App.updateQuickCommandText(itemId, text)
        return false
    }

    function intervalLabel(ms) {
        var n = parseInt(ms || 0, 10) || 0
        return n > 0 ? (n + " ms") : qsTr("立即发送")
    }

    function showCommandPeek(item, data) {
        if (!item || root.dragging || root.anyMenuOpen)
            return
        cmdPeek.showFor(item, data)
    }

    function hideCommandPeek(item) {
        if (item)
            cmdPeek.hideFrom(item)
        else
            cmdPeek.hideNow()
    }

    // 拖拽排序：布局（手柄宽度 / 行边距）不能依赖 App.commandRunning。
    // 终端回车会把 commandRunning 从 true 拨到 false；手柄若因此收起，
    // 每一行 ListView 都会重排，右侧 SoftShadow 也会重新模糊——闪一下，和指令库无关。
    // dragWanted：用户偏好（已持久化）。切换它时允许重排。
    // dragChrome：无搜索过滤时，指令视图的稳定布局。
    // dragEnabled：真正可交互（忙碌中 / 已在拖拽时也会拦住）。
    readonly property bool dragWanted: App && App.quickCommandDragSortEnabled !== undefined
                                       ? !!App.quickCommandDragSortEnabled
                                       : true
    readonly property bool dragChrome: root.isCommands
                                       && root.dragWanted
                                       && !(searchField.text && searchField.text.length)
    readonly property bool dragEnabled: root.dragChrome && !root.busy
    property string dragSourceId: ""
    property string dragSourceName: ""
    property bool dragSourceIsGroup: false
    property string dropTargetId: ""
    property string dropPlacement: "before"   // before | after | into（之前 / 之后 / 放入）
    property real dragGhostY: 0
    property bool dragging: dragSourceId.length > 0
    readonly property bool anyMenuOpen: headerMenu.opened
                                        || contextMenu.opened
                                        || historyMenu.opened
                                        || groupMenu.opened

    function beginDrag(itemId, itemName, isGroup, globalY) {
        if (!root.dragEnabled)
            return
        root.dragSourceId = itemId
        root.dragSourceName = itemName || ""
        root.dragSourceIsGroup = !!isGroup
        root.dropTargetId = ""
        root.dropPlacement = "before"
        root.dragGhostY = globalY
    }

    function updateDrag(globalY, targetId, targetIsGroup, rowY, rowH) {
        if (!root.dragging)
            return
        root.dragGhostY = globalY
        if (!targetId || targetId === root.dragSourceId) {
            root.dropTargetId = ""
            return
        }
        // 分组只能相对其他分组放下
        if (root.dragSourceIsGroup && !targetIsGroup) {
            root.dropTargetId = ""
            return
        }
        root.dropTargetId = targetId
        var localY = globalY - rowY
        if (targetIsGroup && !root.dragSourceIsGroup) {
            // 指针在分组头中部时，把指令放进该分组
            if (localY > rowH * 0.25 && localY < rowH * 0.75)
                root.dropPlacement = "into"
            else
                root.dropPlacement = localY < rowH * 0.5 ? "before" : "after"
        } else {
            root.dropPlacement = localY < rowH * 0.5 ? "before" : "after"
        }
    }

    function commitDrag() {
        if (!root.dragging)
            return
        var src = root.dragSourceId
        var tgt = root.dropTargetId
        var place = root.dropPlacement
        root.dragSourceId = ""
        root.dragSourceName = ""
        root.dragSourceIsGroup = false
        root.dropTargetId = ""
        root.dropPlacement = "before"
        if (!src || !tgt || src === tgt)
            return
        if (App && App.reorderQuickCommand)
            App.reorderQuickCommand(src, tgt, place)
    }

    function cancelDrag() {
        root.dragSourceId = ""
        root.dragSourceName = ""
        root.dragSourceIsGroup = false
        root.dropTargetId = ""
        root.dropPlacement = "before"
    }

    function toggleDragSort() {
        if (root.dragging)
            root.cancelDrag()
        if (App && App.toggleQuickCommandDragSortEnabled)
            App.toggleQuickCommandDragSortEnabled()
        else if (App && App.setQuickCommandDragSortEnabled)
            App.setQuickCommandDragSortEnabled(!root.dragWanted)
    }

    // 拖拽途中若开始执行指令，丢掉虚影，不提交排序。
    onBusyChanged: {
        if (root.busy && root.dragging)
            root.cancelDrag()
    }
    onDragWantedChanged: {
        if (!root.dragWanted && root.dragging)
            root.cancelDrag()
    }
    onAnyMenuOpenChanged: if (anyMenuOpen) hideCommandPeek()
    onDraggingChanged: if (dragging) hideCommandPeek()
    onCollapsedChanged: if (collapsed) hideCommandPeek()
    onViewIndexChanged: hideCommandPeek()

    SoftShadow {
        source: plate
        level: Theme.elevCard
        radius: Theme.shapeMd
        // 收起时不要用 visible:false 切换底板 / 阴影——宿主用宽度裁切。
        // 侧栏宽度在动画时宿主把 shadowEnabled 设为 false；稳定后再缓存，
        // 终端 / 列表重绘才不会逼 DropShadow 整张重新模糊。
        visible: root.shadowEnabled && !root.collapsed && root.width > 8
        cacheShadow: root.shadowEnabled && !root.dragging
    }

    Rectangle {
        id: plate
        anchors.fill: parent
        radius: Theme.shapeMd
        // 与设备栏一致：侧栏比终端卡片低一档，避免三块白板并列。
        color: Theme.isDark ? Theme.surfaceContainerLowest : Theme.surfaceContainerLow
        border.width: 0
        // 保持挂载；关闭时由父级侧栏裁切（visible:false 会闪一下）。
        visible: true
        opacity: root.collapsed ? 0 : 1
        clip: true
        antialiasing: true

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            // ── 顶栏（40px，顶边圆角——与正文同一内容列）
            PaneHeader {
                plateRadius: plate.radius
                headerHeight: 40
                title: qsTr("指令库")
                contentLeftMargin: 10
                contentRightMargin: 6

                AppBadge {
                    text: root.commandCount + qsTr(" 条")
                    tone: "primary"
                    variant: "outline"
                    Layout.alignment: Qt.AlignVCenter
                }
                AppButton {
                    type: "text"
                    textColor: Theme.onSurfaceVariantColor
                    size: "sm"
                    icon: "plus"
                    iconOnly: true
                    implicitWidth: 28
                    implicitHeight: 28
                    Layout.alignment: Qt.AlignVCenter
                    onClicked: {
                        if (App && App.addQuickCommand)
                            App.addQuickCommand()
                    }
                    AppTooltip {
                        target: parent
                        placement: "bottom"
                        text: qsTr("新建快捷指令")
                        delayMs: 400
                    }
                }
                AppButton {
                    type: "text"
                    textColor: Theme.onSurfaceVariantColor
                    size: "sm"
                    icon: "more"
                    iconOnly: true
                    implicitWidth: 28
                    implicitHeight: 28
                    Layout.alignment: Qt.AlignVCenter
                    onClicked: headerMenu.openUnder(this)
                    AppTooltip {
                        target: parent
                        placement: "bottom"
                        text: qsTr("更多指令库操作")
                        delayMs: 400
                    }
                }
                AppButton {
                    type: "text"
                    textColor: Theme.onSurfaceVariantColor
                    size: "sm"
                    icon: "refresh"
                    iconOnly: true
                    implicitWidth: 28
                    implicitHeight: 28
                    Layout.alignment: Qt.AlignVCenter
                    onClicked: {
                        if (App && App.reloadQuickCommands)
                            App.reloadQuickCommands()
                    }
                    AppTooltip {
                        target: parent
                        placement: "bottom"
                        text: qsTr("刷新本地指令库")
                        delayMs: 400
                    }
                }
            }

            // ── 视图页签 ──────────────────────────────────────────
            // 与 header / list 同一侧 inset，避免「顶栏比内容宽一截」
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                Layout.minimumHeight: 40
                clip: false
                AppTabs {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    height: segmentedHeight
                    style: "segmented"
                    segmentedFillWidth: true
                    showAdd: false
                    model: [qsTr("指令"), qsTr("历史"), qsTr("收藏")]
                    currentIndex: root.viewIndex
                    onActivated: function (i) {
                        root.viewIndex = i
                        if (App && App.clearQuickCommandSelection)
                            App.clearQuickCommandSelection()
                        if (App && App.setQuickCommandViewIndex)
                            App.setQuickCommandViewIndex(i)
                        else if (App && App.setQuickCommandViewMode)
                            App.setQuickCommandViewMode(root.viewModeForIndex(i))
                    }
                }
            }

            // ── 搜索 ──────────────────────────────────────────────
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.controlHeightSm + 7
                AppTextField {
                    id: searchField
                    compact: true
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    anchors.topMargin: 0
                    anchors.bottomMargin: 3
                    placeholder: root.isHistory
                                 ? qsTr("搜索历史命令")
                                 : (root.isFavorites
                                    ? qsTr("搜索收藏指令")
                                    : qsTr("搜索名称、描述、命令或参数"))
                    onTextChanged: {
                        if (App && App.setQuickCommandFilter)
                            App.setQuickCommandFilter(text)
                    }
                }
            }

            // ── 选择条 ────────────────────────────────────────────
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: root.selectedCount > 0 ? 32 : 0
                visible: height > 0
                clip: true

                Behavior on Layout.preferredHeight {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
                }

                Rectangle {
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    anchors.bottomMargin: 4
                    radius: Theme.shapeXs + 1
                    color: Theme.isDark
                           ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.12)
                           : Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.08)
                    border.width: 1
                    border.color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b,
                                          Theme.isDark ? 0.28 : 0.16)

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 6
                        spacing: 6
                        Text {
                            text: qsTr("已选 %1 条").arg(root.selectedCount)
                            color: Theme.primary
                            font.pixelSize: Theme.fontCaption
                            font.weight: Font.DemiBold
                            Layout.alignment: Qt.AlignVCenter
                        }
                        Item { Layout.fillWidth: true }
                        AppButton {
                            type: "text"
                            size: "sm"
                            text: qsTr("取消")
                            implicitHeight: 24
                            Layout.alignment: Qt.AlignVCenter
                            onClicked: {
                                if (App && App.clearQuickCommandSelection)
                                    App.clearQuickCommandSelection()
                            }
                        }
                    }
                }
            }

            // ── 列表 ──────────────────────────────────────────────
            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 0
                topMargin: 2
                bottomMargin: 10
                leftMargin: 8
                rightMargin: 8
                model: root.listModel
                visible: count > 0
                boundsBehavior: Flickable.StopAtBounds
                interactive: !root.anyMenuOpen
                // 发送会写入用量 / 历史，以前还会重置模型。
                // 不要让残留的 currentIndex 把视口拽回顶部。
                currentIndex: -1
                highlightFollowsCurrentItem: false
                onContentYChanged: root.hideCommandPeek()
                onMovementStarted: root.hideCommandPeek()
                onCountChanged: root.hideCommandPeek()

                AppScrollBar {
                    flickable: list
                    vertical: true
                }

                delegate: Rectangle {
                    id: row
                    objectName: "quickCommandRow_" + itemId
                    required property string itemId
                    required property string name
                    required property string command
                    required property string group
                    required property bool isGroup
                    required property string description
                    required property int groupCount
                    required property bool expanded
                    required property bool parameterized
                    required property int intervalMs
                    required property bool favorite
                    required property bool selected
                    required property int selectionOrder
                    required property bool isHistory
                    required property int index

                    readonly property bool isDropTarget: root.dragging
                                                         && root.dropTargetId === itemId
                    readonly property bool isDragSource: root.dragging
                                                         && root.dragSourceId === itemId

                    readonly property bool isActive: !isGroup && root.activeItemId === itemId
                    readonly property bool hoverActive: rowHover.hovered && !root.anyMenuOpen
                    readonly property var peekData: ({
                        name: name,
                        description: description,
                        command: command,
                        intervalMs: intervalMs,
                        isHistory: isHistory || root.isHistory,
                        isGroup: isGroup,
                        groupCount: groupCount
                    })

                    width: list.width - list.leftMargin - list.rightMargin
                    height: isGroup ? 28 : 37
                    radius: Theme.shapeXs
                    clip: false
                    opacity: row.isDragSource ? 0.45 : 1
                    color: {
                        if (row.isDropTarget && root.dropPlacement === "into")
                            return Theme.isDark
                                   ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.18)
                                   : Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.12)
                        if (!isGroup && (selected || row.isActive))
                            return Theme.isDark
                                   ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.14)
                                   : Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.09)
                        if (row.hoverActive)
                            return Theme.itemHover
                        if (isGroup)
                            return Theme.isDark ? Qt.rgba(1, 1, 1, 0.03) : Qt.rgba(0, 0, 0, 0.02)
                        return "transparent"
                    }
                    border.width: (!isGroup && (selected || row.isActive || row.hoverActive || row.isDropTarget)) ? 1 : 0
                    border.color: (selected || row.isActive || row.isDropTarget)
                                  ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b,
                                            Theme.isDark ? 0.35 : 0.22)
                                  : Theme.outlineVariant

                    HoverHandler {
                        id: rowHover
                        onHoveredChanged: {
                            if (root.dragging || root.anyMenuOpen || cmdField.activeFocus) {
                                root.hideCommandPeek(row)
                                return
                            }
                            if (hovered)
                                peekDwell.restart()
                            else {
                                peekDwell.stop()
                                root.hideCommandPeek(row)
                            }
                        }
                    }
                    Timer {
                        id: peekDwell
                        interval: 380
                        repeat: false
                        onTriggered: {
                            if (rowHover.hovered && !root.dragging && !root.anyMenuOpen && !cmdField.activeFocus)
                                root.showCommandPeek(row, row.peekData)
                        }
                    }

                    // 放置指示线
                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: 2
                        radius: 1
                        visible: row.isDropTarget && root.dropPlacement === "before"
                        color: Theme.primary
                        z: 6
                    }
                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 2
                        radius: 1
                        visible: row.isDropTarget && root.dropPlacement === "after"
                        color: Theme.primary
                        z: 6
                    }

                    // 单击选中 · 双击发送（沿用旧版交互）
                    TapHandler {
                        acceptedButtons: Qt.LeftButton
                        enabled: !root.anyMenuOpen && !root.dragging
                        onTapped: {
                            if (isGroup) {
                                if (App && App.toggleQuickGroup)
                                    App.toggleQuickGroup(name)
                                return
                            }
                            root.selectItem(itemId)
                        }
                        onDoubleTapped: {
                            if (isGroup)
                                return
                            // 输入框内双击仍用于选词；名称/行空白处双击先保存再发送。
                            var position = cmdPlate.mapFromItem(row, point.position.x, point.position.y)
                            if (position.x >= 0 && position.x < cmdPlate.width
                                    && position.y >= 0 && position.y < cmdPlate.height)
                                return
                            var targetId = itemId
                            if (!cmdField.commitEdit())
                                return
                            cmdField.focus = false
                            root.selectItem(targetId)
                            // runItem 已经经 App.runQuickCommand 调了 submitCommand()。
                            // commandActivated 会让 main.qml 再发一次。
                            root.runItem(targetId)
                        }
                    }

                    TapHandler {
                        acceptedButtons: Qt.RightButton
                        enabled: !root.anyMenuOpen && !root.dragging
                        onTapped: {
                            if (isGroup) {
                                groupMenu.groupName = name
                                groupMenu.groupCount = groupCount
                                groupMenu.openUnder(row)
                                return
                            }
                            root.selectItem(itemId)
                            if (isHistory || root.isHistory) {
                                historyMenu.itemId = itemId
                                historyMenu.itemName = name
                                historyMenu.openUnder(row)
                                return
                            }
                            contextMenu.itemId = itemId
                            contextMenu.itemName = name
                            contextMenu.isFavorite = favorite
                            contextMenu.groupName = group
                            contextMenu.openUnder(row)
                        }
                    }

                    // 拖拽手柄（仅指令视图）。宽度 / 可见性跟 dragChrome，
                    // 忙碌或 commandRunning 时列表才不会重排。
                    MouseArea {
                        id: dragHandle
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: root.dragChrome ? 18 : 0
                        visible: root.dragChrome
                        enabled: root.dragEnabled && !root.anyMenuOpen
                        z: 4
                        cursorShape: root.dragEnabled ? Qt.SizeAllCursor : Qt.ArrowCursor
                        preventStealing: true
                        property real pressY: 0
                        property bool armed: false

                        onPressed: function (mouse) {
                            if (!root.dragEnabled) {
                                mouse.accepted = false
                                return
                            }
                            armed = true
                            pressY = mouse.y
                            mouse.accepted = true
                        }
                        onPositionChanged: function (mouse) {
                            if (!armed)
                                return
                            if (!root.dragging && Math.abs(mouse.y - pressY) > 4) {
                                var gp = mapToItem(list, mouse.x, mouse.y)
                                root.beginDrag(itemId, name, isGroup, gp.y)
                            }
                            if (root.dragging) {
                                var g = mapToItem(list, mouse.x, mouse.y)
                                // 用 ListView.indexAt 找指针下的行
                                var atY = g.y + list.contentY
                                var idx = list.indexAt(list.width / 2, atY)
                                if (idx < 0)
                                    idx = list.indexAt(list.width / 2, atY - 2)
                                if (idx >= 0) {
                                    var data = list.model
                                    // 从 contentItem 子项反查委托很容易碎；
                                    // 用 indexAt 加上行高，把这一行对应项的几何传过去。
                                    var targetItem = list.itemAtIndex(idx)
                                    if (targetItem) {
                                        var tId = targetItem.itemId
                                        var tGroup = targetItem.isGroup
                                        var rowMap = targetItem.mapToItem(list, 0, 0)
                                        root.updateDrag(g.y, tId, tGroup, rowMap.y, targetItem.height)
                                    }
                                }
                            }
                        }
                        onReleased: function (mouse) {
                            armed = false
                            if (root.dragging)
                                root.commitDrag()
                        }
                        onCanceled: {
                            armed = false
                            root.cancelDrag()
                        }

                        // 握点
                        Column {
                            anchors.centerIn: parent
                            spacing: 2
                            opacity: row.hoverActive || row.isDragSource ? 0.85 : 0.35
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

                    // 分组头
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: root.dragChrome ? 18 : 6
                        anchors.rightMargin: 8
                        spacing: 4
                        visible: isGroup

                        AppIcon {
                            name: "chevron-right"
                            size: 12
                            color: Theme.onSurfaceVariantColor
                            Layout.alignment: Qt.AlignVCenter
                            rotation: expanded ? 90 : 0
                            Behavior on rotation {
                                enabled: Theme.animationEnabled
                                NumberAnimation {
                                    duration: Theme.motionShortMs
                                    easing.type: Easing.OutCubic
                                }
                            }
                        }
                        Text {
                            text: name
                            color: Theme.onSurfaceColor
                            font.pixelSize: Theme.fontCaption
                            font.weight: Font.DemiBold
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }
                        AppBadge {
                            text: groupCount + qsTr(" 条")
                            tone: "info"
                            variant: "subtle"
                            Layout.alignment: Qt.AlignVCenter
                        }
                    }

                    // 指令行——名称 + 行内指令框（没有发送 / 编辑图标按钮）
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: root.dragChrome ? 16 : 4
                        anchors.rightMargin: 6
                        spacing: 4
                        visible: !isGroup

                        // 多选框（指令 / 收藏）
                        Item {
                            Layout.preferredWidth: root.isHistory ? 0 : 22
                            Layout.preferredHeight: 22
                            Layout.alignment: Qt.AlignVCenter
                            visible: !root.isHistory

                            Rectangle {
                                id: checkBox
                                anchors.centerIn: parent
                                width: 18
                                height: 18
                                radius: 4
                                color: selected
                                       ? Theme.primary
                                       : (Theme.isDark
                                          ? Qt.lighter(Theme.surfaceContainerHighest, 1.26)
                                          : Qt.rgba(0, 0, 0, 0.06))
                                border.width: selected ? 0 : 1
                                border.color: Theme.outlineVariant
                                Text {
                                    anchors.centerIn: parent
                                    visible: selected
                                    text: selectionOrder > 0 ? ("" + selectionOrder) : ""
                                    color: Theme.onPrimaryColor
                                    font.pixelSize: selectionOrder > 99 ? 7 : (selectionOrder > 9 ? 8 : 10)
                                    font.weight: Font.Bold
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                            }
                            MouseArea {
                                anchors.fill: parent
                                z: 5
                                preventStealing: true
                                enabled: !root.anyMenuOpen
                                onClicked: function (mouse) {
                                    mouse.accepted = true
                                    root.toggleSelect(itemId)
                                    root.activeItemId = itemId
                                }
                            }
                        }

                        AppIcon {
                            visible: favorite && !root.isHistory
                            name: "star"
                            size: 11
                            color: Theme.warning
                            Layout.alignment: Qt.AlignVCenter
                            Layout.preferredWidth: 12
                        }

                        // 名称（紧凑固定份额）
                        Text {
                            Layout.preferredWidth: Math.min(88, parent.width * 0.28)
                            Layout.maximumWidth: 100
                            Layout.alignment: Qt.AlignVCenter
                            text: name
                            color: Theme.onSurfaceColor
                            font.pixelSize: Theme.fontCaption
                            font.weight: (selected || row.isActive) ? Font.DemiBold : Font.Medium
                            elide: Text.ElideRight
                            clip: true
                        }

                        // 行内指令编辑（指令库）/ 只读框（历史）
                        Rectangle {
                            id: cmdPlate
                            Layout.fillWidth: true
                            Layout.preferredHeight: 26
                            Layout.minimumWidth: 48
                            radius: Theme.shapeXs
                            color: Theme.surfaceContainerLowest
                            border.width: cmdField.activeFocus ? 1.5 : 1
                            border.color: cmdField.activeFocus
                                          ? Theme.primary
                                          : (row.hoverActive || row.isActive
                                             ? Theme.outline
                                             : Theme.outlineVariant)
                            clip: true

                            TextInput {
                                id: cmdField
                                objectName: "quickCommandInput_" + itemId
                                anchors.fill: parent
                                anchors.leftMargin: 8
                                anchors.rightMargin: parameterized ? 22 : 8
                                verticalAlignment: TextInput.AlignVCenter
                                text: (command || "").split("\n")[0]
                                color: Theme.onSurfaceColor
                                font.pixelSize: 11
                                font.family: "Cascadia Mono, Consolas, monospace"
                                selectByMouse: true
                                clip: true
                                readOnly: root.isHistory || isHistory || root.busy || root.anyMenuOpen
                                selectionColor: Theme.primaryContainer
                                selectedTextColor: Theme.onPrimaryContainerColor
                                cursorDelegate: Rectangle {
                                    width: 1.5
                                    color: Theme.primary
                                    visible: cmdField.activeFocus && !cmdField.readOnly
                                }

                                // 模型重载时同步输入框（正在编辑时除外）
                                property string _bound: (command || "").split("\n")[0]
                                function commitEdit() {
                                    if (root.isHistory || row.isHistory || text === _bound)
                                        return true
                                    if (!text.trim().length) {
                                        // 交给 controller 弹提示；输入框回到已保存的内容
                                        root.commitInlineCommand(itemId, "")
                                        text = _bound
                                        return false
                                    }
                                    var lines = (row.command || "").split("\n")
                                    lines[0] = text
                                    var saved = root.commitInlineCommand(itemId, lines.join("\n"))
                                    if (!saved)
                                        text = _bound
                                    return saved
                                }
                                on_BoundChanged: {
                                    if (!activeFocus && text !== _bound)
                                        text = _bound
                                }

                                onActiveFocusChanged: {
                                    if (activeFocus) {
                                        root.selectItem(itemId)
                                        root.hideCommandPeek()
                                    } else
                                        commitEdit()
                                }
                                onAccepted: {
                                    var targetId = itemId
                                    if (!commitEdit())
                                        return
                                    // 回车 = 保存并发送。runItem 已经会提交。
                                    focus = false
                                    root.runItem(targetId)
                                }

                                Keys.onShortcutOverride: function (event) {
                                    if (event.key === Qt.Key_Escape && activeFocus)
                                        event.accepted = true
                                }
                                Keys.onEscapePressed: function (event) {
                                    text = _bound
                                    focus = false
                                    event.accepted = true
                                }
                            }

                            // 输入框内的参数标记
                            Text {
                                anchors.right: parent.right
                                anchors.rightMargin: 6
                                anchors.verticalCenter: parent.verticalCenter
                                visible: parameterized
                                text: qsTr("参")
                                color: Theme.primary
                                font.pixelSize: 10
                                font.weight: Font.DemiBold
                                opacity: 0.85
                            }

                            // 历史：悬停时给出「提升到指令库」的入口（没有发送 / 编辑按钮）
                            MouseArea {
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                width: 22
                                visible: root.isHistory && row.hoverActive
                                z: 3
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (App && App.promoteHistoryToLibrary)
                                        App.promoteHistoryToLibrary(itemId)
                                }
                                AppIcon {
                                    anchors.centerIn: parent
                                    name: "plus"
                                    size: 12
                                    color: Theme.primary
                                }
                            }
                        }
                    }
                }

                // 浮动的拖拽虚影标签
                Rectangle {
                    visible: root.dragging
                    z: 20
                    x: 12
                    y: Math.max(0, Math.min(list.height - height, root.dragGhostY - height / 2))
                    width: Math.min(list.width - 24, ghostLabel.implicitWidth + 20)
                    height: 26
                    radius: Theme.shapeXs
                    color: Theme.isDark
                           ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.92)
                           : Theme.primary
                    border.width: 0
                    opacity: 0.95

                    Text {
                        id: ghostLabel
                        anchors.centerIn: parent
                        text: root.dragSourceName || qsTr("移动")
                        color: Theme.onPrimaryColor
                        font.pixelSize: Theme.fontCaption
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                        width: parent.width - 16
                        horizontalAlignment: Text.AlignHCenter
                    }
                }
            }

            // ── 空状态 ────────────────────────────────────────────
            Column {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: list.count === 0
                spacing: 10
                topPadding: 36
                leftPadding: 16
                rightPadding: 16

                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 48
                    height: 48
                    radius: 14
                    color: Theme.isDark
                           ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.14)
                           : Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.08)
                    AppIcon {
                        anchors.centerIn: parent
                        name: root.isHistory ? "history" : (root.isFavorites ? "star" : "list")
                        size: 22
                        color: Theme.primary
                    }
                }

                Text {
                    width: parent.width - 32
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: {
                        if (searchField.text && searchField.text.length)
                            return qsTr("没有匹配的指令")
                        if (root.isHistory)
                            return qsTr("暂无历史命令\n执行快捷指令后会出现在这里")
                        if (root.isFavorites)
                            return qsTr("暂无收藏\n右键指令可加入收藏")
                        return qsTr("指令库为空")
                    }
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                }
                Text {
                    width: parent.width - 32
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    visible: !(searchField.text && searchField.text.length)
                             && root.isCommands
                    text: qsTr("点面板里的新建，或从菜单导入指令库")
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: Theme.space2
                    visible: root.isCommands && !(searchField.text && searchField.text.length)
                    AppButton {
                        type: "filled"
                        size: "sm"
                        text: qsTr("新建指令")
                        icon: "plus"
                        onClicked: {
                            if (App && App.addQuickCommand)
                                App.addQuickCommand()
                        }
                        AppTooltip {
                            target: parent
                            text: qsTr("创建一条新的快捷指令")
                            delayMs: 400
                        }
                    }
                    AppButton {
                        type: "outlined"
                        size: "sm"
                        text: qsTr("导入指令库")
                        icon: "upload"
                        onClicked: {
                            if (App && App.importQuickCommands)
                                App.importQuickCommands()
                        }
                    }
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 8
                    visible: root.isHistory && root.commandCount > 0
                    AppButton {
                        type: "outlined"
                        size: "sm"
                        text: qsTr("清空历史")
                        icon: "trash"
                        onClicked: {
                            if (App && App.clearHistoryCommands)
                                App.clearHistoryCommands()
                        }
                        AppTooltip {
                            target: parent
                            text: qsTr("清空本机历史命令记录")
                            delayMs: 400
                        }
                    }
                }
            }

            // ── 批量条 ────────────────────────────────────────────
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: root.selectedCount > 0 && !root.isHistory ? 48 : 0
                visible: height > 0
                clip: true

                Behavior on Layout.preferredHeight {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
                }

                Rectangle {
                    anchors.fill: parent
                    color: Theme.isDark ? Theme.surfaceContainerLow : Theme.surfaceContainer
                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: 1
                        color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(0, 0, 0, 0.04)
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 8

                        Text {
                            text: qsTr("已选 %1 条，将按选择顺序执行").arg(root.selectedCount)
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }
                        AppButton {
                            type: "outlined"
                            size: "sm"
                            text: qsTr("循环")
                            icon: "refresh"
                            enabled: !root.busy && root.selectedCount > 0
                            Layout.preferredWidth: 72
                            onClicked: {
                                if (App && App.configureLoopSendForSelection)
                                    App.configureLoopSendForSelection()
                            }
                            AppTooltip {
                                target: parent
                                text: qsTr("为每条命令单独设置间隔后再循环")
                                delayMs: 400
                            }
                        }
                        AppButton {
                            type: "outlined"
                            size: "sm"
                            text: qsTr("定时")
                            icon: "clock"
                            enabled: !root.busy && root.selectedCount > 0
                            Layout.preferredWidth: 72
                            onClicked: {
                                if (App && App.configureScheduledSendForSelection)
                                    App.configureScheduledSendForSelection()
                            }
                            AppTooltip {
                                target: parent
                                text: qsTr("为已选指令设置开始时间，到点自动发送")
                                delayMs: 400
                            }
                        }
                        AppButton {
                            type: "filled"
                            size: "sm"
                            text: qsTr("顺序执行")
                            icon: "play"
                            enabled: !root.busy && root.selectedCount > 0
                            Layout.preferredWidth: 108
                            onClicked: {
                                if (App && App.runSelectedQuickCommands)
                                    App.runSelectedQuickCommands()
                            }
                            AppTooltip {
                                target: parent
                                text: qsTr("按勾选先后执行已选指令")
                                delayMs: 400
                            }
                        }
                    }
                }
            }
        }
    }

    // 与终端和设备栏共用根组件外沿描边，避免内容层盖住底板边框。
    Rectangle {
        anchors.fill: parent
        radius: Theme.shapeMd
        color: "transparent"
        border.width: 1
        border.color: Theme.cardOutline
        antialiasing: true
        z: 10
        enabled: false
    }

    // ── 菜单（放在 ListView 外面）─────────────────────────────────

    AppMenu {
        id: headerMenu
        menuWidth: 200
        AppMenuItem {
            text: qsTr("新建指令")
            icon: "plus"
            closeTarget: headerMenu
            onTriggered: if (App && App.addQuickCommand) App.addQuickCommand()
        }
        AppMenuItem {
            text: qsTr("新建分组")
            icon: "folder-open"
            closeTarget: headerMenu
            onTriggered: if (App && App.addQuickCommandGroup) App.addQuickCommandGroup()
        }
        AppMenuItem {
            text: qsTr("导入指令库")
            icon: "upload"
            closeTarget: headerMenu
            onTriggered: if (App && App.importQuickCommands) App.importQuickCommands()
        }
        AppMenuItem {
            text: qsTr("导出指令库")
            icon: "export"
            closeTarget: headerMenu
            onTriggered: if (App && App.exportQuickCommands) App.exportQuickCommands()
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: {
                if (!root.dragWanted)
                    return qsTr("开启拖拽排序")
                if (!root.isCommands)
                    return qsTr("关闭拖拽排序（仅指令视图）")
                if (searchField.text && searchField.text.length)
                    return qsTr("关闭拖拽排序（清空搜索后可用）")
                if (root.busy)
                    return qsTr("关闭拖拽排序（执行中暂不可用）")
                return qsTr("关闭拖拽排序")
            }
            icon: "sort"
            closeTarget: headerMenu
            onTriggered: root.toggleDragSort()
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: qsTr("清空历史")
            icon: "history"
            closeTarget: headerMenu
            enabled: root.isHistory || root.commandCount > 0
            onTriggered: if (App && App.clearHistoryCommands) App.clearHistoryCommands()
        }
        AppMenuItem {
            text: qsTr("清空收藏")
            icon: "star"
            closeTarget: headerMenu
            destructive: true
            onTriggered: if (App && App.clearFavoriteCommands) App.clearFavoriteCommands()
        }
    }

    AppMenu {
        id: contextMenu
        menuWidth: 220
        property string itemId: ""
        property string itemName: ""
        property bool isFavorite: false
        property string groupName: ""

        AppMenuItem {
            text: qsTr("执行")
            icon: "play"
            closeTarget: contextMenu
            onTriggered: root.runItem(contextMenu.itemId)
        }
        AppMenuItem {
            text: root.selectedCount > 1 && root.itemIsSelected(contextMenu.itemId)
                  ? qsTr("循环发送所选 %1 条").arg(root.selectedCount)
                  : qsTr("循环发送")
            icon: "refresh"
            closeTarget: contextMenu
            enabled: !root.busy
            onTriggered: root.loopItem(contextMenu.itemId)
        }
        AppMenuItem {
            text: root.selectedCount > 1 && root.itemIsSelected(contextMenu.itemId)
                  ? qsTr("分别定时所选 %1 条").arg(root.selectedCount)
                  : qsTr("定时发送")
            icon: "clock"
            closeTarget: contextMenu
            enabled: !root.busy
            onTriggered: root.scheduleItem(contextMenu.itemId)
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: qsTr("编辑")
            icon: "edit"
            closeTarget: contextMenu
            onTriggered: root.editItem(contextMenu.itemId)
        }
        AppMenuItem {
            text: qsTr("克隆指令")
            icon: "copy"
            closeTarget: contextMenu
            onTriggered: root.cloneItem(contextMenu.itemId)
        }
        AppMenuItem {
            text: contextMenu.isFavorite ? qsTr("取消收藏") : qsTr("收藏")
            icon: "star"
            closeTarget: contextMenu
            onTriggered: root.toggleFavorite(contextMenu.itemId)
        }
        AppMenuItem {
            text: qsTr("在本组新建")
            icon: "plus"
            closeTarget: contextMenu
            onTriggered: {
                if (App && App.addQuickCommandToGroup)
                    App.addQuickCommandToGroup(contextMenu.groupName)
            }
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: qsTr("删除")
            icon: "trash"
            destructive: true
            closeTarget: contextMenu
            onTriggered: root.deleteItem(contextMenu.itemId)
        }
    }

    AppMenu {
        id: historyMenu
        menuWidth: 196
        property string itemId: ""
        property string itemName: ""

        AppMenuItem {
            text: qsTr("发送")
            icon: "play"
            closeTarget: historyMenu
            onTriggered: root.runItem(historyMenu.itemId)
        }
        AppMenuItem {
            text: qsTr("加入指令库")
            icon: "plus"
            closeTarget: historyMenu
            onTriggered: {
                if (App && App.promoteHistoryToLibrary)
                    App.promoteHistoryToLibrary(historyMenu.itemId)
            }
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: qsTr("删除这条历史")
            icon: "trash"
            destructive: true
            closeTarget: historyMenu
            onTriggered: {
                if (App && App.deleteHistoryCommand)
                    App.deleteHistoryCommand(historyMenu.itemId)
            }
        }
        AppMenuItem {
            text: qsTr("清空历史")
            icon: "trash"
            destructive: true
            closeTarget: historyMenu
            onTriggered: {
                if (App && App.clearHistoryCommands)
                    App.clearHistoryCommands()
            }
        }
    }

    AppMenu {
        id: groupMenu
        menuWidth: 220
        property string groupName: ""
        property int groupCount: 0

        AppMenuItem {
            text: qsTr("批量发送本分组")
            icon: "play"
            closeTarget: groupMenu
            onTriggered: {
                if (App && App.runQuickCommandGroup)
                    App.runQuickCommandGroup(groupMenu.groupName)
            }
        }
        AppMenuItem {
            text: qsTr("循环发送本分组")
            icon: "refresh"
            closeTarget: groupMenu
            enabled: !root.busy
            onTriggered: {
                if (App && App.configureLoopSendForGroup)
                    App.configureLoopSendForGroup(groupMenu.groupName)
            }
        }
        AppMenuItem {
            text: qsTr("分别定时本分组")
            icon: "clock"
            closeTarget: groupMenu
            enabled: !root.busy
            onTriggered: {
                if (App && App.configureScheduledSendForGroup)
                    App.configureScheduledSendForGroup(groupMenu.groupName)
            }
        }
        AppMenuItem {
            text: qsTr("全选本分组")
            icon: "select-all"
            closeTarget: groupMenu
            onTriggered: {
                if (App && App.selectQuickCommandGroup)
                    App.selectQuickCommandGroup(groupMenu.groupName)
            }
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: qsTr("在本组添加指令")
            icon: "plus"
            closeTarget: groupMenu
            onTriggered: {
                if (App && App.addQuickCommandToGroup)
                    App.addQuickCommandToGroup(groupMenu.groupName)
            }
        }
        AppMenuItem {
            text: qsTr("新建分组")
            icon: "folder-open"
            closeTarget: groupMenu
            onTriggered: {
                if (App && App.addQuickCommandGroup)
                    App.addQuickCommandGroup()
            }
        }
        AppMenuItem {
            text: qsTr("分组改名")
            icon: "edit"
            closeTarget: groupMenu
            onTriggered: {
                if (App && App.renameQuickCommandGroup)
                    App.renameQuickCommandGroup(groupMenu.groupName)
            }
        }
        AppMenuSeparator { }
        AppMenuItem {
            text: qsTr("删除分组")
            icon: "trash"
            destructive: true
            closeTarget: groupMenu
            onTriggered: {
                if (App && App.deleteQuickCommandGroup)
                    App.deleteQuickCommandGroup(groupMenu.groupName)
            }
        }
    }

    Item {
        id: cmdPeek
        z: 2600
        visible: false
        width: peekPlate.implicitWidth
        height: peekPlate.implicitHeight
        opacity: 1

        property var sourceItem: null
        property var rowData: null
        property int hideGen: 0
        property string arrowEdge: "left"

        readonly property string peekName: rowData && rowData.name ? ("" + rowData.name) : ""
        readonly property string peekDescription: rowData && rowData.description ? ("" + rowData.description) : ""
        readonly property string peekCommand: rowData && rowData.command ? ("" + rowData.command) : ""
        readonly property bool peekIsGroup: !!(rowData && rowData.isGroup)
        readonly property bool peekIsHistory: !!(rowData && rowData.isHistory)
        readonly property int peekGroupCount: rowData && rowData.groupCount ? rowData.groupCount : 0
        readonly property string peekInterval: {
            if (peekIsGroup)
                return qsTr("%1 条指令").arg(peekGroupCount)
            if (peekIsHistory)
                return qsTr("历史命令")
            return qsTr("发送间隔：%1").arg(root.intervalLabel(rowData ? rowData.intervalMs : 0))
        }

        function overlayHost() {
            if (root.Window && root.Window.window)
                return root.Window.window.contentItem
            return root
        }

        function showFor(item, data) {
            hideTimer.stop()
            sourceItem = item
            rowData = data
            var host = overlayHost()
            if (host && parent !== host)
                parent = host
            visible = true
            Qt.callLater(reposition)
        }

        function hideFrom(item) {
            if (peekHover.hovered)
                return
            if (item && sourceItem && item !== sourceItem)
                return
            hideGen += 1
            hideTimer.restart()
        }

        function hideNow() {
            hideTimer.stop()
            hideGen += 1
            visible = false
            sourceItem = null
            rowData = null
        }

        function reposition() {
            if (!visible || !sourceItem)
                return
            var host = overlayHost()
            if (!host)
                return
            if (parent !== host)
                parent = host
            var pw = width
            var ph = height
            var margin = 10
            var overlap = 10
            var tl = sourceItem.mapToItem(host, 0, 0)
            var preferLeft = Qt.point(tl.x - pw + overlap, tl.y)
            var preferRight = Qt.point(tl.x + sourceItem.width - overlap, tl.y)
            var pt = preferLeft
            if (preferLeft.x < margin && preferRight.x + pw <= host.width - margin)
                pt = preferRight
            else if (preferLeft.x < margin)
                pt = preferRight
            pt.x = Math.max(margin, Math.min(pt.x, host.width - pw - margin))
            pt.y = Math.max(margin, Math.min(pt.y, host.height - ph - margin))
            x = pt.x
            y = pt.y
            arrowEdge = pt.x < tl.x ? "left" : "right"
        }

        onWidthChanged: if (visible) reposition()
        onHeightChanged: if (visible) reposition()
        onVisibleChanged: if (visible) reposition()

        Timer {
            id: hideTimer
            interval: 220
            repeat: false
            onTriggered: {
                if (!cmdPeek.visible)
                    return
                cmdPeek.visible = false
                cmdPeek.sourceItem = null
                cmdPeek.rowData = null
            }
        }

        HoverHandler {
            id: peekHover
            onHoveredChanged: {
                if (hovered)
                    hideTimer.stop()
                else
                    cmdPeek.hideFrom(cmdPeek.sourceItem)
            }
        }

        SoftShadow {
            source: peekPlate
            level: Theme.elevRaised
            compact: true
            cacheShadow: false
        }

        Rectangle {
            id: peekPlate
            implicitWidth: Math.min(420, Math.max(260, peekCol.implicitWidth + Theme.space4 * 2))
            implicitHeight: peekCol.implicitHeight + Theme.space3 * 2
            width: implicitWidth
            height: implicitHeight
            radius: Theme.shapeXs
            color: Theme.surfaceContainerLowest
            border.width: 0
            antialiasing: true

            Rectangle {
                anchors.fill: parent
                anchors.margins: -1
                z: -1
                radius: parent.radius + 1
                color: Theme.isDark
                       ? Qt.rgba(0, 0, 0, 0.35)
                       : Qt.rgba(0, 0, 0, 0.08)
                opacity: 0.9
            }

            Column {
                id: peekCol
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: Theme.space3
                anchors.leftMargin: Theme.space4
                anchors.rightMargin: Theme.space4
                spacing: 6
                width: 320

                Text {
                    width: parent.width
                    text: cmdPeek.peekName || qsTr("快捷指令")
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    visible: cmdPeek.peekDescription.length > 0
                    text: cmdPeek.peekDescription
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontCaption
                    wrapMode: Text.WordWrap
                    maximumLineCount: 4
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    text: cmdPeek.peekInterval
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                }
                Rectangle {
                    width: parent.width
                    visible: !cmdPeek.peekIsGroup && cmdPeek.peekCommand.length > 0
                    implicitHeight: cmdLab.implicitHeight + 14
                    radius: Theme.shapeXs
                    color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.04) : Qt.rgba(0, 0, 0, 0.04)

                    Text {
                        id: cmdLab
                        anchors.fill: parent
                        anchors.margins: 7
                        text: cmdPeek.peekCommand
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontCaption
                        font.family: "Cascadia Mono, Consolas, monospace"
                        wrapMode: Text.WrapAnywhere
                        maximumLineCount: 12
                        elide: Text.ElideRight
                    }
                }
            }
        }

        Rectangle {
            id: cmdPeekCaret
            width: 8
            height: 8
            rotation: 45
            color: peekPlate.color
            border.width: 0
            antialiasing: true
            z: -1

            states: [
                State {
                    when: cmdPeek.arrowEdge === "left"
                    PropertyChanges {
                        target: cmdPeekCaret
                        x: peekPlate.width - width / 2 - 1
                        y: 14
                    }
                },
                State {
                    when: cmdPeek.arrowEdge === "right"
                    PropertyChanges {
                        target: cmdPeekCaret
                        x: -width / 2 + 1
                        y: 14
                    }
                }
            ]
        }
    }
}
