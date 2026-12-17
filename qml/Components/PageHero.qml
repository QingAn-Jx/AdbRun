import QtQuick
import QtQuick.Layouts
import "../Controls"

/**
 * 工作台页头：标题 + 副标题 | 右侧指标或操作。
 * 密度沿用旧 Widgets 版页头（旧页面已移除）。
 */
Item {
    id: root

    property string title: ""
    property string subtitle: ""
    /** 可选的 SVG 图标名，显示在标题左侧的浅色胶囊里。 */
    property string icon: ""
    property string iconTone: "primary"

    default property alias trailing: trailingHost.data

    readonly property color accent: {
        if (iconTone === "success") return Theme.success
        if (iconTone === "warning") return Theme.warning
        if (iconTone === "danger") return Theme.danger
        if (iconTone === "info") return Theme.info
        return Theme.primary
    }

    // 紧凑的工作台页头，不是营销横幅
    implicitHeight: Math.max(44, body.implicitHeight + 16)
    Layout.fillWidth: true
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: 40

    RowLayout {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: 14
        anchors.rightMargin: 12
        anchors.topMargin: 8
        anchors.bottomMargin: 8
        spacing: 8

        Rectangle {
            visible: root.icon.length > 0 && root.width >= 420
            Layout.preferredWidth: 26
            Layout.preferredHeight: 26
            Layout.alignment: Qt.AlignVCenter
            radius: Theme.shapeXs
            color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b,
                           Theme.isDark ? 0.18 : 0.10)

            AppIcon {
                anchors.centerIn: parent
                name: root.icon
                size: 14
                color: root.accent
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 100
            Layout.alignment: Qt.AlignVCenter
            spacing: 1

            Text {
                Layout.fillWidth: true
                text: root.title
                color: Theme.onSurfaceColor
                // 工具页标题用 fontLabel+2，不用展示级的 fontTitle
                font.pixelSize: Theme.fontTitleSmall
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            Text {
                Layout.fillWidth: true
                text: root.subtitle
                visible: text.length > 0
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontCaption
                wrapMode: Text.WordWrap
                maximumLineCount: 1
                elide: Text.ElideRight
            }
        }

        // 右侧指标换行，不溢出页头
        Flow {
            id: trailingHost
            readonly property real maxW: Math.max(120, Math.min(root.width * 0.48, 420))
            Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
            Layout.maximumWidth: maxW
            Layout.preferredWidth: Math.min(implicitWidth > 0 ? implicitWidth : maxW, maxW)
            Layout.fillWidth: false
            spacing: 6
            flow: Flow.LeftToRight
        }
    }

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.05)
    }
}
