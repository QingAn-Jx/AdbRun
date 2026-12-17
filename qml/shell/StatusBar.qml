import QtQuick
import QtQuick.Layouts
import "../Controls"

/**
 * 工作区底部状态条：当前命令 · 状态文案 · 中断按钮 | ADB · 目标设备 · 定时
 * · 队列 · 循环进度 · 版本号。
 * 只负责展示和发出 interruptRequested()，具体停哪一路由 App.interruptCommand() 决定。
 */
Rectangle {
    id: root
    height: 28
    color: Theme.gradientEnabled
           ? "transparent"
           : (Theme.isDark ? Theme.surfaceContainerLow : Theme.windowActiveBackground)

    property string commandText: "—"
    property string stateText: "就绪"
    property string contextText: "ADB 待检测 · 等待 Shell"
    property string versionText: "v1.0.0"
    property bool commandRunning: false
    property bool canInterrupt: false
    property bool adbReady: false

    signal interruptRequested()

    readonly property bool busySelfCheck: App && App.selfCheckActive
    readonly property bool busyLoop: App && App.loopSendActive
    readonly property bool busyScheduled: App && App.scheduledSendActive
    readonly property bool shellWaiting: {
        var s = (root.stateText || "").toLowerCase()
        return s.indexOf("等待") >= 0 || s.indexOf("wait") >= 0
    }

    readonly property string runTone: {
        if (root.busySelfCheck)
            return "info"
        if (root.commandRunning || root.busyLoop || root.busyScheduled)
            return "warning"
        if (root.shellWaiting)
            return "neutral"
        return "success"
    }

    readonly property string adbTone: root.adbReady ? "success" : "warning"

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 1
        visible: !Theme.gradientEnabled
        color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(0, 0, 0, 0.04)
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 10
        spacing: 8

        Text {
            text: root.commandText
            color: Theme.onSurfaceColor
            font.pixelSize: Theme.fontCaption
            font.weight: Font.DemiBold
            elide: Text.ElideRight
            Layout.preferredWidth: Math.min(160, parent.width * 0.22)
            Layout.maximumWidth: 200
            Layout.alignment: Qt.AlignVCenter
            clip: true
        }

        Rectangle {
            width: 1
            height: 12
            color: Theme.outlineVariant
            Layout.alignment: Qt.AlignVCenter
            Layout.preferredWidth: 1
        }

        AppBadge {
            dot: true
            tone: root.runTone
            Layout.alignment: Qt.AlignVCenter
        }

        Text {
            text: root.stateText
            color: {
                if (root.runTone === "warning")
                    return Theme.warning
                if (root.runTone === "info")
                    return Theme.info
                if (root.runTone === "success" && !root.shellWaiting)
                    return Theme.success
                return Theme.onSurfaceVariantColor
            }
            font.pixelSize: Theme.fontCaption
            elide: Text.ElideRight
            Layout.maximumWidth: 88
            Layout.alignment: Qt.AlignVCenter
        }

        AppButton {
            visible: root.canInterrupt
                     || root.busyLoop
                     || root.busyScheduled
                     || root.busySelfCheck
            type: "text"
            size: "sm"
            icon: "stop"
            text: {
                if (root.busySelfCheck)
                    return qsTr("停自动化")
                if (root.busyLoop && !root.commandRunning)
                    return qsTr("停循环")
                if (root.busyScheduled && !root.commandRunning && !root.busyLoop)
                    return qsTr("停定时")
                return qsTr("中断")
            }
            implicitHeight: 22
            Layout.alignment: Qt.AlignVCenter
            Layout.maximumWidth: 96
            clip: true
            onClicked: {
                if (root.busySelfCheck && App && App.stopSelfCheck) {
                    App.stopSelfCheck()
                    return
                }
                if (root.busyLoop && !root.commandRunning && App && App.stopLoopSend) {
                    App.stopLoopSend()
                    return
                }
                if (root.busyScheduled && !root.commandRunning && App && App.cancelScheduledSend)
                    App.cancelScheduledSend()
                else
                    root.interruptRequested()
            }
        }

        Rectangle {
            width: 1
            height: 12
            color: Theme.outlineVariant
            Layout.alignment: Qt.AlignVCenter
            Layout.preferredWidth: 1
        }

        AppBadge {
            text: root.adbReady ? qsTr("ADB") : qsTr("无 ADB")
            tone: root.adbTone
            variant: "subtle"
            Layout.alignment: Qt.AlignVCenter
        }

        AppBadge {
            visible: App && App.defaultTargetSerial && App.deviceCount > 1
            text: App && App.defaultTargetSerial
                  ? qsTr("目标 %1").arg(App.defaultTargetSerial)
                  : ""
            tone: "primary"
            variant: "subtle"
            Layout.alignment: Qt.AlignVCenter
            Layout.maximumWidth: 180
        }

        AppBadge {
            visible: root.busyScheduled
            text: App && App.scheduledSendCount
                  ? qsTr("定时 %1").arg(App.scheduledSendCount)
                  : qsTr("定时")
            tone: "warning"
            variant: "subtle"
            Layout.alignment: Qt.AlignVCenter
            Layout.maximumWidth: 88
        }

        AppBadge {
            visible: App && App.queueLength > 0
            text: App && App.queueLength > 0
                  ? qsTr("队列 %1").arg(App.queueLength)
                  : ""
            tone: "warning"
            variant: "subtle"
            Layout.alignment: Qt.AlignVCenter
            Layout.maximumWidth: 76
        }

        Text {
            objectName: "statusContextText"
            text: root.busyLoop ? App.loopSendProgress : root.contextText
            color: Theme.onSurfaceVariantColor
            font.pixelSize: Theme.fontCaption
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.minimumWidth: 40
            Layout.alignment: Qt.AlignVCenter
            clip: true
        }

        Text {
            text: root.versionText
            color: Theme.onSurfaceVariantColor
            font.pixelSize: Theme.fontCaption
            Layout.alignment: Qt.AlignVCenter
            Layout.preferredWidth: implicitWidth
        }
    }
}
