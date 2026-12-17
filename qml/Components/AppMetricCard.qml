import QtQuick
import QtQuick.Layouts
import "../Controls"

/**
 * KPI 指标卡——仪表盘条带上的一格。
 *
 * 层次：图标胶囊 + 标签 → 主数值 → 变化胶囊 + 补充说明。
 * 颜色：柔和实心底板 + SoftShadow；强调色只出现在胶囊和文字上（底板不加渐变）。
 * 悬停：和 AppCard 同一套——只把阴影变柔，底板不染色、不抬起。
 * 只用 Theme token。
 */
Item {
    id: root

    /** SVG 图标名，来自 qml/Icons/ */
    property string icon: ""
    /** 旧版 Unicode 回退字形 */
    property string iconGlyph: ""
    property string label: ""
    property string value: ""
    property string delta: ""
    property string meta: ""
    /** 为 true 时变化显示 ↑；为 false 且已设变化时显示 · */
    property bool rising: false
    /** 取值：primary | success | warning | danger | info */
    property string tone: "primary"
    /** 中性仪表盘变体：没有彩色胶囊，也没有抬升阴影。 */
    property bool quiet: false
    /**
     * 为 false 时不处理点击（悬停阴影仍然有效，和 AppCard 一样）。
     */
    property bool interactive: true
    /**
     * 安静的悬停反馈（只有阴影）。对齐 AppCard.hoverFloat。
     * 不做平移或浮起——底板颜色保持不动。
     */
    property bool hoverFloat: true
    property int elevation: Theme.elevCard
    property bool hovered: false
    property bool selected: false
    signal clicked()

    readonly property color accent: {
        if (quiet) return Theme.onSurfaceColor
        if (tone === "success") return Theme.success
        if (tone === "warning") return Theme.warning
        if (tone === "danger") return Theme.danger
        if (tone === "info") return Theme.info
        return Theme.primary
    }

    implicitWidth: 200
    implicitHeight: 112
    height: implicitHeight

    SoftShadow {
        source: plate
        level: {
            // 始终留一点抬升，卡片才像浮着，而不是平切出来的块
            if (root.quiet)
                return 0
            var base = Math.max(1, root.elevation)
            if (root.hoverFloat && root.hovered)
                return base + 1
            return base
        }
        compact: false
    }

    Rectangle {
        id: plate
        anchors.fill: parent
        radius: Theme.shapeMd + 2
        antialiasing: true
        smooth: true
        // 只有实心底板——悬停不染色（AppCard 的做法）
        color: Theme.surfaceContainerLowest
        border.width: 0

        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.space4
            anchors.rightMargin: Theme.space4
            anchors.topMargin: Theme.space4
            anchors.bottomMargin: Theme.space3
            spacing: 0
            z: 1

            // 第 1 行：图标 + 标签
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 26
                spacing: Theme.space2

                Rectangle {
                    Layout.preferredWidth: 26
                    Layout.preferredHeight: 26
                    radius: Theme.shapeXs
                    color: root.quiet
                        ? Theme.surfaceContainerHigh
                        : Qt.rgba(root.accent.r, root.accent.g, root.accent.b,
                                  Theme.isDark ? 0.18 : 0.12)
                    border.width: 0

                    AppIcon {
                        anchors.centerIn: parent
                        name: root.icon
                        glyph: root.iconGlyph
                        size: 14
                        color: root.quiet ? Theme.onSurfaceVariantColor : root.accent
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: root.label
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    font.weight: Font.Medium
                    elide: Text.ElideRight
                }
            }

            Item { Layout.preferredHeight: 8 }

            // 第 2 行：主数值
            Text {
                Layout.fillWidth: true
                text: root.value
                color: Theme.onSurfaceColor
                font.pixelSize: 24
                font.weight: Font.Bold
                font.letterSpacing: -0.5
                elide: Text.ElideRight
            }

            Item { Layout.fillHeight: true; Layout.minimumHeight: 6 }

            // 第 3 行：变化 + 补充说明
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 18
                spacing: 6
                visible: root.delta.length > 0 || root.meta.length > 0

                Rectangle {
                    visible: root.delta.length > 0
                    Layout.preferredHeight: 18
                    Layout.preferredWidth: deltaRow.implicitWidth + 10
                    radius: Theme.shapeFull
                    color: root.quiet
                        ? Theme.surfaceContainerHigh
                        : Qt.rgba(root.accent.r, root.accent.g, root.accent.b,
                                  Theme.isDark ? 0.18 : 0.12)
                    border.width: 0

                    Row {
                        id: deltaRow
                        anchors.centerIn: parent
                        spacing: 3

                        Text {
                            text: root.rising ? "↑" : "·"
                            color: root.quiet ? Theme.onSurfaceVariantColor : root.accent
                            font.pixelSize: 10
                            font.weight: Font.Bold
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            text: root.delta
                            color: root.quiet ? Theme.onSurfaceVariantColor : root.accent
                            font.pixelSize: 10
                            font.weight: Font.DemiBold
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: root.meta
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    elide: Text.ElideRight
                    opacity: 0.88
                }
            }
        }

        // HoverHandler 跟踪整张卡片，不抢走子项的悬停和点击。
        // 不浮起、不平移——只有阴影，和 AppCard 一样。
        HoverHandler {
            enabled: root.hoverFloat && !root.quiet
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onHoveredChanged: root.hovered = hovered
        }

        TapHandler {
            enabled: root.interactive && !root.quiet
            acceptedButtons: Qt.LeftButton
            onTapped: root.clicked()
        }
    }
}
