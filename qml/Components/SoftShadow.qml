import QtQuick
import Qt5Compat.GraphicalEffects

/**
 * 用 DropShadow 做真正的模糊抬升，不用多层灰色光晕矩形。
 *
 * 用法：作为底板的兄弟节点，把 source 指到那个 Item。
 *   SoftShadow { source: panel; level: Theme.elevCard }
 *
 * 层次来自 SoftShadow 加表面层级，不用装饰性细边。
 * level 为 0 时隐藏。compact 模糊更紧（按钮）。dark 更淡。
 */
Item {
    id: root

    property Item source: null
    property int level: 1
    property bool compact: false
    /** 为兼容旧接口保留；DropShadow 会跟着 source 的形状走。 */
    property real radius: Theme.shapeMd
    property color shadowColor: Theme.shadow
    /**
     * 弹出菜单/右键等尺寸会变、短生命周期的面：务必 false。
     * cached:true 会把半透明/未布局完成的帧冻住，表现为菜单「半透/半截」。
     */
    property bool cacheShadow: true

    readonly property bool _on: level > 0 && source !== null

    // 几何跟着 source 走（阴影靠 transparentBorder 画到外面）
    x: source ? source.x : 0
    y: source ? source.y : 0
    width: source ? source.width : 0
    height: source ? source.height : 0
    z: source ? (source.z - 1) : -1
    visible: _on
    enabled: false
    // 阴影自身不吃 opacity 动画；始终全显，避免和 source 叠成「半透板」
    opacity: 1
    clip: false

    // 轻的环境抬升：模糊更宽、透明度更低，卡片像浮着，不像被抠出来
    readonly property real _blur: {
        if (!_on)
            return 0
        if (compact)
            return Theme.isDark ? (3 + level * 1.2) : (4 + level * 1.4)
        // 卡片和对话框：柔和、较宽的半影
        return Theme.isDark ? (8 + level * 2.2) : (10 + level * 2.8)
    }
    readonly property real _yOff: {
        if (!_on)
            return 0
        if (compact)
            return Theme.isDark ? 1 : (1 + level * 0.4)
        return Theme.isDark ? (2 + level * 0.5) : (2 + level * 0.85)
    }
    readonly property real _opacity: {
        if (!_on)
            return 0
        if (Theme.isDark)
            return compact ? 0.22 : Math.min(0.36, 0.18 + level * 0.05)
        // 浅色：存在感稍强一点，白底白卡片才不会像平贴上去
        return compact ? 0.14 : Math.min(0.22, 0.10 + level * 0.035)
    }

    DropShadow {
        anchors.fill: parent
        source: root.source
        horizontalOffset: 0
        verticalOffset: root._yOff
        radius: root._blur
        samples: Math.min(37, Math.ceil(root._blur * 2) + 1)
        color: Qt.rgba(0, 0, 0, root._opacity)
        transparentBorder: true
        cached: root.cacheShadow
        // 略微扩散，让接触边更软，轮廓不那么硬
        spread: root.compact ? 0.0 : 0.02
        visible: root._on
        // 阴影图层自身必须不透明；半透明只来自 color 的 alpha
        opacity: 1
    }
}
