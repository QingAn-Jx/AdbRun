import QtQuick
import QtQuick.Layouts
import "../Components"

/**
 * 描边软输入框（shadcn / Fluent / MD3 outlined 的混合）：
 *   空闲   — 中性底板 + 发丝级 outlineVariant
 *   悬停   — 描边略加强（底板不染色）
 *   焦点   — primary 1.5–2px 边 + 单层柔和外环
 *   错误   — danger 边 + 辅助文字
 *
 * 避免双层光晕色罩再叠 primary@10% 底板染色（选中时发脏）。
 * 只用 TextInput（Basic 风格）——不跟 Fusion TextField 皮肤打架。
 */
Item {
    id: control
    property alias text: field.text
    property string placeholder: ""
    property string label: ""
    property string leadingGlyph: ""
    property bool showClear: true
    property bool isHovered: false
    property bool error: false
    property string helperText: ""
    /** 取值：password | normal */
    property bool echoPassword: false
    /** 空 = 跟随 UI 字体；终端/指令可设 Consolas */
    property string fontFamily: ""
    /** 紧凑行高（侧栏搜索等）；默认标准 controlHeightMd */
    property bool compact: false

    signal accepted()
    signal cleared()

    function forceActiveFocus() {
        field.forceActiveFocus()
    }

    function selectAll() {
        field.selectAll()
    }

    readonly property bool fieldFocused: field.activeFocus
    readonly property color accent: error ? Theme.danger : Theme.primary
    readonly property int plateHeight: compact ? Theme.controlHeightSm : Theme.controlHeightMd
    readonly property bool showAccent: field.activeFocus || error

    // 只给隐式尺寸——绝不强制 width/height。
    // 显式宽度会和 Layout.fillWidth 打架，在对话框/表单里把输入框裁成半宽。
    // Layout.minimumWidth 默认等于 implicitWidth（280）；密排时会
    // 溢出并画到下一列上。优先允许收缩，280 只作首选宽度。
    implicitWidth: 280
    Layout.minimumWidth: 0
    implicitHeight: {
        var h = labelText.visible ? (plateHeight + 20) : (plateHeight + 4)
        if (helperLabel.visible)
            h += 16
        return h
    }
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: implicitHeight

    activeFocusOnTab: false
    Accessible.role: Accessible.EditableText
    Accessible.name: label.length ? label : placeholder

    Column {
        anchors.fill: parent
        spacing: 4

        Text {
            id: labelText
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
            width: parent.width
            height: control.plateHeight + 4  // 给外圈焦点环留空

            // 单层柔和外环——键盘 / 焦点提示（不是双层色罩）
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

            // 输入底板——中性填充；状态画在描边上
            Rectangle {
                id: box
                anchors.fill: parent
                anchors.margins: 2
                z: 1
                radius: Theme.shapeSm + 1
                antialiasing: true
                smooth: true
                color: {
                    // 浅色：白底 + 发丝边；深色：输入框比卡片高一档，边界才立得住
                    if (!control.enabled)
                        return Theme.surfaceContainer
                    return Theme.isDark ? Theme.surfaceContainerHigh : Theme.surfaceContainerLowest
                }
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
                    // 空闲：比纯 outlineVariant 略强，浅色卡片上边才看得见
                    return Qt.rgba(
                        Theme.outline.r * 0.35 + Theme.outlineVariant.r * 0.65,
                        Theme.outline.g * 0.35 + Theme.outlineVariant.g * 0.65,
                        Theme.outline.b * 0.35 + Theme.outlineVariant.b * 0.65,
                        1.0
                    )
                }
                Behavior on color {
                    enabled: Theme.animationEnabled
                    ColorAnimation { duration: Theme.motionShortMs }
                }
                Behavior on border.color {
                    enabled: Theme.animationEnabled
                    ColorAnimation { duration: Theme.motionShortMs }
                }

                // 安静的悬停色罩——仅在未聚焦 / 非错误时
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

                Row {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.space3
                    anchors.rightMargin: Theme.space2
                    spacing: Theme.space2

                    // 前置图标 / 字形
                    Text {
                        visible: control.leadingGlyph.length > 0
                        anchors.verticalCenter: parent.verticalCenter
                        text: control.leadingGlyph
                        color: {
                            if (!control.enabled)
                                return Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                                               Theme.onSurfaceColor.b, 0.38)
                            if (control.error || field.activeFocus)
                                return control.accent
                            return Theme.onSurfaceVariantColor
                        }
                        font.pixelSize: Theme.fontLabel
                        width: 18
                        horizontalAlignment: Text.AlignHCenter
                        Behavior on color {
                            enabled: Theme.animationEnabled
                            ColorAnimation { duration: Theme.motionShortMs }
                        }
                    }

                    Item {
                        width: parent.width
                               - (control.leadingGlyph.length > 0 ? 18 + Theme.space2 : 0)
                               - (clearBtn.visible ? clearBtn.width + Theme.space1 : 0)
                        height: parent.height

                        TextInput {
                            id: field
                            anchors.fill: parent
                            enabled: control.enabled
                            color: control.enabled ? Theme.onSurfaceColor
                                 : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                                           Theme.onSurfaceColor.b, 0.38)
                            font.pixelSize: control.compact ? Theme.fontCaption : Theme.fontBody
                            font.family: control.fontFamily.length
                                         ? control.fontFamily
                                         : Qt.application.font.family
                            selectByMouse: true
                            verticalAlignment: TextInput.AlignVCenter
                            clip: true
                            echoMode: control.echoPassword ? TextInput.Password : TextInput.Normal
                            // 选区：柔和的 primary 容器（不是实心 primary 色块）
                            selectionColor: Theme.primaryContainer
                            selectedTextColor: Theme.onPrimaryContainerColor
                            activeFocusOnTab: control.enabled
                            cursorVisible: activeFocus
                            // 光标颜色跟随强调色，焦点更干净
                            cursorDelegate: Rectangle {
                                width: 1.5
                                color: control.accent
                                visible: field.activeFocus
                                SequentialAnimation on opacity {
                                    running: field.activeFocus
                                    loops: Animation.Infinite
                                    NumberAnimation { to: 0; duration: 530 }
                                    NumberAnimation { to: 0; duration: 80 }
                                    NumberAnimation { to: 1; duration: 530 }
                                }
                            }
                            onAccepted: control.accepted()

                            Text {
                                anchors.fill: parent
                                verticalAlignment: Text.AlignVCenter
                                text: control.placeholder
                                color: Qt.rgba(
                                    Theme.onSurfaceVariantColor.r,
                                    Theme.onSurfaceVariantColor.g,
                                    Theme.onSurfaceVariantColor.b,
                                    field.activeFocus ? 0.55 : 0.85
                                )
                                font.pixelSize: field.font.pixelSize
                                font.family: field.font.family
                                // 为空时聚焦也保留占位符（shadcn 风格）
                                visible: !field.text
                            }
                        }
                    }

                    // 清除（尾部）——仅在有内容时
                    Item {
                        id: clearBtn
                        visible: control.showClear && field.text.length > 0 && control.enabled
                        width: 28
                        height: parent.height
                        anchors.verticalCenter: parent.verticalCenter

                        Rectangle {
                            anchors.centerIn: parent
                            width: 20
                            height: 20
                            radius: 10
                            color: clearMa.containsMouse
                                   ? (clearMa.pressed ? Theme.itemPress : Theme.itemHover)
                                   : "transparent"

                            AppIcon {
                                anchors.centerIn: parent
                                name: "close"
                                size: 12
                                color: clearMa.containsMouse
                                       ? Theme.onSurfaceColor
                                       : Theme.onSurfaceVariantColor
                            }
                        }
                        MouseArea {
                            id: clearMa
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                field.text = ""
                                control.cleared()
                                field.forceActiveFocus()
                            }
                        }
                    }
                }

                HoverHandler {
                    onHoveredChanged: control.isHovered = hovered
                }

                // 点空白内边距 → 聚焦输入框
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
            width: parent.width
            visible: text.length > 0
            text: control.helperText
            color: control.error ? Theme.danger : Theme.onSurfaceVariantColor
            font.pixelSize: Theme.fontCaption
            wrapMode: Text.WordWrap
        }
    }
}
