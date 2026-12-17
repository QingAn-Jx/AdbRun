import QtQuick
import QtQuick.Window
import Qt5Compat.GraphicalEffects

/**
 * 随主题着色的单色 SVG 图标。
 *
 * 用法：
 *   AppIcon { name: "dashboard"; size: 18; color: Theme.primary }
 *   AppIcon { name: "check"; size: 16 }          // 默认 onSurface
 *   AppIcon { name: "refresh"; spinning: true }
 *
 * 图标放在 qml/Icons/<name>.svg（黑色描边，经 ColorOverlay 重新着色）。
 * 优先用语义名称，少用 Unicode 字形——跨字体 / DPI 更稳。
 *
 * 清晰度：
 *   - 按 ceil(size × dpr) 设备像素栅格化（与屏幕 1:1）。
 *   - 避免强制 2× 再平滑缩小（会让 12–16px 图标发糊）。
 *   - 18px 以下关掉 ColorOverlay 抗锯齿；几何取整（不要半像素）。
 *
 * 向后兼容：`name` 为空且设置了 `glyph` 时，回退到 Text
 * （迁移调用点期间的旧路径）。优先用 `name`。
 */
Item {
    id: root

    /** 对应 Icons/<name>.svg 的图标键（例如 "dashboard"、"check"） */
    property string name: ""
    /** `name` 为空时的可选 Unicode 回退 */
    property string glyph: ""
    /** 方形图标盒的像素尺寸 */
    property int size: 18
    /** 着色——绑定 Theme token（primary、onSurfaceColor 等） */
    property color color: Theme.onSurfaceColor
    /**
     * 为 false 时，即使父控件禁用也保持完全不透明。
     * 按钮已经把弱化墨色写进 `color`；再叠这层 38% 变暗，
     * 会让深色炭黑底板上的播放 / CTA 图标几乎看不见。
     */
    property bool dimWhenDisabled: true
    /** 持续旋转（刷新 / 加载提示） */
    property bool spinning: false
    /** 水平镜像（RTL / 箭头翻转） */
    property bool mirror: false

    readonly property bool _hasSvg: name.length > 0
    readonly property bool _hasGlyph: !_hasSvg && glyph.length > 0
    readonly property url _source: _hasSvg
        ? Qt.resolvedUrl("../Icons/" + name + ".svg")
        : ""

    // 优先用窗口 DPR，否则回退到 Screen
    readonly property real _dpr: {
        var w = Window.window
        if (w && w.devicePixelRatio > 0)
            return w.devicePixelRatio
        return Screen.devicePixelRatio > 0 ? Screen.devicePixelRatio : 1
    }
    // 对齐设备像素——不再额外软缩小。最小为 1。
    readonly property int _raster: Math.max(1, Math.ceil(root.size * root._dpr))
    // 双线性过滤会在 toast / chip 尺寸上糊掉细描边
    readonly property bool _softScale: root.size >= 20

    implicitWidth: size
    implicitHeight: size
    width: size
    height: size
    visible: _hasSvg || _hasGlyph
    opacity: (!root.dimWhenDisabled || root.enabled) ? 1.0 : 0.38

    // SVG 路径（优先）
    Image {
        id: src
        // 整数盒——父级尺寸为奇数时避免 anchors.fill 半像素
        x: 0
        y: 0
        width: root.size
        height: root.size
        visible: false
        source: root._source
        sourceSize.width: root._raster
        sourceSize.height: root._raster
        fillMode: Image.PreserveAspectFit
        smooth: root._softScale
        asynchronous: false
        mipmap: false
        mirror: root.mirror
    }

    ColorOverlay {
        id: overlay
        x: 0
        y: 0
        width: root.size
        height: root.size
        source: src
        color: root.color
        visible: root._hasSvg
        // 特效抗锯齿会进一步软化小标记的边缘
        antialiasing: root.size >= 20
        transformOrigin: Item.Center
        RotationAnimation on rotation {
            running: root.spinning && root._hasSvg && Theme.animationEnabled
            from: 0
            to: 360
            duration: 900
            loops: Animation.Infinite
        }
        rotation: root.spinning && !Theme.animationEnabled ? 0 : rotation
    }

    // 旧 Unicode 字形路径——NativeRendering 在小尺寸下保持锐利
    Text {
        x: Math.round((root.size - width) / 2)
        y: Math.round((root.size - height) / 2)
        visible: root._hasGlyph
        text: root.glyph
        color: root.color
        font.pixelSize: Math.round(root.size * 0.92)
        font.weight: Font.DemiBold
        renderType: Text.NativeRendering
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
}
