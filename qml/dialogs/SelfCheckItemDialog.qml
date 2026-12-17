import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 新建 / 编辑自检项。
 *
 * 数据模型与旧编辑器一致（身份 · 运行 · 提取器 · 规则）。
 * 布局：身份条 · 左侧（步骤 + 紧凑命令）· 右侧（规则）。
 * 命令为多行：每个非空行按顺序发送；规则
 * 只判定最后一行。额外步骤仍可用于额外检查。
 * 规则行保持单行。每行都用同一套六列
 *（来源 · 提取 · 字段 · 运算符 · 期望值 · 删除），多条条件对齐；用不到的格仍占位。标签放在
 * 该来源当前可见的字段上。
 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1080

    property bool open: false
    property string token: ""
    property bool isEdit: false
    property string editId: ""

    property string fName: ""
    property string fDescription: ""
    property string fCommand: ""
    property int selectedStepIndex: 0
    property bool loadingStep: false
    property bool fEnabled: true
    property int fExecCount: 1
    property int fMaxAttempts: 1
    property int fRetryIntervalMs: 0
    property int fTimeoutMs: 10000
    property int fStepIntervalSec: 0
    readonly property int maxStepIntervalSec: 86400
    property int stepDragIndex: -1
    property int stepDropIndex: -1
    property string stepDropPlacement: "before"
    property real stepDragX: 0
    property real stepDragY: 0
    property real stepDragHotspotX: 0
    property real stepDragHotspotY: 0
    property real stepDragWidth: 0
    property string stepDragLabel: ""
    readonly property bool stepDragging: stepDragIndex >= 0

    property int extractorModeIndex: 0  // 0 direct 1 split 2 regex
    property string fSplitDelim: ","
    property string fPattern: ""

    property int selectedRuleIndex: -1
    property string errorMessage: ""

    ListModel {
        id: stepRows
    }

    ListModel {
        id: ruleRows
    }
    readonly property var extractorModes: [
        { id: "direct", label: qsTr("完整回包") },
        { id: "split", label: qsTr("分隔取值") },
        { id: "regex", label: qsTr("正则取值") }
    ]
    readonly property var ruleSources: [
        { id: "output", label: qsTr("原始回包") },
        { id: "split_field", label: qsTr("分隔字段") },
        { id: "regex_group", label: qsTr("正则提取") },
        { id: "value", label: qsTr("旧提取结果") }
    ]
    readonly property var ruleOps: [
        { id: "contains", label: qsTr("包含") },
        { id: "not_contains", label: qsTr("不包含") },
        { id: "=", label: qsTr("等于") },
        { id: "!=", label: qsTr("不等于") },
        { id: "lines_equal", label: qsTr("整包判断") },
        { id: ">", label: qsTr("大于") },
        { id: ">=", label: qsTr("大于等于") },
        { id: "<", label: qsTr("小于") },
        { id: "<=", label: qsTr("小于等于") },
        { id: "between", label: qsTr("区间") },
        { id: "regex_match", label: qsTr("正则匹配") },
        { id: "is_empty", label: qsTr("为空") },
        { id: "not_empty", label: qsTr("非空") }
    ]
    readonly property int stepChipHeight: 34
    readonly property int stepChipMinWidth: 132
    readonly property int stepChipMaxWidth: 200
    readonly property int ruleColSource: 112
    readonly property int ruleColExtract: 140
    readonly property int ruleColDelim: 88
    readonly property int ruleColField: 72
    readonly property int ruleColOp: 96
    readonly property int ruleColExpected: 128
    readonly property int ruleColTrash: 28
    readonly property int ruleColGap: Theme.space2

    signal accepted(string token, string dataJson)
    signal rejected(string token)

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function indexOfId(list, id, fallback) {
        var s = "" + (id || "")
        for (var i = 0; i < list.length; i++) {
            if (list[i].id === s)
                return i
        }
        return fallback || 0
    }

    function labelsOf(list) {
        var out = []
        for (var i = 0; i < list.length; i++)
            out.push(list[i].label)
        return out
    }

    function modeId() {
        if (extractorModeIndex >= 0 && extractorModeIndex < extractorModes.length)
            return extractorModes[extractorModeIndex].id
        return "direct"
    }

    function resolveExtractorMode(extractor) {
        var ex = extractor || {}
        var explicit = "" + (ex.mode || "")
        if (explicit === "direct" || explicit === "split" || explicit === "regex")
            return explicit
        if (("" + (ex.pattern || "")).trim().length)
            return "regex"
        if (("" + (ex.split_delimiter || "")).trim().length
                || ("" + (ex.field_key || "")).trim().length)
            return "split"
        return "direct"
    }

    function safeInt(text, fallback, minV, maxV) {
        var raw = text === undefined || text === null ? "" : ("" + text)
        var n = parseInt(raw.trim(), 10)
        if (isNaN(n))
            n = fallback
        if (minV !== undefined)
            n = Math.max(minV, n)
        if (maxV !== undefined)
            n = Math.min(maxV, n)
        return n
    }

    function safeFloat(text) {
        var s = ("" + (text || "")).trim()
        if (!s.length)
            return null
        var n = Number(s)
        return isNaN(n) ? null : n
    }

    function hasStepReference(text) {
        return /\$\{[^}]+\}/.test("" + (text || ""))
    }

    function expectedLooksNumeric(text) {
        return hasStepReference(text) || safeFloat(text) !== null
    }

    function decodeSplitDelimiter(value) {
        return ("" + (value || ""))
            .replace(/\\n/g, "\n")
            .replace(/\\r/g, "\r")
            .replace(/\\t/g, "\t")
    }

    function ruleIsLineListOp(op) {
        return op === "lines_equal" || op === "lines_equal_ordered"
    }

    function newRuleId() {
        return "rule_" + Date.now().toString(16)
                + "_" + Math.random().toString(16).slice(2, 8)
    }

    function newStepId() {
        return "step_" + Date.now().toString(16)
                + "_" + Math.random().toString(16).slice(2, 8)
    }

    function stringifyValue(value, fallback) {
        try {
            return JSON.stringify(value === undefined || value === null ? fallback : value)
        } catch (e) {
            return JSON.stringify(fallback)
        }
    }

    function parseValue(text, fallback) {
        try {
            if (text === undefined || text === null || ("" + text).length === 0)
                return fallback
            return JSON.parse("" + text)
        } catch (e) {
            return fallback
        }
    }

    function normalizeRule(rule) {
        var r = rule || {}
        var source = "" + (r.source || "output")
        if (source === "output_field")
            source = "split_field"
        if (indexOfId(ruleSources, source, -1) < 0)
            source = "value"
        var op = "" + (r.operator || "contains")
        if (op === "lines_equal_ordered")
            op = "lines_equal"
        if (indexOfId(ruleOps, op, -1) < 0)
            op = "contains"
        return {
            "id": ("" + (r.id || "")).trim() || newRuleId(),
            "label": ("" + (r.label || "")).trim(),
            "source": source,
            "field_key": ("" + (r.field_key || "")).trim(),
            "split_delimiter": ("" + (r.split_delimiter || "")).trim(),
            "pattern": ("" + (r.pattern || "")).trim(),
            "operator": op,
            "expected": ("" + (r.expected || "")).trim(),
            "expected2": ("" + (r.expected2 || "")).trim()
        }
    }

    function cloneRules(list) {
        var out = []
        if (!list || !list.length)
            return out
        for (var i = 0; i < list.length; i++)
            out.push(normalizeRule(list[i]))
        return out
    }

    function replaceRules(list) {
        var normalized = cloneRules(list)
        ruleRows.clear()
        for (var i = 0; i < normalized.length; i++)
            ruleRows.append(normalized[i])
        selectedRuleIndex = ruleRows.count ? 0 : -1
    }

    function currentExtractorPayload() {
        return {
            "mode": modeId(),
            "split_delimiter": (splitDelimField.text || "").trim(),
            "split_index": 0,
            "field_key": "",
            "pattern": (patternField.text || "").trim(),
            "group": 0
        }
    }

    function currentRulesPayload() {
        var out = []
        for (var i = 0; i < ruleRows.count; i++)
            out.push(normalizeRule(ruleRows.get(i)))
        return out
    }

    function stepCommandLines(command) {
        var raw = ("" + (command || "")).replace(/\r\n/g, "\n").replace(/\r/g, "\n")
        var parts = raw.split("\n")
        var out = []
        for (var i = 0; i < parts.length; i++) {
            var line = parts[i].trim()
            if (line.length)
                out.push(line)
        }
        return out
    }

    function stepCommandSummary(command) {
        var lines = stepCommandLines(command)
        if (!lines.length)
            return qsTr("空命令")
        var s = lines[lines.length - 1]
        var prefixes = [
            "adb shell ",
            "adb "
        ]
        var lower = s.toLowerCase()
        for (var i = 0; i < prefixes.length; i++) {
            if (lower.indexOf(prefixes[i].toLowerCase()) === 0) {
                s = s.slice(prefixes[i].length).trim()
                break
            }
        }
        if (s.length > 36)
            s = s.slice(0, 35) + "…"
        if (lines.length > 1)
            return qsTr("%1条 · %2").arg(lines.length).arg(s)
        return s
    }

    function stepOwnIntervalSec(step) {
        var s = step || {}
        if (s.step_interval_sec !== undefined)
            return safeInt(s.step_interval_sec, 0, 0, root.maxStepIntervalSec)
        if (s.interval_sec !== undefined)
            return safeInt(s.interval_sec, 0, 0, root.maxStepIntervalSec)
        if (s.stepIntervalSec !== undefined)
            return safeInt(s.stepIntervalSec, 0, 0, root.maxStepIntervalSec)
        if (s.step_interval_ms !== undefined) {
            var ms = safeInt(s.step_interval_ms, 0, 0)
            if (ms <= 0)
                return 0
            return Math.min(root.maxStepIntervalSec, Math.floor(ms / 1000))
        }
        return 0
    }

    function stepOwnTimeoutMs(step, fallbackMs) {
        var s = step || {}
        var fallback = safeInt(fallbackMs, 10000, 1000, 600000)
        if (s.timeout_ms !== undefined)
            return safeInt(s.timeout_ms, fallback, 1000, 600000)
        if (s.timeoutMs !== undefined)
            return safeInt(s.timeoutMs, fallback, 1000, 600000)
        if (s.retry && s.retry.timeout_ms !== undefined)
            return safeInt(s.retry.timeout_ms, fallback, 1000, 600000)
        return fallback
    }

    function normalizeStep(step, index, fallbackTimeoutMs) {
        var s = step || {}
        var intervalSec = stepOwnIntervalSec(s)
        var timeoutMs = stepOwnTimeoutMs(s, fallbackTimeoutMs)
        var ex = s.extractorJson !== undefined
                ? parseValue(s.extractorJson, s.extractor || {})
                : (s.extractor || {})
        var rules = cloneRules(
                    s.rulesJson !== undefined
                    ? parseValue(s.rulesJson, s.rules || [])
                    : (s.rules || []))
        if (!rules.length)
            rules = [suggestedRule()]
        return {
            "id": ("" + (s.id || "")).trim() || newStepId(),
            "name": ("" + (s.name || "")).trim() || qsTr("步骤 %1").arg(index + 1),
            "command": ("" + (s.command || "")).replace(/\r\n/g, "\n").trim(),
            "stepIntervalSec": intervalSec,
            "timeoutMs": timeoutMs,
            "extractorJson": stringifyValue({
                "mode": resolveExtractorMode(ex),
                "split_delimiter": ex.split_delimiter !== undefined ? ("" + ex.split_delimiter) : ",",
                "split_index": safeInt(ex.split_index, 0, 0, 99),
                "field_key": ex.field_key !== undefined ? ("" + ex.field_key) : "",
                "pattern": ex.pattern || "",
                "group": safeInt(ex.group, 0, 0, 99)
            }, {"mode": "direct"}),
            "rulesJson": stringifyValue(rules, [])
        }
    }

    function persistCurrentStep() {
        if (selectedStepIndex < 0 || selectedStepIndex >= stepRows.count)
            return
        stepRows.setProperty(selectedStepIndex, "command", (cmdField.text || "").replace(/\r\n/g, "\n"))
        stepRows.setProperty(selectedStepIndex, "stepIntervalSec", safeInt(stepIntervalField.text, 0, 0, root.maxStepIntervalSec))
        stepRows.setProperty(selectedStepIndex, "timeoutMs", safeInt(timeoutField.text, 10000, 1000, 600000))
        stepRows.setProperty(selectedStepIndex, "extractorJson", stringifyValue(currentExtractorPayload(), {"mode": "direct"}))
        stepRows.setProperty(selectedStepIndex, "rulesJson", stringifyValue(currentRulesPayload(), []))
    }

    function writeCurrentStepNumber(role, value, fallback, minV, maxV) {
        if (loadingStep)
            return
        if (selectedStepIndex < 0 || selectedStepIndex >= stepRows.count)
            return
        stepRows.setProperty(selectedStepIndex, role, safeInt(value, fallback, minV, maxV))
    }

    function loadStep(index) {
        if (index < 0 || index >= stepRows.count)
            return
        var step = stepRows.get(index)
        var ex = parseValue(step.extractorJson, {"mode": "direct"})
        loadingStep = true
        selectedStepIndex = index
        fCommand = step.command || ""
        extractorModeIndex = indexOfId(extractorModes, resolveExtractorMode(ex), 0)
        fSplitDelim = ex.split_delimiter !== undefined ? ("" + ex.split_delimiter) : ","
        fPattern = ex.pattern || ""
        cmdField.text = fCommand
        splitDelimField.text = fSplitDelim
        patternField.text = fPattern
        stepIntervalField.text = "" + stepOwnIntervalSec(step)
        timeoutField.text = "" + stepOwnTimeoutMs(step, 10000)
        replaceRules(parseValue(step.rulesJson, []))
        loadingStep = false
        if (stepList)
            stepList.positionViewAtIndex(index, ListView.Contain)
        if (rulesFlick)
            rulesFlick.contentY = 0
    }

    function selectStep(index) {
        if (index === selectedStepIndex)
            return
        persistCurrentStep()
        loadStep(index)
    }

    function replaceSteps(list, legacyCommand, legacyExtractor, legacyRules, fallbackTimeoutMs) {
        var copiedTimeout = safeInt(fallbackTimeoutMs, 10000, 1000, 600000)
        stepRows.clear()
        var source = list && list.length ? list : [{
            "name": qsTr("步骤 1"),
            "command": legacyCommand || "",
            "extractor": legacyExtractor || {"mode": "direct"},
            "rules": legacyRules || [],
            "step_interval_sec": 0,
            "timeout_ms": copiedTimeout
        }]
        for (var i = 0; i < source.length; i++)
            stepRows.append(normalizeStep(source[i], i, copiedTimeout))
        selectedStepIndex = 0
        loadStep(0)
    }

    function addStep() {
        persistCurrentStep()
        stepRows.append(normalizeStep({
            "name": qsTr("步骤 %1").arg(stepRows.count + 1),
            "command": "",
            "extractor": {"mode": "direct"},
            "rules": [{"source": "output", "operator": "contains", "expected": ""}],
            "step_interval_sec": 0,
            "timeout_ms": 10000
        }, stepRows.count, 10000))
        loadStep(stepRows.count - 1)
        Qt.callLater(function () {
            if (stepList)
                stepList.positionViewAtIndex(stepRows.count - 1, ListView.Contain)
            if (cmdField)
                cmdField.forceActiveFocus()
        })
    }

    function removeSelectedStep() {
        if (stepRows.count <= 1 || selectedStepIndex < 0 || selectedStepIndex >= stepRows.count)
            return
        var nextIndex = Math.max(0, Math.min(selectedStepIndex, stepRows.count - 2))
        stepRows.remove(selectedStepIndex)
        loadStep(nextIndex)
    }

    function moveSelectedStep(delta) {
        if (selectedStepIndex < 0 || selectedStepIndex >= stepRows.count)
            return
        var target = selectedStepIndex + delta
        if (target < 0 || target >= stepRows.count)
            return
        persistCurrentStep()
        stepRows.move(selectedStepIndex, target, 1)
        loadStep(target)
    }

    function stepChipItems() {
        var out = []
        if (!stepList)
            return out
        for (var i = 0; i < stepRows.count; i++) {
            var c = stepList.itemAtIndex(i)
            if (!c || c.width <= 0 || c.height <= 0)
                continue
            out.push(c)
        }
        return out
    }

    function beginStepDrag(index, listX, listY, hotspotX, hotspotY, chipW) {
        if (index < 0 || index >= stepRows.count || stepRows.count <= 1)
            return
        persistCurrentStep()
        if (stepList)
            stepList.cancelFlick()
        var step = stepRows.get(index) || {}
        stepDragIndex = index
        stepDropIndex = -1
        stepDropPlacement = "before"
        stepDragX = listX
        stepDragY = listY
        stepDragHotspotX = hotspotX
        stepDragHotspotY = hotspotY
        stepDragWidth = chipW > 0 ? chipW : (stepList ? stepList.width : stepChipMinWidth)
        stepDragLabel = qsTr("%1. %2").arg(index + 1).arg(stepCommandSummary(step.command))
    }

    function applyStepDrop(index, placement) {
        if (index === stepDragIndex) {
            stepDropIndex = -1
            return
        }
        stepDropIndex = index
        stepDropPlacement = placement
    }

    function updateStepDragAt(listX, listY) {
        if (stepDragIndex < 0 || !stepList)
            return
        stepDragX = listX
        stepDragY = listY
        if (stepRows.count <= 0) {
            stepDropIndex = -1
            return
        }
        var contentY = listY + stepList.contentY
        var idx = stepList.indexAt(Math.max(1, stepList.width * 0.5), contentY)
        if (idx < 0)
            idx = stepList.indexAt(Math.max(1, stepList.width * 0.5), contentY - 2)
        if (idx < 0) {
            if (contentY <= 0)
                applyStepDrop(0, "before")
            else
                applyStepDrop(stepRows.count - 1, "after")
            return
        }
        var item = stepList.itemAtIndex(idx)
        if (!item) {
            applyStepDrop(idx, "before")
            return
        }
        var localY = contentY - item.y
        applyStepDrop(idx, (localY < item.height * 0.5) ? "before" : "after")
    }

    function stepDropDestination(from, target, placement) {
        var dest = placement === "after" ? target + 1 : target
        if (from < dest)
            dest -= 1
        return dest
    }

    function commitStepDrag() {
        var from = stepDragIndex
        var target = stepDropIndex
        var placement = stepDropPlacement
        cancelStepDrag()
        if (from < 0 || from >= stepRows.count)
            return
        if (target < 0 || target >= stepRows.count)
            return
        var dest = stepDropDestination(from, target, placement)
        if (dest === from || dest < 0 || dest >= stepRows.count)
            return
        persistCurrentStep()
        stepRows.move(from, dest, 1)
        loadStep(dest)
    }

    function cancelStepDrag() {
        stepDragIndex = -1
        stepDropIndex = -1
        stepDropPlacement = "before"
        stepDragLabel = ""
    }

    function updateRuleField(index, field, value) {
        if (index < 0 || index >= ruleRows.count)
            return
        var current = ruleRows.get(index)
        if (current[field] === value)
            return
        ruleRows.setProperty(index, field, value)
    }

    function ruleUsesField(source) {
        return source === "split_field" || source === "regex_group"
    }

    function ruleUsesExpected(op) {
        return op !== "is_empty" && op !== "not_empty"
    }

    function ruleUsesSecondExpected(op) {
        return op === "between"
    }

    function canReferencePreviousSteps() {
        return selectedStepIndex > 0 && stepRows.count > 1
    }

    function stepReferenceItems() {
        var out = []
        if (!canReferencePreviousSteps())
            return out

        for (var i = 0; i < selectedStepIndex; i++) {
            out.push({
                "label": qsTr("步骤 %1 · 提取结果").arg(i + 1),
                "value": "${步骤" + (i + 1) + ".提取结果}",
                "icon": "braces"
            })
            out.push({
                "label": qsTr("步骤 %1 · 原始回包").arg(i + 1),
                "value": "${步骤" + (i + 1) + ".原始回包}",
                "icon": "terminal"
            })
            var step = stepRows.get(i) || {}
            var rules = parseValue(step.rulesJson, [])
            for (var j = 0; j < rules.length; j++) {
                out.push({
                    "label": qsTr("步骤 %1 · 条件 %2 实际值").arg(i + 1).arg(j + 1),
                    "value": "${步骤" + (i + 1) + ".条件" + (j + 1) + "}",
                    "icon": "braces"
                })
            }
        }
        return out
    }

    function openStepReferenceMenu(anchor, ruleIndex, field) {
        var items = stepReferenceItems()
        if (!items.length)
            return
        selectedRuleIndex = Math.max(-1, Math.min(ruleIndex, ruleRows.count - 1))
        stepReferenceMenu.ruleIndex = ruleIndex
        stepReferenceMenu.targetField = field
        stepReferenceMenu.items = items
        stepReferenceMenu.openUnder(anchor, anchor.width - stepReferenceMenu.menuWidth, anchor.height + 4)
    }

    function applyStepReference(value) {
        if (stepReferenceMenu.ruleIndex < 0 || stepReferenceMenu.ruleIndex >= ruleRows.count)
            return
        updateRuleField(stepReferenceMenu.ruleIndex, stepReferenceMenu.targetField, value)
    }

    function defaultSourceForMode() {
        return "output"
    }

    function nextNumericFieldKey(sourceName) {
        var nextValue = 1
        for (var i = 0; i < ruleRows.count; i++) {
            var r = ruleRows.get(i) || {}
            if (r.source !== sourceName)
                continue
            var n = parseInt(("" + (r.field_key || "")).trim(), 10)
            if (!isNaN(n) && n >= nextValue)
                nextValue = n + 1
        }
        return "" + nextValue
    }

    function suggestedRule() {
        var source = defaultSourceForMode()
        return normalizeRule({
            "source": source,
            "field_key": ruleUsesField(source) ? nextNumericFieldKey(source) : "",
            "split_delimiter": source === "split_field" ? "," : "",
            "pattern": "",
            "operator": source === "output" ? "contains" : "=",
            "expected": "",
            "expected2": "",
            "label": ""
        })
    }

    function addRule() {
        ruleRows.append(suggestedRule())
        selectedRuleIndex = ruleRows.count - 1
    }

    function addMultipleRules() {
        var count = safeInt(bulkCountField.text, 3, 2, 12)
        var source = defaultSourceForMode()
        var usesField = ruleUsesField(source)
        var start = usesField ? parseInt(nextNumericFieldKey(source), 10) : 0
        for (var i = 0; i < count; i++) {
            ruleRows.append(normalizeRule({
                "source": source,
                "field_key": usesField ? ("" + (start + i)) : "",
                "split_delimiter": source === "split_field" ? "," : "",
                "pattern": "",
                "operator": source === "output" ? "contains" : "=",
                "expected": "",
                "expected2": "",
                "label": ""
            }))
        }
        selectedRuleIndex = ruleRows.count - 1
    }

    function removeRuleAt(index) {
        if (index < 0 || index >= ruleRows.count)
            return
        ruleRows.remove(index)
        selectedRuleIndex = ruleRows.count ? Math.min(index, ruleRows.count - 1) : -1
    }

    function removeSelectedRule() {
        removeRuleAt(selectedRuleIndex >= 0 ? selectedRuleIndex : ruleRows.count - 1)
    }

    function selectRule(index) {
        selectedRuleIndex = Math.max(-1, Math.min(index, ruleRows.count - 1))
    }

    function closeChildCombos(item) {
        if (!item)
            return
        if (item.popupOpen && item.closePopup)
            item.closePopup()
        var kids = item.children || []
        for (var i = 0; i < kids.length; i++)
            closeChildCombos(kids[i])
    }

    function closeTransientPopups() {
        closeChildCombos(root)
        if (stepReferenceMenu && stepReferenceMenu.closeNow)
            stepReferenceMenu.closeNow()
    }

    function scrollFlickByWheel(flick, event) {
        if (!flick)
            return
        var dy = 0
        if (event.pixelDelta && event.pixelDelta.y !== 0)
            dy = -event.pixelDelta.y
        else if (event.angleDelta && event.angleDelta.y !== 0)
            dy = -(event.angleDelta.y / 120.0) * 48
        var maxY = Math.max(0, flick.contentHeight - flick.height)
        flick.contentY = Math.max(0, Math.min(maxY, flick.contentY + dy))
        event.accepted = true
    }

    function clearErrors() {
        errorMessage = ""
        nameField.error = false
        cmdField.error = false
        splitDelimField.error = false
        patternField.error = false
    }

    function reportError(message, field) {
        errorMessage = message
        if (field)
            field.error = true
        if (field && field.forceActiveFocus)
            field.forceActiveFocus()
    }

    function openWith(opts) {
        opts = opts || {}
        token = opts.token || ""
        isEdit = !!opts.isEdit
        editId = opts.id || ""
        fName = opts.name || ""
        fDescription = opts.description || ""
        fCommand = opts.command || ""
        fEnabled = opts.enabled !== undefined ? !!opts.enabled : true
        fExecCount = safeInt(opts.execution_count || 1, 1, 1, 20)
        var retry = opts.retry || {}
        fMaxAttempts = safeInt(retry.max_attempts || 1, 1, 1, 20)
        fRetryIntervalMs = safeInt(retry.interval_ms || 0, 0, 0, 60000)
        fTimeoutMs = safeInt(retry.timeout_ms || 10000, 10000, 1000, 600000)
        fStepIntervalSec = 0

        var ex = opts.extractor || {}
        extractorModeIndex = indexOfId(extractorModes, resolveExtractorMode(ex), 0)
        fSplitDelim = ex.split_delimiter !== undefined ? ("" + ex.split_delimiter) : ","
        fPattern = ex.pattern || ""

        nameField.text = fName
        descField.text = fDescription
        enabledCheck.checked = fEnabled
        execField.text = "" + fExecCount
        attemptsField.text = "" + fMaxAttempts
        intervalField.text = "" + fRetryIntervalMs
        bulkCountField.text = "3"
        replaceSteps(opts.steps || [], fCommand, ex, opts.rules || [], fTimeoutMs)
        clearErrors()
        if (rulesFlick)
            rulesFlick.contentY = 0
        open = true
        Qt.callLater(function () {
            if (root.isEdit && cmdField)
                cmdField.forceActiveFocus()
            else if (nameField)
                nameField.forceActiveFocus()
        })
    }

    function buildNormalizedRules() {
        var out = []
        var usesSplit = false
        var usesRegex = false

        for (var i = 0; i < ruleRows.count; i++) {
            var r = normalizeRule(ruleRows.get(i))
            if (r.source === "split_field") {
                usesSplit = true
                if (!r.field_key.length) {
                    selectRule(i)
                    return { error: qsTr("第 %1 条条件需要填写分隔字段或位置。").arg(i + 1) }
                }
                var ruleDelim = (r.split_delimiter || "").trim()
                if (!decodeSplitDelimiter(ruleDelim).length) {
                    selectRule(i)
                    return { error: qsTr("第 %1 条条件需要填写有效分隔符。").arg(i + 1) }
                }
            }
            if (r.source === "regex_group") {
                usesRegex = true
                var rulePattern = (r.pattern || "").trim()
                if (!rulePattern.length) {
                    selectRule(i)
                    return { error: qsTr("第 %1 条条件需要填写正则表达式。").arg(i + 1) }
                }
                try {
                    new RegExp(rulePattern, "m")
                } catch (e) {
                    selectRule(i)
                    return { error: qsTr("第 %1 条条件里的提取正则不合法：%2").arg(i + 1).arg(e) }
                }
                if (!r.field_key.length) {
                    selectRule(i)
                    return { error: qsTr("第 %1 条条件需要填写正则提取分组编号或名称。").arg(i + 1) }
                }
            }

            if (r.operator === "between") {
                if (!r.expected.length || !r.expected2.length) {
                    selectRule(i)
                    return { error: qsTr("第 %1 条区间条件需要填写下限和上限。").arg(i + 1) }
                }
            } else if (ruleUsesExpected(r.operator) && !r.expected.length) {
                // 与旧行为一致：值为空的规则视为未完成的行。
                continue
            }

            if ([">", ">=", "<", "<=", "between"].indexOf(r.operator) >= 0) {
                if (!expectedLooksNumeric(r.expected)
                        || (r.operator === "between" && !expectedLooksNumeric(r.expected2))) {
                    selectRule(i)
                    return { error: qsTr("第 %1 条数值比较条件里有无效数字。").arg(i + 1) }
                }
            }

            if (r.operator === "regex_match" && r.expected.length) {
                try {
                    new RegExp(r.expected, "m")
                } catch (e) {
                    selectRule(i)
                    return { error: qsTr("第 %1 条规则里的正则表达式不合法：%2").arg(i + 1).arg(e) }
                }
            }

            if (!ruleUsesExpected(r.operator)) {
                r.expected = ""
                r.expected2 = ""
            } else if (!ruleUsesSecondExpected(r.operator)) {
                r.expected2 = ""
            }
            out.push(r)
        }

        return { rules: out, usesSplit: usesSplit, usesRegex: usesRegex }
    }

    function validateRulesPayload(sourceRules) {
        var out = []
        var usesSplit = false
        var usesRegex = false
        var rules = sourceRules || []
        for (var i = 0; i < rules.length; i++) {
            var r = normalizeRule(rules[i])
            if (r.source === "split_field") {
                usesSplit = true
                if (!r.field_key.length)
                    return { error: qsTr("第 %1 条条件需要填写分隔字段或位置。").arg(i + 1), ruleIndex: i }
                var ruleDelim = (r.split_delimiter || "").trim()
                if (!decodeSplitDelimiter(ruleDelim).length)
                    return { error: qsTr("第 %1 条条件需要填写有效分隔符。").arg(i + 1), ruleIndex: i }
            }
            if (r.source === "regex_group") {
                usesRegex = true
                var rulePattern = (r.pattern || "").trim()
                if (!rulePattern.length)
                    return { error: qsTr("第 %1 条条件需要填写正则表达式。").arg(i + 1), ruleIndex: i }
                try {
                    new RegExp(rulePattern, "m")
                } catch (e) {
                    return { error: qsTr("第 %1 条条件里的提取正则不合法：%2").arg(i + 1).arg(e), ruleIndex: i }
                }
                if (!r.field_key.length)
                    return { error: qsTr("第 %1 条条件需要填写正则提取分组编号或名称。").arg(i + 1), ruleIndex: i }
            }
            if (r.operator === "between") {
                if (!r.expected.length || !r.expected2.length)
                    return { error: qsTr("第 %1 条区间条件需要填写下限和上限。").arg(i + 1), ruleIndex: i }
            } else if (ruleUsesExpected(r.operator) && !r.expected.length) {
                continue
            }
            if ([">", ">=", "<", "<=", "between"].indexOf(r.operator) >= 0) {
                if (!expectedLooksNumeric(r.expected)
                        || (r.operator === "between" && !expectedLooksNumeric(r.expected2)))
                    return { error: qsTr("第 %1 条数值比较条件里有无效数字。").arg(i + 1), ruleIndex: i }
            }
            if (r.operator === "regex_match" && r.expected.length) {
                try {
                    new RegExp(r.expected, "m")
                } catch (e) {
                    return { error: qsTr("第 %1 条规则里的正则表达式不合法：%2").arg(i + 1).arg(e), ruleIndex: i }
                }
            }
            if (!ruleUsesExpected(r.operator)) {
                r.expected = ""
                r.expected2 = ""
            } else if (!ruleUsesSecondExpected(r.operator)) {
                r.expected2 = ""
            }
            out.push(r)
        }
        return { rules: out, usesSplit: usesSplit, usesRegex: usesRegex }
    }

    function buildStepPayloads() {
        persistCurrentStep()
        var steps = []
        for (var i = 0; i < stepRows.count; i++) {
            var rawStep = normalizeStep(stepRows.get(i), i)
            var command = (rawStep.command || "").replace(/\r\n/g, "\n").trim()
            if (!command.length)
                return { error: qsTr("第 %1 步命令不能为空。").arg(i + 1), stepIndex: i, field: cmdField }

            var ex = parseValue(rawStep.extractorJson, {"mode": "direct"})
            var mode = resolveExtractorMode(ex)
            var splitDelim = ex.split_delimiter !== undefined ? ("" + ex.split_delimiter).trim() : ","
            var pattern = ex.pattern !== undefined ? ("" + ex.pattern).trim() : ""

            var built = validateRulesPayload(parseValue(rawStep.rulesJson, []))
            if (built.error)
                return { error: qsTr("第 %1 步：%2").arg(i + 1).arg(built.error), stepIndex: i, ruleIndex: built.ruleIndex }

            steps.push({
                "id": rawStep.id || "",
                "name": rawStep.name || qsTr("步骤 %1").arg(i + 1),
                "command": command,
                "step_interval_sec": safeInt(rawStep.stepIntervalSec, 0, 0, root.maxStepIntervalSec),
                "timeout_ms": safeInt(rawStep.timeoutMs, 10000, 1000, 600000),
                "extractor": {
                    "mode": mode,
                    "split_delimiter": splitDelim,
                    "split_index": 0,
                    "field_key": "",
                    "pattern": pattern,
                    "group": 0
                },
                "rules": built.rules
            })
        }
        return { steps: steps }
    }

    function doSave() {
        clearErrors()
        fName = (nameField.text || "").trim()
        fDescription = (descField.text || "").trim()
        if (!fName.length) {
            reportError(qsTr("名称不能为空。"), nameField)
            return
        }

        var builtSteps = buildStepPayloads()
        if (builtSteps.error) {
            if (builtSteps.stepIndex !== undefined)
                loadStep(builtSteps.stepIndex)
            if (builtSteps.ruleIndex !== undefined)
                selectRule(builtSteps.ruleIndex)
            reportError(builtSteps.error, builtSteps.field)
            return
        }
        var firstStep = builtSteps.steps.length ? builtSteps.steps[0] : {}

        var payload = {
            "id": isEdit ? editId : "",
            "name": fName,
            "description": fDescription,
            "enabled": enabledCheck.checked,
            "command": firstStep.command || "",
            "execution_count": safeInt(execField.text, 1, 1, 20),
            "step_interval_sec": safeInt(firstStep.step_interval_sec, 0, 0, root.maxStepIntervalSec),
            "retry": {
                "max_attempts": safeInt(attemptsField.text, 1, 1, 20),
                "interval_ms": safeInt(intervalField.text, 0, 0, 60000),
                "timeout_ms": safeInt(firstStep.timeout_ms, 10000, 1000, 600000)
            },
            "extractor": firstStep.extractor || {"mode": "direct"},
            "rules": firstStep.rules || [],
            "steps": builtSteps.steps
        }
        var tok = token
        closeTransientPopups()
        open = false
        accepted(tok, JSON.stringify(payload))
    }

    function doReject() {
        var tok = token
        closeTransientPopups()
        open = false
        rejected(tok)
    }

    onOpenChanged: if (!open) {
        closeTransientPopups()
        cancelStepDrag()
    }

    MouseArea {
        anchors.fill: parent
        enabled: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        propagateComposedEvents: false
        onPressed: function (mouse) { mouse.accepted = true }
        onClicked: function (mouse) { mouse.accepted = true }
        onDoubleClicked: function (mouse) { mouse.accepted = true }
        onWheel: function (wheel) { wheel.accepted = true }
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
        cacheShadow: false
    }

    Rectangle {
        id: card
        objectName: "selfCheckCard"
        width: Math.min(Math.max(760, parent.width - Theme.space6), 1080)
        height: Math.min(parent.height - Theme.space6,
                         Math.max(380, cardCol.implicitHeight + Theme.space4 * 2))
        anchors.centerIn: parent
        radius: Theme.shapeMd + 2
        color: Theme.surfaceContainerLowest
        scale: root.open ? 1 : 0.96
        opacity: root.open ? 1 : 0
        border.width: 0
        clip: true

        Behavior on scale {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
        }

        ColumnLayout {
            id: cardCol
            anchors.fill: parent
            anchors.leftMargin: Theme.space5
            anchors.rightMargin: Theme.space5
            anchors.topMargin: Theme.space4
            anchors.bottomMargin: Theme.space4
            spacing: Theme.space3

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 32
                spacing: Theme.space2
                Text {
                    text: root.isEdit ? qsTr("编辑用例") : qsTr("新增用例")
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
                    onClicked: root.doReject()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.space3

                AppTextField {
                    id: nameField
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    compact: true
                    label: qsTr("名称")
                    placeholder: qsTr("例如：电量检查")
                }
                AppTextField {
                    id: descField
                    Layout.fillWidth: true
                    Layout.preferredWidth: 2
                    compact: true
                    label: qsTr("说明")
                    placeholder: qsTr("用途或失败排查提示（可选）")
                }
                AppCheckBox {
                    id: enabledCheck
                    text: qsTr("启用")
                    Layout.alignment: Qt.AlignBottom
                    Layout.bottomMargin: 2
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: false
                Layout.minimumHeight: 220
                spacing: Theme.space3

                ColumnLayout {
                    id: leftCol
                    objectName: "selfCheckLeftCol"
                    Layout.fillHeight: false
                    Layout.fillWidth: true
                    Layout.preferredWidth: 3
                    Layout.minimumWidth: 280
                    Layout.maximumWidth: 360
                    Layout.alignment: Qt.AlignTop
                    spacing: Theme.space2

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.space2
                        Text {
                            text: qsTr("步骤")
                            color: Theme.onSurfaceColor
                            font.pixelSize: Theme.fontLabel
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("%1 / %2").arg(Math.max(1, root.selectedStepIndex + 1)).arg(Math.max(1, stepRows.count))
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            elide: Text.ElideRight
                        }
                        AppButton {
                            type: "tonal"
                            size: "sm"
                            text: qsTr("新增")
                            icon: "plus"
                            onClicked: root.addStep()
                        }
                        AppButton {
                            type: "text"
                            size: "sm"
                            icon: "chevron-up"
                            iconOnly: true
                            enabled: root.selectedStepIndex > 0
                            onClicked: root.moveSelectedStep(-1)
                            AppTooltip { text: qsTr("上移") }
                        }
                        AppButton {
                            type: "text"
                            size: "sm"
                            icon: "chevron-down"
                            iconOnly: true
                            enabled: root.selectedStepIndex >= 0 && root.selectedStepIndex < stepRows.count - 1
                            onClicked: root.moveSelectedStep(1)
                            AppTooltip { text: qsTr("下移") }
                        }
                        AppButton {
                            type: "text"
                            size: "sm"
                            icon: "trash"
                            iconOnly: true
                            enabled: stepRows.count > 1
                            onClicked: root.removeSelectedStep()
                            AppTooltip { text: qsTr("删除步骤") }
                        }
                    }

                    ListView {
                        id: stepList
                        objectName: "selfCheckStepChipHost"
                        Layout.fillWidth: true
                        Layout.fillHeight: false
                        Layout.preferredHeight: Math.min(184, Math.max(40, stepRows.count * 36 + 4))
                        Layout.maximumHeight: 184
                        Layout.minimumHeight: 40
                        clip: true
                        spacing: 2
                        model: stepRows
                        boundsBehavior: Flickable.StopAtBounds
                        interactive: !root.stepDragging
                        cacheBuffer: root.stepDragging ? Math.ceil(contentHeight) : 0

                        AppScrollBar {
                            flickable: stepList
                            vertical: true
                        }

                        delegate: Rectangle {
                            id: stepChip
                            required property int index
                            required property string command
                            readonly property bool isStepChip: true
                            readonly property bool selected: index === root.selectedStepIndex
                            readonly property bool isDragSource: root.stepDragging && root.stepDragIndex === index
                            readonly property bool isDropTarget: root.stepDragging && root.stepDropIndex === index

                            width: stepList.width
                            height: 34
                            radius: Theme.shapeSm
                            opacity: isDragSource ? 0.4 : 1
                            color: selected ? Theme.itemCheck
                                            : (chipHover.hovered ? Theme.itemHover : "transparent")

                            HoverHandler { id: chipHover }

                            MouseArea {
                                id: chipDrag
                                anchors.fill: parent
                                hoverEnabled: true
                                preventStealing: true
                                cursorShape: root.stepDragging
                                             ? Qt.ClosedHandCursor
                                             : (stepRows.count > 1
                                                ? Qt.OpenHandCursor
                                                : Qt.PointingHandCursor)
                                property real pressX: 0
                                property real pressY: 0
                                property bool armed: false

                                onPressed: function (mouse) {
                                    armed = true
                                    pressX = mouse.x
                                    pressY = mouse.y
                                    mouse.accepted = true
                                }
                                onPositionChanged: function (mouse) {
                                    if (!armed)
                                        return
                                    if (!root.stepDragging && stepRows.count > 1
                                            && Math.max(Math.abs(mouse.x - pressX),
                                                        Math.abs(mouse.y - pressY)) > 6) {
                                        var start = mapToItem(stepList, mouse.x, mouse.y)
                                        root.beginStepDrag(
                                            stepChip.index, start.x, start.y,
                                            mouse.x, mouse.y, stepChip.width
                                        )
                                    }
                                    if (root.stepDragging) {
                                        var g = mapToItem(stepList, mouse.x, mouse.y)
                                        root.updateStepDragAt(g.x, g.y)
                                    }
                                }
                                onReleased: function (mouse) {
                                    armed = false
                                    if (root.stepDragging)
                                        root.commitStepDrag()
                                    else
                                        root.selectStep(stepChip.index)
                                }
                                onCanceled: {
                                    armed = false
                                    root.cancelStepDrag()
                                }
                            }

                            Rectangle {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                height: 2
                                radius: 1
                                visible: stepChip.isDropTarget && root.stepDropPlacement === "before"
                                color: Theme.primary
                                z: 4
                            }
                            Rectangle {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                height: 2
                                radius: 1
                                visible: stepChip.isDropTarget && root.stepDropPlacement === "after"
                                color: Theme.primary
                                z: 4
                            }

                            Text {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                text: qsTr("%1. %2").arg(stepChip.index + 1).arg(root.stepCommandSummary(stepChip.command))
                                color: stepChip.selected ? Theme.onSurfaceColor : Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                font.weight: stepChip.selected ? Font.DemiBold : Font.Normal
                                elide: Text.ElideRight
                                wrapMode: Text.NoWrap
                            }
                        }

                        Rectangle {
                            id: stepDragGhost
                            visible: root.stepDragging
                            x: root.stepDragX - root.stepDragHotspotX
                            y: root.stepDragY - root.stepDragHotspotY
                            width: Math.max(80, root.stepDragWidth)
                            height: 34
                            z: 20
                            radius: Theme.shapeSm
                            color: Theme.itemCheck
                            opacity: 0.92

                            Text {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                text: root.stepDragLabel
                                color: Theme.onSurfaceColor
                                font.pixelSize: Theme.fontCaption
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                                wrapMode: Text.NoWrap
                            }
                        }
                    }

                    AppTextArea {
                        id: cmdField
                        objectName: "selfCheckCmdField"
                        Layout.fillWidth: true
                        Layout.fillHeight: false
                        Layout.preferredHeight: implicitHeight + 30
                        Layout.minimumHeight: implicitHeight + 30
                        Layout.maximumHeight: implicitHeight + 30
                        minLines: 2
                        wrapMode: TextEdit.NoWrap
                        label: qsTr("当前步骤命令")
                        placeholder: qsTr("每行一条，按顺序发送；判定只看最后一条")
                        fontFamily: "Consolas"
                        onTextEdited: {
                            if (root.loadingStep)
                                return
                            if (root.selectedStepIndex >= 0 && root.selectedStepIndex < stepRows.count) {
                                stepRows.setProperty(
                                    root.selectedStepIndex,
                                    "command",
                                    (text || "").replace(/\r\n/g, "\n")
                                )
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.space2
                        AppTextField {
                            id: execField
                            Layout.fillWidth: true
                            compact: true
                            label: qsTr("执行次数")
                            placeholder: "1"
                        }
                        AppTextField {
                            id: stepIntervalField
                            Layout.fillWidth: true
                            compact: true
                            label: qsTr("间隔 s")
                            placeholder: "0"
                            onTextChanged: root.writeCurrentStepNumber(
                                "stepIntervalSec", text, 0, 0, root.maxStepIntervalSec
                            )
                        }
                        AppTextField {
                            id: timeoutField
                            Layout.fillWidth: true
                            compact: true
                            label: qsTr("超时 ms")
                            placeholder: "10000"
                            onTextChanged: root.writeCurrentStepNumber(
                                "timeoutMs", text, 10000, 1000, 600000
                            )
                        }
                        AppTextField {
                            id: attemptsField
                            Layout.fillWidth: true
                            compact: true
                            label: qsTr("最多尝试")
                            placeholder: "1"
                        }
                        AppTextField {
                            id: intervalField
                            Layout.fillWidth: true
                            compact: true
                            label: qsTr("重试间隔 ms")
                            placeholder: "0"
                        }
                    }

                }

                ColumnLayout {
                    id: rightCol
                    objectName: "selfCheckRightCol"
                    Layout.fillHeight: true
                    Layout.fillWidth: true
                    Layout.preferredWidth: 10
                    Layout.minimumWidth: 540
                    Layout.alignment: Qt.AlignTop
                    spacing: Theme.space2

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.space2
                        Text {
                            text: qsTr("判定条件")
                            color: Theme.onSurfaceColor
                            font.pixelSize: Theme.fontLabel
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("步骤 %1 · %2").arg(root.selectedStepIndex + 1).arg(root.stepCommandSummary(cmdField.text))
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            elide: Text.ElideRight
                        }
                        AppButton {
                            type: "tonal"
                            size: "sm"
                            text: qsTr("新增")
                            icon: "plus"
                            onClicked: root.addRule()
                        }
                        AppTextField {
                            id: bulkCountField
                            Layout.preferredWidth: 56
                            Layout.maximumWidth: 56
                            compact: true
                            placeholder: "3"
                        }
                        AppButton {
                            type: "outlined"
                            size: "sm"
                            text: qsTr("连续新增")
                            onClicked: root.addMultipleRules()
                        }
                    }

                    Flickable {
                        id: rulesFlick
                        objectName: "selfCheckItemFlick"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: Math.min(280, Math.max(88, rulesCol.implicitHeight + 8))
                        clip: true
                        contentWidth: width
                        contentHeight: rulesCol.implicitHeight + Theme.space3
                        boundsBehavior: Flickable.StopAtBounds
                        flickableDirection: Flickable.VerticalFlick

                        WheelHandler {
                            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                            onWheel: function (event) { root.scrollFlickByWheel(rulesFlick, event) }
                        }

                        ColumnLayout {
                            id: rulesCol
                            width: rulesFlick.width
                            spacing: Theme.space2

                            ColumnLayout {
                                id: rulesList
                                Layout.fillWidth: true
                                spacing: 4

                                Text {
                                    Layout.fillWidth: true
                                    visible: ruleRows.count === 0
                                    text: qsTr("暂无判定条件。没有条件时，只要命令完成且提取不报错即视为通过。")
                                    color: Theme.onSurfaceVariantColor
                                    font.pixelSize: Theme.fontCaption
                                    wrapMode: Text.WordWrap
                                }

                                Repeater {
                                    id: ruleRepeater
                                    objectName: "selfCheckRuleRepeater"
                                    model: ruleRows
                                    delegate: Rectangle {
                                        id: ruleRow
                                        objectName: "selfCheckRuleRow"
                                        required property int index
                                        required property string source
                                        required property string field_key
                                        required property string operator
                                        required property string expected
                                        required property string expected2
                                        required property string label
                                        required property string split_delimiter
                                        required property string pattern

                                        property string ruleSource: source || "output"
                                        property string ruleOperator: operator || "contains"
                                        readonly property bool selected: index === root.selectedRuleIndex
                                        readonly property bool betweenOp: root.ruleUsesSecondExpected(ruleOperator)
                                        readonly property bool lineListOp: root.ruleIsLineListOp(ruleOperator)
                                        readonly property bool regexMatchOp: ruleOperator === "regex_match"
                                        readonly property bool extractRowVisible: ruleSource === "regex_group"
                                                                                  || ruleSource === "split_field"

                                        Layout.fillWidth: true
                                        // 高度取 childrenRect，不取被撑满的子项 implicitHeight。
                                        // implicitHeight 与 anchors.fill 互相绑定会在 Qt 6.11 里形成布局死循环
                                        // 并在 Qt6Core 中异常退出（0xc0000409 / BEX64）。
                                        implicitHeight: Math.max(Theme.controlHeightSm + 6, ruleBody.implicitHeight + 8)
                                        radius: Theme.shapeXs
                                        color: selected ? Theme.itemCheck : "transparent"

                                        MouseArea {
                                            anchors.fill: parent
                                            z: -1
                                            onClicked: root.selectRule(ruleRow.index)
                                        }

                                        RowLayout {
                                            id: ruleBody
                                            x: Theme.space2
                                            width: parent.width - Theme.space2 - 2
                                            y: 4
                                            spacing: root.ruleColGap

                                            AppComboBox {
                                                id: sourceCombo
                                                Layout.fillWidth: false
                                                Layout.preferredWidth: root.ruleColSource
                                                Layout.maximumWidth: root.ruleColSource
                                                Layout.minimumWidth: root.ruleColSource
                                                Layout.alignment: Qt.AlignBottom
                                                compact: true
                                                label: qsTr("判断对象")
                                                model: root.labelsOf(root.ruleSources)
                                                currentIndex: root.indexOfId(root.ruleSources, ruleRow.ruleSource, 0)
                                                onActivated: function (i) {
                                                    root.selectRule(ruleRow.index)
                                                    var nextSource = root.ruleSources[i].id
                                                    root.updateRuleField(ruleRow.index, "source", nextSource)
                                                    if (!root.ruleUsesField(nextSource))
                                                        root.updateRuleField(ruleRow.index, "field_key", "")
                                                    if (nextSource === "regex_group" && !(ruleRow.field_key || "").length)
                                                        root.updateRuleField(ruleRow.index, "field_key", "1")
                                                    if (nextSource !== "regex_group")
                                                        root.updateRuleField(ruleRow.index, "pattern", "")
                                                    if (nextSource === "split_field" && !(ruleRow.split_delimiter || "").length)
                                                        root.updateRuleField(ruleRow.index, "split_delimiter", ",")
                                                    if (nextSource !== "split_field")
                                                        root.updateRuleField(ruleRow.index, "split_delimiter", "")
                                                }
                                            }

                                            AppTextField {
                                                id: regexPatternInput
                                                objectName: "selfCheckRuleExtractRegex"
                                                Layout.fillWidth: true
                                                Layout.preferredWidth: 180
                                                Layout.minimumWidth: 120
                                                Layout.alignment: Qt.AlignBottom
                                                compact: true
                                                showClear: false
                                                visible: ruleRow.ruleSource === "regex_group"
                                                label: qsTr("提取正则")
                                                fontFamily: "Consolas"
                                                placeholder: qsTr("^MacAddr=(.+)$")
                                                text: ruleRow.pattern || ""
                                                onTextChanged: root.updateRuleField(ruleRow.index, "pattern", text)
                                            }
                                            AppTextField {
                                                id: splitDelimiterInput
                                                Layout.fillWidth: false
                                                Layout.preferredWidth: root.ruleColDelim
                                                Layout.maximumWidth: root.ruleColDelim
                                                Layout.minimumWidth: root.ruleColDelim
                                                Layout.alignment: Qt.AlignBottom
                                                compact: true
                                                showClear: false
                                                visible: ruleRow.ruleSource === "split_field"
                                                label: qsTr("分隔符")
                                                placeholder: qsTr(", 或 \\n")
                                                text: ruleRow.split_delimiter || ""
                                                fontFamily: "Consolas"
                                                onTextChanged: root.updateRuleField(ruleRow.index, "split_delimiter", text)
                                            }
                                            AppTextField {
                                                id: fieldInput
                                                Layout.fillWidth: false
                                                Layout.preferredWidth: root.ruleColField
                                                Layout.maximumWidth: root.ruleColField
                                                Layout.minimumWidth: root.ruleColField
                                                Layout.alignment: Qt.AlignBottom
                                                compact: true
                                                showClear: false
                                                visible: root.ruleUsesField(ruleRow.ruleSource)
                                                label: ruleRow.ruleSource === "split_field"
                                                        ? qsTr("字段")
                                                        : qsTr("分组")
                                                placeholder: ruleRow.ruleSource === "split_field"
                                                             ? qsTr("1 / soc")
                                                             : qsTr("1")
                                                text: ruleRow.field_key || ""
                                                onTextChanged: root.updateRuleField(ruleRow.index, "field_key", text)
                                            }

                                            AppComboBox {
                                                id: opCombo
                                                Layout.fillWidth: false
                                                Layout.preferredWidth: root.ruleColOp
                                                Layout.maximumWidth: root.ruleColOp
                                                Layout.minimumWidth: root.ruleColOp
                                                Layout.alignment: Qt.AlignBottom
                                                compact: true
                                                label: qsTr("运算")
                                                model: root.labelsOf(root.ruleOps)
                                                currentIndex: root.indexOfId(root.ruleOps, ruleRow.ruleOperator, 0)
                                                onActivated: function (i) {
                                                    root.selectRule(ruleRow.index)
                                                    root.updateRuleField(ruleRow.index, "operator", root.ruleOps[i].id)
                                                }
                                            }

                                            RowLayout {
                                                id: expectedCluster
                                                Layout.fillWidth: true
                                                Layout.preferredWidth: root.ruleColExpected
                                                Layout.minimumWidth: 0
                                                Layout.alignment: Qt.AlignBottom
                                                spacing: Theme.space2
                                                Item {
                                                    Layout.fillWidth: true
                                                    Layout.minimumHeight: 1
                                                    visible: !root.ruleUsesExpected(ruleRow.ruleOperator)
                                                }
                                                AppTextField {
                                                    id: expectedInput
                                                    Layout.fillWidth: true
                                                    Layout.minimumWidth: 0
                                                    compact: true
                                                    showClear: false
                                                    visible: !ruleRow.lineListOp && !ruleRow.regexMatchOp
                                                             && root.ruleUsesExpected(ruleRow.ruleOperator)
                                                    label: ruleRow.betweenOp ? qsTr("下限") : qsTr("条件值")
                                                    placeholder: ruleRow.betweenOp ? qsTr("下限") : qsTr("条件值")
                                                    text: ruleRow.expected || ""
                                                    onTextChanged: root.updateRuleField(ruleRow.index, "expected", text)
                                                }
                                                AppTextField {
                                                    id: expectedRegexInput
                                                    objectName: "selfCheckRuleRegexMatch"
                                                    Layout.fillWidth: true
                                                    Layout.minimumWidth: 0
                                                    compact: true
                                                    showClear: false
                                                    visible: ruleRow.regexMatchOp
                                                    label: qsTr("匹配正则")
                                                    fontFamily: "Consolas"
                                                    placeholder: qsTr("OK|PASS")
                                                    text: ruleRow.expected || ""
                                                    onTextChanged: root.updateRuleField(ruleRow.index, "expected", text)
                                                }
                                                AppTextArea {
                                                    id: expectedLinesInput
                                                    Layout.fillWidth: true
                                                    visible: ruleRow.lineListOp
                                                    minLines: 2
                                                    wrapMode: TextEdit.NoWrap
                                                    label: qsTr("期望项")
                                                    placeholder: qsTr("每行一个期望项")
                                                    text: ruleRow.expected || ""
                                                    onTextEdited: root.updateRuleField(ruleRow.index, "expected", text)
                                                }
                                                AppButton {
                                                    type: "text"
                                                    size: "sm"
                                                    icon: "braces"
                                                    iconOnly: true
                                                    visible: root.canReferencePreviousSteps()
                                                             && root.ruleUsesExpected(ruleRow.ruleOperator)
                                                             && !ruleRow.regexMatchOp
                                                             && !ruleRow.lineListOp
                                                    enabled: visible
                                                    Layout.preferredWidth: 28
                                                    Layout.maximumWidth: 28
                                                    Layout.preferredHeight: Theme.controlHeightSm
                                                    Layout.alignment: Qt.AlignBottom
                                                    onClicked: root.openStepReferenceMenu(this, ruleRow.index, "expected")

                                                    AppTooltip {
                                                        target: parent
                                                        text: qsTr("引用前面步骤的结果")
                                                        placement: "top"
                                                    }
                                                }
                                                AppTextField {
                                                    id: expected2Input
                                                    Layout.fillWidth: true
                                                    Layout.preferredWidth: 1
                                                    Layout.minimumWidth: 0
                                                    compact: true
                                                    showClear: false
                                                    visible: ruleRow.betweenOp
                                                    enabled: visible
                                                    label: qsTr("上限")
                                                    placeholder: qsTr("上限")
                                                    text: ruleRow.expected2 || ""
                                                    onTextChanged: root.updateRuleField(ruleRow.index, "expected2", text)
                                                }
                                                AppButton {
                                                    type: "text"
                                                    size: "sm"
                                                    icon: "braces"
                                                    iconOnly: true
                                                    visible: root.canReferencePreviousSteps() && ruleRow.betweenOp
                                                    enabled: visible
                                                    Layout.preferredWidth: 28
                                                    Layout.maximumWidth: 28
                                                    Layout.preferredHeight: Theme.controlHeightSm
                                                    Layout.alignment: Qt.AlignBottom
                                                    onClicked: root.openStepReferenceMenu(this, ruleRow.index, "expected2")

                                                    AppTooltip {
                                                        target: parent
                                                        text: qsTr("引用前面步骤的结果")
                                                        placement: "top"
                                                    }
                                                }
                                            }

                                            AppButton {
                                                type: "text"
                                                size: "sm"
                                                icon: "trash"
                                                iconOnly: true
                                                Layout.preferredWidth: root.ruleColTrash
                                                Layout.maximumWidth: root.ruleColTrash
                                                Layout.preferredHeight: Theme.controlHeightSm
                                                Layout.alignment: Qt.AlignBottom
                                                Layout.bottomMargin: 2
                                                onClicked: root.removeRuleAt(ruleRow.index)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    AppScrollBar {
                        parent: rulesFlick.parent
                        flickable: rulesFlick
                        anchors.top: rulesFlick.top
                        anchors.right: rulesFlick.right
                        anchors.bottom: rulesFlick.bottom
                        z: 2
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                spacing: Theme.space2
                Text {
                    Layout.fillWidth: true
                    visible: root.errorMessage.length > 0
                    text: root.errorMessage
                    color: Theme.danger
                    font.pixelSize: Theme.fontCaption
                    wrapMode: Text.WordWrap
                    elide: Text.ElideRight
                    maximumLineCount: 2
                }
                Item {
                    Layout.fillWidth: true
                    visible: root.errorMessage.length === 0
                }
                AppButton {
                    type: "outlined"
                    size: "sm"
                    text: qsTr("取消")
                    onClicked: root.doReject()
                }
                AppButton {
                    type: "filled"
                    size: "sm"
                    text: qsTr("保存")
                    onClicked: root.doSave()
                }
            }
        }
    }

    AppTextField {
        id: splitDelimField
        visible: false
        width: 0
        height: 0
        x: -1000
        y: -1000
    }
    AppTextField {
        id: patternField
        visible: false
        width: 0
        height: 0
        x: -1000
        y: -1000
    }

    AppMenu {
        id: stepReferenceMenu
        menuWidth: 224

        property int ruleIndex: -1
        property string targetField: "expected"
        property var items: []

        Repeater {
            model: stepReferenceMenu.items || []

            delegate: AppMenuItem {
                required property var modelData

                width: parent ? parent.width : stepReferenceMenu.menuWidth
                text: modelData.label || ""
                icon: modelData.icon || "braces"
                closeTarget: stepReferenceMenu
                onTriggered: root.applyStepReference(modelData.value || "")
            }
        }
    }
}
