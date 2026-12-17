import QtQuick
import QtQuick.Shapes

/**
 * 环形图——安静的结构指标（会话构成、包占比、任务拆分）。
 *
 * segments：[{ value, label, tone? }]
 * layout："stack"（环在图例上方）| "side"（环 | 图例）
 *
 * 环用 Qt Quick Shape（矢量），不用 Canvas FBO——HiDPI 上更清晰，
 * 跨 GPU 驱动也更稳。中心文字按内孔尺寸排，不会撞上描边。
 */
Item {
    id: control

    property var segments: [
        { value: 42, label: qsTr("正常"), tone: "success" },
        { value: 18, label: qsTr("警告"), tone: "warning" },
        { value: 6, label: qsTr("错误"), tone: "danger" }
    ]
    property string centerText: ""
    property string centerSubtext: ""
    property real lineWidth: 11
    /** 扇区之间的视觉间隙角度（每片会钳制）。 */
    property real gapAngle: 3.0
    property bool showLegend: true
    property bool showLegendValues: true
    property bool animated: false
    property bool interactive: false
    property bool monochrome: false
    property bool muted: false
    /** 自定义扇区颜色；避免和 Item.palette 打架。 */
    property var segmentPalette: []
    property string segmentCap: "butt"
    property real startAngle: -90
    property real displayProgress: 1
    /** 取值：stack | side */
    property string layout: "stack"
    /** -1 表示无 */
    property int hoveredIndex: -1
    property bool compact: false

    readonly property bool sideLayout: layout === "side" && showLegend
    readonly property real totalValue: {
        var t = 0
        var data = segments || []
        for (var i = 0; i < data.length; i++)
            t += Math.max(0, Number(data[i].value || 0))
        return t
    }

    property real hoverEmphasis: 0

    // --- 几何只从 ringHost 取（避免和 width/height 形成绑定循环）---
    readonly property real _ringSide: ringHost.width
    readonly property real _stroke: Math.max(5, Math.min(lineWidth, Math.max(1, _ringSide) * 0.14))
    /** 描边中线半径 */
    readonly property real _radius: Math.max(8, _ringSide / 2 - _stroke * 0.5 - 2)
    /** 环内可供中心标签使用的直径 */
    readonly property real _hole: Math.max(12, _ringSide - _stroke * 2 - 8)
    readonly property bool _showCenterSub: centerSubtext.length > 0 && _hole >= 42
    readonly property int _centerMainPx: {
        if (compact)
            return Math.max(14, Math.min(18, Math.round(_hole * 0.32)))
        return sideLayout ? 20 : 22
    }
    readonly property int _centerSubPx: {
        if (compact)
            return Math.max(10, Math.min(12, Math.round(_hole * 0.17)))
        return Theme.fontCaption
    }

    /** Shape 路径用的弧描述（角度，PathAngleArc 约定）。 */
    readonly property var arcModel: {
        var out = []
        var data = segments || []
        var total = Math.max(0.0001, totalValue)
        var angle = startAngle
        var progress = Math.max(0, Math.min(1, displayProgress))
        var gapBase = gapAngle
        var positiveCount = 0
        var i
        for (i = 0; i < data.length; i++) {
            if (Math.max(0, Number(data[i].value || 0)) > 0)
                positiveCount += 1
        }
        for (i = 0; i < data.length; i++) {
            var raw = Math.max(0, Number(data[i].value || 0))
            if (raw <= 0)
                continue
            var fullSweep = 360 * (raw / total)
            var sweep = fullSweep * progress
            var gap = positiveCount > 1 ? Math.min(gapBase, fullSweep * 0.30) : 0
            var usable = Math.max(0.4, sweep - gap)
            if (usable <= 0.05) {
                angle += fullSweep
                continue
            }
            out.push({
                index: i,
                start: angle + gap / 2,
                sweep: usable,
                tone: data[i].tone || "",
                value: raw,
                label: data[i].label || ""
            })
            angle += fullSweep
        }
        return out
    }

    implicitWidth: {
        if (sideLayout)
            return compact ? 260 : 300
        if (!showLegend)
            return compact ? 76 : 96
        return compact ? 168 : 196
    }
    implicitHeight: {
        if (sideLayout)
            return compact ? 128 : 148
        if (!showLegend)
            return compact ? 76 : 96
        return compact ? 196 : 220
    }
    // 不要把 width/height 绑到 implicit*——会和 anchors.fill / Layout 尺寸打架。

    function toneColor(tone, index) {
        var color
        if (monochrome) {
            var neutral = [
                Theme.onSurfaceColor,
                Theme.onSurfaceVariantColor,
                Theme.outline,
                Theme.outlineVariant
            ]
            color = neutral[index % neutral.length]
        } else if (segmentPalette && segmentPalette.length > 0) {
            color = segmentPalette[index % segmentPalette.length]
        } else if (tone === "success") {
            color = Theme.success
        } else if (tone === "warning") {
            color = Theme.warning
        } else if (tone === "danger") {
            color = Theme.danger
        } else if (tone === "info") {
            color = Theme.info
        } else if (tone === "primary") {
            color = Theme.primary
        } else {
            var fallback = [Theme.primary, Theme.info, Theme.success, Theme.warning, Theme.danger]
            color = fallback[index % fallback.length]
        }
        return muted ? Qt.rgba(color.r, color.g, color.b, 0.72) : color
    }

    function segmentTotal() {
        return Math.max(0.0001, totalValue)
    }

    function segmentPercent(value) {
        var t = segmentTotal()
        return Math.round(1000 * Math.max(0, Number(value || 0)) / t) / 10
    }

    function formatValue(v) {
        var n = Number(v)
        if (isNaN(n))
            return "" + v
        if (Math.abs(n) >= 1000000)
            return (n / 1000000).toFixed(n % 1000000 === 0 ? 0 : 2) + "M"
        if (Math.abs(n) >= 1000)
            return (n / 1000).toFixed(n % 1000 === 0 ? 0 : 1) + "K"
        if (Math.floor(n) === n)
            return "" + n
        return n.toFixed(1)
    }

    function hitSegment(mx, my) {
        var data = segments || []
        if (!data.length)
            return -1
        var cx = ringHost.width / 2
        var cy = ringHost.height / 2
        var dx = mx - cx
        var dy = my - cy
        var dist = Math.sqrt(dx * dx + dy * dy)
        var line = _stroke
        var radius = _radius
        var inner = radius - line * 0.95
        var outer = radius + line * 0.95
        if (dist < inner || dist > outer)
            return -1

        var ang = Math.atan2(dy, dx) * 180 / Math.PI
        var start = startAngle
        var rel = ang - start
        while (rel < 0) rel += 360
        while (rel >= 360) rel -= 360

        var total = segmentTotal()
        var acc = 0
        for (var i = 0; i < data.length; i++) {
            var raw = Math.max(0, Number(data[i].value || 0))
            if (raw <= 0)
                continue
            var sweep = 360 * (raw / total)
            if (rel >= acc && rel < acc + sweep)
                return i
            acc += sweep
        }
        return -1
    }

    // 留给模型变更后仍调用 repaint() 的调用方
    function repaint() { }

    onSegmentsChanged: {
        hoveredIndex = -1
        displayProgress = animated && Theme.animationEnabled ? 0 : 1
        if (animated && Theme.animationEnabled)
            progressAnim.restart()
    }

    onHoveredIndexChanged: {
        hoverEmphasisAnim.to = hoveredIndex >= 0 ? 1 : 0
        hoverEmphasisAnim.restart()
    }

    NumberAnimation {
        id: progressAnim
        target: control
        property: "displayProgress"
        from: 0
        to: 1
        duration: Math.max(Theme.motionMediumMs, 360)
        easing.type: Easing.OutCubic
    }

    NumberAnimation {
        id: hoverEmphasisAnim
        target: control
        property: "hoverEmphasis"
        duration: Theme.animationEnabled ? 120 : 0
        easing.type: Easing.OutCubic
    }

    Item {
        id: body
        anchors.fill: parent

        Item {
            id: ringHost
            // 正方形环区——尺寸来自父项，绝不反灌回控件尺寸
            width: {
                if (control.sideLayout)
                    return Math.min(control.compact ? 118 : 136, parent.height)
                if (!control.showLegend)
                    return Math.min(parent.width, parent.height)
                var legendReserve = control.compact ? 100 : 124
                return Math.min(parent.width, Math.max(96, parent.height - legendReserve))
            }
            height: width
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.leftMargin: control.sideLayout ? 0 : Math.max(0, (parent.width - width) / 2)
            anchors.topMargin: {
                if (control.sideLayout || !control.showLegend)
                    return Math.max(0, (parent.height - height) / 2)
                return 0
            }

            // 轨道（整圈安静的圆）——Shape / CurveRenderer，HiDPI 上更清晰
            Shape {
                id: trackShape
                anchors.fill: parent
                preferredRendererType: Shape.CurveRenderer
                asynchronous: false

                ShapePath {
                    strokeWidth: control._stroke
                    strokeColor: Theme.isDark
                                 ? Qt.rgba(1, 1, 1, 0.10)
                                 : Qt.rgba(0, 0, 0, 0.07)
                    fillColor: "transparent"
                    capStyle: ShapePath.FlatCap
                    joinStyle: ShapePath.RoundJoin

                    PathAngleArc {
                        centerX: ringHost.width / 2
                        centerY: ringHost.height / 2
                        radiusX: control._radius
                        radiusY: control._radius
                        startAngle: 0
                        sweepAngle: 360
                    }
                }
            }

            // 扇区——每段弧一个 Shape（稳定，对驱动友好）
            Repeater {
                model: control.arcModel

                delegate: Shape {
                    required property var modelData
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer
                    asynchronous: false
                    opacity: {
                        if (control.hoveredIndex < 0)
                            return 1
                        if (control.hoveredIndex === modelData.index)
                            return 1
                        return 0.32 + (1 - control.hoverEmphasis) * 0.12
                    }
                    Behavior on opacity {
                        enabled: Theme.animationEnabled
                        NumberAnimation { duration: 90 }
                    }

                    ShapePath {
                        strokeWidth: control._stroke
                                     + (control.hoveredIndex === modelData.index
                                        ? control.hoverEmphasis * 1.4 : 0)
                        strokeColor: control.toneColor(modelData.tone, modelData.index)
                        fillColor: "transparent"
                        capStyle: control.segmentCap === "round"
                                  ? ShapePath.RoundCap
                                  : ShapePath.FlatCap
                        joinStyle: ShapePath.RoundJoin

                        PathAngleArc {
                            centerX: ringHost.width / 2
                            centerY: ringHost.height / 2
                            radiusX: control._radius
                                     + (control.hoveredIndex === modelData.index
                                        ? control.hoverEmphasis * 0.5 : 0)
                            radiusY: radiusX
                            startAngle: modelData.start
                            sweepAngle: modelData.sweep
                        }
                    }
                }
            }

            MouseArea {
                anchors.fill: parent
                enabled: control.interactive
                hoverEnabled: control.interactive
                acceptedButtons: Qt.NoButton
                cursorShape: control.hoveredIndex >= 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                onPositionChanged: function (mouse) {
                    control.hoveredIndex = control.hitSegment(mouse.x, mouse.y)
                }
                onExited: control.hoveredIndex = -1
            }

            // 中心读数——限制在内孔里，文字不会撞上描边
            Item {
                id: centerSlot
                anchors.centerIn: parent
                width: control._hole * 0.86
                height: control._hole * 0.86
                clip: true

                Column {
                    anchors.centerIn: parent
                    width: parent.width
                    spacing: control._showCenterSub ? 1 : 0

                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        text: {
                            if (control.hoveredIndex >= 0 && control.segments
                                    && control.segments[control.hoveredIndex]) {
                                var s = control.segments[control.hoveredIndex]
                                return control.formatValue(s.value)
                            }
                            return control.centerText
                        }
                        color: Theme.onSurfaceColor
                        font.pixelSize: control._centerMainPx
                        font.weight: Font.DemiBold
                        font.letterSpacing: -0.2
                        elide: Text.ElideRight
                        maximumLineCount: 1
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: {
                            if (control.hoveredIndex >= 0 && control.segments
                                    && control.segments[control.hoveredIndex]) {
                                var s = control.segments[control.hoveredIndex]
                                return (s.label || "") + " · " + control.segmentPercent(s.value) + "%"
                            }
                            return control.centerSubtext
                        }
                        visible: control._showCenterSub || (control.hoveredIndex >= 0 && text.length > 0
                                                           && control._hole >= 36)
                        color: {
                            if (control.hoveredIndex >= 0 && control.segments
                                    && control.segments[control.hoveredIndex]) {
                                var s = control.segments[control.hoveredIndex]
                                return control.toneColor(s.tone, control.hoveredIndex)
                            }
                            return Theme.onSurfaceVariantColor
                        }
                        font.pixelSize: control._centerSubPx
                        font.weight: Font.Medium
                        elide: Text.ElideRight
                        maximumLineCount: 1
                        Behavior on color {
                            enabled: Theme.animationEnabled
                            ColorAnimation { duration: 100 }
                        }
                    }
                }
            }
        }

        // 图例——紧凑行，不加占比条，避免拥挤
        Column {
            id: legendCol
            visible: control.showLegend
            spacing: control.compact ? 2 : 3
            width: control.sideLayout
                   ? Math.max(100, parent.width - ringHost.width - Theme.space3)
                   : parent.width

            anchors.left: control.sideLayout ? ringHost.right : parent.left
            anchors.leftMargin: control.sideLayout ? Theme.space3 : 0
            anchors.right: parent.right
            anchors.top: control.sideLayout ? undefined : ringHost.bottom
            anchors.topMargin: control.sideLayout ? 0 : Theme.space3
            anchors.verticalCenter: control.sideLayout ? ringHost.verticalCenter : undefined

            Repeater {
                model: control.segments
                delegate: Item {
                    id: legendRow
                    required property var modelData
                    required property int index
                    width: legendCol.width
                    height: control.compact ? 28 : 32

                    readonly property bool active: control.hoveredIndex === index
                    readonly property color tone: control.toneColor(modelData.tone, index)
                    readonly property real pct: control.segmentPercent(modelData.value)
                    readonly property bool dimmed: control.hoveredIndex >= 0 && !active

                    Rectangle {
                        anchors.fill: parent
                        anchors.leftMargin: -4
                        anchors.rightMargin: -4
                        radius: Theme.shapeXs
                        color: control.interactive && legendRow.active
                               ? Qt.rgba(legendRow.tone.r, legendRow.tone.g, legendRow.tone.b,
                                         Theme.isDark ? 0.14 : 0.08)
                               : (control.interactive && rowHover.hovered
                                  ? (Theme.isDark ? Qt.rgba(1, 1, 1, 0.04) : Qt.rgba(0, 0, 0, 0.03))
                                  : "transparent")
                        Behavior on color {
                            enabled: control.interactive && Theme.animationEnabled
                            ColorAnimation { duration: 90 }
                        }
                    }

                    Row {
                        anchors.fill: parent
                        anchors.leftMargin: 4
                        anchors.rightMargin: 4
                        spacing: Theme.space2

                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 8
                            height: 8
                            radius: 4
                            color: legendRow.tone
                            opacity: legendRow.dimmed ? 0.40 : 1
                            Behavior on opacity {
                                enabled: Theme.animationEnabled
                                NumberAnimation { duration: 90 }
                            }
                        }

                        Text {
                            width: Math.max(32, parent.width - 8 - Theme.space2
                                            - (control.showLegendValues ? 72 : 0) - Theme.space1)
                            anchors.verticalCenter: parent.verticalCenter
                            text: legendRow.modelData.label || ""
                            color: legendRow.active ? Theme.onSurfaceColor : Theme.onSurfaceVariantColor
                            opacity: control.interactive && legendRow.dimmed ? 0.50 : 1
                            font.pixelSize: Theme.fontCaption
                            font.weight: legendRow.active ? Font.DemiBold : Font.Medium
                            elide: Text.ElideRight
                        }

                        Text {
                            visible: control.showLegendValues
                            width: 28
                            anchors.verticalCenter: parent.verticalCenter
                            text: control.formatValue(legendRow.modelData.value)
                            color: Theme.onSurfaceVariantColor
                            opacity: control.interactive && legendRow.dimmed ? 0.45 : 0.90
                            font.pixelSize: Theme.fontCaption
                            font.weight: Font.Medium
                            horizontalAlignment: Text.AlignRight
                            elide: Text.ElideRight
                        }

                        Text {
                            visible: control.showLegendValues
                            width: 36
                            anchors.verticalCenter: parent.verticalCenter
                            text: legendRow.pct + "%"
                            color: legendRow.active ? legendRow.tone : Theme.onSurfaceColor
                            opacity: control.interactive && legendRow.dimmed ? 0.45 : 1
                            font.pixelSize: Theme.fontCaption
                            font.weight: Font.DemiBold
                            horizontalAlignment: Text.AlignRight
                        }
                    }

                    HoverHandler {
                        id: rowHover
                        enabled: control.interactive
                        onHoveredChanged: {
                            if (hovered)
                                control.hoveredIndex = legendRow.index
                            else if (control.hoveredIndex === legendRow.index)
                                control.hoveredIndex = -1
                        }
                    }
                }
            }
        }
    }

    Component.onCompleted: {
        if (animated && Theme.animationEnabled) {
            displayProgress = 0
            progressAnim.start()
        }
    }
}
