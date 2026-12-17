import QtQuick
import QtQuick.Layouts
import "../Controls"

/**
 * 抬升表面卡片——软底板，只用 token 颜色。
 * 层级：SoftShadow + 透气环境光（没有装饰细线）。
 * 悬停：只把阴影变柔——不抬起，也不让嵌套再触发一次。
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
    /** 为兼容 API 保留；色罩已关闭——只用实心底板。 */
    property bool accentWash: false
    property color washAccent: headerIconColor
    /**
     * 安静的悬停反馈（只动阴影）。
     * 不平移、不漂浮——自带悬停的子项不能把卡片再抬一次。
     */
    property bool hoverFloat: true
    property bool hovered: false
    /** 可选的标签式标题操作。默认仍是普通标题。 */
    property bool headerInteractive: false

    signal headerClicked()

    // 外部子项 → contentHost（不能吞掉内部树）
    default property alias content: contentHost.data

    implicitWidth: 320
    // childrenRect 让普通 Column/Flow 子项仍可测量，
    // 即使它们没给 ColumnLayout 一个有用的 implicitHeight。
    implicitHeight: cardCol.implicitHeight + padding * 2
    Layout.fillWidth: true
    Layout.preferredHeight: implicitHeight

    // 显式 data，让 SoftShadow/panel 留在根上，不进 contentHost
    data: [
        SoftShadow {
            source: panel
            level: {
                // 始终留一点抬升，卡片像浮着，而不是平切出来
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
            // 圆角略开一点，软卡片更自然
            radius: Theme.shapeMd + 2
            antialiasing: true
            smooth: true
            // 软底板：浅色纯白；深色略抬起的炭黑，靠 1px 低对比边勾出轮廓
            color: Theme.surfaceContainerLowest
            border.width: 1
            border.color: Theme.cardOutline

            // 卡片材质：顶部极淡受光 + 底部轻微收边，纯色板不再像平面贴纸。
            // 两段分开画，避免中间出现可见的色阶分界线。
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: Math.min(parent.height * 0.42, 72)
                topLeftRadius: panel.radius
                topRightRadius: panel.radius
                antialiasing: true
                gradient: Gradient {
                    GradientStop {
                        position: 0.0
                        color: Qt.rgba(1, 1, 1, Theme.isDark ? 0.055 : 0.02)
                    }
                    GradientStop { position: 1.0; color: Qt.rgba(1, 1, 1, 0) }
                }
            }
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: Math.min(parent.height * 0.36, 64)
                bottomLeftRadius: panel.radius
                bottomRightRadius: panel.radius
                antialiasing: true
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Qt.rgba(0, 0, 0, 0) }
                    GradientStop {
                        position: 1.0
                        color: Qt.rgba(0, 0, 0, Theme.isDark ? 0.07 : 0.018)
                    }
                }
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
                    Layout.fillWidth: true
                    Layout.bottomMargin: root.showHeaderDivider ? 0 : Theme.space1
                    spacing: 4
                    visible: root.title.length > 0 || root.subtitle.length > 0

                    RowLayout {
                        Layout.fillWidth: true
                        visible: root.title.length > 0
                        spacing: Theme.space3

                        // 软图标芯片——品牌色罩，尺寸可读（不要微小字形）
                        Rectangle {
                            visible: root.headerIcon.length > 0 || root.headerIconGlyph.length > 0
                            Layout.preferredWidth: 32
                            Layout.preferredHeight: 32
                            Layout.alignment: Qt.AlignVCenter
                            radius: Theme.shapeSm
                            color: {
                                var a = root.headerIconColor
                                // 颜色是默认墨色时，芯片优先染 primary
                                var ink = (a === Theme.onSurfaceVariantColor) ? Theme.primary : a
                                return Qt.rgba(ink.r, ink.g, ink.b, Theme.isDark ? 0.18 : 0.10)
                            }
                            border.width: 0
                            antialiasing: true
                            AppIcon {
                                anchors.centerIn: parent
                                name: root.headerIcon
                                glyph: root.headerIconGlyph
                                size: 18
                                color: {
                                    if (root.headerIconColor === Theme.onSurfaceVariantColor)
                                        return Theme.primary
                                    return root.headerIconColor
                                }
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
                                           ? Theme.primary
                                           : Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontTitleSmall
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 0.15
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
                                    color: Theme.primary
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
                        font.pixelSize: Theme.fontCaption
                        lineHeight: 1.45
                        opacity: 0.90
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 1
                        Layout.topMargin: Theme.space3
                        visible: root.showHeaderDivider
                        color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(0, 0, 0, 0.04)
                    }
                }

                ColumnLayout {
                    id: contentHost
                    Layout.fillWidth: true
                    spacing: root.contentSpacing
                }
            }

            // HoverHandler 跟踪整张卡片，不抢走子项的悬停/点击。
            // 不漂浮、不平移——子项可以有自己的悬停，不会叠两层动效。
            HoverHandler {
                enabled: root.hoverFloat
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onHoveredChanged: root.hovered = hovered
            }
        }
    ]
}
