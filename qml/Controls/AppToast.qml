import QtQuick
import QtQuick.Controls
import QtQuick.Window
import "../Components"

/**
 * Toast 宿主——普通 Item 覆盖层（不是 Popup）。
 *
 * 布局——Ant Design Message 风格；图标走 AppIcon（和全应用一致）：
 *   https://ant.design/components/message-cn
 *
 *   ┌──────────────────────────────────┐
 *   │  (●✓)  配置已保存          ×    │
 *   └──────────────────────────────────┘
 *
 *   - 用 TextMetrics 贴合内容宽度
 *   - 实心语义圆点 + AppIcon 白色标记（Icons/*.svg + ColorOverlay）
 *   - 状态圆点对齐第一行文字（不是整块多行的中线）
 *   - 整数像素几何（不要半像素发糊）
 *   - 只有 SoftShadow，底板没有边框
 */
Item {
    id: root
    objectName: "appToast"

    visible: toastModel.count > 0 || root.pending.length > 0
    opacity: 1.0
    z: 100000

    /*
     * 铺满窗口 contentItem 的宿主。
     * 优先用 anchors，不用 JS 改 x/width——普通 Window 上 Overlay.overlay 的几何不可靠，
     * 而且在 JS 里赋值 width 会切断绑定。
     */
    anchors.left: parent ? parent.left : undefined
    anchors.right: parent ? parent.right : undefined
    anchors.top: parent ? parent.top : undefined
    anchors.topMargin: Theme.titleBarHeight + Theme.space4
    height: Math.max(stackCol.implicitHeight, toastModel.count > 0 ? 40 : 0)

    readonly property real _hostW: width > 0 ? width : (parent ? parent.width : 800)

    // 度量——图标 18 比 16 更贴近正文 13 的视觉重量
    readonly property int toastMaxW: Math.min(Math.max(0, Math.floor(_hostW - Theme.space6 * 2)), 380)
    readonly property int toastMinW: 140
    readonly property int padH: 16
    readonly property int padV: 10
    readonly property int iconBox: 18
    readonly property int closeBox: 16
    readonly property int gapIcon: 8
    readonly property int gapClose: 12
    // 原生渲染的 13px 正文略低于行盒中线。
    // 把圆点/关闭往下挪一点，让它们和第一行的视觉中心对齐。
    readonly property int inlineControlNudgeY: 1
    readonly property int firstLineControlNudgeY: 0
    readonly property int textWidthSlack: 8
    readonly property int maxTextW: toastMaxW - padH * 2 - iconBox - gapIcon - closeBox - gapClose

    property int maxVisible: 3
    property int defaultDuration: 3000
    property var pending: []

    readonly property bool opened: visible && toastModel.count > 0

    ListModel { id: toastModel }

    function _syncHeight() {
        root.height = Math.max(stackCol.implicitHeight, toastModel.count > 0 ? 40 : 0)
    }

    Connections {
        target: stackCol
        function onImplicitHeightChanged() { root._syncHeight() }
    }
    Connections {
        target: toastModel
        function onCountChanged() { root._syncHeight() }
    }

    Column {
        id: stackCol
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: Theme.space2

        Repeater {
            model: toastModel

            delegate: Item {
                id: toastItem
                required property int index
                required property string toastId
                required property string toastKey
                required property string message
                required property string title
                required property string type
                required property int duration
                required property real progress
                required property bool persistent
                required property real taskProgress

                // 全宽行，底板才能相对窗口锚点居中
                width: stackCol.width
                height: plate.height
                implicitHeight: height
                y: -8
                opacity: 1.0

                property bool hovered: false
                property bool exiting: false
                readonly property color accent: root.toneColor(type)
                readonly property bool hasTitle: title.length > 0
                readonly property int progressExtraHeight:
                    persistent && taskProgress >= 0 ? 7 : 0

                TextMetrics {
                    id: msgMetrics
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.Normal
                    text: toastItem.message
                }
                TextMetrics {
                    id: firstLineMetrics
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.Normal
                    text: "Ag"
                }
                TextMetrics {
                    id: titleMetrics
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    text: toastItem.title
                }

                readonly property int textNatW: Math.ceil(
                    Math.max(
                        msgMetrics.advanceWidth,
                        hasTitle ? titleMetrics.advanceWidth : 0
                    )
                ) + root.textWidthSlack
                readonly property int textColW: Math.max(
                    24,
                    Math.min(textNatW, root.maxTextW)
                )
                readonly property bool messageNeedsWrap:
                    msgMetrics.advanceWidth + root.textWidthSlack > root.maxTextW
                readonly property int plateW: Math.max(
                    root.toastMinW,
                    Math.min(
                        root.toastMaxW,
                        root.padH * 2
                            + root.iconBox
                            + root.gapIcon
                            + textColW
                            + root.gapClose
                            + root.closeBox
                    )
                )

                Component.onCompleted: enterAnim.start()

                NumberAnimation {
                    id: enterAnim
                    target: toastItem
                    property: "y"
                    to: 0
                    duration: Theme.animationEnabled ? Theme.motionMediumMs : 1
                    easing.type: Easing.OutCubic
                }

                SequentialAnimation {
                    id: exitAnim
                    ParallelAnimation {
                        NumberAnimation {
                            target: toastItem
                            property: "y"
                            to: -10
                            duration: Theme.animationEnabled ? Theme.motionShortMs : 1
                            easing.type: Easing.InCubic
                        }
                        NumberAnimation {
                            target: toastItem
                            property: "opacity"
                            to: 0
                            duration: Theme.animationEnabled ? Theme.motionShortMs : 1
                            easing.type: Easing.InQuad
                        }
                    }
                    ScriptAction { script: root._removeById(toastItem.toastId) }
                }

                Timer {
                    interval: 40
                    running: !toastItem.persistent && !toastItem.hovered
                             && !toastItem.exiting && toastItem.y > -1
                    repeat: true
                    onTriggered: {
                        if (toastItem.duration <= 0)
                            return
                        var step = interval / toastItem.duration
                        var next = Math.max(0, toastItem.progress - step)
                        toastModel.setProperty(toastItem.index, "progress", next)
                        if (next <= 0.001)
                            toastItem.dismiss()
                    }
                }

                function dismiss() {
                    if (persistent || exiting)
                        return
                    exiting = true
                    exitAnim.start()
                }

                SoftShadow {
                    source: plate
                    level: Theme.elevRaised
                    compact: false
                    z: 0
                }

                Rectangle {
                    id: plate
                    // 锚点居中——宿主改挂和窗口缩放后仍然成立
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: parent.top
                    width: toastItem.plateW
                    height: Math.max(
                        40,
                        contentRow.implicitHeight + root.padV * 2
                            + toastItem.progressExtraHeight
                    )
                    radius: Theme.shapeSm
                    color: Theme.isDark ? Theme.surfaceContainerHigh
                                        : Theme.surfaceContainerLowest
                    border.width: 0
                    antialiasing: true
                    z: 1

                    MouseArea {
                        z: 1
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton
                        cursorShape: toastItem.persistent ? Qt.ArrowCursor : Qt.PointingHandCursor
                        onEntered: toastItem.hovered = true
                        onExited: toastItem.hovered = false
                        onClicked: {
                            if (!toastItem.persistent)
                                toastItem.dismiss()
                        }
                    }

                    /*
                     * 内容行——贴合宽度，在底板里真正垂直居中。
                     * 单行：图标 / 文字 / 关闭共用一条视觉中线。
                     * 多行或有标题：图标+关闭贴第一行文字
                     * （Ant Message），不是整块的中线。
                     * 短 toast 不要 lineHeight > 1——会把行盒垫高，
                     * 字形和按度量对齐的图标看起来偏上。
                     */
                    Item {
                        id: contentRow
                        z: 2
                        width: root.iconBox + root.gapIcon + toastItem.textColW
                               + root.gapClose + root.closeBox
                        // 用真实文字高度（不是 TextMetrics），底板内边距
                        // 才对称包住画出的字形。
                        height: Math.max(bodyCol.height, root.iconBox, root.closeBox)
                        implicitHeight: height
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.verticalCenterOffset: -toastItem.progressExtraHeight / 2

                        readonly property bool multiLineMsg: msgLabel.lineCount > 1
                        readonly property bool pinToFirstLine: toastItem.hasTitle || multiLineMsg
                        // 第一行 = 标题，或消息实际画出的第一行。
                        // lineHeight > 1 时不要用 contentHeight 除以 lineCount
                        // ——会把盒子撑大，圆点会浮到第一行字形上方。
                        readonly property int firstLineH: {
                            if (toastItem.hasTitle)
                                return Math.max(1, titleLabel.height)
                            return Math.max(root.iconBox, Math.round(firstLineMetrics.height))
                        }
                        readonly property int firstLineMidY: Math.round(
                            bodyCol.y + firstLineH / 2
                        )
                        function inlineControlY(boxHeight) {
                            var baseY = pinToFirstLine
                                      ? firstLineMidY - boxHeight / 2
                                      : (height - boxHeight) / 2
                            var nudge = pinToFirstLine
                                      ? root.firstLineControlNudgeY
                                      : root.inlineControlNudgeY
                            return Math.max(
                                0,
                                Math.min(
                                    Math.max(0, height - boxHeight),
                                    Math.round(baseY + nudge)
                                )
                            )
                        }

                        // --- 状态圆点 ---
                        Item {
                            id: statusIcon
                            width: root.iconBox
                            height: root.iconBox
                            x: 0
                            y: contentRow.inlineControlY(height)

                            Rectangle {
                                width: root.iconBox
                                height: root.iconBox
                                radius: root.iconBox / 2
                                color: toastItem.accent
                                antialiasing: true
                            }

                            AppIcon {
                                anchors.centerIn: parent
                                name: root.toneIcon(toastItem.type)
                                size: 16
                                color: "#FFFFFF"
                            }
                        }

                        // --- 文字列 ---
                        Column {
                            id: bodyCol
                            x: root.iconBox + root.gapIcon
                            width: toastItem.textColW
                            spacing: toastItem.hasTitle ? 2 : 0
                            // 文字块在行里始终中线对齐
                            y: Math.round((contentRow.height - height) / 2)

                            Text {
                                id: titleLabel
                                width: parent.width
                                visible: toastItem.hasTitle
                                text: toastItem.title
                                color: Theme.onSurfaceColor
                                font.pixelSize: Theme.fontBody
                                font.weight: Font.DemiBold
                                renderType: Text.NativeRendering
                                horizontalAlignment: Text.AlignLeft
                                verticalAlignment: Text.AlignVCenter
                                elide: Text.ElideRight
                                maximumLineCount: 1
                            }
                            Text {
                                id: msgLabel
                                width: parent.width
                                text: toastItem.message
                                color: toastItem.hasTitle
                                       ? Theme.onSurfaceVariantColor
                                       : Theme.onSurfaceColor
                                font.pixelSize: Theme.fontBody
                                font.weight: Font.Normal
                                renderType: Text.NativeRendering
                                horizontalAlignment: Text.AlignLeft
                                verticalAlignment: Text.AlignVCenter
                                wrapMode: toastItem.messageNeedsWrap ? Text.WordWrap : Text.NoWrap
                                maximumLineCount: 3
                                elide: Text.ElideRight
                                // 行盒保持紧凑，圆点才能和第一行中线对齐，
                                // 不会被 1.25× 抬上去。
                                lineHeight: 1.0
                            }
                        }

                        // --- 关闭 × ---
                        Item {
                            id: closeBtn
                            visible: !toastItem.persistent
                            width: root.closeBox
                            height: root.closeBox
                            x: contentRow.width - width
                            y: contentRow.inlineControlY(height)
                            opacity: toastItem.hovered || closeMa.containsMouse ? 0.88 : 0.36

                            Behavior on opacity {
                                enabled: Theme.animationEnabled
                                NumberAnimation { duration: Theme.motionShortMs }
                            }

                            Rectangle {
                                anchors.centerIn: parent
                                width: 18
                                height: 18
                                radius: 4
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
                                anchors.centerIn: parent
                                width: root.closeBox + 10
                                height: root.closeBox + 10
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onEntered: toastItem.hovered = true
                                onClicked: toastItem.dismiss()
                            }
                        }
                    }

                    Rectangle {
                        id: taskProgressTrack
                        visible: toastItem.persistent && toastItem.taskProgress >= 0
                        z: 3
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        anchors.leftMargin: root.padH
                        anchors.rightMargin: root.padH
                        anchors.bottomMargin: 4
                        height: 3
                        radius: height / 2
                        color: Qt.rgba(
                            Theme.onSurfaceVariantColor.r,
                            Theme.onSurfaceVariantColor.g,
                            Theme.onSurfaceVariantColor.b,
                            Theme.isDark ? 0.20 : 0.12
                        )

                        Rectangle {
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: parent.width * Math.max(0, Math.min(1, toastItem.taskProgress))
                            radius: parent.radius
                            color: toastItem.accent

                            Behavior on width {
                                enabled: Theme.animationEnabled
                                NumberAnimation {
                                    duration: Theme.motionShortMs
                                    easing.type: Easing.OutCubic
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    /**
     * 只挂到 Window.contentItem。
     * 普通 Window 上不要优先用 Overlay.overlay——它的 width/x 可能
     * 不完整或过期，会把“居中”的底板靠左。
     */
    function _bindHost() {
        var w = root.Window.window
        var host = (w && w.contentItem) ? w.contentItem : null
        if (!host)
            return
        if (root.parent !== host) {
            root.parent = host
            root.z = 100000
        }
    }

    Component.onCompleted: _bindHost()

    function showToast(msg, t, dur, title) {
        _bindHost()

        var type = (t !== undefined && t !== null && t !== "") ? String(t) : "info"
        var duration = root.defaultDuration
        if (dur !== undefined && dur !== null && Number(dur) > 0)
            duration = Number(dur)
        var ttl = (title !== undefined && title !== null) ? String(title) : ""

        var entry = {
            "toastId": "t" + Date.now() + "_" + Math.floor(Math.random() * 100000),
            "toastKey": "",
            "message": msg ? String(msg) : "",
            "title": ttl,
            "type": type,
            "duration": duration,
            "progress": 1.0,
            "persistent": false,
            "taskProgress": -1.0
        }

        if (toastModel.count >= root.maxVisible) {
            var q = root.pending.slice()
            q.push(entry)
            root.pending = q
            return
        }
        toastModel.insert(0, entry)
        root.visible = true
        root.opacity = 1.0
    }

    function showProgressToast(key, msg, t, title, taskProgress) {
        _bindHost()
        var normalizedKey = key ? String(key) : ""
        if (!normalizedKey.length)
            return
        var value = Math.max(0, Math.min(1, Number(taskProgress) || 0))
        for (var i = 0; i < toastModel.count; i++) {
            if (toastModel.get(i).toastKey !== normalizedKey)
                continue
            toastModel.setProperty(i, "message", msg ? String(msg) : "")
            toastModel.setProperty(i, "title", title ? String(title) : "")
            toastModel.setProperty(i, "type", t ? String(t) : "info")
            toastModel.setProperty(i, "taskProgress", value)
            toastModel.setProperty(i, "progress", 1.0)
            root.visible = true
            return
        }
        toastModel.insert(0, {
            "toastId": "task_" + normalizedKey,
            "toastKey": normalizedKey,
            "message": msg ? String(msg) : "",
            "title": title ? String(title) : "",
            "type": t ? String(t) : "info",
            "duration": 0,
            "progress": 1.0,
            "persistent": true,
            "taskProgress": value
        })
        root.visible = true
        root.opacity = 1.0
    }

    function removeToast(key) {
        var normalizedKey = key ? String(key) : ""
        for (var i = toastModel.count - 1; i >= 0; i--) {
            if (toastModel.get(i).toastKey === normalizedKey)
                toastModel.remove(i)
        }
        _drainPending()
        if (toastModel.count === 0 && root.pending.length === 0)
            root.visible = false
    }

    function show(title, message, type, duration) {
        showToast(message || title || "", type || "info", duration, title || "")
    }

    function clear() {
        root.pending = []
        toastModel.clear()
        root.visible = false
    }

    function open() {
        root.visible = toastModel.count > 0
        root.opacity = 1.0
    }

    function close() {
        if (toastModel.count === 0)
            root.visible = false
    }

    function _removeById(id) {
        for (var i = 0; i < toastModel.count; i++) {
            if (toastModel.get(i).toastId === id) {
                toastModel.remove(i)
                break
            }
        }
        _drainPending()
        if (toastModel.count === 0 && root.pending.length === 0)
            root.visible = false
    }

    function _drainPending() {
        while (root.pending.length > 0 && toastModel.count < root.maxVisible) {
            var next = root.pending[0]
            root.pending = root.pending.slice(1)
            toastModel.insert(0, next)
        }
    }

    function toneColor(t) {
        if (t === "success")
            return Theme.success
        if (t === "warning")
            return Theme.warning
        if (t === "danger" || t === "error")
            return Theme.danger
        return Theme.primary
    }

    /**
     * 实心圆点只用纯标记 Icons/*（gen_icons: info-mark / exclaim）。
     * 这里不要用 info/alert——它们会再画一圈外环/三角，
     * 和底板叠成两层，白色标记会显得很小。
     */
    function toneIcon(t) {
        if (t === "success")
            return "check"
        if (t === "warning")
            return "exclaim"
        if (t === "danger" || t === "error")
            return "close"
        return "info-mark"
    }
}
