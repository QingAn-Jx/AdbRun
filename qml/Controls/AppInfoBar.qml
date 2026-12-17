import QtQuick
import QtQuick.Layouts
import "../Components"

/**
 * 行内信息条 / 轻提示：success | warning | error | info。
 * 左侧柔和强调色加浅色底板，关闭按钮可选。
 */
Item {
    id: control
    /** info | success | warning | error，信息类型 */
    property string severity: "info"
    property string title: ""
    property string message: ""
    property bool closable: true
    property bool open: true
    signal closed()

    readonly property color accent: {
        if (severity === "success") return Theme.success
        if (severity === "warning") return Theme.warning
        if (severity === "error") return Theme.danger
        return Theme.info
    }
    readonly property string iconName: {
        if (severity === "success") return "check"
        if (severity === "warning") return "alert"
        if (severity === "error") return "close"
        return "info"
    }

    implicitWidth: 400
    // 关闭后干净收起，让表单重新排版
    implicitHeight: open ? Math.max(52, row.implicitHeight + Theme.space3 * 2) : 0
    Layout.fillWidth: true
    Layout.preferredHeight: implicitHeight
    visible: implicitHeight > 0.5 && (title.length > 0 || message.length > 0)
    opacity: open ? 1 : 0
    clip: true

    Behavior on implicitHeight {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
    }
    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function close() {
        open = false
        closed()
    }

    SoftShadow {
        source: plate
        level: 1
        compact: true
    }

    Rectangle {
        id: plate
        anchors.fill: parent
        radius: Theme.shapeSm
        // 语义色直接铺进填充，不画细边
        color: {
            var base = Theme.surfaceContainerLowest
            var a = control.accent
            var t = Theme.isDark ? 0.14 : 0.08
            return Qt.rgba(
                base.r * (1 - t) + a.r * t,
                base.g * (1 - t) + a.g * t,
                base.b * (1 - t) + a.b * t,
                1.0
            )
        }
        border.width: 0
        antialiasing: true

        // 左侧强调条
        Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.margins: 6
            width: 3
            radius: 1.5
            color: control.accent
        }

        RowLayout {
            id: row
            anchors.fill: parent
            anchors.leftMargin: Theme.space4 + 4
            anchors.rightMargin: Theme.space3
            anchors.topMargin: Theme.space3
            anchors.bottomMargin: Theme.space3
            spacing: Theme.space3

            // 图标胶囊
            Rectangle {
                Layout.alignment: Qt.AlignVCenter
                width: 28
                height: 28
                radius: 14
                color: Qt.rgba(control.accent.r, control.accent.g, control.accent.b,
                               Theme.isDark ? 0.22 : 0.14)
                AppIcon {
                    anchors.centerIn: parent
                    name: control.iconName
                    size: 14
                    color: control.accent
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    Layout.fillWidth: true
                    text: control.title
                    visible: text.length > 0
                    color: Theme.onSurfaceColor
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: control.message
                    visible: text.length > 0
                    wrapMode: Text.WordWrap
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    lineHeight: 1.3
                }
            }

            // 关闭按钮，与信息条内容垂直居中
            Rectangle {
                visible: control.closable
                Layout.alignment: Qt.AlignVCenter
                Layout.preferredWidth: 28
                Layout.preferredHeight: 28
                width: 28
                height: 28
                radius: Theme.shapeXs
                color: closeMa.containsMouse
                       ? (closeMa.pressed ? Theme.itemPress : Theme.itemHover)
                       : "transparent"
                AppIcon {
                    anchors.centerIn: parent
                    name: "close"
                    size: 14
                    color: Theme.onSurfaceVariantColor
                }
                MouseArea {
                    id: closeMa
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: control.close()
                }
            }
        }
    }
}
