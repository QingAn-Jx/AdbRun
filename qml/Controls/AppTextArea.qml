import QtQuick
import QtQuick.Layouts
import "../Components"

/**
 * 多行描边编辑器，空闲、悬停、焦点、错误的表现与 AppTextField 一致。
 * 只用 TextEdit（Basic 样式）。回车插入换行，对话框靠自己的按钮保存。
 */
Item {
    id: control
    property alias text: field.text
    property alias cursorPosition: field.cursorPosition
    property string placeholder: ""
    property string label: ""
    property bool isHovered: false
    property bool error: false
    property string helperText: ""
    /** 空 = 跟随 UI 字体；终端/指令可设 Consolas */
    property string fontFamily: ""
    property int minLines: 5
    property int wrapMode: TextEdit.Wrap

    signal textEdited()

    function forceActiveFocus() {
        field.forceActiveFocus()
    }

    function selectAll() {
        field.selectAll()
    }

    readonly property bool fieldFocused: field.activeFocus
    readonly property color accent: error ? Theme.danger : Theme.primary
    readonly property int linePx: Math.max(18, (fontFamily.length ? 13 : Theme.fontBody) + 6)
    readonly property int editorMinH: Math.max(40, minLines * linePx + 16)
    readonly property bool showAccent: field.activeFocus || error

    implicitWidth: 280
    implicitHeight: {
        var h = labelText.visible ? (editorMinH + 24) : (editorMinH + 8)
        if (helperLabel.visible)
            h += helperLabel.implicitHeight + 6
        return h
    }
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: implicitHeight

    activeFocusOnTab: false
    Accessible.role: Accessible.EditableText
    Accessible.name: label.length ? label : placeholder

    ColumnLayout {
        anchors.fill: parent
        spacing: 4

        Text {
            id: labelText
            Layout.fillWidth: true
            text: control.label
            visible: text.length > 0
            color: {
                if (control.error)
                    return Theme.danger
                if (field.activeFocus)
                    return Theme.primary
                return Theme.onSurfaceVariantColor
            }
            font.pixelSize: Theme.fontCaption
            font.weight: Font.DemiBold
            Behavior on color {
                enabled: Theme.animationEnabled
                ColorAnimation { duration: Theme.motionShortMs }
            }
        }

        Item {
            id: plateWrap
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: control.editorMinH + 4

            Rectangle {
                anchors.fill: box
                anchors.margins: -3
                radius: Theme.shapeSm + 3
                color: "transparent"
                border.width: 2
                border.color: control.accent
                opacity: field.activeFocus && control.enabled
                         ? (Theme.isDark ? 0.28 : 0.18) : 0
                z: 0
                antialiasing: true
                Behavior on opacity {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: Theme.motionShortMs }
                }
            }

            Rectangle {
                id: box
                anchors.fill: parent
                anchors.margins: 2
                z: 1
                radius: Theme.shapeSm
                antialiasing: true
                color: !control.enabled ? Theme.surfaceContainerHigh
                                        : Theme.surfaceContainerLowest
                border.width: control.showAccent ? 1.5 : 1
                border.color: {
                    if (!control.enabled)
                        return Qt.rgba(Theme.outlineVariant.r, Theme.outlineVariant.g,
                                       Theme.outlineVariant.b, 0.55)
                    if (control.error)
                        return Theme.danger
                    if (field.activeFocus)
                        return Theme.primary
                    if (control.isHovered)
                        return Theme.outline
                    return Qt.rgba(
                        Theme.outline.r * 0.35 + Theme.outlineVariant.r * 0.65,
                        Theme.outline.g * 0.35 + Theme.outlineVariant.g * 0.65,
                        Theme.outline.b * 0.35 + Theme.outlineVariant.b * 0.65,
                        1.0
                    )
                }
                Behavior on border.color {
                    enabled: Theme.animationEnabled
                    ColorAnimation { duration: Theme.motionShortMs }
                }

                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 1
                    radius: Math.max(0, parent.radius - 1)
                    color: Theme.onSurfaceColor
                    opacity: control.isHovered && !field.activeFocus
                             && !control.error && control.enabled ? 0.025 : 0
                    Behavior on opacity {
                        enabled: Theme.animationEnabled
                        NumberAnimation { duration: 80 }
                    }
                }

                Flickable {
                    id: flick
                    anchors.fill: parent
                    anchors.leftMargin: Theme.space3
                    anchors.rightMargin: Theme.space2
                    anchors.topMargin: 8
                    anchors.bottomMargin: 8
                    contentWidth: control.wrapMode === TextEdit.NoWrap
                                  ? Math.max(width, field.contentWidth)
                                  : width
                    contentHeight: Math.max(height, field.implicitHeight)
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    flickableDirection: control.wrapMode === TextEdit.NoWrap
                                        ? Flickable.HorizontalAndVerticalFlick
                                        : Flickable.VerticalFlick
                    interactive: contentHeight > height + 1
                                 || (control.wrapMode === TextEdit.NoWrap
                                     && contentWidth > width + 1)

                    function clampY(y) {
                        var maxY = Math.max(0, contentHeight - height)
                        contentY = Math.min(maxY, Math.max(0, y))
                    }

                    function ensureCursorVisible() {
                        var r = field.cursorRectangle
                        var top = r.y
                        var bottom = r.y + r.height
                        if (top < contentY)
                            contentY = Math.max(0, top)
                        else if (bottom > contentY + height)
                            contentY = Math.max(0, bottom - height)
                    }

                    WheelHandler {
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        onWheel: function (event) {
                            var dy = 0
                            if (event.pixelDelta && event.pixelDelta.y !== 0)
                                dy = -event.pixelDelta.y
                            else if (event.angleDelta && event.angleDelta.y !== 0)
                                dy = -(event.angleDelta.y / 120.0) * 36
                            if (dy !== 0)
                                flick.clampY(flick.contentY + dy)
                            event.accepted = true
                        }
                    }

                    TextEdit {
                        id: field
                        width: control.wrapMode === TextEdit.NoWrap
                               ? Math.max(flick.width, contentWidth)
                               : flick.width
                        wrapMode: control.wrapMode
                        enabled: control.enabled
                        color: control.enabled ? Theme.onSurfaceColor
                             : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                                       Theme.onSurfaceColor.b, 0.38)
                        font.pixelSize: Theme.fontBody
                        font.family: control.fontFamily.length
                                     ? control.fontFamily
                                     : Qt.application.font.family
                        selectByMouse: true
                        activeFocusOnTab: control.enabled
                        persistentSelection: true
                        selectionColor: Theme.primaryContainer
                        selectedTextColor: Theme.onPrimaryContainerColor
                        cursorDelegate: Rectangle {
                            width: 1.5
                            color: control.accent
                            visible: field.activeFocus
                        }
                        onTextChanged: {
                            control.textEdited()
                            Qt.callLater(flick.ensureCursorVisible)
                        }
                        onCursorRectangleChanged: flick.ensureCursorVisible()
                        Keys.onPressed: function (event) {
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                                Qt.callLater(flick.ensureCursorVisible)
                        }

                        Text {
                            anchors.fill: parent
                            text: control.placeholder
                            color: Qt.rgba(
                                Theme.onSurfaceVariantColor.r,
                                Theme.onSurfaceVariantColor.g,
                                Theme.onSurfaceVariantColor.b,
                                field.activeFocus ? 0.55 : 0.85
                            )
                            font.pixelSize: field.font.pixelSize
                            font.family: field.font.family
                            wrapMode: control.wrapMode === TextEdit.NoWrap
                                      ? Text.NoWrap
                                      : Text.Wrap
                            visible: !field.text.length
                        }
                    }
                }

                HoverHandler {
                    onHoveredChanged: control.isHovered = hovered
                }

                MouseArea {
                    anchors.fill: parent
                    z: -1
                    enabled: control.enabled && !field.activeFocus
                    cursorShape: Qt.IBeamCursor
                    onClicked: field.forceActiveFocus()
                }
            }
        }

        Text {
            id: helperLabel
            Layout.fillWidth: true
            visible: text.length > 0
            text: control.helperText
            color: control.error ? Theme.danger : Theme.onSurfaceVariantColor
            font.pixelSize: Theme.fontCaption
            wrapMode: Text.WordWrap
        }
    }
}
