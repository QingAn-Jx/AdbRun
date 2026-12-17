import QtQuick
import QtQuick.Layouts

/**
 * 次级（菜单）页面用的悬浮工作台卡片。
 * 内容通过默认属性放进 ColumnLayout 的子项。
 *
 * 层次与终端/设备面板一致：画布上是 SoftShadow 加抬升底板，
 * 不是铺满的灰色板块。外圈留白给模糊半影留位置，圆角才像卡片，而不是被裁切的矩形。
 */
Item {
    id: root

    default property alias content: body.data
    /** 圆角略开一点，让外壳读起来像卡片，而不是一块面板。 */
    readonly property real plateRadius: Theme.shapeMd + 2
    /** 与画布的空隙——SoftShadow 需要底板外侧的空间。 */
    readonly property real floatInset: 2

    SoftShadow {
        source: plate
        level: Theme.elevCard
        radius: root.plateRadius
    }

    Rectangle {
        id: plate
        anchors.fill: parent
        anchors.margins: root.floatInset
        radius: root.plateRadius
        // 浅色三级台阶：画布 0.90 → 页面壳 0.965 → 卡片纯白 1.00，越靠上越亮。
        // 浅色以前和 AppCard 同为纯白（1.00:1），设置页读成白纸上贴白纸；
        // 但也不能停在 surfaceContainer（0.929）——画布回到 0.90 之后，
        // 那一档只比画布高 8 级，"中间那块板"会消失，内容像是直接贴在背景上。
        // 深色保持 surfaceContainer 不动：深色下页面壳本来就该比卡片暗。
        color: Theme.isDark ? Theme.surfaceContainer : Theme.surfaceContainerLow
        border.width: 0
        antialiasing: true
        smooth: true

        // 只裁内容列（不裁旁边的 SoftShadow）。
        // Item.clip 是轴对齐的；底板圆角仍画出圆角轮廓——内容靠页面 padding/margins 内缩。
        ColumnLayout {
            id: body
            anchors.fill: parent
            spacing: 0
            clip: true
        }
    }
}
