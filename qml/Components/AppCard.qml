import QtQuick
import QtQuick.Layouts
import "../Controls"

/**
 * 内容卡片：纸白/深墨底板 + 顶部强调线 + 带色罩的卡片头。
 * 头部用本卡片的强调色调（headerIconColor）做衬托：
 *   - 顶部 3px 实色规矩线
 *   - 头部区域同色浅罩 + 底部 1px 发丝线
 *   - 图标芯片跟随同一色调
 * 这样同一页面里每个组件头部有自己的颜色识别，不会整页只剩一种强调色。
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
    /** 为兼容 API 保留。 */
    property bool accentWash: false
    property color washAccent: headerIconColor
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

            // 顶部强调线：整张卡片最先看到的识别色
            Rectangle {
                visible: root.hasHeader
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: 3
                topLeftRadius: panel.radius
                topRightRadius: panel.radius
                bottomLeftRadius: 0
                bottomRightRadius: 0
                color: root.headerTone
                opacity: Theme.isDark ? 0.92 : 0.90
                z: 0.5
            }

            // 头部色罩：平色浅染，不渐变，不抢正文
            Rectangle {
                visible: root.hasHeader
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: root.padding + headerBlock.implicitHeight + root.contentSpacing
                topLeftRadius: panel.radius
                topRightRadius: panel.radius
                bottomLeftRadius: 0
                bottomRightRadius: 0
                antialiasing: true
                color: Qt.rgba(root.headerTone.r, root.headerTone.g, root.headerTone.b,
                               Theme.isDark ? 0.14 : 0.065)
                z: 0.2
            }

            // 头部与正文之间的细规则线
            Rectangle {
                visible: root.hasHeader
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.topMargin: root.padding + headerBlock.implicitHeight + root.contentSpacing
                height: 1
                color: Qt.rgba(root.headerTone.r, root.headerTone.g, root.headerTone.b,
                               Theme.isDark ? 0.30 : 0.20)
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

                        // 图标芯片：与卡片头同色调，加深一档让它像块徽章
                        Rectangle {
                            visible: root.headerIcon.length > 0 || root.headerIconGlyph.length > 0
                            Layout.preferredWidth: 36
                            Layout.preferredHeight: 36
                            Layout.alignment: Qt.AlignVCenter
                            radius: Theme.shapeSm + 2
                            color: Qt.rgba(root.headerTone.r, root.headerTone.g, root.headerTone.b,
                                           Theme.isDark ? 0.24 : 0.16)
                            border.width: 1
                            border.color: Qt.rgba(root.headerTone.r, root.headerTone.g, root.headerTone.b,
                                                  Theme.isDark ? 0.38 : 0.30)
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
                        color: Qt.rgba(root.headerTone.r, root.headerTone.g, root.headerTone.b, 0.18)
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
