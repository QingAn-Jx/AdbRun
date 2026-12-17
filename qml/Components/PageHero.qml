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
        if (iconTone === "success" || iconTone === "green") return Theme.success
        if (iconTone === "warning" || iconTone === "amber") return Theme.warning
        if (iconTone === "danger") return Theme.danger
        if (iconTone === "info" || iconTone === "sky") return Theme.info
        if (iconTone === "violet") return Theme.violet
        if (iconTone === "teal") return Theme.teal
        if (iconTone === "rose") return Theme.rose
        return Theme.accent
    }

    // 工作台页头：一条带品牌色微光的横幅，不是营销大图
    implicitHeight: Math.max(60, body.implicitHeight + 22)
    Layout.fillWidth: true
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: 56

    // 纯色页头底板：贴着 PageShell 圆角，上方两角必须与底板同半径，
    // 否则矩形底会从圆角外露出一小块尖角。
    Rectangle {
        anchors.fill: parent
        topLeftRadius: Theme.shapeMd + 2
        topRightRadius: Theme.shapeMd + 2
        bottomLeftRadius: 0
        bottomRightRadius: 0
        antialiasing: true
        // 页头底板用中性表面色，不再被强调色整块染色；颜色只留给图标和操作控件
        color: Theme.heroSurface
    }

    RowLayout {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: Theme.space4 + 2
        anchors.rightMargin: Theme.space4
        anchors.topMargin: 11
        anchors.bottomMargin: 11
        spacing: Theme.space3

        Rectangle {
            visible: root.icon.length > 0 && root.width >= 420
            Layout.preferredWidth: 34
            Layout.preferredHeight: 34
            Layout.alignment: Qt.AlignVCenter
            radius: Theme.shapeSm + 2
            color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b,
                           Theme.isDark ? 0.24 : 0.15)
            border.width: 1
            border.color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b,
                                  Theme.isDark ? 0.34 : 0.24)

            AppIcon {
                anchors.centerIn: parent
                name: root.icon
                size: 17
                color: root.accent
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 100
            Layout.alignment: Qt.AlignVCenter
            spacing: 2

            Text {
                Layout.fillWidth: true
                text: root.title
                color: Theme.onSurfaceColor
                font.pixelSize: Theme.fontHeadline
                font.weight: Font.DemiBold
                font.letterSpacing: 0.2
                elide: Text.ElideRight
            }
            Text {
                Layout.fillWidth: true
                text: root.subtitle
                visible: text.length > 0
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontLabel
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
