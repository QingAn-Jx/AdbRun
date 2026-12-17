import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import "../Components"

/**
 * 圆形色块 + 主题取色弹层（不用系统 ColorDialog）。
 *
 * 触发：只有圆形色盘——没有底板，也没有「选择」标签。
 * 弹层：SV 平面 + 色相条 + 预设 + hex，SoftShadow，Theme token。
 *
 * 用法：
 *   AppColorSwatch {
 *       color: "#EF4444"
 *       onColorPicked: function (hex) { ... }
 *   }
 */
Item {
    id: control

    /** 当前颜色，#RRGGBB（或 #RGB）。便于绑定。 */
    property color color: "#EF4444"
    /** 色盘直径（px） */
    property int size: 22
    /** 可选提示 / 无障碍名称 */
    property string label: qsTr("颜色")
    /** 在色块旁显示取色器（窗口覆盖层，和 AppComboBox 一样）。 */
    property bool popupOpen: false

    signal colorPicked(string hex)
    signal colorLive(string hex)

    readonly property bool interactive: enabled
    property bool isHovered: false
    property bool isPressed: false

    implicitWidth: size + 8
    implicitHeight: size + 8
    width: implicitWidth
    height: implicitHeight

    activeFocusOnTab: enabled
    Accessible.role: Accessible.Button
    Accessible.name: label + " " + colorToHex(color)
    Accessible.onPressAction: if (interactive) openPicker()

    // ── 颜色计算 ──────────────────────────────────────────────
    function clamp01(x) {
        return Math.max(0, Math.min(1, x))
    }

    function colorToHex(c) {
        if (!c)
            return "#EF4444"
        if (typeof c === "string") {
            var s = ("" + c).trim()
            if (s.charAt(0) !== "#")
                s = "#" + s
            if (s.length === 4) {
                // #RGB 扩成 #RRGGBB
                s = "#" + s.charAt(1) + s.charAt(1)
                      + s.charAt(2) + s.charAt(2)
                      + s.charAt(3) + s.charAt(3)
            }
            return s.toUpperCase()
        }
        function h(n) {
            var v = Math.max(0, Math.min(255, Math.round(Number(n) * 255)))
            var t = v.toString(16).toUpperCase()
            return t.length < 2 ? ("0" + t) : t
        }
        return "#" + h(c.r) + h(c.g) + h(c.b)
    }

    function parseHex(s) {
        s = ("" + (s || "")).trim()
        if (s.charAt(0) !== "#")
            s = "#" + s
        if (s.length === 4) {
            s = "#" + s.charAt(1) + s.charAt(1)
                  + s.charAt(2) + s.charAt(2)
                  + s.charAt(3) + s.charAt(3)
        }
        if (!/^#[0-9A-Fa-f]{6}$/.test(s))
            return null
        return Qt.rgba(
            parseInt(s.substr(1, 2), 16) / 255,
            parseInt(s.substr(3, 2), 16) / 255,
            parseInt(s.substr(5, 2), 16) / 255,
            1
        )
    }

    function rgbToHsv(r, g, b) {
        var max = Math.max(r, g, b)
        var min = Math.min(r, g, b)
        var d = max - min
        var h = 0
        var s = max === 0 ? 0 : d / max
        var v = max
        if (d > 1e-6) {
            if (max === r)
                h = ((g - b) / d + (g < b ? 6 : 0)) / 6
            else if (max === g)
                h = ((b - r) / d + 2) / 6
            else
                h = ((r - g) / d + 4) / 6
        }
        return { h: h, s: s, v: v }
    }

    function hsvToRgb(h, s, v) {
        h = ((h % 1) + 1) % 1
        s = clamp01(s)
        v = clamp01(v)
        var i = Math.floor(h * 6)
        var f = h * 6 - i
        var p = v * (1 - s)
        var q = v * (1 - f * s)
        var t = v * (1 - (1 - f) * s)
        var r = 0, g = 0, b = 0
        switch (i % 6) {
        case 0: r = v; g = t; b = p; break
        case 1: r = q; g = v; b = p; break
        case 2: r = p; g = v; b = t; break
        case 3: r = p; g = q; b = v; break
        case 4: r = t; g = p; b = v; break
        case 5: r = v; g = p; b = q; break
        }
        return { r: r, g: g, b: b }
    }

    function hsvToColor(h, s, v) {
        var rgb = hsvToRgb(h, s, v)
        return Qt.rgba(rgb.r, rgb.g, rgb.b, 1)
    }

    function hsvToHex(h, s, v) {
        return colorToHex(hsvToColor(h, s, v))
    }

    // 取色器工作状态（HSV + hex 草稿）
    property real _h: 0
    property real _s: 0.85
    property real _v: 0.95
    property string _hexDraft: "#EF4444"
    property bool _syncing: false

    function setHexField(hex) {
        var body = ("" + hex).replace(/^#/, "").toUpperCase()
        if (hexField.text.toUpperCase() !== body) {
            _syncing = true
            hexField.text = body
            _syncing = false
        }
    }

    function syncFromColor(c) {
        var hex = colorToHex(c)
        var col = parseHex(hex)
        if (!col)
            return
        var hsv = rgbToHsv(col.r, col.g, col.b)
        _syncing = true
        _h = hsv.h
        _s = hsv.s
        _v = hsv.v
        _hexDraft = hex
        _syncing = false
        setHexField(hex)
    }

    function applyHsv(emitLive) {
        if (_syncing)
            return
        var hex = hsvToHex(_h, _s, _v)
        _hexDraft = hex
        setHexField(hex)
        if (emitLive !== false)
            colorLive(hex)
    }

    function commitHex(hex) {
        var col = parseHex(hex)
        if (!col)
            return false
        var h = colorToHex(col)
        control.color = col
        colorPicked(h)
        return true
    }

    function openPicker() {
        if (!interactive)
            return
        syncFromColor(control.color)
        popup.open()
        popupOpen = true
    }

    function closePicker(apply) {
        if (apply) {
            var hex = hsvToHex(_h, _s, _v)
            // 手输的 hex 有效时优先用它
            var typed = parseHex(_hexDraft)
            if (typed)
                hex = colorToHex(typed)
            control.color = parseHex(hex)
            colorPicked(hex)
        }
        popup.close()
        popupOpen = false
    }

    // ── 圆形色块（只作触发）──────────────────────────
    Item {
        id: discWrap
        anchors.centerIn: parent
        width: control.size
        height: control.size

        // 悬停 / 打开时的柔和外环
        Rectangle {
            anchors.centerIn: parent
            width: parent.width + 6
            height: parent.height + 6
            radius: width / 2
            color: "transparent"
            border.width: 2
            border.color: Theme.primary
            opacity: (control.isHovered || control.popupOpen || control.activeFocus) && control.enabled
                     ? (Theme.isDark ? 0.45 : 0.35) : 0
            antialiasing: true
            Behavior on opacity {
                enabled: Theme.animationEnabled
                NumberAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutCubic }
            }
        }

        readonly property color _display: popup.visible
            ? hsvToColor(control._h, control._s, control._v)
            : control.color

        Rectangle {
            id: disc
            anchors.fill: parent
            radius: width / 2
            color: discWrap._display
            antialiasing: true
            smooth: true
            // 发丝边，浅色在浅底上仍看得见
            border.width: 1
            border.color: {
                var c = discWrap._display
                var lum = 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b
                if (Theme.isDark)
                    return Qt.rgba(1, 1, 1, lum < 0.25 ? 0.35 : 0.14)
                return Qt.rgba(0, 0, 0, lum > 0.85 ? 0.22 : 0.12)
            }
            scale: control.isPressed && control.enabled ? 0.92
                 : (control.isHovered && control.enabled ? 1.06 : 1.0)
            Behavior on scale {
                enabled: Theme.animationEnabled
                NumberAnimation { duration: 120; easing.type: Easing.OutCubic }
            }
            opacity: control.enabled ? 1 : 0.4
        }

        // 内高光（顶部一层很轻的玻璃边）
        Rectangle {
            anchors.fill: disc
            anchors.margins: 1
            radius: width / 2
            color: "transparent"
            border.width: 1
            border.color: Theme.isDark
                          ? Qt.rgba(1, 1, 1, 0.12)
                          : Qt.rgba(1, 1, 1, 0.45)
            antialiasing: true
            opacity: control.enabled ? 0.9 : 0.3
        }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        enabled: control.enabled
        onEntered: control.isHovered = true
        onExited: {
            control.isHovered = false
            control.isPressed = false
        }
        onPressed: control.isPressed = true
        onReleased: control.isPressed = false
        onClicked: control.openPicker()
    }

    Keys.onReturnPressed: if (interactive) openPicker()
    Keys.onSpacePressed: if (interactive) openPicker()
    Keys.onEscapePressed: if (popupOpen) closePicker(false)

    // ── 弹层 ───────────────────────────────────────────────────
    // 改挂到 Window.contentItem，页面/对话框 Flickable 裁不掉它。
    // z 必须压在模态对话框上面（高亮 ≈ 1130，确认 ≈ 1200，更新 ≈ 1300）。
    Item {
        id: popup
        parent: control.Window.window ? control.Window.window.contentItem : control
        z: 2400
        visible: false
        // 根透明度始终为 1——只动画 scale（避免弹层主体半透明）
        opacity: 1
        scale: 0.98
        width: 268
        height: Math.max(panelCol.implicitHeight + Theme.space4 * 2, 220)
        transformOrigin: Item.Top

        Behavior on scale {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: 110; easing.type: Easing.OutCubic }
        }

        function open() {
            if (!control.Window.window)
                return
            var host = control.Window.window.contentItem
            // 保证挂在窗口根上（不是被裁剪的对话框子树）。
            if (parent !== host)
                parent = host
            z = 2400
            height = Math.max(panelCol.implicitHeight + Theme.space4 * 2, 220)

            // 锚到色块：优先下方，否则上方；并夹在窗口内。
            var gap = 8
            var margin = 12
            var below = discWrap.mapToItem(host, discWrap.width / 2 - width / 2, discWrap.height + gap)
            var above = discWrap.mapToItem(host, discWrap.width / 2 - width / 2, -height - gap)
            var preferBelow = below.y + height <= host.height - margin
            var preferAbove = above.y >= margin
            var pickY
            if (preferBelow)
                pickY = below.y
            else if (preferAbove)
                pickY = above.y
            else
                // 两边都溢出：贴最近的边，面板仍在色块附近且在屏幕内。
                pickY = Math.max(margin, Math.min(below.y, host.height - height - margin))

            x = Math.max(margin, Math.min(below.x, host.width - width - margin))
            y = pickY
            visible = true
            opacity = 1
            scale = 0.98
            Qt.callLater(function () {
                if (popup.visible) {
                    popup.scale = 1
                    hexField.forceActiveFocus()
                    hexField.selectAll()
                }
            })
        }

        function close() {
            scale = 0.98
            closeTimer.restart()
        }

        Timer {
            id: closeTimer
            interval: Theme.animationEnabled ? 90 : 0
            onTriggered: {
                popup.visible = false
                popup.opacity = 1
            }
        }

        // 关闭层——紧贴取色器下方，压在所有模态上面。
        MouseArea {
            id: dismissLayer
            parent: control.Window.window ? control.Window.window.contentItem : popup
            x: 0
            y: 0
            width: parent ? parent.width : 0
            height: parent ? parent.height : 0
            z: 2399
            visible: popup.visible
            enabled: popup.visible
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            preventStealing: true
            onClicked: control.closePicker(false)
            onWheel: function (wheel) { wheel.accepted = true }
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
            color: Theme.isDark ? Theme.surfaceContainerHigh : Theme.surfaceContainerLowest
            border.width: 1
            border.color: Theme.isDark
                          ? Qt.rgba(1, 1, 1, 0.12)
                          : Qt.rgba(0, 0, 0, 0.10)
            antialiasing: true
            opacity: 1
            // 吃掉点击，避免触发关闭
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                preventStealing: true
                onClicked: { /* 吞掉 */ }
                onWheel: function (wheel) { wheel.accepted = true }
            }

            ColumnLayout {
                id: panelCol
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: Theme.space4
                spacing: Theme.space3

                // 顶栏：预览 + 标题 + 关闭
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.space2

                    Rectangle {
                        width: 28
                        height: 28
                        radius: 14
                        color: hsvToColor(control._h, control._s, control._v)
                        border.width: 1
                        border.color: Theme.isDark
                                      ? Qt.rgba(1, 1, 1, 0.2)
                                      : Qt.rgba(0, 0, 0, 0.12)
                        antialiasing: true
                    }

                    Text {
                        text: qsTr("选择颜色")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontBody
                        font.weight: Font.DemiBold
                        Layout.fillWidth: true
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        icon: "close"
                        iconOnly: true
                        onClicked: control.closePicker(false)
                    }
                }

                // SV 平面
                Item {
                    id: svArea
                    Layout.fillWidth: true
                    Layout.preferredHeight: 140
                    clip: true

                    // 底色色相（饱和度 / 明度拉满）
                    Rectangle {
                        anchors.fill: parent
                        radius: Theme.shapeXs
                        color: hsvToColor(control._h, 1, 1)
                        antialiasing: true
                    }

                    // 白 → 透明（饱和度）
                    Rectangle {
                        anchors.fill: parent
                        radius: Theme.shapeXs
                        antialiasing: true
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0.0; color: "#FFFFFFFF" }
                            GradientStop { position: 1.0; color: "#00FFFFFF" }
                        }
                    }

                    // 透明 → 黑（明度）
                    Rectangle {
                        anchors.fill: parent
                        radius: Theme.shapeXs
                        antialiasing: true
                        gradient: Gradient {
                            orientation: Gradient.Vertical
                            GradientStop { position: 0.0; color: "#00000000" }
                            GradientStop { position: 1.0; color: "#FF000000" }
                        }
                    }

                    // 滑块
                    Rectangle {
                        id: svThumb
                        width: 14
                        height: 14
                        radius: 7
                        x: control._s * Math.max(0, svArea.width - width)
                        y: (1 - control._v) * Math.max(0, svArea.height - height)
                        color: "transparent"
                        border.width: 2
                        border.color: "#FFFFFF"
                        antialiasing: true
                        // 深色外环，浅色区域上才有对比
                        Rectangle {
                            anchors.centerIn: parent
                            width: parent.width + 2
                            height: parent.height + 2
                            radius: width / 2
                            z: -1
                            color: "transparent"
                            border.width: 1
                            border.color: Qt.rgba(0, 0, 0, 0.35)
                            antialiasing: true
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.CrossCursor
                        preventStealing: true
                        function setFrom(mx, my) {
                            control._s = clamp01(mx / Math.max(1, width))
                            control._v = clamp01(1 - my / Math.max(1, height))
                            control.applyHsv(true)
                        }
                        onPressed: function (e) { setFrom(e.x, e.y) }
                        onPositionChanged: function (e) {
                            if (pressed)
                                setFrom(e.x, e.y)
                        }
                    }
                }

                // 色相条
                Item {
                    id: hueArea
                    Layout.fillWidth: true
                    Layout.preferredHeight: 16

                    Rectangle {
                        anchors.fill: parent
                        radius: 8
                        antialiasing: true
                        // 多色标渐变近似彩虹
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0.0; color: "#FF0000" }
                            GradientStop { position: 0.17; color: "#FFFF00" }
                            GradientStop { position: 0.33; color: "#00FF00" }
                            GradientStop { position: 0.50; color: "#00FFFF" }
                            GradientStop { position: 0.67; color: "#0000FF" }
                            GradientStop { position: 0.83; color: "#FF00FF" }
                            GradientStop { position: 1.0; color: "#FF0000" }
                        }
                    }

                    Rectangle {
                        id: hueThumb
                        width: 10
                        height: parent.height + 4
                        radius: 5
                        anchors.verticalCenter: parent.verticalCenter
                        x: control._h * Math.max(0, hueArea.width - width)
                        color: "transparent"
                        border.width: 2
                        border.color: "#FFFFFF"
                        antialiasing: true
                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: -1
                            z: -1
                            radius: width / 2
                            color: "transparent"
                            border.width: 1
                            border.color: Qt.rgba(0, 0, 0, 0.4)
                            antialiasing: true
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        preventStealing: true
                        function setFrom(mx) {
                            control._h = clamp01(mx / Math.max(1, width))
                            control.applyHsv(true)
                        }
                        onPressed: function (e) { setFrom(e.x) }
                        onPositionChanged: function (e) {
                            if (pressed)
                                setFrom(e.x)
                        }
                    }
                }

                // 预设——终端高亮好认的色板
                Flow {
                    Layout.fillWidth: true
                    spacing: 8

                    readonly property var presets: [
                        "#EF4444", "#F97316", "#EAB308", "#22C55E",
                        "#14B8A6", "#3B82F6", "#8B5CF6", "#EC4899",
                        "#F43F5E", "#A855F7", "#06B6D4", "#84CC16",
                        "#FB7185", "#FBBF24", "#4ADE80", "#60A5FA"
                    ]

                    Repeater {
                        model: parent.presets
                        delegate: Item {
                            width: 22
                            height: 22
                            required property string modelData
                            required property int index

                            Rectangle {
                                anchors.centerIn: parent
                                width: 20
                                height: 20
                                radius: 10
                                color: modelData
                                antialiasing: true
                                border.width: colorToHex(control.color).toUpperCase() === modelData.toUpperCase()
                                              || control._hexDraft.toUpperCase() === modelData.toUpperCase()
                                              ? 2 : 1
                                border.color: colorToHex(control.color).toUpperCase() === modelData.toUpperCase()
                                              || control._hexDraft.toUpperCase() === modelData.toUpperCase()
                                              ? Theme.primary
                                              : (Theme.isDark ? Qt.rgba(1,1,1,0.18) : Qt.rgba(0,0,0,0.12))
                                scale: presetMa.containsMouse ? 1.12 : 1.0
                                Behavior on scale {
                                    enabled: Theme.animationEnabled
                                    NumberAnimation { duration: 100; easing.type: Easing.OutCubic }
                                }
                            }

                            MouseArea {
                                id: presetMa
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    control.syncFromColor(modelData)
                                    control.colorLive(modelData)
                                }
                            }
                        }
                    }
                }

                // Hex + 操作
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.space2

                    Text {
                        text: "#"
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontBody
                        font.family: "Consolas, Cascadia Mono, monospace"
                    }

                    AppTextField {
                        id: hexField
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.controlHeightMd
                        compact: true
                        showClear: false
                        fontFamily: "Consolas, Cascadia Mono, monospace"
                        placeholder: "EF4444"
                        onTextChanged: {
                            if (control._syncing)
                                return
                            var raw = text.trim()
                            if (raw.charAt(0) === "#")
                                raw = raw.substring(1)
                            // 去掉非十六进制字符
                            raw = raw.replace(/[^0-9A-Fa-f]/g, "").substring(0, 6)
                            if (text !== raw) {
                                control._syncing = true
                                text = raw
                                control._syncing = false
                            }
                            var full = "#" + raw
                            control._hexDraft = full.toUpperCase()
                            var col = control.parseHex(full)
                            if (col) {
                                var hsv = control.rgbToHsv(col.r, col.g, col.b)
                                control._syncing = true
                                control._h = hsv.h
                                control._s = hsv.s
                                control._v = hsv.v
                                control._syncing = false
                                control.colorLive(control.colorToHex(col))
                            }
                        }
                        onAccepted: control.closePicker(true)
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        text: qsTr("取消")
                        onClicked: control.closePicker(false)
                    }

                    AppButton {
                        type: "filled"
                        size: "sm"
                        text: qsTr("确定")
                        onClicked: control.closePicker(true)
                    }
                }
            }
        }
    }
}
