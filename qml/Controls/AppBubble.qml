import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import "../Components"

/**
 * 气泡 / 弹出卡片——比 tooltip 更完整：标题、正文、语气、操作。
 * 不透明表面（welcome-dna / craft：不要亚克力菜单残影）。
 *
 * API：
 *   openUnder(targetItem, xOffset?, yOffset?)
 *   openAt(x, y)          // 父级坐标
 *   close()
 *
 * 属性：
 *   title, message, tone（info|success|warning|danger|primary）
 *   placement: below | above | right | left（靠近边缘自动翻转）
 *   primaryAction / secondaryAction 文案（空 = 隐藏）
 *
 * 信号：
 *   primaryClicked() / secondaryClicked() / closed()
 */
Item {
    id: root
    z: 2400

    property string title: ""
    property string message: ""
    property string tone: "info"
    /** 取值：below | above | right | left */
    property string placement: "below"
    property string primaryAction: ""
    property string secondaryAction: ""
    property int maxWidth: 300
    property int gap: 10
    property bool modal: false
    property bool open: false

    property var _anchor: null
    property real _xo: 0
    property real _yo: 0
    property string _edge: "below"
    /** 打开时挂到宿主 contentItem（关闭层 + 逃出裁剪）。 */
    property var _host: null

    signal primaryClicked()
    signal secondaryClicked()
    signal closed()

    readonly property color accent: {
        if (tone === "success") return Theme.success
        if (tone === "warning") return Theme.warning
        if (tone === "danger") return Theme.danger
        if (tone === "primary") return Theme.primary
        return Theme.info
    }
    readonly property string glyph: {
        if (tone === "success") return "✓"
        if (tone === "warning") return "!"
        if (tone === "danger") return "×"
        return "i"
    }

    visible: open
    width: plate.implicitWidth
    height: plate.implicitHeight
    opacity: open ? 1 : 0

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutQuad }
    }

    function windowHost() {
        if (_anchor && _anchor.Window && _anchor.Window.window)
            return _anchor.Window.window.contentItem
        if (parent && parent.Window && parent.Window.window)
            return parent.Window.window.contentItem
        if (typeof Overlay !== "undefined" && Overlay.overlay)
            return Overlay.overlay
        return parent
    }

    function openUnder(targetItem, xOffset, yOffset) {
        _anchor = targetItem || null
        _xo = (xOffset !== undefined && xOffset !== null) ? xOffset : 0
        _yo = (yOffset !== undefined && yOffset !== null) ? yOffset : 0
        open = true
        Qt.callLater(reposition)
    }

    function openAt(px, py) {
        _anchor = null
        x = px
        y = py
        open = true
        Qt.callLater(function () {
            var host = windowHost()
            if (host && parent !== host)
                parent = host
            _host = host
            _syncDismissLayer()
        })
    }

    function close() {
        if (!open)
            return
        open = false
        closed()
    }

    function _syncDismissLayer() {
        var host = _host || windowHost()
        if (!host)
            return
        if (dismissLayer.parent !== host)
            dismissLayer.parent = host
        dismissLayer.z = root.z - 1
        // 气泡要压在全窗口关闭捕获层上面
        if (root.parent === host && root.z <= dismissLayer.z)
            root.z = dismissLayer.z + 1
    }

    function reposition() {
        if (!open)
            return
        var host = windowHost()
        if (!host || !_anchor) {
            // 没有锚点就保持当前 x/y
            return
        }

        // 挂到窗口 contentItem 上，弹出层才能逃出裁剪
        if (parent !== host)
            parent = host
        _host = host
        _syncDismissLayer()

        var pw = plate.implicitWidth
        var ph = plate.implicitHeight
        var margin = 8
        var prefer = placement

        var tl = _anchor.mapToItem(host, 0, 0)
        var aw = _anchor.width
        var ah = _anchor.height
        var cx = tl.x + aw / 2
        var cy = tl.y + ah / 2

        function posFor(edge) {
            if (edge === "above")
                return Qt.point(cx - pw / 2, tl.y - ph - gap)
            if (edge === "right")
                return Qt.point(tl.x + aw + gap, cy - ph / 2)
            if (edge === "left")
                return Qt.point(tl.x - pw - gap, cy - ph / 2)
            // 下方
            return Qt.point(cx - pw / 2, tl.y + ah + gap)
        }

        function fits(pt) {
            return pt.x >= margin
                && pt.y >= margin
                && pt.x + pw <= host.width - margin
                && pt.y + ph <= host.height - margin
        }

        var order = [prefer, "below", "above", "right", "left"]
        var seen = {}
        var chosen = prefer
        var pt = posFor(prefer)
        for (var i = 0; i < order.length; i++) {
            var e = order[i]
            if (seen[e])
                continue
            seen[e] = true
            var tryPt = posFor(e)
            if (fits(tryPt)) {
                chosen = e
                pt = tryPt
                break
            }
        }

        pt.x = Math.max(margin, Math.min(pt.x, host.width - pw - margin))
        pt.y = Math.max(margin, Math.min(pt.y, host.height - ph - margin))
        x = pt.x
        y = pt.y
        _edge = chosen
    }

    onOpenChanged: {
        if (open) {
            Qt.callLater(reposition)
            Qt.callLater(_syncDismissLayer)
            forceActiveFocus()
        } else {
            // 卸下关闭层，关闭后绝不能挡住点击
            dismissLayer.parent = root
            _host = null
        }
    }

    onWidthChanged: if (open) reposition()
    onHeightChanged: if (open) reposition()
    onMessageChanged: if (open) Qt.callLater(reposition)
    onTitleChanged: if (open) Qt.callLater(reposition)

    // 全窗口外部关闭（打开时改挂到宿主）。
    // 不能在 root 的浮动兄弟上用 anchors.fill——父级还是页面 Flickable 时
    // 会坏掉，并留下死区。
    MouseArea {
        id: dismissLayer
        x: 0
        y: 0
        width: parent ? parent.width : 0
        height: parent ? parent.height : 0
        z: 2399
        enabled: root.open
        visible: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        // 只盖住宿主，点击才能落到气泡底板的子项（关闭 / 操作）；
        // 底板是这层上面的兄弟。
        propagateComposedEvents: false
        onPressed: function (mouse) {
            // 按下落在气泡底板上就忽略（z 序正确时不该发生，
            // 但要防改挂竞态）。
            if (root.contains(Qt.point(mouse.x - root.x, mouse.y - root.y))) {
                mouse.accepted = false
                return
            }
            root.close()
        }
        onWheel: function (wheel) { wheel.accepted = true }
    }

    SoftShadow {
        source: plate
        level: 3
        compact: true
    }

    Rectangle {
        id: plate
        anchors.left: parent.left
        anchors.top: parent.top
        implicitWidth: Math.min(root.maxWidth,
                                Math.max(200, bodyCol.implicitWidth + Theme.space4 * 2))
        implicitHeight: bodyCol.implicitHeight + Theme.space3 * 2
        radius: Theme.shapeSm
        // 柔和语气底板（强调色罩烘进填充）——没有细线
        color: {
            var base = Theme.surfaceContainerLowest
            var a = root.accent
            var t = Theme.isDark ? 0.14 : 0.07
            return Qt.rgba(
                base.r * (1 - t) + a.r * t,
                base.g * (1 - t) + a.g * t,
                base.b * (1 - t) + a.b * t,
                1.0
            )
        }
        border.width: 0
        antialiasing: true
        clip: false
        // 挡住底板上的点击，避免穿透到 dismissLayer
        // （底板是 root 的子项；root 在 dismissLayer 上面）
        z: 1

        // 左侧强调条（语气提示，不要外描边）
        Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.margins: 8
            width: 3
            radius: 1.5
            color: root.accent
        }

        ColumnLayout {
            id: bodyCol
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.leftMargin: Theme.space4 + 6
            anchors.rightMargin: Theme.space3
            anchors.topMargin: Theme.space3
            anchors.bottomMargin: Theme.space3
            spacing: Theme.space2
            width: Math.min(root.maxWidth - Theme.space4 * 2, 280)

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.space2

                Rectangle {
                    Layout.preferredWidth: 26
                    Layout.preferredHeight: 26
                    radius: 13
                    color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b,
                                   Theme.isDark ? 0.22 : 0.12)
                    Text {
                        anchors.centerIn: parent
                        text: root.glyph
                        color: root.accent
                        font.pixelSize: Theme.fontBody
                        font.weight: Font.Bold
                    }
                }

                Text {
                    Layout.fillWidth: true
                    visible: root.title.length > 0
                    text: root.title
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                }

                Item {
                    id: closeBtn
                    Layout.preferredWidth: 28
                    Layout.preferredHeight: 28
                    Layout.alignment: Qt.AlignTop

                    Rectangle {
                        anchors.fill: parent
                        radius: Theme.shapeXs
                        color: closeMa.containsMouse
                               ? (closeMa.pressed ? Theme.itemPress : Theme.itemHover)
                               : "transparent"
                    }
                    AppIcon {
                        anchors.centerIn: parent
                        name: "close"
                        size: 14
                        color: Theme.onSurfaceVariantColor
                    }
                    MouseArea {
                        id: closeMa
                        // 放大命中区，关闭才可靠
                        anchors.centerIn: parent
                        width: 32
                        height: 32
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        preventStealing: true
                        onClicked: root.close()
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                visible: root.message.length > 0
                text: root.message
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontCaption
                wrapMode: Text.WordWrap
                lineHeight: 1.35
            }

            Row {
                Layout.fillWidth: true
                Layout.topMargin: Theme.space1
                spacing: Theme.space2
                visible: root.primaryAction.length > 0 || root.secondaryAction.length > 0
                layoutDirection: Qt.RightToLeft

                AppButton {
                    visible: root.primaryAction.length > 0
                    type: "filled"
                    size: "sm"
                    text: root.primaryAction
                    onClicked: {
                        root.primaryClicked()
                        root.close()
                    }
                }
                AppButton {
                    visible: root.secondaryAction.length > 0
                    type: "text"
                    size: "sm"
                    text: root.secondaryAction
                    onClicked: {
                        root.secondaryClicked()
                        root.close()
                    }
                }
            }
        }

        // 吃掉底板空白处的按下，避免被关掉
        MouseArea {
            anchors.fill: parent
            z: -1
            hoverEnabled: true
            acceptedButtons: Qt.AllButtons
            preventStealing: true
            onClicked: { /* 保持打开 */ }
            onWheel: function (wheel) { wheel.accepted = true }
        }
    }

    // 尖角——跟上软底板填充，没有描边
    Rectangle {
        id: caret
        width: 10
        height: 10
        rotation: 45
        color: plate.color
        border.width: 0
        antialiasing: true
        z: 0
        visible: root.open && root._anchor

        states: [
            State {
                when: root._edge === "below"
                PropertyChanges {
                    target: caret
                    x: (plate.width - width) / 2
                    y: -height / 2 + 2
                }
            },
            State {
                when: root._edge === "above"
                PropertyChanges {
                    target: caret
                    x: (plate.width - width) / 2
                    y: plate.height - height / 2 - 2
                }
            },
            State {
                when: root._edge === "right"
                PropertyChanges {
                    target: caret
                    x: -width / 2 + 2
                    y: (plate.height - height) / 2
                }
            },
            State {
                when: root._edge === "left"
                PropertyChanges {
                    target: caret
                    x: plate.width - width / 2 - 2
                    y: (plate.height - height) / 2
                }
            }
        ]
    }

    // Esc 关闭
    Keys.onEscapePressed: root.close()
    focus: open
}
