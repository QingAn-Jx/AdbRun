import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import "../Components"

/**
 * 贴着光标的指令库补全（Tab）。
 *
 * 由键盘唤起：进出都不做动画（tool-ui-motion）。
 * 不透明底板，挂到 Window.contentItem，满足第 11 节可见性。
 * 不抢走终端焦点，按键仍由 TerminalPaintItem 处理。
 */
Item {
    id: root

    property int menuWidth: 420
    property int selectedIndex: 0
    property bool opened: false
    property var _lastTargetItem: null
    property real _lastX: 0
    property real _lastY: 0
    property var _host: null
    property bool _shadowReady: false

    readonly property int padding: Theme.space2
    readonly property int rowH: Theme.controlHeightSm
    readonly property int maxVisibleRows: 8
    readonly property int hintH: 22
    readonly property int _listH: {
        var n = Math.min(Math.max(hitModel.count, 1), root.maxVisibleRows)
        return n * root.rowH
    }
    readonly property int _panelHeight: root.padding * 2 + root._listH + root.hintH

    signal accepted(var item)
    signal closed()

    objectName: "CommandCompletePopup"
    visible: false
    enabled: false
    clip: false
    z: 5000
    width: (opened || visible) ? menuWidth : 0
    height: (opened || visible) ? _panelHeight : 0
    opacity: 1
    implicitWidth: 0
    implicitHeight: 0

    ListModel {
        id: hitModel
    }

    function hostItem() {
        if (typeof Window !== "undefined" && Window.window && Window.window.contentItem)
            return Window.window.contentItem
        var p = root.parent
        while (p && p.parent)
            p = p.parent
        return p
    }

    function setItems(hits) {
        var keepId = ""
        if (root.selectedIndex >= 0 && root.selectedIndex < hitModel.count) {
            var cur = hitModel.get(root.selectedIndex)
            if (cur)
                keepId = String(cur.itemId || "")
        }
        hitModel.clear()
        if (!hits || hits.length === undefined)
            return
        var keepAt = 0
        for (var i = 0; i < hits.length; i++) {
            var h = hits[i] || {}
            var nid = String(h.id || "")
            hitModel.append({
                itemId: nid,
                label: String(h.label || ""),
                command: String(h.command || ""),
                group: String(h.group || ""),
                parameterized: !!h.parameterized,
                isComposite: !!h.composite,
                fromHistory: !!h.fromHistory,
                lineCount: Number(h.lineCount || 1)
            })
            if (keepId && nid === keepId)
                keepAt = i
        }
        root.selectedIndex = keepAt
        Qt.callLater(function () {
            if (root.opened)
                listFlick.ensureVisible(root.selectedIndex)
        })
    }

    function currentItem() {
        if (root.selectedIndex < 0 || root.selectedIndex >= hitModel.count)
            return null
        var row = hitModel.get(root.selectedIndex)
        if (!row)
            return null
        return {
            id: row.itemId,
            label: row.label,
            command: row.command,
            group: row.group,
            parameterized: row.parameterized,
            composite: row.isComposite,
            fromHistory: row.fromHistory,
            lineCount: row.lineCount
        }
    }

    function cycle(direction) {
        var n = hitModel.count
        if (n <= 0)
            return
        var step = direction < 0 ? -1 : 1
        root.selectedIndex = (root.selectedIndex + step + n) % n
        listFlick.ensureVisible(root.selectedIndex)
    }

    function menuPositionAtCursor(targetItem, localX, localY) {
        var host = root.hostItem()
        if (!host || !targetItem)
            return Qt.point(0, 0)
        var mapped = targetItem.mapToItem(host, localX || 0, localY || 0)
        var h = Math.max(root._panelHeight, root.padding * 2 + root.rowH)
        var w = Math.max(root.menuWidth, root.width)
        var margin = 8
        var x = mapped.x
        var y = mapped.y
        if (x + w > host.width - margin)
            x = mapped.x - w
        if (x < margin)
            x = margin
        if (x + w > host.width - margin)
            x = Math.max(margin, host.width - w - margin)
        if (y + h > host.height - margin)
            y = mapped.y - h - 4
        if (y < margin)
            y = margin
        if (y + h > host.height - margin)
            y = Math.max(margin, host.height - h - margin)
        return Qt.point(x, y)
    }

    function reposition() {
        if (!root._lastTargetItem || !root.opened)
            return
        if (root._lastTargetItem.visible === false) {
            root.close()
            return
        }
        var point = root.menuPositionAtCursor(root._lastTargetItem, root._lastX, root._lastY)
        root.x = point.x
        root.y = point.y
    }

    function openAtCaret(targetItem) {
        if (!targetItem || targetItem.caretAnchor === undefined)
            return
        var caret = targetItem.caretAnchor()
        var lx = caret && caret.x !== undefined ? caret.x : 0
        var ly = caret && caret.y !== undefined
                 ? (caret.y + (caret.height || 18) + 4)
                 : 0
        root._lastTargetItem = targetItem
        root._lastX = lx
        root._lastY = ly
        var host = root.hostItem()
        if (!host)
            return
        if (!root._shadowReady)
            root._shadowReady = true
        root._host = host
        if (root.parent !== host)
            root.parent = host
        if (dismissLayer.parent !== host)
            dismissLayer.parent = host
        dismissLayer.x = 0
        dismissLayer.y = 0
        dismissLayer.width = host.width
        dismissLayer.height = host.height
        dismissLayer.z = root.z - 1
        dismissLayer.visible = true
        var point = root.menuPositionAtCursor(targetItem, lx, ly)
        root.x = point.x
        root.y = point.y
        root.enabled = true
        root.opened = true
        root.visible = true
        root.opacity = 1
        Qt.callLater(function () {
            if (root.opened)
                root.reposition()
        })
    }

    function _detach() {
        root.opened = false
        root.enabled = false
        dismissLayer.visible = false
        if (dismissLayer.parent !== root)
            dismissLayer.parent = root
        root._host = null
    }

    function close() {
        if (!root.opened && !root.visible)
            return
        root._detach()
        root.visible = false
        root.closed()
    }

    function closeNow() {
        root.close()
    }

    Item {
        id: dismissLayer
        objectName: "CommandCompleteDismiss"
        visible: false
        z: 4999
        x: 0
        y: 0
        width: parent ? parent.width : 0
        height: parent ? parent.height : 0

        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            hoverEnabled: true
            preventStealing: true
            onPressed: function (mouse) {
                root.close()
                mouse.accepted = true
            }
        }
    }

    Connections {
        target: root.Window.window
        enabled: root.opened
        function onWidthChanged() { if (root.opened) root.reposition() }
        function onHeightChanged() { if (root.opened) root.reposition() }
        function onActiveChanged() {
            if (root.opened && root.Window.window && !root.Window.window.active)
                root.close()
        }
        function onVisibilityChanged() {
            if (!root.opened)
                return
            var v = root.Window.window ? root.Window.window.visibility : 0
            if (v === Window.Hidden || v === Window.Minimized || v === 0 || v === 3)
                root.close()
            else
                root.reposition()
        }
    }

    Connections {
        target: root._host
        enabled: root.opened && root._host !== null
        ignoreUnknownSignals: true
        function onWidthChanged() {
            if (!root.opened || !root._host)
                return
            dismissLayer.width = root._host.width
            root.reposition()
        }
        function onHeightChanged() {
            if (!root.opened || !root._host)
                return
            dismissLayer.height = root._host.height
            root.reposition()
        }
    }

    Loader {
        id: shadowLoader
        active: root._shadowReady && (root.opened || root.visible)
        sourceComponent: Component {
            SoftShadow {
                source: bgPanel
                level: 3
                compact: false
                cacheShadow: false
            }
        }
    }

    Rectangle {
        id: bgPanel
        anchors.fill: parent
        radius: Theme.shapeSm
        color: Theme.isDark ? Theme.surfaceContainerHigh : Theme.surfaceContainerLowest
        border.width: 1
        border.color: Theme.isDark
                      ? Qt.rgba(1, 1, 1, 0.10)
                      : Qt.rgba(0, 0, 0, 0.08)
        antialiasing: true
        opacity: 1
        visible: root.opened || root.visible
        z: 0
    }

    Column {
        id: bodyCol
        x: root.padding
        y: root.padding
        z: 1
        width: Math.max(0, root.menuWidth - root.padding * 2)
        spacing: 0
        visible: true
        opacity: 1

        Flickable {
            id: listFlick
            width: parent.width
            height: root._listH
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            interactive: hitModel.count > root.maxVisibleRows
            contentWidth: width
            contentHeight: hitColumn.height

            function ensureVisible(index) {
                var y = index * root.rowH
                if (y < contentY)
                    contentY = y
                else if (y + root.rowH > contentY + height)
                    contentY = Math.max(0, y + root.rowH - height)
            }

            Column {
                id: hitColumn
                width: listFlick.width
                spacing: 0

                Repeater {
                    model: hitModel
                    delegate: Rectangle {
                        width: hitColumn.width
                        height: root.rowH
                        radius: Theme.shapeXs
                        color: {
                            if (index === root.selectedIndex)
                                return Theme.isDark
                                       ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.22)
                                       : Theme.primaryContainer
                            if (rowMa.containsMouse)
                                return Theme.itemHover
                            return "transparent"
                        }

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: Theme.space2
                            anchors.rightMargin: Theme.space2
                            spacing: Theme.space2

                            Text {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.minimumWidth: 48
                                text: command
                                color: index === root.selectedIndex
                                       ? (Theme.isDark ? Theme.onSurfaceColor : Theme.onPrimaryContainerColor)
                                       : Theme.onSurfaceColor
                                font.pixelSize: Theme.fontLabel
                                font.family: "Cascadia Mono, Consolas, monospace"
                                elide: Text.ElideRight
                                verticalAlignment: Text.AlignVCenter
                            }

                            Text {
                                Layout.fillHeight: true
                                text: {
                                    var bits = []
                                    if (label && label !== command)
                                        bits.push(label)
                                    if (fromHistory)
                                        bits.push("历史")
                                    if (isComposite)
                                        bits.push("复合 " + Math.max(1, lineCount) + " 条")
                                    if (parameterized)
                                        bits.push("参数")
                                    return bits.join(" · ")
                                }
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                verticalAlignment: Text.AlignVCenter
                                visible: text.length > 0
                            }
                        }

                        MouseArea {
                            id: rowMa
                            anchors.fill: parent
                            hoverEnabled: true
                            onEntered: root.selectedIndex = index
                            onClicked: {
                                root.selectedIndex = index
                                var item = root.currentItem()
                                if (item)
                                    root.accepted(item)
                            }
                        }
                    }
                }
            }
        }

        Text {
            width: parent.width
            height: root.hintH
            text: "Tab 切换 · Enter 发送 · Esc 关闭"
            color: Theme.onSurfaceVariantColor
            font.pixelSize: Theme.fontCaption
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }
}
