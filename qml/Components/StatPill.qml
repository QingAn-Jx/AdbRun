import QtQuick
import QtQuick.Layouts

/**
 * 紧凑指标胶囊，沿用旧 Widgets 版自检的小胶囊（已移除）。
 * 布局：色点 · 标签 · 数值
 * tone: primary | success | warning | danger | info | neutral
 */
Item {
    id: root

    property string label: ""
    property string value: "0"
    property string tone: "primary"
    property bool emphasized: false

    readonly property color accent: {
        if (tone === "success") return Theme.success
        if (tone === "warning") return Theme.warning
        if (tone === "danger") return Theme.danger
        if (tone === "info") return Theme.info
        if (tone === "neutral") return Theme.onSurfaceVariantColor
        return Theme.primary
    }

    // 给信息较密的工作台头图用的紧凑指标胶囊
    implicitWidth: Math.ceil(row.implicitWidth + 16)
    implicitHeight: 22

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: {
            if (root.emphasized)
                return Qt.rgba(root.accent.r, root.accent.g, root.accent.b,
                               Theme.isDark ? 0.22 : 0.12)
            return Theme.isDark ? Theme.surfaceContainerHighest : Qt.rgba(0, 0, 0, 0.05)
        }
        border.width: 0

        Row {
            id: row
            anchors.centerIn: parent
            spacing: 5

            Rectangle {
                width: 5
                height: 5
                radius: 2.5
                anchors.verticalCenter: parent.verticalCenter
                color: root.accent
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: root.label
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontCaption
                font.weight: Font.Medium
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: root.value
                color: root.emphasized ? root.accent : Theme.onSurfaceColor
                font.pixelSize: Theme.fontCaption
                font.weight: Font.DemiBold
                font.family: "Cascadia Mono, Consolas, monospace"
            }
        }
    }
}
