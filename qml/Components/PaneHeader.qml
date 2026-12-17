import QtQuick
import QtQuick.Layouts
import "../Controls"

/**
 * 工作台窗格标题条，顶角圆角跟父卡片半径走。
 *
 * 原因：普通标题 Rectangle 会画出直角，把卡片的圆顶裁掉。
 * 这里先画整段圆角矩形，再只把底边抹成直角。
 *
 * 放在圆角底板里用（建议底板 clip）：
 *   PaneHeader {
 *     Layout.fillWidth: true
 *     plateRadius: plate.radius
 *     title: qsTr("设备")
 *     // 尾部操作走默认属性 / trailing 槽
 *   }
 */
Item {
    id: root

    property string title: ""
    /** 父卡片圆角，本条顶部圆角跟它走。 */
    property real plateRadius: Theme.shapeMd
    // 标题条与正文保持明暗台阶：深色提亮，浅色压暗，由 Theme 统一决定。
    property color fillColor: Theme.surfaceToolbar
    property int headerHeight: 40
    property bool showDivider: true
    /** 标题和操作的左右内边距，与正文边距对齐。 */
    property real contentLeftMargin: 12
    property real contentRightMargin: 6

    default property alias trailing: trailingHost.data

    Layout.fillWidth: true
    Layout.preferredHeight: headerHeight
    Layout.minimumHeight: headerHeight
    implicitHeight: headerHeight
    implicitWidth: 200

    // 第 1 层：圆角，对齐卡片顶部
    Rectangle {
        id: roundCap
        anchors.fill: parent
        radius: root.plateRadius
        color: root.fillColor
        antialiasing: true
    }

    // 第 2 层：盖住圆角的下半，只留顶部圆角
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: Math.ceil(root.plateRadius) + 1
        color: root.fillColor
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: root.contentLeftMargin
        anchors.rightMargin: root.contentRightMargin
        spacing: 4
        z: 1

        Text {
            text: root.title
            color: Theme.onSurfaceColor
            font.pixelSize: Theme.fontLabel
            font.weight: Font.DemiBold
            Layout.alignment: Qt.AlignVCenter
            elide: Text.ElideRight
            Layout.maximumWidth: Math.max(48, root.width * 0.4)
            visible: root.title.length > 0
        }

        // 左侧额外内容（徽标）可以放在右侧操作之前；
        // 以后需要时，用属性别名把项放进 leadingHost。
        Item { Layout.fillWidth: true }

        RowLayout {
            id: trailingHost
            Layout.alignment: Qt.AlignVCenter
            spacing: 4
        }
    }

    Rectangle {
        visible: root.showDivider
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        z: 2
        color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0, 0, 0, 0.06)
    }
}
