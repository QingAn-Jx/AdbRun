import QtQuick
import QtQuick.Layouts
import "../Components"

/**
 * 按钮变体：filled | tonal | outlined | text | elevated | danger | danger-outlined
 *
 * Passion8 风格表面：软填充——不要装饰细线。
 *   filled / danger     实心品牌色
 *   tonal               secondaryContainer 色罩
 *   outlined            弱化软底板 + primary 文字
 *   danger-outlined     danger@10% 色罩 + danger 文字
 *   elevated            白底板 + 只有 SoftShadow
 *   text                透明 + 状态色罩
 *
 * 圆角：单个抗锯齿 Rectangle（一次绘制）。状态烘进
 * containerColor——绝不再叠第二块半透明底板（会把圆弧切成面）。
 *
 * 产品附加：
 *   size: sm | md | lg · icon / iconOnly · loading · danger 变体
 * 打磨：MD3 状态染色 + Fluent 约 140ms 悬停；按下 = 内容偏移 1px。
 */
Item {
    id: control
    property string type: "filled"
    property string text: ""
    // 工具栏可选择中性前景；默认绑定淡色底上的强调文字 token。
    property color textColor: Theme.onPrimaryTintColor
    /** sm | md | lg——桌面工具 / 默认 / 对话框主按钮 */
    property string size: "md"
    property string icon: ""
    property string iconGlyph: ""
    property string iconPosition: "leading"
    property bool iconOnly: false
    property bool loading: false
    property bool useRipple: false
    /** 实心按钮顶部的缎面高光与底部收边，让主操作不再像平面贴纸。 */
    property bool showSheen: true
    signal clicked()

    readonly property bool _hasIcon: icon.length > 0 || iconGlyph.length > 0

    property bool isHovered: false
    property bool isPressed: false
    readonly property bool focused: activeFocus
    property bool showFocusRing: false
    property bool _fromPointer: false

    readonly property bool isDanger: type === "danger" || type === "danger-outlined"
    readonly property bool isOutlinedDanger: type === "danger-outlined"
    readonly property bool interactive: enabled && !loading
    // 软填充种类按实心算悬停抬升（没有描边可倚靠）
    readonly property bool isSolid: type === "filled" || type === "tonal"
                                   || type === "danger" || type === "elevated"
                                   || type === "danger-outlined" || type === "outlined"

    readonly property int _h: {
        if (size === "sm") return Theme.controlHeightSm
        if (size === "lg") return Theme.controlHeightLg
        return Theme.controlHeightMd
    }
    readonly property int _iconPx: size === "sm" ? 14 : (size === "lg" ? 18 : 16)
    readonly property int _fontPx: size === "sm" ? Theme.fontCaption : Theme.fontBody
    readonly property real horizontalPadding: {
        if (iconOnly)
            return 0
        if (type === "text")
            return Theme.space3
        if (size === "sm")
            return Theme.space3
        if (size === "lg")
            return Theme.space6
        return Theme.space5
    }

    // 紧凑桌面圆角——按尺寸固定阶梯，不按高度百分比。
    // 圆角跟着高度约 38% 走时，宽按钮会像胶囊。
    // sm→shapeXs(6) · md→shapeSm(8) · lg→shapeSm+2(10)——软，但不鼓。
    readonly property real _radius: {
        if (control.size === "sm")
            return Theme.shapeXs
        if (control.size === "lg")
            return Theme.shapeSm + 2
        return Theme.shapeSm
    }

    implicitWidth: iconOnly
                   ? _h
                   : Math.max(contentRow.implicitWidth + horizontalPadding * 2,
                              size === "sm" ? 56 : 64)
    implicitHeight: _h
    // 不要把 width/height 绑到 implicit——会和 Layout.preferredWidth 打架，
    // 并在工具栏里裁掉文字。整像素取整做在底板上。
    Layout.preferredWidth: Math.round(implicitWidth)
    Layout.preferredHeight: Math.round(implicitHeight)
    Layout.minimumWidth: iconOnly ? _h : (size === "sm" ? 48 : 56)
    Layout.minimumHeight: _h

    // 这里不要离屏图层——大量按钮 × FBO 抖动会冻住壳层。
    // 底板上的 Rectangle.antialiasing 足够画出软圆弧。
    layer.enabled: false

    activeFocusOnTab: interactive
    Accessible.role: Accessible.Button
    Accessible.name: text.length ? text : (icon.length ? icon : iconGlyph)
    Accessible.onPressAction: if (interactive) clicked()

    onActiveFocusChanged: {
        if (activeFocus) {
            showFocusRing = !_fromPointer
            _fromPointer = false
        } else {
            showFocusRing = false
            _fromPointer = false
        }
    }

    /** 把墨色不透明混进底板——绝不用半透明描边（抗锯齿会把边画双）。 */
    function _mixOnto(base, ink, t) {
        var a = Math.max(0, Math.min(1, t))
        return Qt.rgba(
            base.r * (1 - a) + ink.r * a,
            base.g * (1 - a) + ink.g * a,
            base.b * (1 - a) + ink.b * a,
            1.0
        )
    }

    readonly property color _plateBase: Theme.surfaceContainerLowest

    readonly property color _baseContainer: {
        if (!enabled) {
            // 深色：底板略抬起，禁用的主按钮仍有轮廓。
            if (Theme.isDark)
                return Theme.surfaceContainerHighest
            return Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                           Theme.onSurfaceColor.b, 0.12)
        }
        if (type === "tonal")
            return Theme.secondaryContainer
        // 柔和 danger 色罩——passion8 bg-destructive/10 + text-destructive
        if (type === "danger-outlined") {
            if (Theme.isDark)
                return control._mixOnto(Theme.surfaceContainerHighest, Theme.danger, 0.22)
            return control._mixOnto(Theme.surfaceContainerLowest, Theme.danger, 0.10)
        }
        // Outlined 是真正的描边次级按钮：中性底板 + 1px outline，和 tonal 拉开
        if (type === "outlined")
            return Theme.surfaceContainerLowest
        if (type === "elevated")
            return Theme.surfaceContainerLowest
        if (type === "text")
            return "transparent"
        if (type === "danger")
            return Theme.danger
        return Theme.primary
    }

    /** 悬停/按下时把墨色混进底板——单一不透明色，一次绘制。 */
    function _stateMix(base, ink, t) {
        if (t <= 0.001 || base.a < 0.01)
            return base
        return control._mixOnto(base, ink, t)
    }

    readonly property color _stateInk: {
        if (type === "danger")
            return Theme.onDangerColor
        if (type === "filled")
            return Theme.onPrimaryColor
        if (type === "tonal")
            return Theme.onSecondaryContainerColor
        if (type === "danger-outlined")
            return Theme.danger
        return Theme.primary
    }

    readonly property real _stateAmount: {
        if (!control.interactive)
            return 0
        // 实心底板：浅墨色罩；软底板：略强一点才读得清
        var press = control.isSolid ? 0.10 : 0.12
        var hover = control.isSolid ? 0.06 : 0.08
        if (control.type === "outlined" || control.type === "danger-outlined") {
            press = 0.08
            hover = 0.05
        }
        if (control.isPressed)
            return press
        if (control.isHovered)
            return hover
        if (control.showFocusRing && control.type !== "text")
            return 0.05
        return 0
    }

    property color containerColor: {
        var c = control._baseContainer
        if (!control.enabled)
            return c
        if (control.type === "text")
            return c
        // 把悬停/按下烘进一次不透明填充——不再叠半透明底板
        if (control._stateAmount > 0 && c.a > 0.01)
            return control._stateMix(c, control._stateInk, control._stateAmount)
        return c
    }

    Behavior on containerColor {
        enabled: Theme.animationEnabled
        ColorAnimation { duration: Theme.motionShortMs; easing.type: Easing.OutQuad }
    }

    property color contentColor: {
        if (!enabled) {
            // 深色实心主按钮（开始执行）以前叠 onSurface@12% 底板
            // + onSurface@38% 墨色——两边都接近炭黑，播放图标
            // 会消失。禁用底板上保留可读的弱化文字。
            if (Theme.isDark && (type === "filled" || type === "danger" || type === "tonal"))
                return Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                               Theme.onSurfaceColor.b, 0.62)
            return Qt.rgba(Theme.onSurfaceColor.r, Theme.onSurfaceColor.g,
                           Theme.onSurfaceColor.b, 0.38)
        }
        if (type === "tonal")
            return Theme.onSecondaryContainerColor
        if (type === "text")
            return textColor
        if (type === "elevated" || type === "outlined")
            return Theme.onPrimaryTintColor
        if (type === "danger-outlined")
            return Theme.danger
        if (type === "danger")
            return Theme.onDangerColor
        return Theme.onPrimaryColor
    }

    // SoftShadow 宿主就是底板本身（单个圆角矩形）
    SoftShadow {
        source: plate
        level: {
            if (!control.enabled)
                return 0
            if (control.type === "elevated") {
                if (control.isPressed)
                    return 1
                if (control.isHovered)
                    return 3
                return 2
            }
            // 实心 / 软填充：静止保持平贴，只悬停时抬一级
            if (control.isHovered && !control.isPressed
                    && (control.type === "filled"
                        || control.type === "tonal"
                        || control.type === "danger")) {
                return 1
            }
            return 0
        }
        compact: true
    }

    // ── 单层底板（一次填充，平滑圆弧抗锯齿）─────────────────────────────
    // 实心软按钮用 Rectangle + antialiasing 比双 ShapePath 圆弧更稳；
    // 不要第二条路径把圆角切成面。
    Rectangle {
        id: plate
        anchors.fill: parent
        radius: control._radius
        // text：没有实心底板（悬停用兄弟色罩）。实心类型：一次填充。
        color: control.type === "text" ? "transparent" : control.containerColor
        visible: control.type !== "text"
        antialiasing: true
        smooth: true
        border.width: control.type === "outlined" ? 1 : 0
        border.color: {
            if (control.type !== "outlined")
                return "transparent"
            if (!control.enabled)
                return Qt.rgba(Theme.outlineVariant.r, Theme.outlineVariant.g,
                               Theme.outlineVariant.b, 0.55)
            if (control.showFocusRing)
                return Theme.accent
            return Theme.isHovered ? Theme.accent : Theme.outline
        }
    }

    // 顶部缎面高光 + 底部收边（与底板同圆角，一次渐变覆盖，不加描边）
    Rectangle {
        anchors.fill: parent
        radius: control._radius
        visible: control.showSheen
                 && (control.type === "filled"
                     || control.type === "danger"
                     || (control.type === "tonal" && Theme.isDark))
        opacity: control.enabled ? (control.isPressed ? 0.55 : 1.0) : 0
        antialiasing: true
        smooth: true
        border.width: 0
        z: 0.4
        gradient: Gradient {
            GradientStop { position: 0.00; color: Theme.sheenLight }
            GradientStop {
                position: 0.14
                color: Qt.rgba(1, 1, 1, Theme.isDark ? 0.025 : 0.03)
            }
            GradientStop { position: 0.56; color: Qt.rgba(1, 1, 1, 0) }
            GradientStop { position: 1.00; color: Theme.sheenShade }
        }
        Behavior on opacity {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: 90 }
        }
    }

    // text 类型的悬停底板（弱化表面，不是透明底上的墨色毛边）
    Rectangle {
        anchors.fill: parent
        radius: control._radius
        visible: control.type === "text" && control.interactive
        color: {
            var base = Theme.surfaceContainerHigh
            return control._mixOnto(base, control._stateInk, 0.14)
        }
        opacity: control.isPressed ? 1.0 : (control.isHovered || control.showFocusRing ? 0.85 : 0)
        antialiasing: true
        smooth: true
        border.width: 0
        Behavior on opacity {
            enabled: Theme.animationEnabled
            NumberAnimation { duration: 90 }
        }
        z: 0
    }

    // 可选软墨色（默认关闭）
    Rectangle {
        id: softInk
        visible: control.useRipple
        width: Math.min(control.width, control.height) * 1.15
        height: width
        radius: width / 2
        color: control._stateInk
        opacity: 0
        x: 0
        y: 0
        z: 0
        scale: 0.4
    }

    SequentialAnimation {
        id: inkAnim
        ParallelAnimation {
            NumberAnimation {
                target: softInk
                property: "opacity"
                from: 0.14
                to: 0
                duration: Theme.motionMediumMs
                easing.type: Easing.OutQuad
            }
            NumberAnimation {
                target: softInk
                property: "scale"
                from: 0.4
                to: 1.0
                duration: Theme.motionMediumMs
                easing.type: Easing.OutCubic
            }
        }
    }

    FocusGlow {
        active: control.showFocusRing && control.enabled
        radius: control._radius
        pad: 5
        showRing: true
    }

    Row {
        id: contentRow
        anchors.centerIn: parent
        spacing: control.iconOnly ? 0 : Theme.space2
        z: 1
        anchors.verticalCenterOffset: control.isPressed && control.interactive ? 1 : 0
        opacity: control.loading ? 0.92 : 1

        Item {
            visible: control.loading
                     || (control._hasIcon
                         && (control.iconOnly || control.iconPosition !== "trailing"))
            width: control._iconPx
            height: control._iconPx
            anchors.verticalCenter: parent.verticalCenter

            Item {
                id: spinner
                visible: control.loading
                anchors.fill: parent
                RotationAnimation on rotation {
                    running: control.loading && Theme.animationEnabled
                    from: 0
                    to: 360
                    duration: 850
                    loops: Animation.Infinite
                }
                Rectangle {
                    anchors.fill: parent
                    radius: width / 2
                    color: "transparent"
                    border.width: 2
                    border.color: control.contentColor
                    opacity: 0.22
                }
                Canvas {
                    id: spinArc
                    anchors.fill: parent
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.reset()
                        var cx = width / 2, cy = height / 2
                        var r = Math.min(width, height) / 2 - 1.5
                        ctx.beginPath()
                        ctx.arc(cx, cy, r, -Math.PI / 2, Math.PI * 0.55, false)
                        ctx.strokeStyle = control.contentColor
                        ctx.lineWidth = 2
                        ctx.lineCap = "round"
                        ctx.stroke()
                    }
                    Connections {
                        target: control
                        function onContentColorChanged() { spinArc.requestPaint() }
                        function onLoadingChanged() { if (control.loading) spinArc.requestPaint() }
                    }
                    Component.onCompleted: requestPaint()
                }
            }

            AppIcon {
                visible: !control.loading && control._hasIcon
                anchors.centerIn: parent
                name: control.icon
                glyph: control.iconGlyph
                size: control._iconPx
                color: control.contentColor
                dimWhenDisabled: false
            }
        }

        Text {
            id: label
            anchors.verticalCenter: parent.verticalCenter
            text: control.loading && control.text.length === 0 ? qsTr("…") : control.text
            visible: !control.iconOnly && text.length > 0
            color: control.contentColor
            font.pixelSize: control._fontPx
            font.weight: Font.DemiBold
            Behavior on color {
                enabled: Theme.animationEnabled
                ColorAnimation { duration: Theme.motionShortMs }
            }
        }

        Item {
            visible: !control.loading && !control.iconOnly
                     && control._hasIcon
                     && control.iconPosition === "trailing"
            width: control._iconPx
            height: control._iconPx
            anchors.verticalCenter: parent.verticalCenter

            AppIcon {
                anchors.verticalCenter: parent.verticalCenter
                x: (parent.width - width) / 2
                   + (control.isHovered && control.interactive ? 2 : 0)
                name: control.icon
                glyph: control.iconGlyph
                size: control._iconPx
                color: control.contentColor
                dimWhenDisabled: false
                Behavior on x {
                    enabled: Theme.animationEnabled
                    NumberAnimation {
                        duration: Theme.motionShortMs
                        easing.type: Easing.OutCubic
                    }
                }
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        enabled: control.interactive
        hoverEnabled: true
        cursorShape: control.interactive ? Qt.PointingHandCursor : Qt.ArrowCursor
        onEntered: control.isHovered = true
        onExited: {
            control.isHovered = false
            control.isPressed = false
        }
        onPressed: function (mouse) {
            control._fromPointer = true
            control.showFocusRing = false
            control.isPressed = true
            if (control.useRipple && Theme.animationEnabled) {
                softInk.scale = 0.4
                softInk.x = mouse.x - softInk.width / 2
                softInk.y = mouse.y - softInk.height / 2
                inkAnim.restart()
            }
        }
        onReleased: {
            control.isPressed = false
            control._fromPointer = false
        }
        onCanceled: {
            control.isPressed = false
            control.isHovered = false
            control._fromPointer = false
        }
        onClicked: {
            control._fromPointer = true
            control.showFocusRing = false
            control.clicked()
            control._fromPointer = false
        }
    }

    Keys.onReturnPressed: if (interactive) clicked()
    Keys.onEnterPressed: if (interactive) clicked()
    Keys.onSpacePressed: if (interactive) clicked()
}
