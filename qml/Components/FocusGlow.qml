import QtQuick

/**
 * 柔和的焦点 / 选中指示。
 *
 * 让键盘用户看得见焦点，但点击过的控件不要变成第二块色面，
 * 光晕也不要渗进旁边的边框。
 *
 * 优先用于键盘或程序设置的焦点；指针点击可以藏起它
 * （见 AppButton.showFocusRing），点击手感更干净。
 */
Item {
    id: root
    property bool active: false
    property real radius: Theme.shapeSm
    /** 焦点边缘向外留出的少量空隙。 */
    property real pad: 2
    /** 保留，用来兼容现有控件。 */
    property bool showRing: false

    anchors.fill: parent
    anchors.margins: -root.pad
    visible: active
    opacity: active ? 1 : 0
    z: 20
    enabled: false

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: 100; easing.type: Easing.OutCubic }
    }

    // 柔和焦点光晕（无障碍）：浅色铺底加很淡的边，不是 2px 硬框。
    Rectangle {
        anchors.fill: parent
        radius: root.radius + root.pad
        antialiasing: true
        color: Qt.rgba(
            Theme.primary.r, Theme.primary.g, Theme.primary.b,
            Theme.isDark ? 0.14 : 0.08
        )
        border.width: root.showRing ? 1 : 0
        border.color: Qt.rgba(
            Theme.primary.r, Theme.primary.g, Theme.primary.b,
            Theme.isDark ? 0.40 : 0.28
        )
    }
}
