import QtQuick
import QtQuick.Window

/**
 * 悬停 / 焦点提示——不透明底板，不做淡入（侧栏和工具栏上更少卡顿）。
 *
 * 用法：
 *   AppTooltip { target: myBtn; text: qsTr("保存") }
 *   AppTooltip { target: iconBtn; text: qsTr("刷新"); placement: "bottom"; delayMs: 200 }
 *
 * placement：top | bottom | left | right（靠近窗口边缘时自动翻转）
 * delayMs：显示延迟；隐藏是即时的
 * forceVisible：保持打开（演示或键盘焦点巡览用）
 */
Item {
    id: root

    property Item target: null
    property string text: ""
    /** 取值：top | bottom | left | right */
    property string placement: "top"
    property int delayMs: 380
    property int gap: 8
    property bool forceVisible: false
    /** 为 true 时，目标获得 activeFocus（键盘）也显示。 */
    property bool showOnFocus: true
    property Item effectiveTarget: null

    readonly property Item _anchor: effectiveTarget || target
    readonly property bool targetReady: _anchor !== null && _anchor.visible
    readonly property bool wantShow: targetReady
                                      && text.length > 0
                                      && (forceVisible
                                          || (_anchor && _anchor.isHovered === true)
                                          || (_anchor && typeof _anchor.containsMouse === "boolean" && _anchor.containsMouse)
                                          || tipProbe.containsMouse
                                          || (showOnFocus && _anchor && _anchor.activeFocus))

    z: 2500
    visible: tipVisible && text.length > 0 && parent
    width: tipLabel.implicitWidth + Theme.space3 * 2
    height: tipLabel.implicitHeight + Theme.space2 * 2 + 2
    opacity: 1

    property bool tipVisible: false

    onWantShowChanged: {
        if (wantShow) {
            if (delayMs <= 0 || forceVisible)
                showNow()
            else
                showTimer.restart()
        } else {
            showTimer.stop()
            tipVisible = false
        }
    }

    onTextChanged: if (tipVisible) reposition()
    onPlacementChanged: if (tipVisible) reposition()
    onVisibleChanged: if (visible) reposition()

    onTargetChanged: {
        if (!effectiveTarget && target) {
            var t = target
            effectiveTarget = t
            target = t
            moveToOverlay()
        }
    }

    onParentChanged: {
        if (!effectiveTarget) {
            Qt.callLater(function () {
                captureTarget()
                moveToOverlay()
            })
        }
    }

    Component.onCompleted: Qt.callLater(function () {
        captureTarget()
        moveToOverlay()
    })

    function captureTarget() {
        if (effectiveTarget)
            return
        // 在提示移到窗口浮层之前，先抓住声明时的父项。
        // 这样常见的 `target: parent` 仍指向按钮，而不会重新绑到浮层宿主。
        var t = target || parent
        if (!t)
            return
        effectiveTarget = t
        target = t
    }

    function overlayHost() {
        var t = _anchor
        if (t && t.Window && t.Window.window)
            return t.Window.window.contentItem
        return parent
    }

    function moveToOverlay() {
        var host = overlayHost()
        if (host && parent !== host)
            parent = host
    }

    function showNow() {
        captureTarget()
        moveToOverlay()
        if (!wantShow || !text.length)
            return
        tipVisible = true
        reposition()
    }

    function windowHost() {
        var t = _anchor
        if (t && t.Window && t.Window.window)
            return t.Window.window.contentItem
        return parent
    }

    function reposition() {
        captureTarget()
        moveToOverlay()
        var t = _anchor
        if (!t || !parent)
            return
        var host = windowHost()
        if (!host)
            return

        var tw = width
        var th = height
        var prefer = placement
        var margin = 8

        // 目标矩形，坐标系是宿主
        var tl = t.mapToItem(host, 0, 0)
        var tr = tl.x + t.width
        var tb = tl.y + t.height
        var cx = tl.x + t.width / 2
        var cy = tl.y + t.height / 2

        function posFor(p) {
            if (p === "bottom")
                return Qt.point(cx - tw / 2, tb + gap)
            if (p === "left")
                return Qt.point(tl.x - tw - gap, cy - th / 2)
            if (p === "right")
                return Qt.point(tr + gap, cy - th / 2)
            // 默认在上方
            return Qt.point(cx - tw / 2, tl.y - th - gap)
        }

        function fits(p, pt) {
            return pt.x >= margin
                && pt.y >= margin
                && pt.x + tw <= host.width - margin
                && pt.y + th <= host.height - margin
        }

        var order = [prefer]
        var alts = ["top", "bottom", "right", "left"]
        for (var i = 0; i < alts.length; i++) {
            if (alts[i] !== prefer)
                order.push(alts[i])
        }

        var chosen = prefer
        var pt = posFor(prefer)
        for (var j = 0; j < order.length; j++) {
            var tryP = order[j]
            var tryPt = posFor(tryP)
            if (fits(tryP, tryPt)) {
                chosen = tryP
                pt = tryPt
                break
            }
        }

        // 把剩余溢出钳进窗口内
        pt.x = Math.max(margin, Math.min(pt.x, host.width - tw - margin))
        pt.y = Math.max(margin, Math.min(pt.y, host.height - th - margin))

        // 父项可能已经是宿主
        if (parent === host) {
            x = pt.x
            y = pt.y
        } else {
            var local = host.mapToItem(parent, pt.x, pt.y)
            x = local.x
            y = local.y
        }
        arrowEdge = chosen
    }

    property string arrowEdge: "top"

    Timer {
        id: showTimer
        interval: Math.max(0, root.delayMs)
        repeat: false
        onTriggered: root.showNow()
    }

    // 跟踪目标几何和悬停，不依赖 AppButton 专有属性
    Connections {
        target: root._anchor
        ignoreUnknownSignals: true
        function onWidthChanged() { if (root.tipVisible) root.reposition() }
        function onHeightChanged() { if (root.tipVisible) root.reposition() }
        function onXChanged() { if (root.tipVisible) root.reposition() }
        function onYChanged() { if (root.tipVisible) root.reposition() }
        function onIsHoveredChanged() { /* 触发 _wantShow */ }
        function onActiveFocusChanged() { if (root.tipVisible) root.reposition() }
    }

    // 悬停探针：目标没有 isHovered 时，盖一层透明监视器。
    // 目标已经在报悬停时不盖。父项会改挂到目标上。
    MouseArea {
        id: tipProbe
        parent: root._anchor
        anchors.fill: parent
        enabled: root._anchor !== null
                 && (root._anchor.isHovered === undefined
                     || root._anchor.enabled === false)
                 && !(root._anchor && typeof root._anchor.containsMouse === "boolean")
        hoverEnabled: true
        acceptedButtons: Qt.NoButton
        propagateComposedEvents: true
        z: 9999
    }

    Rectangle {
        anchors.fill: parent
        radius: Theme.shapeXs
        color: Theme.surfaceContainerLowest
        border.width: 0
        antialiasing: true

        // 用第二层底板做柔和抬升（不加发丝边）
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
    }

    Text {
        id: tipLabel
        anchors.centerIn: parent
        text: root.text
        color: Theme.onSurfaceColor
        font.pixelSize: Theme.fontCaption
        font.weight: Font.Medium
        horizontalAlignment: Text.AlignHCenter
        maximumLineCount: 3
        wrapMode: Text.WordWrap
        width: Math.min(implicitWidth, 240)
    }

    // 指向目标的小尖角
    Rectangle {
        id: caret
        width: 8
        height: 8
        rotation: 45
        color: Theme.surfaceContainerLowest
        border.width: 0
        antialiasing: true
        z: -1

        states: [
            State {
                when: root.arrowEdge === "top"
                PropertyChanges {
                    target: caret
                    x: (root.width - width) / 2
                    y: root.height - height / 2 - 1
                }
            },
            State {
                when: root.arrowEdge === "bottom"
                PropertyChanges {
                    target: caret
                    x: (root.width - width) / 2
                    y: -height / 2 + 1
                }
            },
            State {
                when: root.arrowEdge === "left"
                PropertyChanges {
                    target: caret
                    x: root.width - width / 2 - 1
                    y: (root.height - height) / 2
                }
            },
            State {
                when: root.arrowEdge === "right"
                PropertyChanges {
                    target: caret
                    x: -width / 2 + 1
                    y: (root.height - height) / 2
                }
            }
        ]
    }
}
