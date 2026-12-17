import QtQuick

/**
 * 紧凑的状态或计数徽标。
 * variant: subtle | solid | outline
 * tone: primary | success | warning | danger | info | neutral
 */
Item {
    id: control

    property string text: ""
    property string tone: "primary"
    property string variant: "subtle"
    property bool dot: false

    readonly property color toneColor: {
        if (tone === "success") return Theme.success
        if (tone === "warning") return Theme.warning
        if (tone === "danger") return Theme.danger
        if (tone === "info") return Theme.info
        if (tone === "neutral") return Theme.onSurfaceVariantColor
        return Theme.primary
    }
    readonly property bool solid: variant === "solid"

    implicitWidth: dot ? 10 : Math.max(22, label.implicitWidth + Theme.space3 * 2)
    implicitHeight: dot ? 10 : 24
    // 只用隐式尺寸，避免父级 Layout 指定大小时被裁切

    Rectangle {
        anchors.fill: parent
        radius: Theme.shapeFull
        color: {
            if (control.dot || control.solid)
                return control.toneColor
            // subtle 和 outline：浅色铺底（outline 不再用描边）
            return Qt.rgba(control.toneColor.r, control.toneColor.g, control.toneColor.b,
                           control.variant === "outline"
                               ? (Theme.isDark ? 0.22 : 0.12)
                               : (Theme.isDark ? 0.18 : 0.10))
        }
        border.width: 0

        Text {
            id: label
            visible: !control.dot
            anchors.centerIn: parent
            text: control.text
            // solid：深色底用浅色字；底板太亮时才用深色字（例如 warning）
            color: {
                if (!control.solid) {
                    // 深色品牌徽标使用容器前景色，实心按钮用的 primary 在淡底上太暗。
                    if (Theme.isDark && control.tone === "primary")
                        return Theme.onPrimaryContainerColor
                    return control.toneColor
                }
                // danger 在深色下是浅红底，白字压不住——统一取 onDanger
                if (control.tone === "danger")
                    return Theme.onDangerColor
                // 用相对亮度近似判断，品牌色、危险色、成功色仍用浅色 onPrimary
                var L = 0.2126 * control.toneColor.r
                        + 0.7152 * control.toneColor.g
                        + 0.0722 * control.toneColor.b
                return L > 0.55 ? Theme.onSurfaceColor : Theme.onPrimaryColor
            }
            font.pixelSize: Theme.fontCaption
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }
    }
}
