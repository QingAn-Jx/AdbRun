import QtQuick
import QtQuick.Layouts

/**
 * 终端上方的命令纠错气泡：提示「可能想输入 · 来自指令库」。
 * 点建议只替换终端输入、不执行；关闭按钮或 Esc 忽略这一条。
 * positionAt() 按光标位置摆放，上方放不下就翻到光标下方，并返回是否完整可见。
 */
Rectangle {
    id: root
    property string command: ""
    signal accepted()
    signal dismissed()
    objectName: "CommandCorrectionHint"
    visible: false
    width: Math.max(0, Math.min(460, parent ? parent.width - Theme.space4 * 2 : 0))
    height: body.implicitHeight + Theme.space3 * 2
    radius: Theme.shapeSm
    color: Theme.surfaceContainerHigh
    border.width: 1
    border.color: Theme.outlineVariant
    z: 4

    function positionAt(target) {
        var caret = target.caretAnchor()
        var point = target.mapToItem(parent, caret.x, caret.y)
        var margin = Theme.space3
        x = Math.max(margin, Math.min(point.x, parent.width - width - margin))
        var above = point.y - height - Theme.space2
        y = above >= margin ? above : point.y + caret.height + Theme.space2
        return width >= 260 && y + height <= parent.height - margin
    }

    // 吃掉底板上的点击，焦点仍留在终端。
    MouseArea { anchors.fill: parent }
    ColumnLayout {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Theme.space3
        spacing: Theme.space1
        Text {
            text: qsTr("可能想输入 · 来自指令库")
            color: Theme.onSurfaceVariantColor
            font.pixelSize: Theme.fontCaption
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space2
            Rectangle {
                id: suggestion
                objectName: "acceptCommandCorrection"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                implicitHeight: Theme.controlHeightSm
                radius: Theme.shapeXs
                color: !enabled ? "transparent" : commandMouse.pressed ? Theme.itemPress
                       : commandMouse.containsMouse ? Theme.itemHover : "transparent"
                border.width: activeFocus ? 1 : 0
                border.color: Theme.primary
                // 键盘焦点和 Tab 补全仍留在终端。
                activeFocusOnTab: false
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("采用 %1，仅替换输入，不执行").arg(root.command)
                Accessible.onPressAction: if (suggestion.enabled) root.accepted()
                Text {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.space2
                    anchors.rightMargin: Theme.space2
                    verticalAlignment: Text.AlignVCenter
                    text: root.command
                    textFormat: Text.PlainText
                    color: suggestion.enabled ? Theme.onSurfaceColor : Theme.onSurfaceVariantColor
                    font.family: Terminal.fontFamily
                    font.pixelSize: Theme.fontBody
                    elide: Text.ElideRight
                }
                MouseArea {
                    id: commandMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.accepted()
                }
                AppTooltip { text: qsTr("点击采用，仅替换输入\n%1").arg(root.command); target: commandMouse }
            }
            AppButton {
                objectName: "dismissCommandCorrection"
                type: "text"
                size: "sm"
                icon: "close"
                iconOnly: true
                contentColor: Theme.onSurfaceVariantColor
                Accessible.name: qsTr("忽略本条纠错建议")
                onClicked: root.dismissed()
                AppTooltip { text: qsTr("忽略 · Esc"); target: parent }
            }
        }
    }
}
