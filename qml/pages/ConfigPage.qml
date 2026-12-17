import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 设置工作台，管理页布局沿用旧 Widgets 版（旧窗口已移除）：
 * 页头 · 分区卡片，卡片里是操作行（标题 + 说明 | 按钮）。
 */
Item {
    id: root

    signal openHighlightRules()

    PageShell {
        anchors.fill: parent

        PageHero {
            Layout.fillWidth: true
            title: qsTr("设置")
            subtitle: qsTr("运行维护、终端安全与配置迁移放在一个页面里")
            icon: "settings"
            iconTone: "info"

            Row {
                spacing: 6
                StatPill {
                    label: qsTr("版本")
                    value: App ? App.appVersion : "—"
                    tone: "info"
                    emphasized: true
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Flickable {
                id: flick
                anchors.fill: parent
                // 内缩一圈，避免最后几张卡片的 SoftShadow 画到底板外面
                anchors.leftMargin: 2
                anchors.rightMargin: 2
                anchors.bottomMargin: 2
                contentWidth: width
                contentHeight: col.implicitHeight + 40
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                boundsMovement: Flickable.StopAtBounds
                flickableDirection: Flickable.VerticalFlick
                // 到顶或到底就停住，不再回弹。
                rebound: Transition {}
                interactive: contentHeight > height + 1
                maximumFlickVelocity: 2800
                flickDeceleration: 3000

                // 压住高分辨率滚轮或触控板留下的越界滚动。
                onContentYChanged: {
                    var maxY = Math.max(0, contentHeight - height)
                    if (contentY < 0)
                        contentY = 0
                    else if (contentY > maxY)
                        contentY = maxY
                }

                ColumnLayout {
                    id: col
                    width: Math.min(parent.width - 32, 760)
                    x: Math.max(16, (parent.width - width) / 2)
                    y: 14
                    spacing: Theme.space3

                // ── 运行维护 ──
                AppCard {
                    Layout.fillWidth: true
                    title: qsTr("运行维护")
                    subtitle: qsTr("ADB、会话与本地目录")
                    headerIcon: "cpu"
                    headerIconColor: Theme.accent
                    padding: Theme.space4
                    contentSpacing: 0

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0

                        SettingRow {
                            title: qsTr("无线 ADB IP")
                            description: qsTr("给 {{adb_ip}} / {{adb_endpoint}} 使用；可填 192.168.1.10 或 192.168.1.10:5555。留空时会从当前默认无线设备解析。")
                            showDivider: true

                            AppTextField {
                                id: adbIpPlaceholderField
                                width: 300
                                height: implicitHeight
                                compact: true
                                showClear: true
                                placeholder: "192.168.1.10:5555"
                                text: App ? App.adbIpPlaceholder : ""
                                onTextChanged: adbIpPlaceholderSaveTimer.restart()
                                onAccepted: {
                                    adbIpPlaceholderSaveTimer.stop()
                                    if (App && App.setAdbIpPlaceholder)
                                        App.setAdbIpPlaceholder(text)
                                }

                                Timer {
                                    id: adbIpPlaceholderSaveTimer
                                    interval: 500
                                    repeat: false
                                    onTriggered: {
                                        if (App && App.setAdbIpPlaceholder)
                                            App.setAdbIpPlaceholder(adbIpPlaceholderField.text)
                                    }
                                }
                            }
                            Connections {
                                target: App
                                function onAdbIpPlaceholderChanged() {
                                    adbIpPlaceholderField.text = App ? App.adbIpPlaceholder : ""
                                }
                            }
                        }
                        ConfigActionRow {
                            title: qsTr("检测 ADB")
                            body: qsTr("重新读取系统 PATH / SDK 环境，再探测本机 ADB 并刷新设备。")
                            buttonText: qsTr("开始检测")
                            buttonIcon: "search"
                            buttonType: "tonal"
                            onClicked: if (App && App.detectAdb) App.detectAdb()
                        }
                        ConfigActionRow {
                            title: qsTr("日志目录")
                            body: App && App.logsPath
                                  ? qsTr("每次会话单独一份日志：") + App.logsPath
                                  : qsTr("打开本地日志目录，方便查看和归档运行记录。")
                            buttonText: qsTr("打开目录")
                            buttonIcon: "folder-open"
                            buttonType: "text"
                            showDivider: false
                            onClicked: if (App && App.openLogsDir) App.openLogsDir()
                        }
                    }
                }

                // ── 终端发送前缀 ──
                AppCard {
                    Layout.fillWidth: true
                    title: qsTr("终端发送前缀")
                    subtitle: qsTr("识别命令名和两条发送前缀")
                    headerIcon: "code"
                    headerIconColor: Theme.violet
                    padding: Theme.space4
                    contentSpacing: 0

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0

                        SettingRow {
                            title: qsTr("识别命令名")
                            description: qsTr("逗号分隔，用于自动补 -s")
                            showDivider: true

                            AppTextField {
                                id: commandPrefixNamesField
                                width: 300
                                height: implicitHeight
                                compact: true
                                showClear: false
                                placeholder: "adb"
                                text: App ? App.commandPrefixNames : "adb"
                                onTextChanged: commandPrefixNamesSaveTimer.restart()
                                onAccepted: {
                                    commandPrefixNamesSaveTimer.stop()
                                    if (App && App.setCommandPrefixNames)
                                        App.setCommandPrefixNames(text)
                                }

                                Timer {
                                    id: commandPrefixNamesSaveTimer
                                    interval: 500
                                    repeat: false
                                    onTriggered: {
                                        if (App && App.setCommandPrefixNames)
                                            App.setCommandPrefixNames(commandPrefixNamesField.text)
                                    }
                                }
                            }
                            Connections {
                                target: App
                                function onCommandPrefixNamesChanged() {
                                    commandPrefixNamesField.text = App ? App.commandPrefixNames : "adb"
                                }
                            }
                        }
                        SettingRow {
                            title: qsTr("快捷前缀 1")
                            description: qsTr("开启后显示在终端顶栏")
                            showDivider: true

                            Row {
                                spacing: Theme.space3
                                height: Math.max(sendPrefix1Switch.implicitHeight, sendPrefix1TextField.implicitHeight)

                                AppSwitch {
                                    id: sendPrefix1Switch
                                    anchors.verticalCenter: parent.verticalCenter
                                    checked: App ? App.sendPrefix1Enabled : false
                                    onToggled: function(value) {
                                        if (App && App.setSendPrefix1Enabled)
                                            App.setSendPrefix1Enabled(value)
                                    }
                                }
                                AppTextField {
                                    id: sendPrefix1TextField
                                    width: 240
                                    height: implicitHeight
                                    anchors.verticalCenter: parent.verticalCenter
                                    compact: true
                                    enabled: sendPrefix1Switch.checked
                                    showClear: false
                                    placeholder: "adb shell"
                                    text: App ? App.sendPrefix1Text : "adb shell"
                                    onTextChanged: sendPrefix1TextSaveTimer.restart()
                                    onAccepted: {
                                        sendPrefix1TextSaveTimer.stop()
                                        if (App && App.setSendPrefix1Text)
                                            App.setSendPrefix1Text(text)
                                    }

                                    Timer {
                                        id: sendPrefix1TextSaveTimer
                                        interval: 500
                                        repeat: false
                                        onTriggered: {
                                            if (App && App.setSendPrefix1Text)
                                                App.setSendPrefix1Text(sendPrefix1TextField.text)
                                        }
                                    }
                                }
                                Connections {
                                    target: App
                                    function onSendPrefix1EnabledChanged() {
                                        sendPrefix1Switch.checked = App ? App.sendPrefix1Enabled : false
                                    }
                                    function onSendPrefix1TextChanged() {
                                        sendPrefix1TextField.text = App ? App.sendPrefix1Text : "adb shell"
                                    }
                                }
                            }
                        }
                        SettingRow {
                            title: qsTr("快捷前缀 2")
                            description: qsTr("开启后显示在终端顶栏")
                            showDivider: false

                            Row {
                                spacing: Theme.space3
                                height: Math.max(sendPrefix2Switch.implicitHeight, sendPrefix2TextField.implicitHeight)

                                AppSwitch {
                                    id: sendPrefix2Switch
                                    anchors.verticalCenter: parent.verticalCenter
                                    checked: App ? App.sendPrefix2Enabled : false
                                    onToggled: function(value) {
                                        if (App && App.setSendPrefix2Enabled)
                                            App.setSendPrefix2Enabled(value)
                                    }
                                }
                                AppTextField {
                                    id: sendPrefix2TextField
                                    width: 240
                                    height: implicitHeight
                                    anchors.verticalCenter: parent.verticalCenter
                                    compact: true
                                    enabled: sendPrefix2Switch.checked
                                    showClear: false
                                    placeholder: "adb shell"
                                    text: App ? App.sendPrefix2Text : "adb shell"
                                    onTextChanged: sendPrefix2TextSaveTimer.restart()
                                    onAccepted: {
                                        sendPrefix2TextSaveTimer.stop()
                                        if (App && App.setSendPrefix2Text)
                                            App.setSendPrefix2Text(text)
                                    }

                                    Timer {
                                        id: sendPrefix2TextSaveTimer
                                        interval: 500
                                        repeat: false
                                        onTriggered: {
                                            if (App && App.setSendPrefix2Text)
                                                App.setSendPrefix2Text(sendPrefix2TextField.text)
                                        }
                                    }
                                }
                                Connections {
                                    target: App
                                    function onSendPrefix2EnabledChanged() {
                                        sendPrefix2Switch.checked = App ? App.sendPrefix2Enabled : false
                                    }
                                    function onSendPrefix2TextChanged() {
                                        sendPrefix2TextField.text = App ? App.sendPrefix2Text : "adb shell"
                                    }
                                }
                            }
                        }
                    }
                }

                // ── 终端安全 ──
                AppCard {
                    Layout.fillWidth: true
                    title: qsTr("终端安全")
                    subtitle: qsTr("粘贴保护、Tab 补全、输入纠错与关键字高亮")
                    headerIcon: "terminal"
                    headerIconColor: Theme.warning
                    padding: Theme.space4
                    contentSpacing: 0

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0

                        SettingRow {
                            title: qsTr("粘贴确认")
                            description: qsTr("粘贴多条命令前先确认，避免一次性误执行。")
                            showDivider: true

                            AppSwitch {
                                id: pasteConfirmSwitch
                                checked: false
                                Component.onCompleted: {
                                    checked = App ? App.terminalPasteConfirmEnabled : false
                                }
                                onToggled: function(value) {
                                    if (App && App.setTerminalPasteConfirmEnabled)
                                        App.setTerminalPasteConfirmEnabled(value)
                                }
                            }
                            Connections {
                                target: App
                                function onTerminalPasteConfirmChanged() {
                                    pasteConfirmSwitch.checked = App ? App.terminalPasteConfirmEnabled : false
                                }
                            }
                        }
                        SettingRow {
                            title: qsTr("Tab 补全包含复合指令")
                            description: qsTr("默认只检索单条指令。开启后，多行复合指令里任意一行匹配都会出现在候选里。")
                            showDivider: true

                            AppSwitch {
                                id: tabCompleteCompositeSwitch
                                checked: App ? App.tabCompleteIncludeComposite : false
                                onToggled: function(value) {
                                    if (App && App.setTabCompleteIncludeComposite)
                                        App.setTabCompleteIncludeComposite(value)
                                }
                            }
                            Connections {
                                target: App
                                function onTabCompleteIncludeCompositeChanged() {
                                    tabCompleteCompositeSwitch.checked = App ? App.tabCompleteIncludeComposite : false
                                }
                            }
                        }
                        SettingRow {
                            title: qsTr("输入纠错建议")
                            description: qsTr("输入停顿后，从指令库查找明显的命令词手误。仅建议、不自动执行；Tab 补全显示时隐藏。")
                            showDivider: true
                            AppSwitch {
                                id: commandCorrectionSwitch
                                objectName: "commandCorrectionSwitch"
                                checked: App ? App.commandCorrectionEnabled : true
                                onToggled: function(value) {
                                    if (App)
                                        App.setCommandCorrectionEnabled(value)
                                }
                            }
                            Connections {
                                target: App
                                function onCommandCorrectionEnabledChanged() {
                                    commandCorrectionSwitch.checked = App.commandCorrectionEnabled
                                }
                            }
                        }
                        SettingRow {
                            title: qsTr("防休眠")
                            description: qsTr("ADBRUN 运行期间阻止系统休眠和屏幕自动关闭，避免设备连接中断。")
                            showDivider: true

                            AppSwitch {
                                id: keepAwakeSwitch
                                checked: App ? App.keepAwakeEnabled : false
                                onToggled: function(value) {
                                    if (App && App.setKeepAwakeEnabled)
                                        App.setKeepAwakeEnabled(value)
                                }
                            }
                            Connections {
                                target: App
                                function onKeepAwakeEnabledChanged() {
                                    keepAwakeSwitch.checked = App ? App.keepAwakeEnabled : false
                                }
                            }
                        }
                        ConfigActionRow {
                            title: qsTr("高亮规则")
                            body: qsTr("按关键字给终端输出加背景色（错误 / 警告 / 成功 / 元信息），可编辑词表与颜色。")
                            buttonText: qsTr("编辑")
                            buttonIcon: "theme"
                            buttonType: "tonal"
                            showDivider: false
                            onClicked: root.openHighlightRules()
                        }
                    }
                }

                // ── 配置迁移 ──
                AppCard {
                    Layout.fillWidth: true
                    title: qsTr("配置迁移")
                    subtitle: qsTr("完整配置备份与恢复")
                    headerIcon: "export"
                    headerIconColor: Theme.teal
                    padding: Theme.space4
                    contentSpacing: 0

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0

                        ConfigActionRow {
                            title: qsTr("导入完整配置")
                            body: qsTr("从 JSON 配置包恢复快捷指令、界面设置、自动化方案和在线更新配置。")
                            buttonText: qsTr("导入")
                            buttonIcon: "upload"
                            buttonType: "tonal"
                            onClicked: if (App && App.importConfigBundle) App.importConfigBundle()
                        }
                        ConfigActionRow {
                            title: qsTr("导出完整配置")
                            body: qsTr("把当前本地配置和快捷指令导出为 JSON。")
                            buttonText: qsTr("导出")
                            buttonIcon: "export"
                            buttonType: "tonal"
                            showDivider: false
                            onClicked: if (App && App.exportConfigBundle) App.exportConfigBundle()
                        }
                    }
                }

                // ── 应用路径 ──
                AppCard {
                    Layout.fillWidth: true
                    title: qsTr("应用路径")
                    subtitle: qsTr("配置、日志与用户数据目录")
                    headerIcon: "folder-open"
                    headerIconColor: Theme.info
                    padding: Theme.space4
                    contentSpacing: 0

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0

                        ConfigActionRow {
                            title: qsTr("配置文件")
                            body: App ? App.configPath : "—"
                            buttonText: qsTr("打开目录")
                            buttonIcon: "folder-open"
                            buttonType: "text"
                            onClicked: if (App && App.openConfigDir) App.openConfigDir()
                        }
                        ConfigActionRow {
                            title: qsTr("日志目录")
                            body: App ? App.logsPath : "—"
                            buttonText: qsTr("打开")
                            buttonIcon: "folder-open"
                            buttonType: "text"
                            onClicked: if (App && App.openLogsDir) App.openLogsDir()
                        }
                        ConfigActionRow {
                            title: qsTr("用户数据")
                            body: App ? App.userDataPath : "—"
                            buttonText: qsTr("打开")
                            buttonIcon: "folder-open"
                            buttonType: "text"
                            showDivider: false
                            onClicked: if (App && App.openUserDataDir) App.openUserDataDir()
                        }
                    }
                }

                // ── 更新 ──
                AppCard {
                    Layout.fillWidth: true
                    title: qsTr("软件更新")
                    subtitle: qsTr("检查远端版本清单（需配置 manifest_url）")
                    headerIcon: "download"
                    headerIconColor: Theme.success
                    padding: Theme.space4
                    contentSpacing: 0

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        ConfigActionRow {
                            title: qsTr("检查更新")
                            body: qsTr("读取 update_config.manifest_url，与当前版本比较。")
                            buttonText: qsTr("检查")
                            buttonIcon: "refresh"
                            buttonType: "tonal"
                            showDivider: false
                            onClicked: if (App && App.checkForUpdates) App.checkForUpdates()
                        }
                    }
                }

                // ── 关于 ──
                AppCard {
                    objectName: "aboutAdbRunCard"
                    Layout.fillWidth: true
                    title: qsTr("关于 ADBRUN")
                    subtitle: qsTr("版本与快捷键")
                    headerIcon: "info"
                    headerIconColor: Theme.rose
                    padding: Theme.space4
                    contentSpacing: Theme.space2

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.space2

                        RowLayout {
                            Layout.fillWidth: true
                            Layout.topMargin: Theme.space2
                            spacing: 10
                            Text {
                                text: (App ? App.appName : "ADBRUN") + "  v" + (App ? App.appVersion : "")
                                color: Theme.onSurfaceColor
                                font.pixelSize: Theme.fontBody
                                font.weight: Font.Medium
                            }
                            Item { Layout.fillWidth: true }
                        }
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: qsTr("面向 Android 开发与测试的 ADB 图形终端工作台。快捷键：Ctrl+R 刷新设备 · Ctrl+L 清屏 · Esc 中断。")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            lineHeight: 1.4
                        }
                    }
                }

                // 底部留出空隙，让最后一张卡片和阴影仍落在底板内
                Item { Layout.preferredHeight: 28 }
                }
            }

            AppScrollBar {
                anchors.top: parent.top
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.rightMargin: 6
                anchors.bottomMargin: 4
                flickable: flick
                vertical: true
            }
        }
    }
}
