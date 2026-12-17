import QtQuick

/**
 * 轻量加载占位。
 * shape: rect | line | circle
 */
Item {
    id: control

    property string shape: "rect"
    property bool animated: true

    implicitWidth: shape === "circle" ? 36 : 160
    implicitHeight: shape === "line" ? 12 : (shape === "circle" ? 36 : 72)
    width: implicitWidth
    height: implicitHeight
    clip: true

    Rectangle {
        id: bg
        anchors.fill: parent
        radius: control.shape === "circle" ? width / 2 : (control.shape === "line" ? height / 2 : Theme.shapeSm)
        color: Theme.isDark
            ? Qt.rgba(1, 1, 1, 0.07)
            : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.07)
    }

    Rectangle {
        id: sheen
        visible: control.animated && Theme.animationEnabled
        width: Math.max(32, parent.width * 0.42)
        height: parent.height
        radius: bg.radius
        x: -width
        color: Theme.isDark
            ? Qt.rgba(1, 1, 1, 0.08)
            : Qt.rgba(1, 1, 1, 0.52)

        SequentialAnimation on x {
            running: sheen.visible && control.visible
            loops: Animation.Infinite
            NumberAnimation {
                from: -sheen.width
                to: control.width
                duration: 1150
                easing.type: Easing.OutCubic
            }
            PauseAnimation { duration: 480 }
        }
    }
}
