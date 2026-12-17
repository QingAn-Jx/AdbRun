import QtQuick

/**
 * 径向仪表——遥测 / 资源刻度盘。
 *
 * 做法（只用 Theme token）：
 *   - 安静轨道 + 实心数值弧
 *   - 需要上下文的读数可加阈值标记
 *   - 中心数值 + 语气胶囊；开口弧底部放标签 / 最小-最大
 *   - displayRatio 用 Theme.motion 补间
 */
Item {
    id: control

    property real value: 0.68
    property real minimumValue: 0
    property real maximumValue: 1
    property string valueText: ""
    property string valueSuffix: "%"
    property int valueDecimals: 0
    property string label: ""
    property string detail: ""
    /** 取值：primary | success | warning | danger | info */
    property string tone: "primary"

    property real startAngle: 140
    property real sweepAngle: 260
    property real lineWidth: 11
    property bool animated: false
    property bool showTicks: true
    /** 取值：dots | lines | none */
    property string tickStyle: "lines"
    property int tickCount: 6
    property bool showThresholds: true
    property real warningAt: 0.72
    property real dangerAt: 0.90
    /** 在 warn/danger 之后的轨道上涂一层很淡的分区色（密度保持安静）。 */
    property bool showZoneWash: false
    property bool showEndCap: false
    property string minText: ""
    property string maxText: ""
    property bool compact: false
    property bool showDialWash: false

    readonly property real range: Math.max(0.0001, maximumValue - minimumValue)
    readonly property real clampedValue: Math.max(0, Math.min(1, (value - minimumValue) / range))
    property real displayRatio: clampedValue

    readonly property color accentColor: toneColor(tone)
    readonly property color trackColor: Theme.isDark
        ? Qt.rgba(1, 1, 1, 0.09)
        : Qt.rgba(0, 0, 0, 0.07)
    readonly property color tickColor: Theme.isDark
        ? Qt.rgba(1, 1, 1, 0.20)
        : Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g, Theme.onSurfaceColor.b, 0.18)

    implicitWidth: compact ? 144 : 168
    implicitHeight: compact ? 148 : 170
    width: implicitWidth
    height: implicitHeight

    function toneColor(t) {
        if (t === "success") return Theme.success
        if (t === "warning") return Theme.warning
        if (t === "danger") return Theme.danger
        if (t === "info") return Theme.info
        return Theme.primary
    }

    function clampRatio(v) {
        return Math.max(0, Math.min(1, v))
    }

    function displayValue() {
        return minimumValue + displayRatio * range
    }

    function formattedValue() {
        if (valueText.length > 0)
            return valueText
        if (minimumValue === 0 && maximumValue === 1 && valueSuffix === "%")
            return Math.round(displayRatio * 100) + "%"
        return displayValue().toFixed(valueDecimals) + valueSuffix
    }

    function syncDisplayRatio() {
        displayRatio = clampedValue
    }

    function repaint() {
        gauge.requestPaint()
    }

    onValueChanged: syncDisplayRatio()
    onMinimumValueChanged: syncDisplayRatio()
    onMaximumValueChanged: syncDisplayRatio()

    Behavior on displayRatio {
        enabled: control.animated && Theme.animationEnabled
        NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
    }

    // 环境晕染——表盘下方的柔和品牌底板
    Rectangle {
        id: dialWash
        visible: control.showDialWash
        anchors.horizontalCenter: gauge.horizontalCenter
        anchors.verticalCenter: gauge.verticalCenter
        anchors.verticalCenterOffset: control.compact ? -2 : -4
        width: gauge.width * (control.compact ? 0.62 : 0.66)
        height: width
        radius: width / 2
        color: Qt.rgba(control.accentColor.r, control.accentColor.g, control.accentColor.b,
                       Theme.isDark ? 0.08 : 0.05)
        opacity: 0.85 + control.displayRatio * 0.12
        Behavior on color {
            enabled: Theme.animationEnabled
            ColorAnimation { duration: Theme.motionShortMs }
        }
    }

    Canvas {
        id: gauge
        readonly property real footReserve: {
            if (control.label.length > 0)
                return control.compact ? 16 : 26
            if (control.minText.length > 0 || control.maxText.length > 0)
                return control.compact ? 12 : 16
            return 0
        }
        width: Math.min(parent.width, parent.height - footReserve)
        height: width
        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter
        antialiasing: true
        renderTarget: Canvas.FramebufferObject
        renderStrategy: Canvas.Cooperative

        onPaint: {
            var ctx = getContext("2d")
            var w = width
            var h = height
            var cx = w / 2
            var cy = h / 2
            var line = Math.max(5, control.lineWidth)
            var pad = line + 7
            var radius = Math.min(w, h) / 2 - pad
            var start = control.startAngle * Math.PI / 180
            var sweep = control.sweepAngle * Math.PI / 180
            var end = start + sweep
            var ratio = control.clampRatio(control.displayRatio)
            var acc = control.accentColor
            var isDark = Theme.isDark
            var warn = control.clampRatio(control.warningAt)
            var dang = control.clampRatio(control.dangerAt)

            ctx.reset()
            ctx.clearRect(0, 0, w, h)
            ctx.lineCap = "round"

            // 主轨道
            ctx.beginPath()
            ctx.lineWidth = line
            ctx.arc(cx, cy, radius, start, end, false)
            ctx.strokeStyle = control.trackColor
            ctx.stroke()

            // 分区晕染只在「越高越差」（danger > warn）时画。反预算跳过。
            if (control.showZoneWash && control.showThresholds && dang > warn + 0.02) {
                ctx.beginPath()
                ctx.lineWidth = line
                ctx.arc(cx, cy, radius,
                        start + sweep * warn,
                        start + sweep * dang, false)
                ctx.strokeStyle = Qt.rgba(Theme.warning.r, Theme.warning.g, Theme.warning.b,
                                          isDark ? 0.14 : 0.10)
                ctx.stroke()
                if (dang < 0.995) {
                    ctx.beginPath()
                    ctx.arc(cx, cy, radius,
                            start + sweep * dang,
                            end, false)
                    ctx.strokeStyle = Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b,
                                              isDark ? 0.12 : 0.08)
                    ctx.stroke()
                }
            }

            // 刻度
            if (control.showTicks && control.tickStyle !== "none" && control.tickCount > 1) {
                for (var i = 0; i < control.tickCount; i++) {
                    var r = i / (control.tickCount - 1)
                    var a = start + sweep * r
                    var isEnd = (i === 0 || i === control.tickCount - 1)
                    if (control.tickStyle === "lines") {
                        ctx.lineWidth = isEnd ? 1.6 : 1.1
                        ctx.strokeStyle = control.tickColor
                        var outer = radius - line * 0.08
                        var inner = radius - line * 0.52
                        ctx.beginPath()
                        ctx.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner)
                        ctx.lineTo(cx + Math.cos(a) * outer, cy + Math.sin(a) * outer)
                        ctx.stroke()
                    } else {
                        var dotR = radius - line * 0.72
                        ctx.beginPath()
                        ctx.arc(cx + Math.cos(a) * dotR, cy + Math.sin(a) * dotR,
                                isEnd ? 1.7 : 1.15, 0, Math.PI * 2)
                        ctx.fillStyle = control.tickColor
                        ctx.fill()
                    }
                }
            }

            // 阈值珠——只在还「领先」当前值时画
            if (control.showThresholds) {
                function drawMarker(tr, col) {
                    if (tr <= 0.02 || tr >= 0.98)
                        return
                    // 已被数值越过的珠跳过（少一点视觉噪音）
                    if (ratio >= tr - 0.01)
                        return
                    var ma = start + sweep * tr
                    var mx = cx + Math.cos(ma) * radius
                    var my = cy + Math.sin(ma) * radius
                    ctx.beginPath()
                    ctx.arc(mx, my, 2.2, 0, Math.PI * 2)
                    ctx.fillStyle = col
                    ctx.fill()
                }
                drawMarker(control.warningAt, Theme.warning)
                drawMarker(control.dangerAt, Theme.danger)
            }

            // 当前数值弧
            if (ratio > 0.001) {
                var aEnd = start + sweep * ratio

                // 实心弧
                ctx.beginPath()
                ctx.lineWidth = line
                ctx.arc(cx, cy, radius, start, aEnd, false)
                ctx.strokeStyle = acc
                ctx.stroke()

                // 可选端帽；默认关掉，仪表保持安静。
                if (control.showEndCap) {
                    var capX = cx + Math.cos(aEnd) * radius
                    var capY = cy + Math.sin(aEnd) * radius
                    var capR = line * 0.46

                    ctx.beginPath()
                    ctx.arc(capX, capY, capR, 0, Math.PI * 2)
                    ctx.fillStyle = acc
                    ctx.fill()
                }
            }
        }

        Connections {
            target: control
            function onDisplayRatioChanged() { gauge.requestPaint() }
            function onToneChanged() { gauge.requestPaint() }
            function onStartAngleChanged() { gauge.requestPaint() }
            function onSweepAngleChanged() { gauge.requestPaint() }
            function onLineWidthChanged() { gauge.requestPaint() }
            function onShowTicksChanged() { gauge.requestPaint() }
            function onTickCountChanged() { gauge.requestPaint() }
            function onShowThresholdsChanged() { gauge.requestPaint() }
            function onShowZoneWashChanged() { gauge.requestPaint() }
            function onWidthChanged() { gauge.requestPaint() }
            function onHeightChanged() { gauge.requestPaint() }
            function onAccentColorChanged() { gauge.requestPaint() }
            function onWarningAtChanged() { gauge.requestPaint() }
            function onDangerAtChanged() { gauge.requestPaint() }
        }
        Connections {
            target: Theme
            function onChanged() { gauge.requestPaint() }
            function onIsDarkChanged() { gauge.requestPaint() }
        }
        Component.onCompleted: {
            control.syncDisplayRatio()
            requestPaint()
        }
    }

    // 开口弧底部的最小 / 最大
    Item {
        anchors.left: gauge.left
        anchors.right: gauge.right
        anchors.top: gauge.top
        anchors.topMargin: gauge.height - (control.compact ? 12 : 16)
        height: control.compact ? 12 : 14
        visible: control.minText.length > 0 || control.maxText.length > 0

        Text {
            anchors.left: parent.left
            anchors.leftMargin: Math.max(8, gauge.width * 0.10)
            text: control.minText
            color: Theme.onSurfaceVariantColor
            font.pixelSize: control.compact ? 10 : (Theme.fontCaption - 1)
            font.weight: Font.Medium
            opacity: 0.78
        }
        Text {
            anchors.right: parent.right
            anchors.rightMargin: Math.max(8, gauge.width * 0.10)
            text: control.maxText
            color: Theme.onSurfaceVariantColor
            font.pixelSize: control.compact ? 10 : (Theme.fontCaption - 1)
            font.weight: Font.Medium
            opacity: 0.78
        }
    }

    // 中心读数
    Column {
        anchors.centerIn: gauge
        anchors.verticalCenterOffset: control.compact ? -3 : -5
        width: gauge.width * (control.compact ? 0.54 : 0.50)
        spacing: control.compact ? 3 : 4

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: control.formattedValue()
            color: Theme.onSurfaceColor
            font.pixelSize: {
                if (gauge.width < 118)
                    return 18
                if (gauge.width < 138)
                    return 20
                return control.compact ? 22 : 26
            }
            font.weight: Font.Bold
            font.letterSpacing: -0.5
            elide: Text.ElideRight
        }
        Rectangle {
            visible: control.detail.length > 0
            anchors.horizontalCenter: parent.horizontalCenter
            width: detailText.implicitWidth + (control.compact ? 10 : 12)
            height: control.compact ? 16 : 18
            radius: Theme.shapeFull
            color: Qt.rgba(control.accentColor.r, control.accentColor.g, control.accentColor.b,
                           Theme.isDark ? 0.18 : 0.12)
            border.width: 0

            Text {
                id: detailText
                anchors.centerIn: parent
                text: control.detail
                color: control.accentColor
                font.pixelSize: control.compact ? 9 : 10
                font.weight: Font.DemiBold
            }
        }
    }

    Text {
        visible: control.label.length > 0
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        horizontalAlignment: Text.AlignHCenter
        text: control.label
        color: Theme.onSurfaceVariantColor
        font.pixelSize: Theme.fontCaption
        font.weight: Font.Medium
        elide: Text.ElideRight
        opacity: 0.90
    }
}
