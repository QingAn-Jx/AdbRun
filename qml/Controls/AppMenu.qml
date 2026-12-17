import QtQuick
import QtQuick.Controls
import QtQuick.Window
import "../Components"

/**
 * 弹出菜单（兼容 plain Window / ApplicationWindow）。
 *
 * 不依赖 Overlay.overlay（product 用 Window 时它常为 null，导致
 * CloseOnPressOutside 失效、菜单关不掉）。改为：
 *   - parent = Window.contentItem
 *   - 全窗透明 dismiss 层捕获外部点击
 *   - openUnder 前关掉同层其它 AppMenu
 *   - closedAt 供按钮 toggle 防「关完立刻又开」
 */
Item {
    id: root

    default property alias content: menuColumn.data
    property int menuWidth: 200
    property var _lastTargetItem: null
    property var _lastXOffset: null
    property var _lastYOffset: null
    /** true = 锚在点击点（右键菜单）；false = 锚在控件下方（按钮菜单） */
    property bool _placeAtCursor: false
    /** 最近一次关闭时间戳（ms），按钮 toggle 用 */
    property real closedAt: 0
    property bool opened: false
    /** 打开时记录的窗口屏幕坐标；拖动窗口时关掉弹出层，避免「菜单不跟」 */
    property real _openWinX: 0
    property real _openWinY: 0
    /** 当前挂载的 contentItem（Connections 用属性，勿写 hostItem() 瞬时值） */
    property var _host: null
    /** SoftShadow/DropShadow 仅在首次打开后创建，避免启动期 GPU 开销与 ListView 误布局 */
    property bool _shadowReady: false

    signal closed()

    objectName: "AppMenuPopup"
    // 关闭时必须不参与任何父布局（尤其勿放在 ListView 默认 content 里）
    visible: false
    enabled: false
    clip: false
    z: 5000
    // 宽高只靠绑定：open()/close() 里绝不能 root.height = …，
    // 否则会打断绑定；若此时 menuColumn.implicitHeight 仍为 0，
    // 底板只剩 padding 高的一条白边，菜单项画在透明区上。
    width: (opened || visible) ? menuWidth : 0
    height: (opened || visible) ? _panelHeight : 0
    // 根节点永不半透明：opacity 动画会让整盘菜单（含文字）呈「半截/半透」
    // 打开态固定 1；关闭瞬间直接 0，动效只做 scale
    opacity: 1
    scale: 0.98
    transformOrigin: Item.TopLeft
    // 不作为 implicit 尺寸源
    implicitWidth: 0
    implicitHeight: 0

    readonly property int padding: Theme.space2
    /** 内容高度（含内边距）；至少一行菜单高，避免首帧 0 高度闪一下 */
    readonly property int _panelHeight: {
        var content = menuColumn.implicitHeight + padding * 2
        var minH = padding * 2 + 36
        return Math.max(content, minH)
    }

    function hostItem() {
        if (typeof Window !== "undefined" && Window.window && Window.window.contentItem)
            return Window.window.contentItem
        // 兜底：沿 parent 链找
        var p = root.parent
        while (p && p.parent)
            p = p.parent
        return p
    }

    function menuHeight() {
        return root._panelHeight
    }

    function menuPositionOnHost(targetItem, xOffset, yOffset) {
        var host = root.hostItem()
        if (!host || !targetItem)
            return Qt.point(0, 0)
        var xo = (xOffset !== undefined && xOffset !== null) ? xOffset : 0
        var downOffset = (yOffset !== undefined && yOffset !== null)
                         ? yOffset : (targetItem.height + 4)
        // 优先用量出来的面板尺寸，否则用 menuWidth 和最小高度。
        // 关键：关闭时绑定让 root.width 为 0，不能只拿它
        // 做边界限制，否则靠右的菜单会画出窗口。
        var h = Math.max(root.menuHeight(), root.padding * 2 + 36)
        var w = Math.max(root.menuWidth, root.width)
        var margin = 8
        // 大致按 SoftShadow 的半影留边，不透明底板要留在宿主内。
        var shadowPad = 12
        var below = targetItem.mapToItem(host, xo, downOffset)
        var above = targetItem.mapToItem(host, xo, -h - 4)
        var y = below.y
        if (below.y + h > host.height - margin && above.y >= margin)
            y = above.y
        var x = below.x
        // 默认左对齐会溢出宿主时，让菜单右边对齐锚点。
        if (x + w > host.width - margin) {
            var rightAligned = targetItem.mapToItem(host, targetItem.width - w, downOffset)
            if (rightAligned.x >= margin)
                x = rightAligned.x
            else
                x = Math.max(margin, host.width - w - margin)
        }
        if (x < margin)
            x = margin
        if (x + w > host.width - margin)
            x = Math.max(margin, host.width - w - margin)
        if (y < margin)
            y = margin
        if (y + h > host.height - margin)
            y = Math.max(margin, host.height - h - margin)
        // 给阴影留一点空隙，但不要把底板推出屏幕。
        if (x + w + shadowPad > host.width)
            x = Math.max(margin, host.width - w - margin)
        if (y + h + shadowPad > host.height)
            y = Math.max(margin, host.height - h - margin)
        return Qt.point(x, y)
    }

    /** 右键：菜单左上角贴点击点；超出窗口则向左 / 向上翻。 */
    function menuPositionAtCursor(targetItem, localX, localY) {
        var host = root.hostItem()
        if (!host || !targetItem)
            return Qt.point(0, 0)
        var lx = (localX !== undefined && localX !== null) ? localX : 0
        var ly = (localY !== undefined && localY !== null) ? localY : 0
        var mapped = targetItem.mapToItem(host, lx, ly)
        var h = Math.max(root.menuHeight(), root.padding * 2 + 36)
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
            y = mapped.y - h
        if (y < margin)
            y = margin
        if (y + h > host.height - margin)
            y = Math.max(margin, host.height - h - margin)
        return Qt.point(x, y)
    }

    function reposition() {
        if (!root._lastTargetItem || !root.opened)
            return
        // 锚点已销毁 / 不可见时直接关，避免飘在旧坐标
        if (root._lastTargetItem.visible === false) {
            root.close()
            return
        }
        var point = root._placeAtCursor
                    ? root.menuPositionAtCursor(
                          root._lastTargetItem, root._lastXOffset, root._lastYOffset)
                    : root.menuPositionOnHost(
                          root._lastTargetItem, root._lastXOffset, root._lastYOffset)
        root.x = point.x
        root.y = point.y
    }

    function closeSiblingMenus() {
        var host = root.hostItem()
        if (!host)
            return
        var kids = host.children
        for (var i = 0; i < kids.length; i++) {
            var c = kids[i]
            if (c && c !== root && c !== dismissLayer
                    && c.objectName === "AppMenuPopup"
                    && c.opened && c.close !== undefined) {
                try { c.close() } catch (e) {}
            }
        }
    }

    function open() {
        var host = root.hostItem()
        if (!host)
            return
        // 首次打开再挂阴影，避免冷启动每个 AppMenu 都建 DropShadow
        if (!root._shadowReady)
            root._shadowReady = true
        root._host = host
        if (root.parent !== host)
            root.parent = host
        // dismiss 层也挂到 host，盖住整窗但 z 低于菜单
        if (dismissLayer.parent !== host)
            dismissLayer.parent = host
        // 显式铺满 host（勿依赖 anchors.fill：reparent 后偶发不刷新）
        dismissLayer.x = 0
        dismissLayer.y = 0
        dismissLayer.width = host.width
        dismissLayer.height = host.height
        dismissLayer.z = root.z - 1
        dismissLayer.visible = true
        root.enabled = true
        root.opened = true
        root.visible = true
        // 宽高交给绑定（_panelHeight / menuWidth），勿在此赋值打断绑定
        // 不透明板必须立刻可读；scale 下一帧再弹到 1，避免同帧双赋值吞掉 Behavior
        root.opacity = 1
        root.scale = 0.98
        var w = root.Window.window
        if (w) {
            root._openWinX = w.x
            root._openWinY = w.y
        }
        root.forceActiveFocus()
        Qt.callLater(function () {
            if (!root.opened)
                return
            root.scale = 1
            // 内容 implicitHeight 在首帧后才稳定，再贴一次位置
            root.reposition()
        })
    }

    function _detach() {
        root.opened = false
        root.enabled = false
        root.scale = 0.98
        dismissLayer.visible = false
        if (dismissLayer.parent !== root)
            dismissLayer.parent = root
        root._host = null
        root.closedAt = Date.now()
    }

    function close() {
        if (!root.opened && !root.visible)
            return
        root._detach()
        closeAnim.restart()
        root.closed()
    }

    /** 立刻隐藏，打开对话框前用。菜单的 z 高于浮层；
        延迟关闭再碰上阻塞的 QEventLoop，菜单会一直盖住表单。 */
    function closeNow() {
        closeAnim.stop()
        if (!root.opened && !root.visible)
            return
        root._detach()
        root.visible = false
        root.opacity = 1
        root.closed()
    }

    function popup(targetItem, xOffset, yOffset) {
        root._placeAtCursor = false
        root._lastTargetItem = targetItem || null
        root._lastXOffset = (xOffset !== undefined) ? xOffset : null
        root._lastYOffset = (yOffset !== undefined) ? yOffset : null
        root.closeSiblingMenus()
        if (targetItem) {
            // 先挂 parent 再算坐标（mapToItem 需要同窗）
            var host = root.hostItem()
            if (host && root.parent !== host)
                root.parent = host
            var point = root.menuPositionOnHost(targetItem, xOffset, yOffset)
            root.x = point.x
            root.y = point.y
        } else {
            if (xOffset !== undefined) root.x = xOffset
            if (yOffset !== undefined) root.y = yOffset
        }
        root.open()
    }

    function openUnder(targetItem, xOffset, yOffset) {
        root.popup(targetItem, xOffset, yOffset)
    }

    /** 右键菜单：贴在 targetItem 局部坐标 (localX, localY)，通常是点击点。 */
    function openAt(targetItem, localX, localY) {
        root._lastTargetItem = targetItem || null
        root._lastXOffset = (localX !== undefined) ? localX : 0
        root._lastYOffset = (localY !== undefined) ? localY : 0
        root._placeAtCursor = true
        root.closeSiblingMenus()
        if (targetItem) {
            var host = root.hostItem()
            if (host && root.parent !== host)
                root.parent = host
            var point = root.menuPositionAtCursor(targetItem, localX, localY)
            root.x = point.x
            root.y = point.y
        }
        root.open()
    }

    /** 按钮 toggle：若已开则关；刚被 dismiss 关过则不再立刻开 */
    function toggleUnder(targetItem, xOffset, yOffset) {
        if (root.opened || root.visible) {
            root.close()
            return
        }
        if (Date.now() - root.closedAt < 120)
            return
        root.openUnder(targetItem, xOffset, yOffset)
    }

    // 全窗透明点击层 — 点外部关闭（不依赖 Overlay modal）
    // 不用 anchors.fill：parent 在 open() 时改为 contentItem，显式宽高更稳
    Item {
        id: dismissLayer
        objectName: "AppMenuDismiss"
        visible: false
        z: 4999
        x: 0
        y: 0
        width: parent ? parent.width : 0
        height: parent ? parent.height : 0

        // 点外部关闭；菜单打开时底层界面不应继续 hover / 点击响应。
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            hoverEnabled: true
            preventStealing: true
            cursorShape: Qt.ArrowCursor
            onPressed: function (mouse) {
                root.close()
                mouse.accepted = true
            }
            onPositionChanged: function (mouse) {
                mouse.accepted = true
            }
        }
    }

    Keys.onEscapePressed: root.close()

    Connections {
        target: root.Window.window
        enabled: root.opened
        function onWidthChanged() { if (root.opened) root.reposition() }
        function onHeightChanged() { if (root.opened) root.reposition() }
        function onXChanged() {
            // 拖动窗口：客户区坐标不变但弹出层应对齐关闭（系统菜单同款）
            if (!root.opened)
                return
            var w = root.Window.window
            if (!w)
                return
            if (w.x !== root._openWinX || w.y !== root._openWinY)
                root.close()
        }
        function onYChanged() {
            if (!root.opened)
                return
            var w = root.Window.window
            if (!w)
                return
            if (w.x !== root._openWinX || w.y !== root._openWinY)
                root.close()
        }
        function onActiveChanged() {
            if (root.opened && root.Window.window && !root.Window.window.active)
                root.close()
        }
        function onVisibilityChanged() {
            if (!root.opened)
                return
            var v = root.Window.window ? root.Window.window.visibility : 0
            // 隐藏或最小化
            if (v === Window.Hidden || v === Window.Minimized || v === 0 || v === 3)
                root.close()
            else
                root.reposition()
        }
    }

    // 锚点几何变化时跟随（侧栏折叠、标题栏 trailing 宽度变化等）
    Connections {
        target: root._lastTargetItem
        enabled: root.opened && root._lastTargetItem !== null
        ignoreUnknownSignals: true
        function onWidthChanged() { root.reposition() }
        function onHeightChanged() { root.reposition() }
        function onXChanged() { root.reposition() }
        function onYChanged() { root.reposition() }
        function onVisibleChanged() {
            if (root._lastTargetItem && !root._lastTargetItem.visible)
                root.close()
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

    // 禁止 Behavior on opacity：半透明菜单/右键菜单几乎都来自这里 + DropShadow cache
    Behavior on scale {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: 110; easing.type: Easing.OutCubic }
    }

    Timer {
        id: closeAnim
        interval: Theme.animationEnabled ? 90 : 0
        onTriggered: {
            if (!root.opened) {
                root.visible = false
                // width/height 随 opened||visible 绑定归零，勿再赋值
                root.opacity = 1
            }
        }
    }

    // 内容高度变化时重算上下翻转位置（首开 / 动态菜单项）
    Connections {
        target: menuColumn
        enabled: root.opened
        function onImplicitHeightChanged() {
            if (root.opened)
                root.reposition()
        }
    }

    // 阴影按需创建（与 bgPanel 同级，SoftShadow 自跟 source 几何）
    // 注意：阴影画在板后方，绝不能让 source 半透明
    Loader {
        id: shadowLoader
        active: root._shadowReady && (root.opened || root.visible)
        // SoftShadow 以 source 的 x/y 定位，Loader 保持 (0,0)
        // 等底板有真实高度再挂阴影，避免 0 高缓存/半截阴影
        sourceComponent: Component {
            SoftShadow {
                source: bgPanel
                level: 3
                compact: false
                // 弹出层尺寸会变，禁用 cache 避免半透明/残影帧被冻住
                cacheShadow: false
            }
        }
    }

    Rectangle {
        id: bgPanel
        // 始终铺满菜单根节点（高度由 _panelHeight 绑定驱动）
        anchors.fill: parent
        radius: Theme.shapeSm
        // 强制不透明弹出面：菜单/右键必须盖住背后内容，不可读成「半透玻璃」
        color: Theme.isDark ? Theme.surfaceContainerHigh : Theme.surfaceContainerLowest
        border.width: 1
        border.color: Theme.isDark
                      ? Qt.rgba(1, 1, 1, 0.10)
                      : Qt.rgba(0, 0, 0, 0.08)
        antialiasing: true
        smooth: true
        // 不透明层：避免 GraphicalEffects 采样时把板当成带 alpha
        opacity: 1
        visible: root.opened || root.visible
        // 内容在板之上
        z: 0
    }

    Column {
        id: menuColumn
        x: root.padding
        y: root.padding
        z: 1
        // 关闭时仍保留宽度，便于 Column 在打开前就算好 implicitHeight
        width: Math.max(0, root.menuWidth - root.padding * 2)
        spacing: 2
        // 关闭时用 opacity/enabled 藏，不要 visible:false，否则 implicitHeight 归零
        // 再被 open() 冻成「一条白底」
        visible: true
        opacity: (root.opened || root.visible) ? 1 : 0
        enabled: root.opened
    }
}
