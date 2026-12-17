import QtQuick
import AdbRun.Terminal 1.0
import "../Controls"

/**
 * 方案 A 终端外壳：Theme 外壳 + TerminalPaintItem 画布。
 * 不用 ListView / RichText / 底栏 TextInput——绘制和按键都在绘制项里。
 */
Item {
    id: root

    property bool active: true
    property var _correction: ({})
    property string _tabSuppressedDraft: ""
    readonly property bool correctionEligible: root.active && root.visible
        && termCanvas.activeFocus && !termCanvas.inputMethodComposing
        && Terminal && !Terminal.inputLocked && !Terminal.rawInputEnabled
        && Terminal.promptText.length > 0 && App && App.commandCorrectionEnabled
        && !completePopup.opened && !termCanvas.completeSessionActive

    function _hideCorrection() {
        correctionTimer.stop()
        correctionHint.visible = false
        root._correction = ({})
    }

    function _queueCorrection() {
        root._hideCorrection()
        if (root.correctionEligible && termCanvas.draft.trim()
                && termCanvas.draft !== root._tabSuppressedDraft)
            correctionTimer.restart()
    }

    function _dismissCorrection() {
        if (root._correction.original)
            App.dismissCommandCorrection(root._correction.original)
        root._hideCorrection()
    }

    function _acceptCorrection() {
        var current = root._correction
        if (!root.correctionEligible || !current.command || termCanvas.draft !== current.original) {
            root._hideCorrection()
            return
        }
        // 应用可能过期的提示前，先再查一次指令库和设置。
        var fresh = App.suggestCommandCorrection(termCanvas.draft)
        root._hideCorrection()
        if (fresh.command === current.command) {
            Terminal.setInputText(current.command)
            root.focusInput()
        }
    }

    onCorrectionEligibleChanged: root._queueCorrection()
    onWidthChanged: if (termCanvas && correctionTimer) root._queueCorrection()
    onHeightChanged: if (termCanvas && correctionTimer) root._queueCorrection()

    Timer {
        id: correctionTimer
        interval: 500
        onTriggered: {
            if (!root.correctionEligible || termCanvas.draft === root._tabSuppressedDraft)
                return
            var suggestion = App.suggestCommandCorrection(termCanvas.draft)
            if (suggestion && suggestion.command && suggestion.original === termCanvas.draft) {
                root._correction = suggestion
                correctionHint.command = suggestion.command
                correctionHint.visible = correctionHint.positionAt(termCanvas)
            }
        }
    }
    // 圆角对齐工作台卡片，画布跟着底板的左下 / 右下角走，而不是画成直角。
    readonly property real surfaceRadius: Theme.shapeMd

    signal findRequested()

    readonly property int terminalOverflowLines: termCanvas
                                               ? Math.max(0, termCanvas.contentHeightLines - termCanvas.viewportRows)
                                               : 0

    function focusInput() {
        if (termCanvas)
            termCanvas.focusTerminal()
    }

    function dismissInputSuggestion() {
        if (completePopup.opened) {
            root._closeComplete()
            return true
        }
        if (correctionHint.visible) {
            root._dismissCorrection()
            return true
        }
        return false
    }

    function _completeHits() {
        if (!App || App.completeQuickCommands === undefined || !termCanvas)
            return []
        var hits = App.completeQuickCommands(termCanvas.draft || "")
        if (!hits || hits.length === undefined)
            return []
        var out = []
        for (var i = 0; i < hits.length; i++)
            out.push(hits[i])
        return out
    }

    function _onCompleteRequested() {
        root._tabSuppressedDraft = termCanvas.draft
        root._hideCorrection()
        if (!termCanvas || (Terminal && Terminal.inputLocked))
            return
        var hits = root._completeHits()
        if (!hits.length)
            return
        if (hits.length === 1) {
            if (hits[0].parameterized)
                root._applyComplete(hits[0])
            else
                root._fillDraft(hits[0])
            return
        }
        completePopup.selectedIndex = 0
        completePopup.setItems(hits)
        completePopup.openAtCaret(termCanvas)
        if (completePopup.opened)
            termCanvas.completeSessionActive = true
        root.focusInput()
    }

    function _refreshComplete() {
        if (!completePopup.opened)
            return
        var draft = termCanvas ? String(termCanvas.draft || "") : ""
        if (!draft.trim()) {
            root._closeComplete()
            return
        }
        var hits = root._completeHits()
        if (!hits.length) {
            root._closeComplete()
            return
        }
        completePopup.setItems(hits)
        completePopup.reposition()
    }

    function _onCompleteCycle(direction) {
        if (!completePopup.opened)
            return
        completePopup.cycle(direction)
    }

    function _onCompleteAccept() {
        if (!completePopup.opened)
            return
        var item = completePopup.currentItem()
        if (item)
            root._applyComplete(item)
        else
            root._closeComplete()
    }

    function _closeComplete() {
        if (completePopup.opened || termCanvas.completeSessionActive)
            root._tabSuppressedDraft = termCanvas.draft
        if (termCanvas)
            termCanvas.completeSessionActive = false
        if (completePopup.opened || completePopup.visible)
            completePopup.closeNow()
    }

    function _fillDraft(item) {
        if (!item || !Terminal)
            return
        var cmd = String(item.command || "")
        Terminal.setInputText(cmd)
        root.focusInput()
    }

    function _applyComplete(item) {
        root._closeComplete()
        if (!item || !App)
            return
        var id = String(item.id || "")
        if (id) {
            App.runQuickCommand(id)
            root.focusInput()
            return
        }
        var cmd = String(item.command || "")
        if (!cmd || !Terminal)
            return
        Terminal.setInputText(cmd)
        Terminal.submitInput(cmd)
        root.focusInput()
    }

    function _pushDropValue(payload, value) {
        if (value === undefined || value === null)
            return
        var text = String(value)
        if (text.length)
            payload.push(text)
    }

    function _collectDropPayload(drop) {
        var payload = []
        var urls = drop.urls
        if (urls && urls.length) {
            for (var i = 0; i < urls.length; ++i)
                root._pushDropValue(payload, urls[i])
        }
        if (!payload.length && drop.hasText) {
            var raw = String(drop.text || "").replace(/\r\n/g, "\n")
            var lines = raw.split("\n")
            for (var j = 0; j < lines.length; ++j)
                root._pushDropValue(payload, String(lines[j] || "").trim())
        }
        if (!payload.length) {
            try {
                var uriList = String(drop.getDataAsString("text/uri-list") || "")
                var uriLines = uriList.replace(/\r\n/g, "\n").split("\n")
                for (var k = 0; k < uriLines.length; ++k) {
                    var line = String(uriLines[k] || "").trim()
                    if (line.length && line.charAt(0) !== "#")
                        root._pushDropValue(payload, line)
                }
            } catch (e) { }
        }
        return payload
    }

    Rectangle {
        id: chrome
        anchors.fill: parent
        // 先跟实时配色，再跟外壳槽色 token——不要再用旧的深蓝板块。
        color: (Terminal && Terminal.backgroundColor)
               ? Terminal.backgroundColor
               : Theme.terminalWell
        // 顶栏下方的接缝做成直角。四角都圆角会在第一行提示符上咬出底板色缺口。
        topLeftRadius: 0
        topRightRadius: 0
        bottomLeftRadius: root.surfaceRadius
        bottomRightRadius: root.surfaceRadius
        border.width: 0
        antialiasing: true

        TerminalPaintItem {
            id: termCanvas
            objectName: "terminalCanvas"
            anchors.fill: parent
            host: Terminal
            cornerRadius: root.surfaceRadius
            focus: true
            activeFocusOnTab: true
            correctionHintVisible: correctionHint.visible
            onCorrectionDismissRequested: root._dismissCorrection()
            onCompleteRequested: root._onCompleteRequested()
            onCompleteCycleRequested: function (direction) {
                root._onCompleteCycle(direction)
            }
            onCompleteAcceptRequested: root._onCompleteAccept()
            onCompleteDismissRequested: root._closeComplete()
            onDraftChanged: {
                root._queueCorrection()
                if (completePopup.opened)
                    root._refreshComplete()
            }
            onFirstLineChanged: {
                if (correctionTimer.running)
                    root._queueCorrection()
                else
                    root._hideCorrection()
                if (completePopup.opened)
                    root._closeComplete()
            }
        }

        // 自绘终端不会白送一条 Flickable 滚动条。
        // 这条浮层保持窄、可拖，点轨道时不要抢走终端焦点。
        Rectangle {
            id: scrollTrack
            visible: root.terminalOverflowLines > 0
            anchors.right: parent.right
            anchors.rightMargin: 4
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: 6
            anchors.bottomMargin: 6
            width: 7
            radius: 3.5
            color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(0, 0, 0, 0.08)
            z: 3

            MouseArea {
                anchors.fill: parent
                onClicked: function(mouse) {
                    if (!termCanvas)
                        return
                    var travel = Math.max(1, scrollTrack.height - scrollThumb.height)
                    var nextY = Math.max(0, Math.min(travel, mouse.y - scrollThumb.height / 2))
                    termCanvas.firstLine = Math.round(nextY / travel * root.terminalOverflowLines)
                    termCanvas.forceActiveFocus()
                }
            }

            Rectangle {
                id: scrollThumb
                property real scrollRatio: termCanvas && root.terminalOverflowLines > 0
                                           ? termCanvas.firstLine / root.terminalOverflowLines
                                           : 1
                width: parent.width
                height: termCanvas
                        ? Math.max(28, parent.height * termCanvas.viewportRows
                                   / Math.max(1, termCanvas.contentHeightLines))
                        : 28
                y: (parent.height - height) * Math.max(0, Math.min(1, scrollRatio))
                radius: width / 2
                color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.42) : Qt.rgba(0, 0, 0, 0.28)

                MouseArea {
                    anchors.fill: parent
                    property real pressTrackY: 0
                    property real pressThumbY: 0
                    cursorShape: Qt.SizeVerCursor
                    onPressed: function(mouse) {
                        pressTrackY = mapToItem(scrollTrack, mouse.x, mouse.y).y
                        pressThumbY = scrollThumb.y
                    }
                    onPositionChanged: function(mouse) {
                        if (!pressed || !termCanvas)
                            return
                        var travel = Math.max(1, scrollTrack.height - scrollThumb.height)
                        var trackY = mapToItem(scrollTrack, mouse.x, mouse.y).y
                        var nextY = Math.max(0, Math.min(travel, pressThumbY + trackY - pressTrackY))
                        termCanvas.firstLine = Math.round(nextY / travel * root.terminalOverflowLines)
                    }
                    onReleased: if (termCanvas) termCanvas.forceActiveFocus()
                }
            }
        }
    }

    DropArea {
        id: dropCatcher
        anchors.fill: parent
        z: 2
        onEntered: function (drag) {
            // 资源管理器经常要到真正放下时才填 hasUrls。
            drag.accepted = !(Terminal && Terminal.inputLocked)
        }
        onDropped: function (drop) {
            if (!Terminal || Terminal.inputLocked)
                return
            var payload = root._collectDropPayload(drop)
            if (payload.length)
                termCanvas.insertDroppedPaths(payload)
            drop.acceptProposedAction()
            root.focusInput()
        }
    }

    CommandCompletePopup {
        id: completePopup
        onAccepted: function (item) { root._applyComplete(item) }
        onClosed: {
            root._tabSuppressedDraft = termCanvas.draft
            if (termCanvas)
                termCanvas.completeSessionActive = false
            root.focusInput()
        }
    }

    CommandCorrectionHint {
        id: correctionHint
        onAccepted: root._acceptCorrection()
        onDismissed: root._dismissCorrection()
    }

    Connections {
        target: App
        function onCommandCorrectionLibraryChanged() { root._hideCorrection() }
    }

    Connections {
        target: Terminal
        function onFocusRequested() { root.focusInput() }
        function onInputLockedChanged() {
            if (Terminal && Terminal.inputLocked)
                root._closeComplete()
            // 提交后保持焦点，python 和其他锁定的交互会话里进程光标才继续可见。
            root.focusInput()
        }
        function onPromptTextChanged() {
            if (Terminal && !Terminal.inputLocked)
                root.focusInput()
        }
    }

    Component.onCompleted: {
        Qt.callLater(function () {
            if (root.active)
                root.focusInput()
        })
    }

    onActiveChanged: {
        if (root.active)
            root.focusInput()
    }
}
