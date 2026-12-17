import QtQuick
import QtQuick.Layouts

/**
 * 桌面风格菜单栏，建在 AppMenu 上。
 *
 * menus: [
 *   { title: "文件", items: [
 *       { text, action, icon?, shortcut?, checkable?, checked?, destructive?,
 *         enabled?, visible? },
 *       { separator: true }
 *   ]}
 * ]
 *
 * 设计：
 *  - 透明底（嵌入 TitleBar 时不另起一块 surface 板）
 *  - 打开后悬停其它顶栏项可切换（Windows 菜单栏手感）
 *  - 关闭后 activeMenu 复位，悬停不再连环弹出
 */
Item {
    id: root

    property var menus: []
    property int menuWidth: 208
    property int activeMenu: -1
    property var currentItems: []
    property int currentMenuWidth: menuWidth
    property int _openSerial: 0
    /** 标题栏内嵌时用更矮的条，对齐 sm 控件 */
    property int barHeight: 28
    property bool flat: true

    signal triggered(string action, string text)

    function openMenu(index, targetItem) {
        var menu = (root.menus && root.menus.length > index) ? root.menus[index] : null
        if (!menu)
            return
        var serial = ++root._openSerial
        root.activeMenu = index
        // 过滤 visible:false 的项；分隔符保留
        var raw = menu.items || []
        var filtered = []
        for (var i = 0; i < raw.length; i++) {
            var it = raw[i]
            if (!it)
                continue
            if (it.separator === true) {
                filtered.push(it)
                continue
            }
            if (it.visible === false)
                continue
            filtered.push(it)
        }
        // 去掉首尾/连续分隔
        var cleaned = []
        for (var j = 0; j < filtered.length; j++) {
            var cur = filtered[j]
            if (cur.separator === true) {
                if (cleaned.length === 0)
                    continue
                if (cleaned[cleaned.length - 1].separator === true)
                    continue
            }
            cleaned.push(cur)
        }
        while (cleaned.length && cleaned[cleaned.length - 1].separator === true)
            cleaned.pop()
        root.currentItems = cleaned
        root.currentMenuWidth = Math.max(root.menuWidth, Number(menu.width ? menu.width : 0))
        Qt.callLater(function() {
            if (root.activeMenu === index && serial === root._openSerial)
                menuPopup.popup(targetItem, 0, targetItem ? targetItem.height + 2 : root.height + 2)
        })
    }

    function closeMenu() {
        root._openSerial++
        menuPopup.close()
        root.activeMenu = -1
    }

    readonly property bool menuOpen: menuPopup.opened

    implicitWidth: Math.max(48, menuRow.implicitWidth + (flat ? 0 : Theme.space4))
    implicitHeight: barHeight
    width: implicitWidth
    height: implicitHeight
    z: 20
    clip: false

    Rectangle {
        anchors.fill: parent
        radius: Theme.shapeXs
        color: root.flat ? "transparent" : Theme.surfaceContainer
        border.width: 0
        visible: !root.flat
    }

    Row {
        id: menuRow
        anchors.fill: parent
        anchors.leftMargin: root.flat ? 0 : Theme.space2
        anchors.rightMargin: root.flat ? 0 : Theme.space2
        spacing: Theme.space1

        Repeater {
            model: root.menus || []

            delegate: Item {
                id: menuButton
                required property var modelData
                required property int index

                readonly property bool active: root.activeMenu === index && menuPopup.opened
                readonly property bool hovered: menuArea.containsMouse

                width: Math.max(40, label.implicitWidth + Theme.space3)
                height: parent.height
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: modelData.title || ""

                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width
                    height: Math.max(22, parent.height - 4)
                    radius: Theme.shapeXs
                    color: {
                        if (menuArea.pressed || menuButton.active)
                            return Theme.itemPress
                        if (menuButton.hovered || menuButton.activeFocus)
                            return Theme.itemHover
                        return "transparent"
                    }
                    border.width: 0
                    Behavior on color {
                        enabled: Theme.animationEnabled
                        ColorAnimation { duration: 90 }
                    }
                }

                Text {
                    id: label
                    anchors.centerIn: parent
                    text: modelData.title || ""
                    color: menuButton.active ? Theme.onSurfaceColor : Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    font.weight: menuButton.active ? Font.DemiBold : Font.Medium
                }

                MouseArea {
                    id: menuArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onEntered: {
                        // 已有菜单打开时，悬停其它顶栏项 → 切换（系统菜单栏手感）
                        if (root.menuOpen && root.activeMenu !== menuButton.index)
                            root.openMenu(menuButton.index, menuButton)
                    }
                    onClicked: {
                        if (menuPopup.opened && root.activeMenu === menuButton.index) {
                            root.closeMenu()
                        } else {
                            root.openMenu(menuButton.index, menuButton)
                        }
                    }
                }

                Keys.onReturnPressed: root.openMenu(menuButton.index, menuButton)
                Keys.onEnterPressed: root.openMenu(menuButton.index, menuButton)
                Keys.onSpacePressed: root.openMenu(menuButton.index, menuButton)
            }
        }
    }

    AppMenu {
        id: menuPopup
        menuWidth: root.currentMenuWidth
        onClosed: root.activeMenu = -1

        Repeater {
            model: root.currentItems || []

            delegate: Item {
                required property var modelData

                // 隐藏项不占位（visible:false 已在 openMenu 过滤；兜底）
                visible: modelData && modelData.visible !== false
                width: parent ? parent.width : root.menuWidth
                height: !visible ? 0 : (modelData.separator === true ? 9 : 36)

                AppMenuSeparator {
                    visible: modelData.separator === true
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                }

                AppMenuItem {
                    visible: modelData.separator !== true
                    width: parent.width
                    text: modelData.text || ""
                    icon: modelData.icon || ""
                    iconGlyph: modelData.iconGlyph || ""
                    shortcutText: modelData.shortcut || ""
                    checkable: modelData.checkable === true
                    checked: modelData.checked === true
                    destructive: modelData.destructive === true
                    enabled: modelData.enabled === undefined ? true : modelData.enabled
                    closeTarget: menuPopup
                    onTriggered: root.triggered(modelData.action || modelData.text || "", modelData.text || "")
                }
            }
        }
    }
}
