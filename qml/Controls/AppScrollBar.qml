import QtQuick

/**
 * 细的悬停才显现的滚动条（passion8 悬停滚动条做法）。
 *
 * - 轨道透明；滑块只用 outline / outlineVariant token
 * - 默认几乎看不见；悬停、拖动或内容移动时淡入
 * - 贴在 Flickable 边缘；页面应预留 Theme.scrollGutter，
 *   内容和卡片不要画到滑块下面（不是画在卡片「里面」）
 * - 纵向（默认）或横向
 */
Item {
    id: root

    property Flickable flickable: null
    /** true 为右边缘纵向条；false 为底部横向条 */
    property bool vertical: true
    /** 可交互点击区的可见厚度 */
    property int thickness: 10
    /** 滑块视觉厚度（画在点击区内部，更细） */
    property int thumbThickness: 5
    property int minThumbLength: 28
    property int edgeMargin: 2
    /** 相对 Flickable 顶/底的内缩，让滑块躲开卡片圆角 */
    property int endInset: 6
    /** 内容溢出时保留一条很淡的滑块（passion8 仍更偏向悬停才显现） */
    property real idleOpacity: 0.18
    property real hoverOpacity: 1.0

    readonly property bool canScroll: {
        if (!flickable)
            return false
        if (vertical)
            return flickable.contentHeight > flickable.height + 1
        return flickable.contentWidth > flickable.width + 1
    }

    readonly property real viewSize: {
        if (!flickable)
            return 1
        return vertical ? Math.max(1, flickable.height) : Math.max(1, flickable.width)
    }

    readonly property real contentSize: {
        if (!flickable)
            return 1
        return vertical
            ? Math.max(viewSize, flickable.contentHeight)
            : Math.max(viewSize, flickable.contentWidth)
    }

    readonly property real maxContentPos: Math.max(0, contentSize - viewSize)

    readonly property real thumbLength: {
        if (!canScroll)
            return 0
        var ratio = viewSize / contentSize
        return Math.max(minThumbLength, Math.floor(viewSize * ratio))
    }

    readonly property real thumbTravel: Math.max(0, viewSize - thumbLength)

    readonly property real contentPos: {
        if (!flickable)
            return 0
        return vertical ? flickable.contentY : flickable.contentX
    }

    readonly property real thumbPos: {
        if (maxContentPos <= 0 || thumbTravel <= 0)
            return 0
        return (contentPos / maxContentPos) * thumbTravel
    }

    readonly property bool active: {
        if (!canScroll)
            return false
        if (dragArea.pressed || hoverHandler.hovered || thumbMa.containsMouse)
            return true
        if (flickable && (flickable.moving || flickable.flicking))
            return true
        return false
    }

    // 改挂到 Flickable 本身（不是 contentItem），滚动条才不会跟着滚走。
    // 先声明成 Flickable 子项会落进 contentItem；加载或变更时改回来。
    z: 100
    visible: canScroll
    opacity: {
        if (!canScroll)
            return 0
        return active ? hoverOpacity : idleOpacity
    }
    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: 140; easing.type: Easing.OutQuad }
    }

    width: vertical ? thickness : (flickable ? Math.max(0, flickable.width - endInset * 2) : 0)
    height: vertical
            ? (flickable ? Math.max(0, flickable.height - endInset * 2) : 0)
            : thickness
    x: {
        if (!flickable)
            return 0
        if (vertical)
            return flickable.width - width - edgeMargin
        return endInset
    }
    y: {
        if (!flickable)
            return 0
        if (vertical)
            return endInset
        return flickable.height - height - edgeMargin
    }

    function _attachToFlickable() {
        if (flickable && parent !== flickable)
            parent = flickable
    }

    Component.onCompleted: _attachToFlickable()
    onFlickableChanged: _attachToFlickable()

    // 整条悬停，光标进入边缘时滑块就出现
    HoverHandler {
        id: hoverHandler
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
    }

    // 轨道（看不见的点击区）——点击翻页；滑块负责拖动
    MouseArea {
        id: dragArea
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        preventStealing: true
        cursorShape: Qt.ArrowCursor
        propagateComposedEvents: false

        onClicked: function (mouse) {
            if (!root.canScroll || !root.flickable)
                return
            var onThumb = root.vertical
                ? (mouse.y >= thumb.y && mouse.y <= thumb.y + thumb.height)
                : (mouse.x >= thumb.x && mouse.x <= thumb.x + thumb.width)
            if (onThumb)
                return
            // 把滑块中心对准点击位置
            var click = root.vertical ? mouse.y : mouse.x
            root._setFromThumbPos(click - root.thumbLength / 2)
        }
    }

    // 滑块
    Rectangle {
        id: thumb
        radius: Theme.shapeFull
        color: {
            if (thumbMa.pressed || dragArea.pressed)
                return Theme.isDark
                    ? Qt.rgba(1, 1, 1, 0.28)
                    : Qt.rgba(0, 0, 0, 0.28)
            if (thumbMa.containsMouse || hoverHandler.hovered)
                return Theme.isDark
                    ? Qt.rgba(1, 1, 1, 0.20)
                    : Qt.rgba(0, 0, 0, 0.18)
            // 空闲（仅 idleOpacity > 0 时）：更柔、像边框的底板
            return Theme.isDark
                ? Qt.rgba(1, 1, 1, 0.12)
                : Qt.rgba(0, 0, 0, 0.12)
        }
        Behavior on color {
            enabled: Theme.animationEnabled
            ColorAnimation { duration: 100 }
        }

        width: root.vertical ? root.thumbThickness : root.thumbLength
        height: root.vertical ? root.thumbLength : root.thumbThickness
        x: root.vertical
           ? Math.round((root.width - width) / 2)
           : Math.round(root.thumbPos)
        y: root.vertical
           ? Math.round(root.thumbPos)
           : Math.round((root.height - height) / 2)

        MouseArea {
            id: thumbMa
            anchors.fill: parent
            anchors.margins: -3
            hoverEnabled: true
            preventStealing: true
            cursorShape: Qt.ArrowCursor
            // 拖动由父级 dragArea 按位置映射处理
            onPressed: function (mouse) {
                mouse.accepted = true
                root._dragOriginThumb = root.vertical ? thumb.y : thumb.x
                root._dragOriginMouse = root.vertical
                    ? mapToItem(root, mouse.x, mouse.y).y
                    : mapToItem(root, mouse.x, mouse.y).x
            }
            onPositionChanged: function (mouse) {
                if (!pressed)
                    return
                var cur = root.vertical
                    ? mapToItem(root, mouse.x, mouse.y).y
                    : mapToItem(root, mouse.x, mouse.y).x
                root._setFromThumbPos(root._dragOriginThumb + (cur - root._dragOriginMouse))
            }
        }
    }

    property real _dragOriginThumb: 0
    property real _dragOriginMouse: 0

    function _setFromThumbPos(pos) {
        if (!flickable || maxContentPos <= 0 || thumbTravel <= 0)
            return
        var p = Math.max(0, Math.min(thumbTravel, pos))
        var ratio = p / thumbTravel
        if (vertical)
            flickable.contentY = ratio * maxContentPos
        else
            flickable.contentX = ratio * maxContentPos
    }
}
