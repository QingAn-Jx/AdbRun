import QtQuick
import QtQuick.Layouts
import "../Controls"

/**
 * 次级工作区菜单条（放在标题栏下方时使用）。
 * 与 AdbTopBar 一致：纯文字菜单，没有底板，只在底部画下划线。
 */
Item {
    id: root
    height: Theme.workbenchChromeH
    property string currentPage: "terminal"
    signal pageRequested(string pageId)

    readonly property var items: [
        { id: "terminal",   label: qsTr("终端") },
        { id: "appearance", label: qsTr("外观") },
        { id: "automation", label: qsTr("自动化") },
        { id: "config",     label: qsTr("设置") }
    ]

    Rectangle {
        anchors.fill: parent
        color: Theme.surfaceContainerLow
    }
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        color: Theme.outlineVariant
    }

    Row {
        id: tabRow
        anchors.left: parent.left
        anchors.leftMargin: Theme.space3
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        height: 28

        Repeater {
            id: tabRepeater
            model: root.items
            delegate: Item {
                id: cell
                property bool selected: root.currentPage === modelData.id
                property bool hovered: ma.containsMouse
                height: tabRow.height
                width: Math.max(36, label.implicitWidth + 18)

                Text {
                    id: label
                    anchors.centerIn: parent
                    anchors.verticalCenterOffset: cell.selected ? -1 : 0
                    text: modelData.label
                    color: (cell.selected || cell.hovered)
                           ? Theme.onSurfaceColor
                           : Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    font.weight: cell.selected ? Font.DemiBold : Font.Medium
                }

                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    width: cell.selected
                           ? Math.max(12, Math.min(parent.width - 10, label.implicitWidth))
                           : 0
                    height: 2
                    radius: 1
                    color: Theme.primary
                    visible: cell.selected
                }

                MouseArea {
                    id: ma
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.pageRequested(modelData.id)
                }
            }
        }
    }
}
