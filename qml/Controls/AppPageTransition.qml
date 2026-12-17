import QtQuick
import QtQuick.Layouts

/*
 * 桌面外壳可复用的页面过渡宿主。
 *
 * currentIndex 立刻反映导航状态，displayIndex 要等离开页淡出后才切换。
 * 大内容区因此保持安静：没有轮播滑动，只有一小段纵向漂移和微缩放。
 */
Item {
    id: control

    property int currentIndex: 0
    /** StackLayout 实际显示的页；过渡中可能落后于 currentIndex。 */
    property int displayIndex: currentIndex
    /** 进行中过渡的目标下标。 */
    property int pendingIndex: currentIndex
    /** +1 从下方进入；-1 从上方进入。 */
    property int moveDir: 1
    property bool handoffActive: false
    property real contentOpacity: 1
    property real contentY: 0
    property real contentScale: 1
    property int transitionGen: 0
    property int activeGen: 0
    /** 工作台页面直接切；只在演示 / 营销外壳里保持为 true。 */
    property bool animated: true
    /** 立刻换页，再把新页淡入。避免等离开动画，菜单点击就不会觉得慢半拍。 */
    property bool enterOnly: false

    property real enterDrift: 8
    property real exitDrift: 4
    property real enterScaleFrom: 0.995
    property real exitScaleTo: 0.997

    readonly property int exitMs: Math.max(90, Theme.motionShortMs - 40)
    readonly property int enterMs: enterOnly ? Theme.motionShortMs : Theme.motionMediumMs
    readonly property bool animRunning: pageExitAnim.running || pageEnterAnim.running
    readonly property bool transitioning: handoffActive

    default property alias pages: pageStack.data

    // 只在过渡中裁切。空闲时 PageShell / AppCard 的 SoftShadow 会伸出底板；
    // 一直裁切会让菜单页看起来像方角的硬灰板
    // （轴对齐裁切会吃掉圆角抬升）。
    clip: animRunning

    onCurrentIndexChanged: {
        if (currentIndex === displayIndex && !animRunning)
            return
        transitionTo(displayIndex, currentIndex)
    }

    Connections {
        target: Theme
        function onAnimationEnabledChanged() {
            if (!Theme.animationEnabled && control.handoffActive)
                control.snapTo(control.currentIndex)
        }
    }

    function resetPose() {
        contentOpacity = 1
        contentY = 0
        contentScale = 1
        handoffActive = false
    }

    function stopAllAnims() {
        // 停动画前先作废还在飞的 onFinished 回调。
        transitionGen++
        pageExitAnim.stop()
        pageEnterAnim.stop()
    }

    function snapTo(index) {
        stopAllAnims()
        pendingIndex = index
        displayIndex = index
        resetPose()
    }

    function beginEnter(gen) {
        if (gen !== transitionGen)
            return
        activeGen = gen
        displayIndex = pendingIndex
        contentY = enterDrift * moveDir
        contentScale = enterScaleFrom
        contentOpacity = 0
        pageEnterAnim.start()
    }

    function transitionTo(fromIndex, toIndex) {
        if (fromIndex === toIndex && !animRunning)
            return

        var directionAnchor = animRunning ? pendingIndex : fromIndex
        moveDir = toIndex >= directionAnchor ? 1 : -1
        pendingIndex = toIndex

        // 懒加载页第一次进入时，Loader 在透明度 0 时编译，
        // 整个工作台会闪一下画布。这类交接直接切过去。
        var incoming = pageStack.children.length > toIndex ? pageStack.children[toIndex] : null
        var incomingCold = false
        if (incoming && incoming.hasOwnProperty("status")) {
            incomingCold = !incoming.item || incoming.status !== Loader.Ready
        }

        if (!control.animated || !Theme.animationEnabled || incomingCold) {
            snapTo(toIndex)
            return
        }

        stopAllAnims()
        var gen = transitionGen
        activeGen = gen
        handoffActive = true

        if (control.enterOnly) {
            displayIndex = toIndex
            contentY = enterDrift * moveDir
            contentScale = 1
            contentOpacity = 0.88
            pageEnterAnim.start()
            return
        }

        var alreadyTransparent = contentOpacity < 0.15
        if (alreadyTransparent) {
            beginEnter(gen)
            return
        }

        pageExitAnim.start()
    }

    ParallelAnimation {
        id: pageExitAnim
        onFinished: {
            if (control.activeGen !== control.transitionGen)
                return
            control.beginEnter(control.transitionGen)
        }

        NumberAnimation {
            target: control
            property: "contentOpacity"
            to: 0.72
            duration: control.exitMs
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            target: control
            property: "contentY"
            to: -control.exitDrift * control.moveDir
            duration: control.exitMs
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            target: control
            property: "contentScale"
            to: control.exitScaleTo
            duration: control.exitMs
            easing.type: Easing.OutCubic
        }
    }

    ParallelAnimation {
        id: pageEnterAnim
        onFinished: {
            if (control.activeGen === control.transitionGen)
                control.resetPose()
        }

        NumberAnimation {
            target: control
            property: "contentOpacity"
            to: 1
            duration: control.enterMs
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            target: control
            property: "contentY"
            to: 0
            duration: control.enterMs
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            target: control
            property: "contentScale"
            to: 1
            duration: control.enterMs
            easing.type: Easing.OutCubic
        }
    }

    StackLayout {
        id: pageStack
        anchors.fill: parent
        currentIndex: control.displayIndex
        opacity: control.contentOpacity

        transform: [
            Scale {
                origin.x: pageStack.width / 2
                origin.y: pageStack.height / 2
                xScale: control.contentScale
                yScale: control.contentScale
            },
            Translate { y: control.contentY }
        ]
    }
}
