import QtQuick
import QtQuick.Window

/**
 * 无边框标题栏（Fluent / qframelesswindow 做法）。
 * - 高度来自 Theme.titleBarHeight（紧凑桌面外壳约 32–40）
 * - 柔和的标题栏底板；栏下有安静的表面台阶（不加硬发丝线）
 * - 拖拽 / 双击最大化；尾部和 ─□× 不被拖拽盖住
 *
 * 布局（从左到右）：图标 | 标题 | leading（菜单）| （弹性空白）| trailing | windowButtons
 * 内部树写在显式的 `data: [...]` 里，默认属性只接收 trailing。
 * leadingArea：菜单栏等「跟标题」的控件挂这里（z 高于拖拽带）。
 */
Item {
    id: root
    property string title: ""
    property string subtitle: ""
    property var targetWindow: null
    property bool showIcon: true
    /**
     * 标题旁的应用标记。优先用产品图标 / 品牌资源。
     * 为空则回退到字母（没有后端的演示外壳）。
     */
    property url iconSource: ""
    /**
     * 外层窗口顶角圆角（DWM 约 8，或 QML chromeRadius）。
     * 用在关闭按钮悬停上，红色罩色跟着圆弧走。
     */
    property real windowCornerRadius: 0

    default property alias trailing: trailingHost.data
    /** 标题右侧、窗控左侧之间的主菜单区（外部可 parent 到此，或写入 leading:） */
    readonly property alias leadingArea: leadingHost
    property alias leading: leadingHost.data

    readonly property bool maximized: {
        if (!targetWindow)
            return false
        var v = targetWindow.visibility
        return v === Window.Maximized
            || v === Window.FullScreen
            || v === 4
            || v === 5
    }

    // 右侧外壳宽度：trailing + 间隙 + 3 个标题栏按钮宽
    readonly property real captionBtnW: 46
    readonly property real rightChromeWidth:
        Math.max(trailingHost.childrenRect.width, trailingHost.width) + 8 + captionBtnW * 3

    readonly property int iconLogicalPx: 16
    readonly property real iconDpr: {
        if (targetWindow && targetWindow.devicePixelRatio > 0)
            return targetWindow.devicePixelRatio
        return Screen.devicePixelRatio > 0 ? Screen.devicePixelRatio : 1
    }
    readonly property int iconRasterPx: Math.max(
        iconLogicalPx * 2,
        Math.ceil(iconLogicalPx * iconDpr * 2)
    )

    height: Theme.titleBarHeight
    // 不要用矩形裁切关闭按钮的悬停圆弧（方裁切会把圆角重新切尖）
    clip: false

    /**
     * 霓虹欢迎舞台时，标题栏跟暗色 chrome（即使 Theme 尚未切到 dark）。
     * App 为产品 context property；没有 App 上下文时保持 Theme 分支。
     */
    readonly property bool neonChrome: {
        if (typeof App === "undefined" || !App)
            return false
        return App.openTabCount === 0 && App.welcomeSkin === "neon"
    }

    data: [
        // 标题栏底板——DWM ROUND 下保持方角（操作系统裁 HWND）。
        // 只有关闭按钮悬停用 windowCornerRadius 做右上圆弧。
        Rectangle {
            anchors.fill: parent
            color: {
                if (root.neonChrome)
                    return Qt.rgba(0.06, 0.08, 0.14, 1)
                return Theme.isDark
                       ? Theme.surfaceContainerLow
                       : Theme.windowActiveBackground
            }
            border.width: 0
        },

        // 标题栏下方的安静表面台阶（很轻的分隔，不是硬发丝线）。
        Rectangle {
            id: captionDivider
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            z: 5
            color: {
                if (root.neonChrome)
                    return Qt.rgba(0.55, 0.68, 1.0, 0.10)
                return Theme.isDark
                       ? Qt.rgba(1, 1, 1, 0.05)
                       : Qt.rgba(0, 0, 0, 0.04)
            }
        },

        // 只在左侧/中间条上拖拽（兄弟几何——不做跨树锚点）
        // leading（菜单）z 更高，不抢拖拽；标题字本身不接收事件
        MouseArea {
            id: dragArea
            z: 1
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            width: Math.max(80, parent.width - root.rightChromeWidth)
            acceptedButtons: Qt.LeftButton
            onPressed: {
                if (root.targetWindow)
                    root.targetWindow.startSystemMove()
            }
            onDoubleClicked: root.toggleMaximize()
        },

        // 左侧：图标 + 标题（不交互；按下交给拖拽）
        Row {
            id: leftRow
            z: 0
            anchors.left: parent.left
            anchors.leftMargin: Theme.space3
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.space2
            height: parent.height
            enabled: false

            // 应用图标：产品传入 iconSource（站点图标）；演示保留字母标记
            Item {
                visible: root.showIcon
                width: root.iconLogicalPx
                height: root.iconLogicalPx
                anchors.verticalCenter: parent.verticalCenter

                Image {
                    id: appIconImage
                    anchors.fill: parent
                    visible: root.iconSource.toString().length > 0 && status === Image.Ready
                    source: root.iconSource
                    sourceSize.width: root.iconRasterPx
                    sourceSize.height: root.iconRasterPx
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    asynchronous: false
                    mipmap: false
                }

                Rectangle {
                    anchors.fill: parent
                    visible: !appIconImage.visible
                    radius: 4
                    color: Theme.primaryContainer
                    Text {
                        anchors.centerIn: parent
                        text: "B"
                        color: Theme.onPrimaryContainerColor
                        font.pixelSize: 9
                        font.weight: Font.Bold
                    }
                }
            }

            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 0
                width: Math.min(280, Math.max(48, dragArea.width - 36))

                Text {
                    text: root.title
                    color: root.neonChrome
                           ? Qt.rgba(0.93, 0.95, 0.98, 0.96)
                           : Theme.onSurfaceColor
                    font.pixelSize: Theme.fontCaption
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                    width: parent.width
                    // 没有副标题时单行标题；纵向更紧
                    height: root.subtitle.length > 0
                            ? implicitHeight
                            : Math.min(implicitHeight, root.height - 4)
                    verticalAlignment: Text.AlignVCenter
                }
                // 双层副标题：离开层淡出，进入层落定——没有硬切
                Item {
                    id: subtitleHost
                    width: parent.width
                    height: Math.max(subtitleA.implicitHeight, subtitleB.implicitHeight)
                    visible: root.subtitle.length > 0 || subtitleA.opacity > 0.02 || subtitleB.opacity > 0.02
                    clip: true

                    property bool useA: true
                    property string liveSubtitle: root.subtitle

                    function applySubtitle(next) {
                        if (next === liveSubtitle)
                            return
                        if (!Theme.animationEnabled || next.length === 0 || liveSubtitle.length === 0) {
                            // 首次绘制、空文本或减少动效时立刻切换
                            subtitleCrossfade.stop()
                            liveSubtitle = next
                            if (useA) {
                                subtitleA.text = next
                                subtitleA.opacity = next.length ? 1 : 0
                                subtitleB.opacity = 0
                            } else {
                                subtitleB.text = next
                                subtitleB.opacity = next.length ? 1 : 0
                                subtitleA.opacity = 0
                            }
                            return
                        }

                        // 交叉淡入：离开层保留旧文字；进入层接新文字
                        var outLabel = useA ? subtitleA : subtitleB
                        var inLabel = useA ? subtitleB : subtitleA
                        inLabel.text = next
                        inLabel.opacity = 0
                        liveSubtitle = next
                        useA = !useA
                        subtitleCrossfade.stop()
                        crossOut.target = outLabel
                        crossIn.target = inLabel
                        subtitleCrossfade.start()
                    }

                    Connections {
                        target: root
                        function onSubtitleChanged() {
                            subtitleHost.applySubtitle(root.subtitle)
                        }
                    }

                    Component.onCompleted: {
                        subtitleA.text = root.subtitle
                        subtitleA.opacity = root.subtitle.length ? 1 : 0
                        subtitleB.opacity = 0
                        liveSubtitle = root.subtitle
                    }

                    Text {
                        id: subtitleA
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        color: root.neonChrome
                               ? Qt.rgba(0.70, 0.78, 1.0, 0.55)
                               : Theme.onSurfaceVariantColor
                        font.pixelSize: 10
                        elide: Text.ElideRight
                        opacity: 0
                    }
                    Text {
                        id: subtitleB
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        color: root.neonChrome
                               ? Qt.rgba(0.70, 0.78, 1.0, 0.55)
                               : Theme.onSurfaceVariantColor
                        font.pixelSize: 10
                        elide: Text.ElideRight
                        opacity: 0
                    }

                    ParallelAnimation {
                        id: subtitleCrossfade
                        NumberAnimation {
                            id: crossOut
                            property: "opacity"
                            to: 0
                            duration: Math.max(90, Math.round(Theme.motionShortMs * 0.75))
                            easing.type: Easing.OutQuad
                        }
                        NumberAnimation {
                            id: crossIn
                            property: "opacity"
                            to: 1
                            duration: Theme.motionShortMs
                            easing.type: Easing.OutCubic
                        }
                    }
                }
            }
        },

        // 前置外壳：应用菜单挨着标题（不挤进窗口按钮）
        Item {
            id: leadingHost
            z: 4
            anchors.left: leftRow.right
            anchors.leftMargin: Theme.space2
            anchors.verticalCenter: parent.verticalCenter
            // 限制最大宽度，避免挤掉中间拖拽区 / 右侧窗控
            width: Math.max(childrenRect.width, 0)
            height: Math.max(childrenRect.height, 28)
            // 可选：外部 parent 到 leadingArea，或写入 leading:（如菜单按钮）
        },

        // 右侧一簇：trailing + 窗口按钮（在拖拽之上）
        // 用整栏高度，让 ─□× 和胶囊共用同一纵向度量
        Item {
            id: rightCluster
            z: 3
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            width: trailingHost.width + 8 + windowButtons.width

            Item {
                id: trailingHost
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                // 尺寸跟随 trailing 内容；宿主在整段标题栏高度里居中
                width: Math.max(childrenRect.width, 0)
                height: Math.max(childrenRect.height, 24)
            }

            Row {
                id: windowButtons
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                spacing: 0

                WindowButton {
                    kind: "min"
                    width: root.captionBtnW
                    height: root.height
                    onClicked: if (root.targetWindow) root.targetWindow.showMinimized()
                }
                WindowButton {
                    kind: "max"
                    width: root.captionBtnW
                    height: root.height
                    isMaximized: root.maximized
                    onClicked: root.toggleMaximize()
                }
                WindowButton {
                    kind: "close"
                    width: root.captionBtnW
                    height: root.height
                    isMaximized: root.maximized
                    topRightRadius: root.maximized ? 0 : root.windowCornerRadius
                    onClicked: if (root.targetWindow) root.targetWindow.close()
                }
            }
        }
    ]

    function toggleMaximize() {
        if (!targetWindow)
            return
        if (maximized)
            targetWindow.showNormal()
        else
            targetWindow.showMaximized()
    }
}
