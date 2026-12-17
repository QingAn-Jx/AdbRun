import QtQuick
import "../Components"

/** 菜单分隔线：1px，深浅色各一套透明度。 */
Rectangle {
    width: parent ? parent.width : 180
    height: 1
    color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0, 0, 0, 0.06)
}
