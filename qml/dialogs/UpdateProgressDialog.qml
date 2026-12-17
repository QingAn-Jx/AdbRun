import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/** 非阻断的更新下载进度覆盖层。 */
Item {
    id: root
    anchors.fill: parent
    visible: opacity > 0.01
    opacity: open ? 1 : 0
    z: 1300

    property bool open: false
    property string title: qsTr("下载更新")
    property string message: qsTr("正在下载安装包…")
    property real progress: 0  // 0..1, -1 indeterminate
    property bool canCancel: true
    property bool done: false
    property bool success: false
    property bool showInstallAction: true

    signal cancelRequested()
    signal closeRequested()
    signal installRequested()

    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionShortMs }
    }

    function showProgress(opts) {
        opts = opts || {}
        title = opts.title || qsTr("下载更新")
        message = opts.message || qsTr("正在下载安装包…")
        progress = opts.progress !== undefined ? opts.progress : -1
        canCancel = opts.canCancel !== undefined ? !!opts.canCancel : true
        showInstallAction = opts.showInstallAction !== undefined ? !!opts.showInstallAction : true
        done = false
        success = false
        open = true
    }

    function setProgress(received, total) {
        if (total > 0)
            progress = Math.max(0, Math.min(1, received / total))
        else
            progress = -1
        if (total > 0) {
            message = qsTr("已下载 %1 / %2")
                     .arg(_fmtBytes(received))
                     .arg(_fmtBytes(total))
        }
    }

    function finish(ok, msg) {
        done = true
        success = !!ok
        message = msg || (ok ? qsTr("下载完成") : qsTr("下载失败"))
        progress = ok ? 1 : progress
        canCancel = false
    }

    function close() {
        open = false
    }

    function _fmtBytes(n) {
        n = Number(n) || 0
        if (n < 1024)
            return n + " B"
        if (n < 1024 * 1024)
            return (n / 1024).toFixed(1) + " KB"
        return (n / (1024 * 1024)).toFixed(1) + " MB"
    }

    MouseArea {
        anchors.fill: parent
        enabled: root.open
        hoverEnabled: true
        acceptedButtons: Qt.AllButtons
        preventStealing: true
        onClicked: { /* 吞掉点击 */ }
    }
    Rectangle {
        anchors.fill: parent
        color: Theme.scrim
        opacity: root.open ? 1 : 0
    }

    SoftShadow {
        source: card
        level: Theme.elevRaised
    }

    Rectangle {
        id: card
        width: Math.min(Math.max(320, parent.width - Theme.space8), 520)
        // 高度限制在视口内；内容较短，通常能放下
        height: Math.min(parent.height - Theme.space8,
                         Math.max(160, col.implicitHeight + Theme.space5 * 2))
        anchors.centerIn: parent
        radius: Theme.shapeMd + 2
        color: Theme.surfaceContainerLowest
        scale: root.open ? 1 : 0.94
        opacity: root.open ? 1 : 0
        border.width: 0
        clip: true

        ColumnLayout {
            id: col
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.space5
            width: parent.width - Theme.space5 * 2
            spacing: Theme.space3

            Text {
                text: root.title
                color: Theme.onSurfaceColor
                font.pixelSize: Theme.fontHeadline
                font.weight: Font.Bold
                Layout.fillWidth: true
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WrapAnywhere
                text: root.message
                color: Theme.onSurfaceVariantColor
                font.pixelSize: Theme.fontBody
            }
            AppProgressBar {
                Layout.fillWidth: true
                value: root.progress < 0 ? 0 : root.progress
                indeterminate: root.progress < 0 && !root.done
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: Theme.space2
                Item { Layout.fillWidth: true }
                AppButton {
                    visible: root.canCancel && !root.done
                    type: "outlined"
                    text: qsTr("取消")
                    onClicked: root.cancelRequested()
                }
                AppButton {
                    visible: root.done && root.success && root.showInstallAction
                    type: "filled"
                    text: qsTr("退出并安装")
                    onClicked: root.installRequested()
                }
                AppButton {
                    visible: root.done
                    type: root.success && root.showInstallAction ? "outlined" : "filled"
                    text: root.success && root.showInstallAction ? qsTr("稍后") : qsTr("关闭")
                    onClicked: {
                        root.open = false
                        root.closeRequested()
                    }
                }
            }
        }
    }
}
