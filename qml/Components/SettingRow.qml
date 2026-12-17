import QtQuick
import QtQuick.Layouts

/**
 * 设置列表行：标题 + 说明 | 右侧控件。
 * 外部子项放进右侧槽位（default property）。
 */
Item {
    id: root
    property string title: ""
    property string description: ""
    property bool showDivider: false
    property bool isHovered: false

    default property alias trailing: trailingHost.data

    // 放在 Column 里时撑满父级（Layout.* 在布局外会被忽略）。
    // 高度跟随内容，不要写死高度，否则多行说明会被裁掉。
    width: parent && parent.width > 0 ? parent.width : implicitWidth
    implicitWidth: 280
    implicitHeight: Math.max(52, row.implicitHeight + Theme.space3)
    clip: false
    Layout.fillWidth: true
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: 48

    data: [
        Rectangle {
            anchors.fill: parent
            anchors.leftMargin: -Theme.space2
            anchors.rightMargin: -Theme.space2
            radius: Theme.shapeSm
            color: root.isHovered ? Theme.itemHover : "transparent"
            Behavior on color {
                enabled: Theme.animationEnabled
                ColorAnimation { duration: 80 }
            }
        },
        RowLayout {
            id: row
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.topMargin: Theme.space2 - Theme.space1
            anchors.bottomMargin: Theme.space2
            spacing: Theme.space4

            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 80
                Layout.alignment: Qt.AlignVCenter
                spacing: 2

                Text {
                    Layout.fillWidth: true
                    text: root.title
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.Medium
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: root.description
                    visible: text.length > 0
                    wrapMode: Text.WordWrap
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    lineHeight: 1.3
                }
            }

            Item {
                id: trailingHost
                Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
                // 以子项真实尺寸为准；maximum 给到 52% 以免 segmented tabs / 长按钮被裁半截
                Layout.preferredWidth: Math.max(childrenRect.width, 1)
                Layout.preferredHeight: Math.max(32, childrenRect.height)
                Layout.maximumWidth: Math.max(120, root.width * 0.52)
                Layout.minimumWidth: Math.min(childrenRect.width, Layout.maximumWidth)
                implicitWidth: Math.max(childrenRect.width, 1)
                implicitHeight: Math.max(32, childrenRect.height)
                clip: false
            }
        },
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            visible: root.showDivider
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 0.08; color: Theme.outlineVariant }
                GradientStop { position: 0.92; color: Theme.outlineVariant }
                GradientStop { position: 1.0; color: "transparent" }
            }
            opacity: Theme.isDark ? 0.70 : 0.85
        },
        HoverHandler {
            onHoveredChanged: root.isHovered = hovered
        }
    ]
}
