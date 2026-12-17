import QtQuick
import QtQuick.Layouts
import "../Components"

/**
 * 页签——指示条用软动效。
 * model: string[] 或 { label, icon?, iconGlyph?, closable? }[]
 * style: "underline" | "segmented" | "browser" | "card"
 * 优先用 icon（SVG 名）；iconGlyph 是旧的 Unicode。
 *
 * browser：独立圆角「箱子」（选中 primary 字色 · 浅灰盒 · 可选 × · 可选 +）
 *          对齐终端会话顶栏 SessionTabBar
 * card：   对齐 image.png Card/Editable Tab
 *          顶圆角底直角 · 闭合描边 · 底线贯通 · 选中与内容连通 · 末格右边对齐内容区
 *
 * 「+」：紧跟末 tab；仅当 tabs+加号溢出父级宽度时才钉在右侧，tabs 区水平滚动。
 */
Item {
    id: control
    property var model: []
    property int currentIndex: 0
    /** underline | segmented | browser | card，选项卡样式 */
    property string style: "underline"
    /** browser / card 末尾「+」；false 则隐藏 */
    property bool showAdd: false
    /** browser / card 默认是否显示关闭 ×（单项 closable 可覆盖） */
    property bool closable: false
    /** 分段选项卡可以贴合内容，也可以平分可用轨道。 */
    property bool segmentedFillWidth: false
    readonly property int segmentedHeight: Theme.controlHeightSm + 2

    signal activated(int index)
    signal tabClosed(int index)
    signal addClicked()

    readonly property real _cardAddW: showAdd ? (cardTabH + 2) : 0
    readonly property real _browserAddW: showAdd ? (browserBoxH + 4) : 0
    readonly property real _cardTabsContentW: cardTabsRow.implicitWidth
    readonly property real _browserTabsContentW: browserTabsRow.implicitWidth
    /** 含 + 的完整内容宽（未约束时的 preferred） */
    readonly property real _cardContentW: _cardTabsContentW
                                          + (showAdd && _cardTabsContentW > 0 ? cardGap : 0)
                                          + _cardAddW
    readonly property real _browserContentW: _browserTabsContentW
                                             + (showAdd && _browserTabsContentW > 0 ? 6 : 0)
                                             + _browserAddW
    /**
     * 「+」水平位置：默认紧跟末 tab；父级更宽时不拉到右缘；
     * 仅 tabs+加号超出可用宽时钉在右侧（maxX）。
     */
    readonly property real _cardAddX: {
        if (!showAdd)
            return 0
        var after = _cardTabsContentW + (_cardTabsContentW > 0 ? cardGap : 0)
        var avail = width > 1 ? width : _cardContentW
        var maxX = Math.max(0, avail - _cardAddW)
        return Math.min(after, maxX)
    }
    readonly property real _browserAddX: {
        if (!showAdd)
            return 0
        var after = _browserTabsContentW + (_browserTabsContentW > 0 ? 6 : 0)
        var avail = width > 1 ? width : _browserContentW
        var maxX = Math.max(0, avail - _browserAddW)
        return Math.min(after, maxX)
    }

    implicitWidth: {
        if (style === "segmented")
            // 内容宽 + track 左右 margin(3*2)；父级更窄时由 width 约束，不强制撑破
            return Math.max(120, segTrack._naturalW + 6)
        if (style === "browser")
            return Math.max(200, _browserContentW)
        if (style === "card")
            return Math.max(200, _cardContentW)
        return Math.max(240, underlineRow.implicitWidth)
    }
    // segmented 默认更矮（工具栏/设置行）；其它样式 40
    implicitHeight: style === "segmented" ? segmentedHeight : 40
    Layout.preferredHeight: implicitHeight
    Layout.minimumHeight: implicitHeight
    // 不强制 width/height = implicit：父级 Layout / anchors.fill 才能真正约束
    // 旧代码 height: implicitHeight 会盖掉 anchors.fill 的高度 → 指令库 tabs 只显示半截

    function itemLabel(it) {
        if (it === null || it === undefined)
            return ""
        if (typeof it === "object" && it.label !== undefined)
            return "" + it.label
        return "" + it
    }
    /** SVG 图标名 */
    function itemIcon(it) {
        if (it && typeof it === "object" && it.icon !== undefined)
            return "" + it.icon
        return ""
    }
    /** 旧的 Unicode 字符 */
    function itemIconGlyph(it) {
        if (it && typeof it === "object" && it.iconGlyph !== undefined)
            return "" + it.iconGlyph
        return ""
    }
    function itemClosable(it) {
        if (it && typeof it === "object" && it.closable !== undefined)
            return !!it.closable
        return control.closable
    }
    function select(i) {
        if (i < 0 || !model || i >= model.length)
            return
        if (currentIndex !== i) {
            activated(i)
            // 优先用父级绑定（currentIndex: root.xxx）。
            // 父级不更新时，退回选项卡自己管理。
            if (currentIndex !== i)
                currentIndex = i
        }
        Qt.callLater(function () { ensureIndexVisible(i) })
    }

    /** 把第 index 个 tab 滚入可视区（card / browser） */
    function ensureIndexVisible(index) {
        if (index < 0)
            return
        if (style === "card")
            _ensureInFlickable(cardFlick, cardTabsRow, index)
        else if (style === "browser")
            _ensureInFlickable(browserFlick, browserTabsRow, index)
    }

    function _ensureInFlickable(flick, row, index) {
        if (!flick || !row || index < 0 || index >= row.children.length)
            return
        // children 含 Repeater 占位；实际 delegate 是 Item
        var item = null
        var tabCount = 0
        for (var i = 0; i < row.children.length; i++) {
            var ch = row.children[i]
            if (ch && ch.tabIndex !== undefined) {
                if (ch.tabIndex === index) {
                    item = ch
                    break
                }
                tabCount++
            }
        }
        if (!item) {
            // 回退：按顺序数非 Repeater 子项
            var seen = 0
            for (var j = 0; j < row.children.length; j++) {
                var c = row.children[j]
                if (!c || c.toString().indexOf("QQuickRepeater") >= 0)
                    continue
                if (seen === index) {
                    item = c
                    break
                }
                seen++
            }
        }
        if (!item)
            return
        var left = item.x
        var right = item.x + item.width
        var viewL = flick.contentX
        var viewR = flick.contentX + flick.width
        if (left < viewL)
            flick.contentX = Math.max(0, left)
        else if (right > viewR)
            flick.contentX = Math.min(Math.max(0, flick.contentWidth - flick.width),
                                      right - flick.width)
    }

    onCurrentIndexChanged: Qt.callLater(function () {
        ensureIndexVisible(currentIndex)
    })
    onModelChanged: Qt.callLater(function () {
        ensureIndexVisible(currentIndex)
    })

    // —— Card Tab / Editable Tab（对齐 image.png）——
    // · 仅顶圆角；与底线相接的底角保持直角（不需要弧度）
    // · 整框 border 闭合（右侧竖线到底）
    // · 底轨贯通；选中盖住底边与内容连通
    // · cardBarWidth：可见条宽（含固定 +），内容区应对齐此宽度
    readonly property real cardTabH: 34
    readonly property real cardR: 8
    readonly property real cardGap: 2
    /** 内容面板宽度应对齐此值（父级约束后的可见宽度，而非无限撑开的内容宽） */
    readonly property real cardBarWidth: {
        if (width > 1)
            return width
        return Math.max(200, _cardContentW)
    }
    readonly property color cardFill: Theme.isDark
                                      ? Qt.rgba(1, 1, 1, 0.06)
                                      : Theme.surfaceContainerLow
    readonly property color cardFillActive: Theme.isDark
                                            ? Qt.rgba(1, 1, 1, 0.12)
                                            : Theme.surfaceContainerLowest
    readonly property color cardFillHover: Theme.isDark
                                           ? Qt.rgba(1, 1, 1, 0.09)
                                           : Theme.surfaceContainer
    readonly property color cardStroke: Theme.isDark
                                        ? Qt.rgba(1, 1, 1, 0.12)
                                        : Qt.rgba(0, 0, 0, 0.10)

    // 底部分隔线：贯通可见宽度（含固定 + 区）
    Rectangle {
        id: cardBaseRail
        visible: control.style === "card"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        z: 0
        color: control.cardStroke
    }

    // 标签可滚动区；宽度止于「+」左侧（未溢出时 + 跟在末 tab 后，不占右缘坑位）
    Flickable {
        id: cardFlick
        visible: control.style === "card"
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        // showAdd：右缘 = + 左缘前的 gap；否则铺满
        width: {
            if (!control.showAdd)
                return parent.width
            var gap = control._cardTabsContentW > 0 ? control.cardGap : 0
            return Math.max(0, control._cardAddX - gap)
        }
        height: control.cardTabH
        contentWidth: Math.max(width, cardTabsRow.implicitWidth)
        contentHeight: height
        flickableDirection: Flickable.HorizontalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        interactive: contentWidth > width + 0.5
        z: 1

        Row {
            id: cardTabsRow
            height: control.cardTabH
            spacing: control.cardGap

            Repeater {
                model: control.model
                delegate: Item {
                    id: cardItem
                    required property var modelData
                    required property int index
                    // 供 ensureIndexVisible 定位
                    readonly property int tabIndex: index
                    readonly property bool active: index === control.currentIndex
                    readonly property bool canClose: control.itemClosable(modelData)
                    width: Math.max(96, cardLabel.implicitWidth + (canClose ? 48 : 32))
                    height: control.cardTabH
                    property bool hovered: false
                    property bool closeHovered: false

                    // 仅顶圆角；底角直角贴底线。整框 border 保证右侧闭合到底
                    Rectangle {
                        id: cardPlate
                        anchors.fill: parent
                        anchors.bottomMargin: cardItem.active ? -1 : 0
                        topLeftRadius: control.cardR
                        topRightRadius: control.cardR
                        bottomLeftRadius: 0
                        bottomRightRadius: 0
                        color: {
                            if (cardItem.active)
                                return control.cardFillActive
                            if (cardItem.hovered)
                                return control.cardFillHover
                            return control.cardFill
                        }
                        border.width: 1
                        border.color: control.cardStroke
                        antialiasing: true
                        smooth: true
                        Behavior on color {
                            enabled: Theme.animationEnabled
                            ColorAnimation { duration: Theme.motionShortMs }
                        }

                        Row {
                            anchors.centerIn: parent
                            spacing: 6

                            Text {
                                id: cardLabel
                                anchors.verticalCenter: parent.verticalCenter
                                text: control.itemLabel(modelData)
                                color: cardItem.active ? Theme.accent : Theme.onSurfaceColor
                                font.pixelSize: Theme.fontBody
                                font.weight: cardItem.active ? Font.Medium : Font.Normal
                                Behavior on color {
                                    enabled: Theme.animationEnabled
                                    ColorAnimation { duration: Theme.motionShortMs }
                                }
                            }

                            Item {
                                visible: cardItem.canClose
                                width: 16
                                height: 16
                                anchors.verticalCenter: parent.verticalCenter

                                Rectangle {
                                    anchors.fill: parent
                                    radius: 3
                                    color: cardItem.closeHovered
                                           ? (Theme.isDark ? Qt.rgba(1, 1, 1, 0.12)
                                                           : Qt.rgba(0, 0, 0, 0.08))
                                           : "transparent"
                                }
                                Text {
                                    anchors.centerIn: parent
                                    text: "×"
                                    color: {
                                        if (cardItem.closeHovered)
                                            return Theme.onSurfaceColor
                                        if (cardItem.active)
                                            return Theme.primary
                                        return Theme.onSurfaceVariantColor
                                    }
                                    font.pixelSize: 13
                                    opacity: cardItem.closeHovered || cardItem.active ? 1.0 : 0.75
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: cardItem.closeHovered = true
                                    onExited: cardItem.closeHovered = false
                                    onClicked: control.tabClosed(index)
                                }
                            }
                        }
                    }

                    // 选中：盖住底边描边 + 底轨，与内容白底连通；左右竖边保留
                    Rectangle {
                        visible: cardItem.active
                        z: 2
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        anchors.leftMargin: 1
                        anchors.rightMargin: 1
                        anchors.bottomMargin: -1
                        height: 3
                        color: control.cardFillActive
                    }

                    MouseArea {
                        anchors.fill: parent
                        z: -1
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onEntered: cardItem.hovered = true
                        onExited: cardItem.hovered = false
                        onClicked: control.select(index)
                    }
                }
            }
        }
    }

    // 「+」：跟在末 tab 后；仅溢出时钉右缘，不随标签滚走
    Rectangle {
        id: cardAddBtn
        visible: control.style === "card" && control.showAdd
        x: control._cardAddX
        anchors.bottom: parent.bottom
        width: control.showAdd ? (control.cardTabH + 2) : 0
        height: control.cardTabH
        z: 2
        topLeftRadius: control.cardR
        topRightRadius: control.cardR
        bottomLeftRadius: 0
        bottomRightRadius: 0
        color: cardAddHover ? control.cardFillHover : control.cardFill
        border.width: visible ? 1 : 0
        border.color: control.cardStroke
        antialiasing: true
        smooth: true
        property bool cardAddHover: false

        Behavior on x {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
        }

        Text {
            anchors.centerIn: parent
            visible: parent.visible
            text: "+"
            color: parent.cardAddHover ? Theme.accent : Theme.onSurfaceVariantColor
            font.pixelSize: 16
            font.weight: Font.Medium
        }
        MouseArea {
            anchors.fill: parent
            enabled: parent.visible
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onEntered: parent.cardAddHover = true
            onExited: parent.cardAddHover = false
            onClicked: control.addClicked()
        }
    }

    // —— Browser 箱子（对齐 image.png / SessionTabBar）——
    // 固定圆角 8 = 方盒感；禁止 height/2 胶囊
    readonly property real browserBoxR: 8
    readonly property real browserBoxH: 28
    readonly property color browserBoxFill: Theme.isDark
                                            ? Qt.rgba(1, 1, 1, 0.08)
                                            : Theme.surfaceContainer
    readonly property color browserBoxFillActive: Theme.isDark
                                                  ? Qt.rgba(1, 1, 1, 0.12)
                                                  : Theme.surfaceContainerHigh
    readonly property color browserBoxStroke: Theme.isDark
                                              ? Qt.rgba(1, 1, 1, 0.12)
                                              : Qt.rgba(0, 0, 0, 0.10)

    Flickable {
        id: browserFlick
        visible: control.style === "browser"
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        // showAdd：右缘止于 + 左侧；未溢出时 + 紧跟末 tab
        width: {
            if (!control.showAdd)
                return parent.width
            var gap = control._browserTabsContentW > 0 ? 6 : 0
            return Math.max(0, control._browserAddX - gap)
        }
        height: control.browserBoxH
        contentWidth: Math.max(width, browserTabsRow.implicitWidth)
        contentHeight: height
        flickableDirection: Flickable.HorizontalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        interactive: contentWidth > width + 0.5
        z: 1

        Row {
            id: browserTabsRow
            height: control.browserBoxH
            spacing: 6

            Repeater {
                model: control.model
                delegate: Item {
                    id: browserItem
                    required property var modelData
                    required property int index
                    readonly property int tabIndex: index
                    readonly property bool active: index === control.currentIndex
                    readonly property bool canClose: control.itemClosable(modelData)
                    width: Math.max(76, browserLabel.implicitWidth + (canClose ? 44 : 28))
                    height: control.browserBoxH
                    property bool hovered: false
                    property bool closeHovered: false

                    Rectangle {
                        anchors.fill: parent
                        radius: control.browserBoxR
                        color: {
                            if (browserItem.active)
                                return control.browserBoxFillActive
                            if (browserItem.hovered)
                                return Theme.isDark
                                       ? Qt.rgba(1, 1, 1, 0.14)
                                       : Theme.surfaceContainerHigh
                            return control.browserBoxFill
                        }
                        border.width: 1
                        border.color: control.browserBoxStroke
                        antialiasing: true
                        smooth: true
                        Behavior on color {
                            enabled: Theme.animationEnabled
                            ColorAnimation { duration: Theme.motionShortMs }
                        }

                        Row {
                            anchors.centerIn: parent
                            spacing: 6

                            Text {
                                id: browserLabel
                                anchors.verticalCenter: parent.verticalCenter
                                text: control.itemLabel(modelData)
                                color: browserItem.active ? Theme.accent : Theme.onSurfaceColor
                                font.pixelSize: Theme.fontBody
                                font.weight: browserItem.active ? Font.Medium : Font.Normal
                                Behavior on color {
                                    enabled: Theme.animationEnabled
                                    ColorAnimation { duration: Theme.motionShortMs }
                                }
                            }

                            Item {
                                visible: browserItem.canClose
                                width: 16
                                height: 16
                                anchors.verticalCenter: parent.verticalCenter

                                Rectangle {
                                    anchors.fill: parent
                                    radius: 3
                                    color: browserItem.closeHovered
                                           ? (Theme.isDark ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(0, 0, 0, 0.08))
                                           : "transparent"
                                }
                                Text {
                                    anchors.centerIn: parent
                                    text: "×"
                                    color: {
                                        if (browserItem.closeHovered)
                                            return Theme.onSurfaceColor
                                        if (browserItem.active)
                                            return Theme.primary
                                        return Theme.onSurfaceVariantColor
                                    }
                                    font.pixelSize: 13
                                    opacity: browserItem.closeHovered || browserItem.active ? 1.0 : 0.75
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: browserItem.closeHovered = true
                                    onExited: browserItem.closeHovered = false
                                    onClicked: control.tabClosed(index)
                                }
                            }
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        z: -1
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onEntered: browserItem.hovered = true
                        onExited: browserItem.hovered = false
                        onClicked: control.select(index)
                    }
                }
            }
        }
    }

    // Browser「+」箱子：跟在末 tab 后；仅溢出时钉右缘
    Rectangle {
        id: browserAddBtn
        visible: control.style === "browser" && control.showAdd
        x: control._browserAddX
        anchors.verticalCenter: parent.verticalCenter
        width: control.showAdd ? (control.browserBoxH + 4) : 0
        height: control.browserBoxH
        z: 2
        radius: control.browserBoxR
        color: browserAddHover ? (Theme.isDark ? Qt.rgba(1, 1, 1, 0.14)
                                               : Theme.surfaceContainerHigh)
                               : control.browserBoxFill
        border.width: visible ? 1 : 0
        border.color: control.browserBoxStroke
        antialiasing: true
        smooth: true
        property bool browserAddHover: false

        Behavior on x {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
        }

        Text {
            anchors.centerIn: parent
            visible: parent.visible
            text: "+"
            color: parent.browserAddHover ? Theme.accent : Theme.onSurfaceVariantColor
            font.pixelSize: 16
            font.weight: Font.Medium
        }
        MouseArea {
            anchors.fill: parent
            enabled: parent.visible
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onEntered: parent.browserAddHover = true
            onExited: parent.browserAddHover = false
            onClicked: control.addClicked()
        }
    }

    // —— 分段（胶囊轨道）——
    // 关键可用宽时均分；否则按内容宽。禁止固定 cell 宽把三字标签挤出可视区。
    Rectangle {
        id: segTrack
        visible: control.style === "segmented"
        anchors.fill: parent
        radius: Theme.shapeFull
        color: Theme.isDark ? Theme.surfaceContainerHigh : Theme.surfaceContainer
        border.width: 1
        border.color: Theme.isDark ? Theme.cardOutline : "transparent"
        antialiasing: true
        smooth: true
        clip: true

        readonly property real _innerW: Math.max(0, width - 6)
        readonly property int _count: control.model ? control.model.length : 0
        // 内容总宽（各段自然宽之和）
        readonly property real _naturalW: {
            var n = 0
            for (var i = 0; i < segRow.children.length; i++) {
                var ch = segRow.children[i]
                if (ch && ch.segNaturalW !== undefined)
                    n += ch.segNaturalW
            }
            return n
        }
        readonly property bool _needShare: _count > 0 && _naturalW > _innerW + 0.5
        readonly property bool _shareSegments: _count > 0
                                               && (control.segmentedFillWidth || _needShare)
        readonly property real _shareW: _count > 0 ? (_innerW / _count) : 64

        // 滑动的选中底板，用表面层级 + 紧凑阴影做出轻微抬起
        SoftShadow {
            source: segThumb
            level: Theme.isDark ? 0 : 1
            compact: true
            cacheShadow: true
        }
        Rectangle {
            id: segThumb
            property var targetItem: null
            x: targetItem ? targetItem.x + 3 : 3
            y: 3
            width: targetItem ? Math.max(24, targetItem.width) : Math.max(40, parent.width / Math.max(1, control.model.length) - 6)
            height: Math.max(18, parent.height - 6)
            radius: Theme.shapeFull
            color: Theme.isDark ? Theme.surfaceContainerHighest : Theme.surfaceContainerLowest
            border.width: 1
            border.color: Theme.isDark ? Theme.cardOutline : "transparent"
            antialiasing: true
            smooth: true
            z: 0
            Behavior on x {
                enabled: Theme.animationEnabled
                NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
            }
            Behavior on width {
                enabled: Theme.animationEnabled
                NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
            }
        }

        Row {
            id: segRow
            anchors.fill: parent
            anchors.margins: 3
            spacing: 0
            z: 1

            Repeater {
                model: control.model
                delegate: Item {
                    id: segItem
                    required property var modelData
                    required property int index
                    // 自然内容宽（供 track 判断是否均分）
                    readonly property real segNaturalW: Math.max(
                        48, segLabel.implicitWidth + (segIcon.visible ? 28 : 16)
                    )
                    width: segTrack._shareSegments
                           ? segTrack._shareW
                           : segNaturalW
                    height: parent.height
                    clip: true

                    Component.onCompleted: {
                        if (index === control.currentIndex)
                            segThumb.targetItem = segItem
                    }
                    Connections {
                        target: control
                        function onCurrentIndexChanged() {
                            if (index === control.currentIndex)
                                segThumb.targetItem = segItem
                        }
                    }
                    // 宽度变化时拇指跟手
                    onWidthChanged: {
                        if (index === control.currentIndex)
                            segThumb.targetItem = segItem
                    }

                    Row {
                        anchors.centerIn: parent
                        spacing: 4
                        AppIcon {
                            id: segIcon
                            visible: control.itemIcon(modelData).length > 0
                                     || control.itemIconGlyph(modelData).length > 0
                            anchors.verticalCenter: parent.verticalCenter
                            name: control.itemIcon(modelData)
                            glyph: control.itemIconGlyph(modelData)
                            size: 13
                            color: index === control.currentIndex ? Theme.accent : Theme.onSurfaceVariantColor
                        }
                        Text {
                            id: segLabel
                            anchors.verticalCenter: parent.verticalCenter
                            text: control.itemLabel(modelData)
                            color: index === control.currentIndex ? Theme.onSurfaceColor : Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            font.weight: index === control.currentIndex ? Font.DemiBold : Font.Medium
                            elide: Text.ElideRight
                            // 均分时限制最大宽，避免把邻段挤没
                            width: segTrack._needShare
                                   ? Math.max(20, segItem.width - (segIcon.visible ? 22 : 8))
                                   : implicitWidth
                            horizontalAlignment: Text.AlignHCenter
                            Behavior on color {
                                enabled: Theme.animationEnabled
                                ColorAnimation { duration: Theme.motionShortMs }
                            }
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: control.select(index)
                    }
                }
            }
        }
    }

    // —— 下划线选项卡 ——
    Item {
        visible: control.style === "underline"
        anchors.fill: parent

        Row {
            id: underlineRow
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.space1
            height: parent.height

            Repeater {
                model: control.model
                delegate: Item {
                    id: tabItem
                    required property var modelData
                    required property int index
                    width: tabLabel.implicitWidth + Theme.space4 * 2
                    height: parent.height
                    property bool hovered: false

                    Rectangle {
                        anchors.fill: parent
                        radius: Theme.shapeSm
                        color: tabItem.hovered && index !== control.currentIndex
                               ? Theme.itemHover : "transparent"
                        Behavior on color {
                            enabled: Theme.animationEnabled
                            ColorAnimation { duration: 80 }
                        }
                    }

                    Text {
                        id: tabLabel
                        anchors.centerIn: parent
                        anchors.verticalCenterOffset: -2
                        text: control.itemLabel(modelData)
                        color: index === control.currentIndex ? Theme.accent : Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontBody
                        font.weight: index === control.currentIndex ? Font.DemiBold : Font.Medium
                        Behavior on color {
                            enabled: Theme.animationEnabled
                            ColorAnimation { duration: Theme.motionShortMs }
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onEntered: tabItem.hovered = true
                        onExited: tabItem.hovered = false
                        onClicked: control.select(index)
                    }

                    Component.onCompleted: {
                        if (index === control.currentIndex)
                            underline.snapTo(tabItem)
                    }
                    Connections {
                        target: control
                        function onCurrentIndexChanged() {
                            if (index === control.currentIndex)
                                underline.snapTo(tabItem)
                        }
                    }
                }
            }
        }

        // 安静的底轨，用柔和表面层级，不用硬细线
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(0, 0, 0, 0.05)
        }

        // 当前项指示条
        Rectangle {
            id: underline
            property real targetX: 0
            property real targetW: 40
            function snapTo(item) {
                if (!item)
                    return
                targetX = item.x + Theme.space3
                targetW = Math.max(24, item.width - Theme.space3 * 2)
            }
            x: targetX
            width: targetW
            height: 3
            radius: 1.5
            anchors.bottom: parent.bottom
            color: Theme.accent
            Behavior on x {
                enabled: Theme.animationEnabled
                NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
            }
            Behavior on width {
                enabled: Theme.animationEnabled
                NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
            }
        }
    }
}
