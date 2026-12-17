import QtQuick
import QtQuick.Layouts
import "../Controls"

/**
 * 管理页操作行：标题 + 说明 | 主按钮。
 * 密度和层级沿用旧 Widgets 版操作行（旧面板已移除）。
 */
Item {
    id: root

    property string title: ""
    property string body: ""
    property string buttonText: ""
    property string buttonIcon: ""
    property string buttonType: "filled"   // filled | tonal | outlined | text
    property bool danger: false
    // 直接用 Item.enabled，不要再声明同名属性，Qt 6 的 propertyCache 会对覆盖告警
    property bool showDivider: true

    signal clicked()

    // 高度由内容决定，说明文字变长时行要长高，不能裁掉
    implicitHeight: Math.max(56, row.implicitHeight + Theme.space4)
    Layout.fillWidth: true
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: 52

    property bool hovered: false

    Rectangle {
        anchors.fill: parent
        anchors.leftMargin: -4
        anchors.rightMargin: -4
        radius: Theme.shapeSm
        color: root.hovered ? Theme.itemHover : "transparent"
        Behavior on color {
            enabled: Theme.animationEnabled
            ColorAnimation { duration: 80 }
        }
    }

    RowLayout {
        id: row
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: Theme.space2
        anchors.bottomMargin: Theme.space2
        spacing: 14

        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 80
            Layout.alignment: Qt.AlignVCenter
            spacing: 4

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
                text: root.body
                visible: text.length > 0
                wrapMode: Text.WordWrap
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontCaption
                lineHeight: 1.35
            }
        }

        AppButton {
            type: root.danger ? "outlined" : root.buttonType
            size: "sm"
            text: root.buttonText
            icon: root.buttonIcon
            enabled: root.enabled
            Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
            Layout.preferredHeight: 30
            // 说明换行时，不要把操作按钮挤扁
            Layout.maximumWidth: Math.max(88, root.width * 0.32)
            onClicked: root.clicked()
        }
    }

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
    }

    HoverHandler {
        onHoveredChanged: root.hovered = hovered
    }
}
