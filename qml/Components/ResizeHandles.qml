import QtQuick
import QtQuick.Window

/**
 * 无边框窗口的边和角缩放，走 startSystemResize。
 * 最大化或全屏时停用。
 */
Item {
    id: root
    anchors.fill: parent
    property var targetWindow: null
    property int edge: 5

    readonly property bool active: {
        if (!targetWindow)
            return false
        var v = targetWindow.visibility
        return v !== Window.Maximized && v !== Window.FullScreen && v !== 4 && v !== 5
    }

    visible: active
    z: 1000

    function resize(edges) {
        if (targetWindow)
            targetWindow.startSystemResize(edges)
    }

    MouseArea {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: root.edge
        cursorShape: Qt.SizeHorCursor
        onPressed: root.resize(Qt.LeftEdge)
    }
    MouseArea {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: root.edge
        cursorShape: Qt.SizeHorCursor
        onPressed: root.resize(Qt.RightEdge)
    }
    MouseArea {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: root.edge
        // 避开标题栏按钮，顶边缩放只落在外侧细条上
        cursorShape: Qt.SizeVerCursor
        onPressed: root.resize(Qt.TopEdge)
    }
    MouseArea {
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: root.edge
        cursorShape: Qt.SizeVerCursor
        onPressed: root.resize(Qt.BottomEdge)
    }

    MouseArea {
        width: root.edge + 6
        height: root.edge + 6
        anchors.left: parent.left
        anchors.top: parent.top
        cursorShape: Qt.SizeFDiagCursor
        onPressed: root.resize(Qt.LeftEdge | Qt.TopEdge)
    }
    MouseArea {
        width: root.edge + 6
        height: root.edge + 6
        anchors.right: parent.right
        anchors.top: parent.top
        cursorShape: Qt.SizeBDiagCursor
        onPressed: root.resize(Qt.RightEdge | Qt.TopEdge)
    }
    MouseArea {
        width: root.edge + 6
        height: root.edge + 6
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        cursorShape: Qt.SizeBDiagCursor
        onPressed: root.resize(Qt.LeftEdge | Qt.BottomEdge)
    }
    MouseArea {
        width: root.edge + 6
        height: root.edge + 6
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        cursorShape: Qt.SizeFDiagCursor
        onPressed: root.resize(Qt.RightEdge | Qt.BottomEdge)
    }
}
