import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import "../Components"

/**
 * 自绘下拉框（不用 Fusion ComboBox）。
 * 输入框外观对齐 AppTextField（描边 + 单层焦点环）。
 * 菜单：不透明表面 + SoftShadow（welcome-dna：菜单不要透明）。
 *
 * model: string[] 或 { label, value }[]
 * editable: false = 只读选择；true = 框内可输入 + 右侧一体 chevron 选已有
 * 附加：键盘导航、屏幕夹紧、打开动画、禁用
 *
 * 选中行（列表）：柔和 secondaryContainer + 前置强调条 + 勾选——
 * 不是实心 primary 色块（MD3 / Fluent 列表选中）。
 */
Item {
    id: control
    property var model: []
    property int currentIndex: -1
    property string placeholder: qsTr("请选择…")
    property string label: ""
    property bool isHovered: false
    property bool error: false
    property string helperText: ""
    /**
     * 可编辑：同一框内 TextInput + chevron（分组名等需手输新值时用）。
     * 只读模式保持整框点击开列表。
     */
    property bool editable: false
    /** 紧凑工具栏密度；输入框与 sm 按钮/标签对齐。 */
    property bool compact: false
    /** editable 时的当前文本；选列表项会同步写入 */
    property string editText: ""
    property bool _editSyncing: false
    // 用 Item.enabled（不要再声明——避免 QML 覆盖警告）

    signal activated(int index)
    /** 选中变化时发出（不叫 *Changed——会和属性信号撞名）。 */
    signal selectionChanged()
    /** editable 时文本变更（手输或从列表选中） */
    signal editTextEdited()

    readonly property bool popupOpen: popup.visible
    readonly property bool fieldActive: popup.visible
            || control.activeFocus
            || (editable && editInput.activeFocus)

    onEditTextChanged: {
        if (!editable || _editSyncing)
            return
        if (editInput.text !== editText) {
            _editSyncing = true
            editInput.text = editText
            _editSyncing = false
        }
        currentIndex = indexOfLabel(editText)
    }

    onEditableChanged: {
        if (editable && editText.length === 0 && currentIndex >= 0)
            editText = itemLabel(currentItem)
    }
    readonly property color accent: error ? Theme.danger : Theme.primary
    readonly property var currentItem: {
        if (currentIndex < 0 || !model || currentIndex >= model.length)
            return null
        return model[currentIndex]
    }
    readonly property string displayText: {
        if (editable)
            return editText
        return itemLabel(currentItem)
    }
    readonly property var currentValue: {
        if (editable)
            return editText
        var it = currentItem
        if (it === null || it === undefined)
            return null
        if (typeof it === "object" && it.value !== undefined)
            return it.value
        return it
    }
    readonly property int fieldOuterHeight: compact
                                            ? Theme.controlHeightSm + 2
                                            : Theme.controlHeightMd + 4

    // 只给隐式尺寸——绝不强制 width/height（会弄坏 Layout.fillWidth）。
    implicitWidth: 240
    implicitHeight: {
        if (!compact) {
            var normalH = labelText.visible ? 64 : 44
            if (helperLabel.visible)
                normalH += Math.max(16, helperLabel.implicitHeight + 4)
            return normalH
        }
        var h = fieldOuterHeight
        if (labelText.visible)
            h += labelText.implicitHeight + 4
        if (helperLabel.visible)
            h += helperLabel.implicitHeight + 4
        return h
    }
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: implicitHeight

    activeFocusOnTab: enabled && !editable
    Accessible.role: Accessible.ComboBox
    Accessible.name: label.length ? label : displayText

    function itemLabel(it) {
        if (it === null || it === undefined)
            return ""
        if (typeof it === "object" && it.label !== undefined)
            return "" + it.label
        return "" + it
    }

    function indexOfLabel(text) {
        if (!model || text === undefined || text === null)
            return -1
        var s = ("" + text).trim()
        for (var i = 0; i < model.length; i++) {
            if (itemLabel(model[i]) === s)
                return i
        }
        return -1
    }

    /** 外部同步：设置文本并尽量对齐 currentIndex */
    function setEditText(text, emitSignal) {
        var s = text === undefined || text === null ? "" : ("" + text)
        if (editText === s) {
            currentIndex = indexOfLabel(s)
            return
        }
        editText = s
        currentIndex = indexOfLabel(s)
        if (emitSignal !== false)
            editTextEdited()
    }

    function openPopup() {
        if (!enabled || !model || model.length === 0)
            return
        popup.open()
        if (editable)
            editInput.forceActiveFocus()
        else
            forceActiveFocus()
    }

    function closePopup() {
        popup.close()
    }

    function selectIndex(i) {
        if (!model || i < 0 || i >= model.length)
            return
        var lab = itemLabel(model[i])
        if (currentIndex !== i) {
            currentIndex = i
            selectionChanged()
        }
        if (editable && editText !== lab) {
            editText = lab
            editTextEdited()
        }
        activated(i)
        closePopup()
        if (editable)
            editInput.forceActiveFocus()
    }

    function toggle() {
        if (!enabled)
            return
        if (popup.visible)
            closePopup()
        else
            openPopup()
    }

    function focusField() {
        if (editable)
            editInput.forceActiveFocus()
        else
            forceActiveFocus()
    }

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
                if (control.fieldActive)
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
            id: fieldWrap
            width: parent.width
            height: control.fieldOuterHeight

            // 单层柔和外环（对齐 AppTextField）
            Rectangle {
                anchors.fill: field
                anchors.margins: -3
                radius: Theme.shapeSm + 3
                color: "transparent"
                border.width: 2
                border.color: control.accent
                opacity: control.fieldActive && control.enabled
                         ? (Theme.isDark ? 0.28 : 0.18) : 0
                z: 0
                antialiasing: true
                Behavior on opacity {
                    enabled: Theme.animationEnabled
                    NumberAnimation { duration: Theme.motionShortMs }
                }
            }

            Rectangle {
                id: field
                anchors.fill: parent
                anchors.margins: control.compact ? 0 : 2
                z: 1
                radius: Theme.shapeSm
                antialiasing: true
                color: {
                    if (!control.enabled)
                        return Theme.surfaceContainerHigh
                    return Theme.surfaceContainerLowest
                }
                border.width: (control.fieldActive || control.error) ? 1.5 : 1
                border.color: {
                    if (!control.enabled)
                        return Qt.rgba(Theme.outlineVariant.r, Theme.outlineVariant.g,
                                       Theme.outlineVariant.b, 0.55)
                    if (control.error)
                        return Theme.danger
                    if (control.fieldActive)
                        return Theme.primary
                    if (control.isHovered)
                        return Theme.outline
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

                // 安静的悬停色罩
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 1
                    radius: Math.max(0, parent.radius - 1)
                    color: Theme.onSurfaceColor
                    opacity: control.isHovered && !control.fieldActive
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

                    // 只读：展示文案；可编辑：同一框内 TextInput
                    Item {
                        width: parent.width - 28 - Theme.space2
                        height: parent.height

                        Text {
                            anchors.fill: parent
                            visible: !control.editable
                            verticalAlignment: Text.AlignVCenter
                            text: control.displayText.length ? control.displayText : control.placeholder
                            color: {
                                if (!control.enabled)
                                    return Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                                                   Theme.onSurfaceColor.b, 0.38)
                                if (!control.displayText.length)
                                    return Theme.onSurfaceVariantColor
                                return Theme.onSurfaceColor
                            }
                            font.pixelSize: Theme.fontBody
                            elide: Text.ElideRight
                        }

                        TextInput {
                            id: editInput
                            anchors.fill: parent
                            visible: control.editable
                            enabled: control.enabled && control.editable
                            color: control.enabled ? Theme.onSurfaceColor
                                 : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                                           Theme.onSurfaceColor.b, 0.38)
                            font.pixelSize: Theme.fontBody
                            selectByMouse: true
                            verticalAlignment: TextInput.AlignVCenter
                            clip: true
                            activeFocusOnTab: control.enabled && control.editable
                            selectionColor: Theme.primaryContainer
                            selectedTextColor: Theme.onPrimaryContainerColor
                            cursorDelegate: Rectangle {
                                width: 1.5
                                color: control.accent
                                visible: editInput.activeFocus
                                SequentialAnimation on opacity {
                                    running: editInput.activeFocus
                                    loops: Animation.Infinite
                                    NumberAnimation { to: 0; duration: 530 }
                                    NumberAnimation { to: 0; duration: 80 }
                                    NumberAnimation { to: 1; duration: 530 }
                                }
                            }
                            onTextChanged: {
                                if (!control.editable || control._editSyncing)
                                    return
                                if (control.editText === text) {
                                    control.currentIndex = control.indexOfLabel(text)
                                    return
                                }
                                control._editSyncing = true
                                control.editText = text
                                control._editSyncing = false
                                control.currentIndex = control.indexOfLabel(text)
                                control.editTextEdited()
                            }
                            onAccepted: {
                                // 回车：若匹配列表项则选中，否则只关列表
                                var i = control.indexOfLabel(text)
                                if (i >= 0)
                                    control.selectIndex(i)
                                else
                                    control.closePopup()
                            }

                            Text {
                                anchors.fill: parent
                                verticalAlignment: Text.AlignVCenter
                                text: control.placeholder
                                color: Qt.rgba(
                                    Theme.onSurfaceVariantColor.r,
                                    Theme.onSurfaceVariantColor.g,
                                    Theme.onSurfaceVariantColor.b,
                                    editInput.activeFocus ? 0.55 : 0.85
                                )
                                font.pixelSize: editInput.font.pixelSize
                                visible: control.editable && !editInput.text
                            }

                            Keys.onDownPressed: function (event) {
                                if (!control.popupOpen)
                                    control.openPopup()
                                else if (control.model && popup.highlightIndex < control.model.length - 1)
                                    popup.highlightIndex = popup.highlightIndex + 1
                                event.accepted = true
                            }
                            Keys.onUpPressed: function (event) {
                                if (control.popupOpen && popup.highlightIndex > 0)
                                    popup.highlightIndex = popup.highlightIndex - 1
                                event.accepted = true
                            }
                            Keys.onEscapePressed: function (event) {
                                if (control.popupOpen) {
                                    control.closePopup()
                                    event.accepted = true
                                }
                            }
                        }
                    }

                    // 箭头芯片——与框一体；可编辑时仅点此开列表
                    Item {
                        id: chevronHit
                        width: 28
                        height: parent.height
                        anchors.verticalCenter: parent.verticalCenter

                        Rectangle {
                            anchors.centerIn: parent
                            width: 22
                            height: 22
                            radius: Theme.shapeXs
                            color: (popup.visible || control.isHovered || chevronMa.containsMouse)
                                   && control.enabled
                                   ? Theme.itemHover : "transparent"
                            Behavior on color {
                                enabled: Theme.animationEnabled
                                ColorAnimation { duration: 80 }
                            }

                            AppIcon {
                                anchors.centerIn: parent
                                name: "chevron-down"
                                size: 14
                                color: {
                                    if (!control.enabled)
                                        return Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                                                       Theme.onSurfaceColor.b, 0.38)
                                    if (popup.visible || control.isHovered || chevronMa.containsMouse)
                                        return Theme.primary
                                    return Theme.onSurfaceVariantColor
                                }
                                rotation: popup.visible ? 180 : 0
                                Behavior on rotation {
                                    enabled: Theme.animationEnabled
                                    NumberAnimation {
                                        duration: 160
                                        easing.type: Easing.OutCubic
                                    }
                                }
                                Behavior on color {
                                    enabled: Theme.animationEnabled
                                    ColorAnimation { duration: 100 }
                                }
                            }
                        }

                        MouseArea {
                            id: chevronMa
                            anchors.fill: parent
                            enabled: control.enabled
                            hoverEnabled: true
                            cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: control.toggle()
                        }
                    }
                }

                // 只读：整框点击开列表；可编辑：点文字区聚焦输入（chevron 自带 hit）
                MouseArea {
                    anchors.fill: parent
                    enabled: control.enabled && !control.editable
                    hoverEnabled: true
                    cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onEntered: control.isHovered = true
                    onExited: control.isHovered = false
                    onClicked: control.toggle()
                    z: -1
                }

                HoverHandler {
                    enabled: control.editable
                    onHoveredChanged: control.isHovered = hovered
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

    // 弹层挂在 Window contentItem 下，页面 Flickable 裁不掉它。
    // 硬规则（beautiful-gui §11）：根透明度始终为 1；opacity 上不要 Behavior；
    // SoftShadow cacheShadow:false；底板完全不透明；高度按模型条数算，不要用
    // listCol.implicitHeight（首次打开 implicit 可能为 0 → “只剩一条白边”）。
    Item {
        id: popup
        parent: control.Window.window ? control.Window.window.contentItem : control
        z: 2400
        visible: false
        // 绝不要动画根透明度——半透明菜单看起来是坏的
        opacity: 1
        scale: 0.98
        width: Math.max(fieldWrap.width, 160)
        height: contentH
        transformOrigin: Item.Top

        readonly property int rowH: 36
        readonly property int rowGap: 2
        readonly property int rowStride: rowH + rowGap
        readonly property int maxVisibleRows: 7
        readonly property int pad: 6
        readonly property int modelCount: {
            if (!control.model)
                return 0
            if (typeof control.model.length === "number")
                return control.model.length
            if (typeof control.model.count === "number")
                return control.model.count
            return 0
        }
        readonly property int listContentH: modelCount * rowH
                                            + Math.max(0, modelCount - 1) * rowGap
        readonly property int maxListH: maxVisibleRows * rowH
                                        + (maxVisibleRows - 1) * rowGap
        readonly property bool hasOverflow: listContentH > maxListH
        // 显式高度：行 + 间距 + 内边距；上限为 maxVisibleRows。
        readonly property int contentH: Math.min(
            Math.max(rowH, listContentH),
            maxListH
        ) + pad * 2

        Behavior on scale {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: 110; easing.type: Easing.OutCubic }
        }

        function open() {
            if (!control.Window.window)
                return
            var host = control.Window.window.contentItem
            // 下拉框经常用在模态对话框里（z≈1050–1300）。
            // 改挂到窗口根之后必须压在该模态上面，
            // 否则列表会画到对话框/遮罩后面，看起来贴在对话框底部。
            if (parent !== host)
                parent = host
            z = 2400
            if (dismissLayer.parent !== host)
                dismissLayer.parent = host
            dismissLayer.x = 0
            dismissLayer.y = 0
            dismissLayer.width = host.width
            dismissLayer.height = host.height
            dismissLayer.z = z - 1
            width = Math.max(fieldWrap.width, 160)
            // 映射前先强制高度（contentH 已绑定，但要保证布局用上它）
            height = contentH
            var below = fieldWrap.mapToItem(host, 0, fieldWrap.height + 4)
            var above = fieldWrap.mapToItem(host, 0, -height - 4)
            var preferBelow = below.y + height <= host.height - 8
            x = Math.max(8, Math.min(below.x, host.width - width - 8))
            y = preferBelow ? Math.max(8, below.y) : Math.max(8, above.y)
            visible = true
            opacity = 1
            scale = 0.98
            highlightIndex = control.currentIndex >= 0 ? control.currentIndex : 0
            Qt.callLater(function () {
                if (popup.visible) {
                    popup.scale = 1
                    popup.scrollToIndex(popup.highlightIndex)
                }
            })
        }
        function close() {
            scale = 0.98
            closeTimer.restart()
        }

        function scrollToIndex(i) {
            if (!flick || i < 0)
                return
            var top = i * rowStride
            var bottom = top + rowH
            var viewTop = flick.contentY
            var viewBottom = viewTop + flick.height
            if (top < viewTop)
                flick.contentY = Math.max(0, top)
            else if (bottom > viewBottom)
                flick.contentY = Math.min(Math.max(0, flick.contentHeight - flick.height),
                                          bottom - flick.height)
        }

        function applyWheel(pixelDeltaY, angleDeltaY) {
            if (!flick)
                return
            var dy = 0
            if (pixelDeltaY !== 0)
                dy = -pixelDeltaY
            else if (angleDeltaY !== 0)
                dy = -(angleDeltaY / 120.0) * 36
            if (dy === 0)
                return
            var maxY = Math.max(0, flick.contentHeight - flick.height)
            flick.contentY = Math.max(0, Math.min(maxY, flick.contentY + dy))
        }

        Timer {
            id: closeTimer
            interval: Theme.animationEnabled ? 90 : 0
            onTriggered: {
                popup.visible = false
                popup.opacity = 1
                popup.scale = 0.98
            }
        }

        property int highlightIndex: 0
        onHighlightIndexChanged: scrollToIndex(highlightIndex)

        MouseArea {
            id: dismissLayer
            parent: control.Window.window ? control.Window.window.contentItem : popup
            // 显式几何——打开后再改挂会让 anchors 过期
            x: 0
            y: 0
            width: parent ? parent.width : 0
            height: parent ? parent.height : 0
            z: 2399
            visible: popup.visible
            enabled: popup.visible
            hoverEnabled: true
            preventStealing: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            cursorShape: Qt.ArrowCursor
            onPressed: function (mouse) {
                popup.close()
                mouse.accepted = true
            }
            onClicked: function (mouse) { mouse.accepted = true }
            onPositionChanged: function (mouse) { mouse.accepted = true }

            WheelHandler {
                enabled: popup.visible
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onWheel: function (event) {
                    var pos = event.position
                    var local = plate.mapFromItem(dismissLayer, pos.x, pos.y)
                    var overPlate = local.x >= 0 && local.y >= 0
                                    && local.x <= plate.width && local.y <= plate.height
                    if (overPlate)
                        popup.applyWheel(event.pixelDelta.y, event.angleDelta.y)
                    event.accepted = true
                }
            }
        }

        SoftShadow {
            source: plate
            level: Theme.elevRaised
            compact: false
            cacheShadow: false
        }

        Rectangle {
            id: plate
            anchors.fill: parent
            radius: Theme.shapeMd
            // 完全不透明的菜单表面（绝不用玻璃 / 透明）
            color: Theme.isDark ? Theme.surfaceContainerHigh : Theme.surfaceContainerLowest
            // 抬升来自表面台阶 + 软阴影。硬描边会让这个临时列表
            // 看起来比对话框还重。
            border.width: 0
            antialiasing: true
            clip: true
            opacity: 1
            z: 1

            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton
                onPressed: function (mouse) { mouse.accepted = true }
                onClicked: function (mouse) { mouse.accepted = true }
                onWheel: function (wheel) {
                    popup.applyWheel(wheel.pixelDelta ? wheel.pixelDelta.y : 0,
                                     wheel.angleDelta ? wheel.angleDelta.y : 0)
                    wheel.accepted = true
                }
            }

            Flickable {
                id: flick
                anchors.fill: parent
                anchors.margins: popup.pad
                contentHeight: popup.listContentH
                contentWidth: width
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                flickableDirection: Flickable.VerticalFlick
                maximumFlickVelocity: 2500
                z: 1

                WheelHandler {
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                    onWheel: function (event) {
                        popup.applyWheel(event.pixelDelta.y, event.angleDelta.y)
                        event.accepted = true
                    }
                }

                AppScrollBar {
                    flickable: flick
                    vertical: true
                    thickness: 8
                    thumbThickness: 4
                }

                Column {
                    id: listCol
                    // AppScrollBar 叠在 Flickable 边缘上。只有列表能滚动时
                    // 才预留共享滚动条槽，行文字和状态层才不会画到它下面。
                    width: Math.max(0, flick.width
                                       - (popup.hasOverflow ? Theme.scrollGutter : 0))
                    spacing: popup.rowGap

                    Repeater {
                        model: control.model
                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            width: listCol.width
                            height: popup.rowH
                            radius: Theme.shapeXs
                            antialiasing: true
                            readonly property bool isSelected: index === control.currentIndex
                            readonly property bool isHighlight: index === popup.highlightIndex
                                    && popup.visible
                            readonly property bool isHover: rowMa.containsMouse
                            // 全局悬停 token 在密排表面上故意很轻。
                            // 下拉行在不透明弹层底板上需要再分开一点。
                            readonly property color rowHoverColor: Qt.rgba(
                                Theme.onSurfaceColor.r,
                                Theme.onSurfaceColor.g,
                                Theme.onSurfaceColor.b,
                                Theme.isDark ? 0.16 : 0.12
                            )

                            color: {
                                if (isSelected && (isHover || isHighlight))
                                    return Theme.itemCheck
                                if (isSelected)
                                    return Theme.secondaryContainer
                                if (isHover || isHighlight)
                                    return rowHoverColor
                                // 不透明行底，列表才不会透出“洞”
                                return Theme.isDark ? Theme.surfaceContainerHigh
                                                    : Theme.surfaceContainerLowest
                            }
                            // 悬停/高亮跟着指针走。给行背景做动画会让上一行还在
                            // 灰色淡出、下一行已经激活，看起来像两个选项在闪。
                            // 这个状态保持即时；弹层本身打开/关闭仍用 scale 过渡。

                            Rectangle {
                                visible: isSelected
                                width: 3
                                height: parent.height - 10
                                radius: 1.5
                                anchors.left: parent.left
                                anchors.leftMargin: 4
                                anchors.verticalCenter: parent.verticalCenter
                                color: Theme.primary
                            }

                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: Theme.space3 + (isSelected ? 4 : 0)
                                anchors.rightMargin: Theme.space3
                                spacing: Theme.space2

                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: parent.width - 22
                                    text: control.itemLabel(modelData)
                                    color: isSelected
                                           ? Theme.onSecondaryContainerColor
                                           : Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontBody
                                    font.weight: isSelected ? Font.DemiBold : Font.Normal
                                    elide: Text.ElideRight
                                }

                                AppIcon {
                                    anchors.verticalCenter: parent.verticalCenter
                                    visible: isSelected
                                    name: "check"
                                    size: 14
                                    color: Theme.primary
                                }
                            }

                            MouseArea {
                                id: rowMa
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onEntered: popup.highlightIndex = index
                                onClicked: control.selectIndex(index)
                            }
                        }
                    }
                }
            }
        }
    }

    Keys.onPressed: function (event) {
        if (!enabled)
            return
        if (event.key === Qt.Key_Escape && popup.visible) {
            closePopup()
            event.accepted = true
        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            if (popup.visible && popup.highlightIndex >= 0)
                selectIndex(popup.highlightIndex)
            else
                toggle()
            event.accepted = true
        } else if (event.key === Qt.Key_Space) {
            toggle()
            event.accepted = true
        } else if (event.key === Qt.Key_Down) {
            if (!popup.visible) {
                openPopup()
            } else if (model && popup.highlightIndex < model.length - 1) {
                popup.highlightIndex = popup.highlightIndex + 1
            }
            event.accepted = true
        } else if (event.key === Qt.Key_Up) {
            if (popup.visible && popup.highlightIndex > 0)
                popup.highlightIndex = popup.highlightIndex - 1
            event.accepted = true
        } else if (event.key === Qt.Key_PageDown && popup.visible && model) {
            popup.highlightIndex = Math.min(model.length - 1, popup.highlightIndex + 5)
            event.accepted = true
        } else if (event.key === Qt.Key_PageUp && popup.visible) {
            popup.highlightIndex = Math.max(0, popup.highlightIndex - 5)
            event.accepted = true
        } else if (event.key === Qt.Key_Home && popup.visible) {
            popup.highlightIndex = 0
            event.accepted = true
        } else if (event.key === Qt.Key_End && popup.visible && model) {
            popup.highlightIndex = Math.max(0, model.length - 1)
            event.accepted = true
        }
    }
}
