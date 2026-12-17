import QtQuick
import QtQuick.Layouts
import "../Controls"

/**
 * 内容卡片：表面层级负责区分卡片，强调色只用于小面积图标。
 */
Item {
    id: root
    property string title: ""
    property string subtitle: ""
    /** qml/Icons/ 里的 SVG 图标名（优先） */
    property string headerIcon: ""
    /** headerIcon 不是 SVG 名时的旧 Unicode 回退——优先用 headerIcon */
    property string headerIconGlyph: ""
    property color headerIconColor: Theme.onSurfaceVariantColor
    property bool showHeaderDivider: false
    property int elevation: Theme.elevCard
    property int contentSpacing: Theme.space3
    property int padding: Theme.space4
    /** 安静的悬停反馈（只动阴影）。 */
    property bool hoverFloat: true
    property bool hovered: false
    /** 可选的标签式标题操作。默认仍是普通标题。 */
    property bool headerInteractive: false

    signal headerClicked()

    // 外部子项 → contentHost（不能吞掉内部树）
    default property alias content: contentHost.data

    readonly property bool hasHeader: title.length > 0 || subtitle.length > 0
    readonly property color headerTone: {
        var c = root.headerIconColor
        if (c === Theme.onSurfaceVariantColor)
            return Theme.accent
        return c
    }

    implicitWidth: 320
    implicitHeight: cardCol.implicitHeight + padding * 2
    Layout.fillWidth: true
    Layout.preferredHeight: implicitHeight

    data: [
        SoftShadow {
            source: panel
            level: {
                var base = Math.max(1, root.elevation)
                if (root.hoverFloat && root.hovered)
                    return base + 1
                return base
            }
            compact: false
        },
        Rectangle {
            id: panel
            anchors.fill: parent
            radius: Theme.shapeMd + 2
            antialiasing: true
            smooth: true
            color: Theme.surfaceContainerLowest
            border.width: 1
            border.color: Theme.cardOutline

            // 卡片底部轻微收边，给纸面一点厚度
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: Math.min(parent.height * 0.30, 56)
                bottomLeftRadius: panel.radius
                bottomRightRadius: panel.radius
                antialiasing: true
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Qt.rgba(0, 0, 0, 0) }
                    GradientStop {
                        position: 1.0
                        color: Qt.rgba(0, 0, 0, Theme.isDark ? 0.05 : 0.012)
                    }
                }
            }

            // 头部与正文之间的细规则线
            Rectangle {
                visible: root.hasHeader
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.topMargin: root.padding + headerBlock.implicitHeight + root.contentSpacing
                height: 1
                color: Theme.outlineVariant
                z: 0.3
            }

            ColumnLayout {
                id: cardCol
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: root.padding
                spacing: root.contentSpacing
                z: 1

                ColumnLayout {
                    id: headerBlock
                    Layout.fillWidth: true
                    spacing: 4
                    visible: root.hasHeader

                    RowLayout {
                        Layout.fillWidth: true
                        visible: root.title.length > 0
                        spacing: Theme.space3

                        // 颜色只落在图标上，卡片标题区保持安静。
                        Rectangle {
                            visible: root.headerIcon.length > 0 || root.headerIconGlyph.length > 0
                            Layout.preferredWidth: 36
                            Layout.preferredHeight: 36
                            Layout.alignment: Qt.AlignVCenter
                            radius: Theme.shapeSm + 2
                            color: Theme.secondaryContainer
                            border.width: 0
                            antialiasing: true
                            AppIcon {
                                anchors.centerIn: parent
                                name: root.headerIcon
                                glyph: root.headerIconGlyph
                                size: 19
                                color: root.headerTone
                            }
                        }
                        Item {
                            id: headerAction
                            Layout.fillWidth: true
                            Layout.preferredHeight: titleLabel.implicitHeight + 2
                            Layout.alignment: Qt.AlignVCenter

                            Item {
                                id: headerButton
                                width: titleLabel.implicitWidth
                                height: parent.height
                                anchors.left: parent.left
                                activeFocusOnTab: root.headerInteractive
                                Accessible.role: root.headerInteractive ? Accessible.Button : Accessible.StaticText
                                Accessible.name: root.title
                                Accessible.onPressAction: if (root.headerInteractive) root.headerClicked()
                                property bool hovered: false

                                Text {
                                    id: titleLabel
                                    anchors.left: parent.left
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: root.title
                                    color: root.headerInteractive
                                           && (headerButton.hovered || headerButton.activeFocus)
                                           ? root.headerTone
                                           : Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontTitleSmall + 1
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 0.1
                                    Behavior on color {
                                        enabled: Theme.animationEnabled
                                        ColorAnimation { duration: Theme.motionShortMs }
                                    }
                                }

                                Rectangle {
                                    anchors.left: titleLabel.left
                                    anchors.right: titleLabel.right
                                    anchors.bottom: parent.bottom
                                    height: 1
                                    visible: root.headerInteractive
                                    color: root.headerTone
                                    opacity: headerButton.hovered || headerButton.activeFocus ? 0.75 : 0
                                    Behavior on opacity {
                                        enabled: Theme.animationEnabled
                                        NumberAnimation { duration: 90 }
                                    }
                                }

                                HoverHandler {
                                    enabled: root.headerInteractive
                                    onHoveredChanged: headerButton.hovered = hovered
                                }
                                TapHandler {
                                    enabled: root.headerInteractive
                                    gesturePolicy: TapHandler.WithinBounds
                                    onTapped: root.headerClicked()
                                }
                                Keys.onReturnPressed: if (root.headerInteractive) root.headerClicked()
                                Keys.onEnterPressed: if (root.headerInteractive) root.headerClicked()
                                Keys.onSpacePressed: if (root.headerInteractive) root.headerClicked()
                            }
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.subtitle
                        visible: text.length > 0
                        wrapMode: Text.WordWrap
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontLabel
                        lineHeight: 1.4
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 1
                        Layout.topMargin: Theme.space2
                        visible: root.showHeaderDivider
                        color: Theme.outlineVariant
                    }
                }

                ColumnLayout {
                    id: contentHost
                    Layout.fillWidth: true
                    spacing: root.contentSpacing
                }
            }

            HoverHandler {
                enabled: root.hoverFloat
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onHoveredChanged: root.hovered = hovered
            }
        }
    ]
}
