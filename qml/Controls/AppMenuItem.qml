import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Components"

Rectangle {
    id: root

    property string text: ""
    /** qml/Icons/ 里的 SVG 图标名（优先使用） */
    property string icon: ""
    /** 旧的 Unicode 回退字符 */
    property string iconGlyph: ""
    property string shortcutText: ""
    property string tone: ""
    property bool destructive: false
    property bool checkable: false
    property bool checked: false
    property var closeTarget: null
    readonly property bool isDanger: destructive || tone === "danger"

    signal triggered()
    signal clicked()

    width: parent ? parent.width : 180
    height: 36
    radius: Theme.shapeXs
    opacity: enabled ? 1.0 : 0.45

    color: {
        if (!root.enabled) return "transparent"
        if (ma.pressed) {
            return root.isDanger
                ? Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b, 0.18)
                : Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.16)
        }
        if (ma.containsMouse) {
            return root.isDanger
                ? Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b, 0.10)
                : (Theme.isDark ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.04))
        }
        return "transparent"
    }

    Behavior on color {
        enabled: Theme.animationEnabled
        ColorAnimation { duration: Theme.motionShortMs }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.space3
        anchors.rightMargin: Theme.space3
        spacing: Theme.space2

        // 固定左侧图标槽：无图标项也占位，文字列对齐（系统菜单手感）
        Item {
            Layout.preferredWidth: 18
            Layout.preferredHeight: 18
            Layout.alignment: Qt.AlignVCenter

            AppIcon {
                anchors.centerIn: parent
                visible: root.checkable
                         || root.icon.length > 0
                         || root.iconGlyph.length > 0
                name: root.checkable ? (root.checked ? "check" : "") : root.icon
                glyph: root.checkable ? "" : root.iconGlyph
                size: 16
                color: root.isDanger ? Theme.danger
                                     : (root.checked ? Theme.primary : Theme.onSurfaceColor)
            }
        }

        Text {
            Layout.fillWidth: true
            Layout.fillHeight: true
            text: root.text
            color: root.isDanger ? Theme.danger : Theme.onSurfaceColor
            font.pixelSize: Theme.fontBody
            font.weight: root.checked ? Font.Bold : Font.Normal
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }

        Text {
            id: shortcutTextItem
            visible: root.shortcutText.length > 0
            Layout.fillHeight: true
            text: root.shortcutText
            color: Theme.onSurfaceVariantColor
            font.pixelSize: Theme.fontCaption
            verticalAlignment: Text.AlignVCenter
        }
    }

    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: root.enabled
        cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: {
            if (!root.enabled)
                return
            if (root.checkable)
                root.checked = !root.checked
            // 先关掉菜单。对话框会停在 QEventLoop 上；如果先发 triggered()，
            // 菜单要等对话框关掉才会执行到 close()。
            var menu = root.closeTarget
            if (!menu || menu.close === undefined) {
                var p = root.parent
                while (p) {
                    if (p.close !== undefined) {
                        menu = p
                        break
                    }
                    p = p.parent
                }
            }
            if (menu) {
                if (menu.closeNow !== undefined)
                    menu.closeNow()
                else if (menu.close !== undefined)
                    menu.close()
            }
            root.triggered()
            root.clicked()
        }
    }
}
