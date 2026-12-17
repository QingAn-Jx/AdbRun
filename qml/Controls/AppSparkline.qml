import QtQuick

/**
 * 给密集仪表盘用的小型趋势图。
 * 平滑路径加双层渐变（线条淡出 + 区域晕染）；端点脉冲可选。
 * 只用 Theme token，不写死品牌色。
 */
Item {
    id: control

    property var values: [18, 24, 21, 30, 36, 32, 42, 39]
    property string tone: "primary"
    property bool filled: true
    property bool showGrid: true
    property bool showEndpoint: true
    /** 端点上的柔和实时脉冲（仪表盘的「在动」感）。 */
    property bool pulseEndpoint: false
    property real lineWidth: 2.2
    property real fillOpacity: 0.16
    property real horizontalPadding: 4
    property real verticalPadding: 8
    property bool includeZeroBaseline: false
    property bool showYAxis: false
    property real yAxisWidth: 36
    property string yAxisSuffix: ""
    /** 点与点之间用二次平滑（仪表盘曲线更好看）。 */
    property bool smooth: true

    readonly property real maximumValue: {
        var rawValues = values || []
        var maximum = 0
        for (var i = 0; i < rawValues.length; i++) {
            var parsed = Number(rawValues[i])
            if (!isNaN(parsed))
                maximum = Math.max(maximum, parsed)
        }
        return maximum
    }
    readonly property real yAxisMaximum: {
        var maximum = Math.max(0, maximumValue)
        if (maximum <= 1)
            return 1
        // 三个可读的整数刻度：0、中点和最大值。
        return Math.ceil(maximum / 2) * 2
    }

    readonly property color lineColor: {
        if (tone === "success") return Theme.success
        if (tone === "warning") return Theme.warning
        if (tone === "danger") return Theme.danger
        if (tone === "info") return Theme.info
        return Theme.primary
    }
    readonly property color lineHi: Qt.lighter(lineColor, Theme.isDark ? 1.15 : 1.20)
    readonly property color gridColor: Theme.isDark
        ? Qt.rgba(1, 1, 1, 0.055)
        : Qt.rgba(0, 0, 0, 0.045)

    function axisLabel(value) {
        return Math.round(Math.max(0, Number(value || 0))).toLocaleString(Qt.locale())
                + yAxisSuffix
    }

    // 端点脉冲相位 0..1（仅 pulseEndpoint 为真时）
    property real pulsePhase: 0

    implicitWidth: 220
    implicitHeight: 72
    width: implicitWidth
    height: implicitHeight

    SequentialAnimation on pulsePhase {
        running: control.pulseEndpoint && control.visible && Theme.animationEnabled
        loops: Animation.Infinite
        NumberAnimation { from: 0; to: 1; duration: 1400; easing.type: Easing.InOutSine }
        NumberAnimation { from: 1; to: 0; duration: 1400; easing.type: Easing.InOutSine }
    }

    onPulsePhaseChanged: if (pulseEndpoint) chart.requestPaint()

    Canvas {
        id: chart
        anchors.fill: parent
        antialiasing: true
        renderTarget: Canvas.FramebufferObject
        renderStrategy: Canvas.Cooperative

        onPaint: {
            var ctx = getContext("2d")
            var rawValues = control.values || []
            var data = []
            for (var n = 0; n < rawValues.length; n++) {
                var parsed = Number(rawValues[n])
                if (!isNaN(parsed))
                    data.push(parsed)
            }
            ctx.reset()
            if (data.length < 2)
                return

            var min = Number(data[0])
            var max = min
            for (var i = 1; i < data.length; i++) {
                var number = Number(data[i])
                if (isNaN(number))
                    continue
                min = Math.min(min, number)
                max = Math.max(max, number)
            }
            if (control.includeZeroBaseline && min >= 0) {
                min = 0
                max = Math.max(1, control.yAxisMaximum)
            } else {
                // 纵向留一点余量，曲线不要贴到裁切边
                var padRange = (max - min) * 0.12
                if (padRange < 1)
                    padRange = 1
                min -= padRange * 0.35
                max += padRange * 0.65
            }

            var padRight = Math.max(2, control.horizontalPadding)
            var padX = padRight + (control.showYAxis ? Math.max(0, control.yAxisWidth) : 0)
            var padY = Math.max(2, control.verticalPadding)
            var w = Math.max(1, width - padX - padRight)
            var h = Math.max(1, height - padY * 2)
            var lc = control.lineColor
            var lh = control.lineHi

            function xAt(index) {
                return padX + (w * index / (data.length - 1))
            }
            function yAt(v) {
                return padY + h - ((v - min) / (max - min)) * h
            }

            // 安静的水平参考线（不要刺眼的条纹）
            if (control.showGrid) {
                ctx.lineWidth = 1
                ctx.strokeStyle = control.gridColor
                var firstGuide = control.showYAxis ? 0 : 1
                var lastGuide = 2
                var guideDivisor = control.showYAxis ? 2 : 3
                for (var g = firstGuide; g <= lastGuide; g++) {
                    var gy = padY + h * (g / guideDivisor)
                    ctx.beginPath()
                    ctx.moveTo(padX, gy)
                    ctx.lineTo(padX + w, gy)
                    ctx.stroke()
                }
            }

            function strokePath(pathFn) {
                ctx.beginPath()
                pathFn()
            }

            function buildLine() {
                if (!control.smooth || data.length < 3) {
                    ctx.moveTo(xAt(0), yAt(data[0]))
                    for (var j = 1; j < data.length; j++)
                        ctx.lineTo(xAt(j), yAt(data[j]))
                    return
                }
                // 中点二次平滑——柔和的仪表盘曲线
                ctx.moveTo(xAt(0), yAt(data[0]))
                for (var k = 0; k < data.length - 1; k++) {
                    var x0 = xAt(k)
                    var y0 = yAt(data[k])
                    var x1 = xAt(k + 1)
                    var y1 = yAt(data[k + 1])
                    if (k === data.length - 2) {
                        ctx.quadraticCurveTo(x0, y0, x1, y1)
                    } else {
                        var mx = (x0 + x1) / 2
                        var my = (y0 + y1) / 2
                        ctx.quadraticCurveTo(x0, y0, mx, my)
                    }
                }
            }

            if (control.filled) {
                // 线条下方的柔和纵向渐变
                var area = ctx.createLinearGradient(0, padY, 0, padY + h)
                area.addColorStop(0, Qt.rgba(lc.r, lc.g, lc.b, control.fillOpacity * 1.5))
                area.addColorStop(0.55, Qt.rgba(lc.r, lc.g, lc.b, control.fillOpacity * 0.45))
                area.addColorStop(1, Qt.rgba(lc.r, lc.g, lc.b, 0.0))
                ctx.beginPath()
                buildLine()
                ctx.lineTo(padX + w, padY + h)
                ctx.lineTo(padX, padY + h)
                ctx.closePath()
                ctx.fillStyle = area
                ctx.fill()
            }

            // 描边带一点纵向色移（色带顶部更亮）
            var lineGrad = ctx.createLinearGradient(0, padY, 0, padY + h)
            lineGrad.addColorStop(0, lh)
            lineGrad.addColorStop(1, lc)

            ctx.beginPath()
            buildLine()
            ctx.lineWidth = Math.max(1, control.lineWidth)
            ctx.lineCap = "round"
            ctx.lineJoin = "round"
            ctx.strokeStyle = lineGrad
            ctx.stroke()

            // 峰值上的柔和圆点（隔一个点画一个，很淡）
            if (data.length <= 16) {
                for (var d = 0; d < data.length - 1; d++) {
                    if (d % 2 !== 0)
                        continue
                    ctx.beginPath()
                    ctx.arc(xAt(d), yAt(data[d]), 1.6, 0, Math.PI * 2)
                    ctx.fillStyle = Qt.rgba(lc.r, lc.g, lc.b, Theme.isDark ? 0.35 : 0.28)
                    ctx.fill()
                }
            }

            if (control.showEndpoint) {
                var ex = xAt(data.length - 1)
                var ey = yAt(data[data.length - 1])
                if (control.pulseEndpoint && Theme.animationEnabled) {
                    var ringR = 5 + control.pulsePhase * 4
                    ctx.beginPath()
                    ctx.arc(ex, ey, ringR, 0, Math.PI * 2)
                    ctx.strokeStyle = Qt.rgba(lc.r, lc.g, lc.b, 0.30 * (1 - control.pulsePhase * 0.55))
                    ctx.lineWidth = 1.5
                    ctx.stroke()
                }
                // 外圈光晕
                ctx.beginPath()
                ctx.arc(ex, ey, 5.5, 0, Math.PI * 2)
                ctx.fillStyle = Qt.rgba(lc.r, lc.g, lc.b, Theme.isDark ? 0.18 : 0.14)
                ctx.fill()
                ctx.beginPath()
                ctx.arc(ex, ey, 3.2, 0, Math.PI * 2)
                ctx.fillStyle = lh
                ctx.fill()
                // 柔和的白芯
                ctx.beginPath()
                ctx.arc(ex, ey, 1.25, 0, Math.PI * 2)
                ctx.fillStyle = Qt.rgba(1, 1, 1, Theme.isDark ? 0.40 : 0.65)
                ctx.fill()
            }
        }

        Connections {
            target: control
            function onValuesChanged() { chart.requestPaint() }
            function onToneChanged() { chart.requestPaint() }
            function onShowGridChanged() { chart.requestPaint() }
            function onShowEndpointChanged() { chart.requestPaint() }
            function onPulseEndpointChanged() { chart.requestPaint() }
            function onLineWidthChanged() { chart.requestPaint() }
            function onFillOpacityChanged() { chart.requestPaint() }
            function onHorizontalPaddingChanged() { chart.requestPaint() }
            function onVerticalPaddingChanged() { chart.requestPaint() }
            function onIncludeZeroBaselineChanged() { chart.requestPaint() }
            function onShowYAxisChanged() { chart.requestPaint() }
            function onYAxisWidthChanged() { chart.requestPaint() }
            function onSmoothChanged() { chart.requestPaint() }
            function onWidthChanged() { chart.requestPaint() }
            function onHeightChanged() { chart.requestPaint() }
        }
        Connections {
            target: Theme
            function onChanged() { chart.requestPaint() }
            function onIsDarkChanged() { chart.requestPaint() }
        }
        Component.onCompleted: requestPaint()
    }

    Item {
        visible: control.showYAxis
        x: 0
        y: 0
        width: Math.max(24, control.yAxisWidth)
        height: control.height

        Text {
            width: parent.width - control.horizontalPadding
            y: control.verticalPadding - height / 2
            text: control.axisLabel(control.yAxisMaximum)
            color: Theme.onSurfaceVariantColor
            opacity: 0.82
            font.pixelSize: Theme.fontCaption
            horizontalAlignment: Text.AlignRight
        }

        Text {
            width: parent.width - control.horizontalPadding
            y: (parent.height - height) / 2
            visible: control.yAxisMaximum >= 2
            text: control.axisLabel(control.yAxisMaximum / 2)
            color: Theme.onSurfaceVariantColor
            opacity: 0.72
            font.pixelSize: Theme.fontCaption
            horizontalAlignment: Text.AlignRight
        }

        Text {
            width: parent.width - control.horizontalPadding
            y: parent.height - control.verticalPadding - height / 2
            text: control.axisLabel(0)
            color: Theme.onSurfaceVariantColor
            opacity: 0.72
            font.pixelSize: Theme.fontCaption
            horizontalAlignment: Text.AlignRight
        }
    }
}
