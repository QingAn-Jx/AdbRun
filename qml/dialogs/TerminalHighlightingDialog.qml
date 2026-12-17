import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 终端关键词高亮规则。
 * 匹配纯文本（非 ANSI）输出片段，并涂上背景色。
 *
 * 配置结构（与 settings.terminal_highlighting 相同）：
 *   { enabled, rules: {error, warn, success, meta_prefixes}, colors: {scheme: {error..}} }
 *
 * 布局与 FormDialog / SelfCheckItemDialog 一致：
 *   固定顶栏（标题 + 关闭）· 可滚动正文 · 固定底栏
 *
 * 关键词 TextEdit 故意不做持续的 text: 绑定，避免回车
 * 重新赋值 text 后光标跳走（看得见换行，光标却滞后）。
 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1130

    property bool open: false
    property bool fEnabled: true
    property string fErrorTokens: ""
    property string fWarnTokens: ""
    property string fSuccessTokens: ""
    property string fMetaPrefixes: ""
    /** 当前终端配色方案 id（颜色按方案存储；界面只编辑当前方案）。 */
    property string activeSchemeId: "light"
    /** 工作副本：schemeId → { error, warn, success, meta } */
    property var colorMap: ({})
    property var defaultConfig: ({})
    /** colorMap 变更时递增，让预览绑定刷新。 */
    property int colorRevision: 0

    readonly property var severityKeys: [
        { id: "error", label: qsTr("错误") },
        { id: "warn", label: qsTr("警告") },
        { id: "success", label: qsTr("成功") },
        { id: "meta", label: qsTr("元信息") }
    ]

    signal saved()
    signal cancelled()

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function tokensToText(list) {
        if (!list || !list.length)
            return ""
        var lines = []
        for (var i = 0; i < list.length; i++) {
            var t = ("" + list[i]).trim()
            if (t.length)
                lines.push(t)
        }
        return lines.join("\n")
    }

    function textToTokens(text) {
        var raw = ("" + (text || "")).replace(/\r\n/g, "\n").replace(/,/g, "\n").replace(/;/g, "\n")
        var parts = raw.split("\n")
        var out = []
        var seen = {}
        for (var i = 0; i < parts.length; i++) {
            var t = ("" + parts[i]).trim()
            if (!t.length)
                continue
            var key = t.toLowerCase()
            if (seen[key])
                continue
            seen[key] = true
            out.push(t)
        }
        return out
    }

    function deepCopyColors(src) {
        var out = {}
        if (!src)
            return out
        for (var scheme in src) {
            if (!src.hasOwnProperty(scheme))
                continue
            var row = src[scheme] || {}
            out[scheme] = {
                error: "" + (row.error || ""),
                warn: "" + (row.warn || ""),
                success: "" + (row.success || ""),
                meta: "" + (row.meta || "")
            }
        }
        return out
    }

    function currentSchemeId() {
        var sid = ("" + (activeSchemeId || "")).trim()
        return sid.length ? sid : "light"
    }

    function schemeColor(role) {
        var sid = currentSchemeId()
        var row = colorMap[sid] || {}
        var v = row[role]
        if (v && ("" + v).length)
            return "" + v
        var defRow = (defaultConfig.colors && defaultConfig.colors[sid]) || {}
        return "" + (defRow[role] || "#888888")
    }

    function setSchemeColor(role, hex) {
        var sid = currentSchemeId()
        var next = deepCopyColors(colorMap)
        if (!next[sid])
            next[sid] = {}
        next[sid][role] = ("" + hex).toUpperCase()
        colorMap = next
        colorRevision++
    }

    function inkForBg(hex) {
        // 用大致相对亮度，让预览文字在色块上仍能看清。
        var s = ("" + (hex || "")).replace("#", "")
        if (s.length === 3)
            s = s.charAt(0) + s.charAt(0) + s.charAt(1) + s.charAt(1) + s.charAt(2) + s.charAt(2)
        if (s.length !== 6)
            return "#111827"
        var r = parseInt(s.substring(0, 2), 16) / 255
        var g = parseInt(s.substring(2, 4), 16) / 255
        var b = parseInt(s.substring(4, 6), 16) / 255
        var lum = 0.299 * r + 0.587 * g + 0.114 * b
        return lum >= 0.55 ? "#111827" : "#F8FAFC"
    }

    /** 把属性文本写入编辑器，不做实时绑定（保留光标）。 */
    function applyTokenFieldsToEditors() {
        errorArea.text = fErrorTokens
        warnArea.text = fWarnTokens
        successArea.text = fSuccessTokens
        metaArea.text = fMetaPrefixes
    }

    /** 回车或粘贴后，让光标保持在小型关键词 Flickable 的可视区域内。 */
    function ensureEditorCursorVisible(area, flick) {
        if (!area || !flick)
            return
        var r = area.cursorRectangle
        // cursorRectangle 是 TextEdit 坐标；contentY 是滚动偏移。
        var top = r.y
        var bottom = r.y + r.height
        if (top < flick.contentY)
            flick.contentY = Math.max(0, top)
        else if (bottom > flick.contentY + flick.height)
            flick.contentY = Math.max(0, bottom - flick.height)
    }

    function clampEditorContentY(flick, y) {
        if (!flick)
            return
        var maxY = Math.max(0, flick.contentHeight - flick.height)
        flick.contentY = Math.min(maxY, Math.max(0, y))
    }

    /** 让滚轮 / 触控板滚动只作用于关键词编辑器。 */
    function scrollEditorByWheel(flick, event) {
        if (!flick || !event)
            return
        var delta = 0
        if (event.pixelDelta && event.pixelDelta.y !== 0)
            delta = -event.pixelDelta.y
        else if (event.angleDelta && event.angleDelta.y !== 0)
            delta = -(event.angleDelta.y / 120) * 34
        if (delta !== 0)
            clampEditorContentY(flick, flick.contentY + delta)
        event.accepted = true
    }

    function loadFromApp() {
        var cfg = {}
        try {
            if (App && App.getTerminalHighlightingConfig)
                cfg = App.getTerminalHighlightingConfig() || {}
        } catch (e) {
            cfg = {}
        }
        var defJson = "{}"
        try {
            if (App && App.getDefaultTerminalHighlightingConfigJson)
                defJson = App.getDefaultTerminalHighlightingConfigJson() || "{}"
            defaultConfig = JSON.parse(defJson)
        } catch (e2) {
            defaultConfig = {}
        }

        fEnabled = cfg.enabled !== false
        var rules = cfg.rules || {}
        fErrorTokens = tokensToText(rules.error)
        fWarnTokens = tokensToText(rules.warn)
        fSuccessTokens = tokensToText(rules.success)
        fMetaPrefixes = tokensToText(rules.meta_prefixes)
        colorMap = deepCopyColors(cfg.colors || (defaultConfig.colors || {}))
        colorRevision++
        activeSchemeId = (App && App.terminalScheme) ? ("" + App.terminalScheme) : "light"
        applyTokenFieldsToEditors()
        formFlick.contentY = 0
    }

    function openDialog() {
        loadFromApp()
        open = true
    }

    function doCancel() {
        open = false
        cancelled()
    }

    function doSave() {
        // 优先用编辑器里的实时文本（属性会同步，但这里写明确）。
        fErrorTokens = errorArea.text
        fWarnTokens = warnArea.text
        fSuccessTokens = successArea.text
        fMetaPrefixes = metaArea.text
        var payload = {
            enabled: !!fEnabled,
            rules: {
                error: textToTokens(fErrorTokens),
                warn: textToTokens(fWarnTokens),
                success: textToTokens(fSuccessTokens),
                meta_prefixes: textToTokens(fMetaPrefixes)
            },
            colors: deepCopyColors(colorMap)
        }
        var ok = false
        try {
            if (App && App.applyTerminalHighlightingConfigJson)
                ok = App.applyTerminalHighlightingConfigJson(JSON.stringify(payload))
        } catch (e) {
            ok = false
        }
        if (ok) {
            open = false
            saved()
        }
    }

    function restoreAllDefaults() {
        var cfg = defaultConfig || {}
        fEnabled = cfg.enabled !== false
        var rules = cfg.rules || {}
        fErrorTokens = tokensToText(rules.error)
        fWarnTokens = tokensToText(rules.warn)
        fSuccessTokens = tokensToText(rules.success)
        fMetaPrefixes = tokensToText(rules.meta_prefixes)
        colorMap = deepCopyColors(cfg.colors || {})
        colorRevision++
        applyTokenFieldsToEditors()
    }

    MouseArea {
        anchors.fill: parent
        enabled: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        onClicked: { /* 吞掉点击 */ }
        // 拦住滚轮，避免模态层后面的页面 Flickable 跟着滚。
        onWheel: function (wheel) { wheel.accepted = true }
    }

    // 再加一道，防触控板或设备绕过 MouseArea.wheel
    WheelHandler {
        enabled: root.open
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: function (event) { event.accepted = true }
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.scrim
        opacity: root.open ? 1 : 0
    }

    SoftShadow {
        source: card
        level: Theme.elevRaised
        compact: false
    }

    Rectangle {
        id: card
        width: Math.min(Math.max(360, parent.width - Theme.space8), 640)
        // 限制在视口内；顶栏和底栏固定，正文滚动（同 FormDialog）。
        height: Math.min(Math.max(360, parent.height - Theme.space8), 720)
        anchors.centerIn: parent
        radius: Theme.shapeMd + 2
        color: Theme.surfaceContainerLowest
        scale: root.open ? 1 : 0.94
        opacity: root.open ? 1 : 0
        border.width: 0
        clip: true

        Behavior on scale {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.space5
            spacing: Theme.space3

            // ── 固定顶栏：标题 + 关闭（始终可见，不在滚动正文里）──
            ColumnLayout {
                id: headerBlock
                Layout.fillWidth: true
                spacing: Theme.space2

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 32
                    spacing: Theme.space2
                    Text {
                        text: qsTr("终端高亮规则")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontHeadline
                        font.weight: Font.Bold
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                    }
                    AppButton {
                        type: "text"
                        size: "sm"
                        icon: "close"
                        iconOnly: true
                        onClicked: root.doCancel()
                    }
                }

                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: qsTr("对没有 ANSI 颜色的普通输出，按关键字给匹配片段加背景色；修改后对后续输出生效。")
                    color: Theme.onSurfaceVariantColor
                    font.pixelSize: Theme.fontCaption
                    lineHeight: 1.35
                }
            }

            // ── 可滚动正文 ──
            Flickable {
                id: formFlick
                objectName: "terminalHighlightingFlick"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 120
                contentWidth: Math.max(1, width - Theme.scrollGutter)
                contentHeight: formCol.implicitHeight + 8
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                boundsMovement: Flickable.StopAtBounds
                flickableDirection: Flickable.VerticalFlick
                rebound: Transition {}
                interactive: contentHeight > height + 1

                WheelHandler {
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                    onWheel: function (event) { root.scrollEditorByWheel(formFlick, event) }
                }

                ColumnLayout {
                    id: formCol
                    width: formFlick.contentWidth
                    spacing: Theme.space3

                    // ── 总开关 ──
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: enableRow.implicitHeight + 20
                        radius: Theme.shapeSm
                        color: Theme.surfaceContainerLow
                        border.width: 1
                        border.color: Theme.outlineVariant

                        RowLayout {
                            id: enableRow
                            anchors.fill: parent
                            anchors.margins: 12
                            spacing: Theme.space3

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                Text {
                                    text: qsTr("启用关键词高亮")
                                    color: Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontBody
                                    font.weight: Font.DemiBold
                                }
                                Text {
                                    Layout.fillWidth: true
                                    wrapMode: Text.WordWrap
                                    text: root.fEnabled
                                          ? qsTr("后续新增的普通输出会按下方关键字自动高亮。")
                                          : qsTr("当前已关闭。规则与颜色会保留，重新启用后继续生效。")
                                    color: Theme.onSurfaceVariantColor
                                    font.pixelSize: Theme.fontCaption
                                }
                            }
                            AppSwitch {
                                checked: root.fEnabled
                                onToggled: function (v) { root.fEnabled = v }
                            }
                        }
                    }

                    // ── 关键词规则 ──
                    Text {
                        text: qsTr("关键字（每行一个，也支持逗号或分号分隔）")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontBody
                        font.weight: Font.DemiBold
                        Layout.topMargin: 4
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.space2

                        Text {
                            text: qsTr("错误关键字")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 88
                            radius: Theme.shapeXs + 1
                            color: Theme.surfaceContainerLow
                            border.width: 1
                            border.color: errorArea.activeFocus ? Theme.primary : Theme.outlineVariant
                            Flickable {
                                id: errorFlick
                                anchors.fill: parent
                                anchors.margins: 8
                                contentWidth: width
                                contentHeight: Math.max(height, errorArea.implicitHeight)
                                clip: true
                                boundsBehavior: Flickable.StopAtBounds
                                flickableDirection: Flickable.VerticalFlick
                                interactive: contentHeight > height + 1
                                WheelHandler {
                                    target: null
                                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                                    onWheel: function (event) { root.scrollEditorByWheel(errorFlick, event) }
                                }
                                TextEdit {
                                    id: errorArea
                                    width: errorFlick.width
                                    wrapMode: TextEdit.Wrap
                                    color: Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontBody
                                    font.family: "Consolas"
                                    selectByMouse: true
                                    activeFocusOnPress: true
                                    // 不做持续的 text: 绑定，只通过 applyTokenFieldsToEditors() 写入
                                    onTextChanged: {
                                        if (root.fErrorTokens !== text)
                                            root.fErrorTokens = text
                                        root.ensureEditorCursorVisible(errorArea, errorFlick)
                                    }
                                    onCursorRectangleChanged: root.ensureEditorCursorVisible(errorArea, errorFlick)
                                    Keys.onPressed: function (event) {
                                        // 回车后延迟 ensure，等布局拿到新行高。
                                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                            Qt.callLater(function () {
                                                root.ensureEditorCursorVisible(errorArea, errorFlick)
                                            })
                                        }
                                    }
                                    Text {
                                        anchors.fill: parent
                                        visible: !errorArea.text.length && !errorArea.activeFocus
                                        text: "error\nfailed\nexception"
                                        color: Theme.onSurfaceVariantColor
                                        opacity: 0.55
                                        font: errorArea.font
                                    }
                                }
                            }
                        }

                        Text {
                            text: qsTr("警告关键字")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 88
                            radius: Theme.shapeXs + 1
                            color: Theme.surfaceContainerLow
                            border.width: 1
                            border.color: warnArea.activeFocus ? Theme.primary : Theme.outlineVariant
                            Flickable {
                                id: warnFlick
                                anchors.fill: parent
                                anchors.margins: 8
                                contentWidth: width
                                contentHeight: Math.max(height, warnArea.implicitHeight)
                                clip: true
                                boundsBehavior: Flickable.StopAtBounds
                                flickableDirection: Flickable.VerticalFlick
                                interactive: contentHeight > height + 1
                                WheelHandler {
                                    target: null
                                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                                    onWheel: function (event) { root.scrollEditorByWheel(warnFlick, event) }
                                }
                                TextEdit {
                                    id: warnArea
                                    width: warnFlick.width
                                    wrapMode: TextEdit.Wrap
                                    color: Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontBody
                                    font.family: "Consolas"
                                    selectByMouse: true
                                    activeFocusOnPress: true
                                    onTextChanged: {
                                        if (root.fWarnTokens !== text)
                                            root.fWarnTokens = text
                                        root.ensureEditorCursorVisible(warnArea, warnFlick)
                                    }
                                    onCursorRectangleChanged: root.ensureEditorCursorVisible(warnArea, warnFlick)
                                    Keys.onPressed: function (event) {
                                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                            Qt.callLater(function () {
                                                root.ensureEditorCursorVisible(warnArea, warnFlick)
                                            })
                                        }
                                    }
                                    Text {
                                        anchors.fill: parent
                                        visible: !warnArea.text.length && !warnArea.activeFocus
                                        text: "warning\ntimeout\noffline"
                                        color: Theme.onSurfaceVariantColor
                                        opacity: 0.55
                                        font: warnArea.font
                                    }
                                }
                            }
                        }

                        Text {
                            text: qsTr("成功关键字")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 88
                            radius: Theme.shapeXs + 1
                            color: Theme.surfaceContainerLow
                            border.width: 1
                            border.color: successArea.activeFocus ? Theme.primary : Theme.outlineVariant
                            Flickable {
                                id: successFlick
                                anchors.fill: parent
                                anchors.margins: 8
                                contentWidth: width
                                contentHeight: Math.max(height, successArea.implicitHeight)
                                clip: true
                                boundsBehavior: Flickable.StopAtBounds
                                flickableDirection: Flickable.VerticalFlick
                                interactive: contentHeight > height + 1
                                WheelHandler {
                                    target: null
                                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                                    onWheel: function (event) { root.scrollEditorByWheel(successFlick, event) }
                                }
                                TextEdit {
                                    id: successArea
                                    width: successFlick.width
                                    wrapMode: TextEdit.Wrap
                                    color: Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontBody
                                    font.family: "Consolas"
                                    selectByMouse: true
                                    activeFocusOnPress: true
                                    onTextChanged: {
                                        if (root.fSuccessTokens !== text)
                                            root.fSuccessTokens = text
                                        root.ensureEditorCursorVisible(successArea, successFlick)
                                    }
                                    onCursorRectangleChanged: root.ensureEditorCursorVisible(successArea, successFlick)
                                    Keys.onPressed: function (event) {
                                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                            Qt.callLater(function () {
                                                root.ensureEditorCursorVisible(successArea, successFlick)
                                            })
                                        }
                                    }
                                    Text {
                                        anchors.fill: parent
                                        visible: !successArea.text.length && !successArea.activeFocus
                                        text: "success\ncompleted\nready"
                                        color: Theme.onSurfaceVariantColor
                                        opacity: 0.55
                                        font: successArea.font
                                    }
                                }
                            }
                        }

                        Text {
                            text: qsTr("元信息前缀（匹配行首）")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 64
                            radius: Theme.shapeXs + 1
                            color: Theme.surfaceContainerLow
                            border.width: 1
                            border.color: metaArea.activeFocus ? Theme.primary : Theme.outlineVariant
                            Flickable {
                                id: metaFlick
                                anchors.fill: parent
                                anchors.margins: 8
                                contentWidth: width
                                contentHeight: Math.max(height, metaArea.implicitHeight)
                                clip: true
                                boundsBehavior: Flickable.StopAtBounds
                                flickableDirection: Flickable.VerticalFlick
                                interactive: contentHeight > height + 1
                                WheelHandler {
                                    target: null
                                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                                    onWheel: function (event) { root.scrollEditorByWheel(metaFlick, event) }
                                }
                                TextEdit {
                                    id: metaArea
                                    width: metaFlick.width
                                    wrapMode: TextEdit.Wrap
                                    color: Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontBody
                                    font.family: "Consolas"
                                    selectByMouse: true
                                    activeFocusOnPress: true
                                    onTextChanged: {
                                        if (root.fMetaPrefixes !== text)
                                            root.fMetaPrefixes = text
                                        root.ensureEditorCursorVisible(metaArea, metaFlick)
                                    }
                                    onCursorRectangleChanged: root.ensureEditorCursorVisible(metaArea, metaFlick)
                                    Keys.onPressed: function (event) {
                                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                            Qt.callLater(function () {
                                                root.ensureEditorCursorVisible(metaArea, metaFlick)
                                            })
                                        }
                                    }
                                    Text {
                                        anchors.fill: parent
                                        visible: !metaArea.text.length && !metaArea.activeFocus
                                        text: "[\n$"
                                        color: Theme.onSurfaceVariantColor
                                        opacity: 0.55
                                        font: metaArea.font
                                    }
                                }
                            }
                        }
                    }

                    // ── 背景色（仅当前终端配色方案）──
                    Text {
                        text: qsTr("高亮背景色")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontBody
                        font.weight: Font.DemiBold
                        Layout.topMargin: 6
                    }

                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: qsTr("编辑错误 / 警告 / 成功 / 元信息四类关键字的背景色（作用于当前终端配色）。")
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontCaption
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.space2

                        Repeater {
                            model: root.severityKeys
                            delegate: RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: Theme.space3

                                // 依赖 activeSchemeId + colorRevision，让预览刷新。
                                readonly property string bgHex: {
                                    var _rev = root.colorRevision
                                    var _sid = root.activeSchemeId
                                    return root.schemeColor(modelData.id)
                                }

                                Text {
                                    text: modelData.label
                                    color: Theme.onSurfaceColor
                                    font.pixelSize: Theme.fontBody
                                    Layout.preferredWidth: 64
                                }

                                // 背景色块的实时预览
                                Rectangle {
                                    Layout.preferredWidth: 120
                                    Layout.preferredHeight: 28
                                    radius: Theme.shapeXs
                                    color: bgHex
                                    border.width: 1
                                    border.color: Theme.outlineVariant
                                    Text {
                                        anchors.centerIn: parent
                                        text: modelData.label
                                        color: root.inkForBg(bgHex)
                                        font.pixelSize: Theme.fontCaption
                                        font.weight: Font.DemiBold
                                    }
                                }

                                AppColorSwatch {
                                    size: 26
                                    color: bgHex
                                    label: modelData.label
                                    onColorPicked: function (hex) {
                                        root.setSchemeColor(modelData.id, hex)
                                    }
                                }

                                Text {
                                    text: ("" + bgHex).toUpperCase()
                                    color: Theme.onSurfaceVariantColor
                                    font.pixelSize: Theme.fontCaption
                                    font.family: "Consolas"
                                    Layout.fillWidth: true
                                }
                            }
                        }
                    }

                    Item { Layout.preferredHeight: 4 }
                }
            }

            AppScrollBar {
                parent: formFlick.parent
                flickable: formFlick
                anchors.top: formFlick.top
                anchors.right: formFlick.right
                anchors.bottom: formFlick.bottom
                z: 2
            }

            // ── 固定底栏 ──
            RowLayout {
                id: footerBlock
                Layout.fillWidth: true
                Layout.preferredHeight: 36
                spacing: Theme.space2
                AppButton {
                    type: "text"
                    text: qsTr("恢复默认")
                    onClicked: root.restoreAllDefaults()
                }
                Item { Layout.fillWidth: true }
                AppButton {
                    type: "outlined"
                    text: qsTr("取消")
                    onClicked: root.doCancel()
                }
                AppButton {
                    type: "filled"
                    text: qsTr("保存")
                    onClicked: root.doSave()
                }
            }
        }
    }
}
