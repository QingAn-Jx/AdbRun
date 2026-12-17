import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/** 外观工作区：主题模式 · 强调色 · 终端配色 */
Item {
    id: root

    readonly property var accentPresets: [
        "#3B82F6", "#0EA5E9", "#14B8A6", "#8B5CF6",
        "#EC4899", "#F97316", "#22C55E", "#64748B"
    ]

    function schemeIndexOf(schemeId) {
        if (!App || !App.terminalSchemeLabels)
            return 0
        var labels = App.terminalSchemeLabels
        var id = schemeId || ""
        for (var i = 0; i < labels.length; i++) {
            var label = String(labels[i] || "")
            if (label.indexOf("(" + id + ")") >= 0 || label === id)
                return i
        }
        return 0
    }

    function modeIndex() {
        var m = Theme.mode || "system"
        if (m === "light") return 0
        if (m === "dark") return 1
        return 2
    }

    function applyModeIndex(i) {
        if (i === 0) Theme.setMode("light")
        else if (i === 1) Theme.setMode("dark")
        else Theme.setMode("system")
    }

    PageShell {
        anchors.fill: parent

        PageHero {
            Layout.fillWidth: true
            title: qsTr("外观")
            subtitle: qsTr("壳层主题、渐变背景、强调色与终端配色")
            icon: "theme"
            iconTone: "primary"

            Row {
                spacing: 6
                StatPill {
                    label: qsTr("模式")
                    value: Theme.mode === "system"
                           ? qsTr("跟随系统")
                           : (Theme.isDark ? qsTr("深色") : qsTr("浅色"))
                    tone: "info"
                    emphasized: true
                }
                StatPill {
                    label: qsTr("终端")
                    value: App ? (App.terminalScheme || "—") : "—"
                    tone: "neutral"
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Flickable {
                id: flick
                anchors.fill: parent
                anchors.leftMargin: 2
                anchors.rightMargin: 2
                anchors.bottomMargin: 2
                contentWidth: width
                contentHeight: body.implicitHeight + 40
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
                    id: body
                    width: Math.min(parent.width - 32, 820)
                    x: Math.max(16, (parent.width - width) / 2)
                    y: 14
                    spacing: Theme.space3

                    AppCard {
                        Layout.fillWidth: true
                        title: qsTr("界面主题")
                        subtitle: qsTr("浅色 / 深色 / 跟随系统。切换界面主题时，终端浅色 / 工作台配色会一起变")
                        headerIcon: "theme"
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0

                            SettingRow {
                                title: qsTr("主题模式")
                                description: qsTr("跟随系统时随 Windows 明暗自动切换")
                                // 给 segmented 足够宽：三档中文标签 + 内边距；勿钉死 220 在窄 trailing 里被裁
                                AppTabs {
                                    style: "segmented"
                                    showAdd: false
                                    model: [qsTr("浅色"), qsTr("深色"), qsTr("系统")]
                                    currentIndex: root.modeIndex()
                                    width: implicitWidth
                                    height: segmentedHeight
                                    onActivated: function (i) { root.applyModeIndex(i) }
                                }
                            }
                            SettingRow {
                                title: qsTr("动画")
                                description: qsTr("面板展开与页面过渡")
                                AppSwitch {
                                    checked: Theme.animationEnabled
                                    onToggled: function (v) { Theme.setAnimationEnabled(v) }
                                }
                            }
                            SettingRow {
                                title: qsTr("渐变背景")
                                description: qsTr("开启后整窗铺一层很淡的冷色环境光，顶栏底栏一起融入；卡片保持纯色")
                                showDivider: false
                                AppSwitch {
                                    checked: Theme.gradientEnabled
                                    onToggled: function (v) { Theme.setGradientEnabled(v) }
                                }
                            }
                        }
                    }

                    AppCard {
                        Layout.fillWidth: true
                        title: qsTr("强调色")
                        subtitle: qsTr("背景、面板和控件随强调色同步变化；关闭渐变也生效，重启后保持")
                        headerIcon: "theme"
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: Theme.space3

                            Flow {
                                Layout.fillWidth: true
                                Layout.leftMargin: 4
                                spacing: 6
                                Repeater {
                                    model: root.accentPresets
                                    delegate: Item {
                                        id: swatch
                                        required property string modelData
                                        readonly property bool selected: Theme.seed
                                            && Theme.seed.toString().toLowerCase().indexOf(modelData.toLowerCase().slice(1)) >= 0
                                        width: 36
                                        height: 36
                                        scale: swMa.containsMouse ? 1.08 : 1
                                        Behavior on scale {
                                            enabled: Theme.animationEnabled
                                            NumberAnimation { duration: 120; easing.type: Easing.OutCubic }
                                        }
                                        // 选中环：与色点留 2px 间隙，不把任意色点和边框糊在一起
                                        Rectangle {
                                            anchors.fill: parent
                                            radius: width / 2
                                            color: "transparent"
                                            border.width: swatch.selected ? 2 : (swMa.containsMouse ? 1 : 0)
                                            border.color: swatch.selected ? Theme.accent : Theme.outline
                                            antialiasing: true
                                            Behavior on border.color {
                                                enabled: Theme.animationEnabled
                                                ColorAnimation { duration: Theme.motionShortMs }
                                            }
                                        }
                                        Rectangle {
                                            anchors.centerIn: parent
                                            width: 24
                                            height: 24
                                            radius: 12
                                            color: swatch.modelData
                                            border.width: 1
                                            border.color: Theme.isDark
                                                          ? Qt.rgba(1, 1, 1, 0.22)
                                                          : Qt.rgba(0, 0, 0, 0.12)
                                            antialiasing: true
                                            AppIcon {
                                                visible: swatch.selected
                                                anchors.centerIn: parent
                                                name: "check"
                                                size: 13
                                                color: {
                                                    var c = swatch.modelData
                                                    var r = parseInt(c.substr(1, 2), 16) / 255
                                                    var g = parseInt(c.substr(3, 2), 16) / 255
                                                    var b = parseInt(c.substr(5, 2), 16) / 255
                                                    return (r * 0.299 + g * 0.587 + b * 0.114) > 0.62
                                                           ? "#10233F" : "#FFFFFF"
                                                }
                                            }
                                        }
                                        MouseArea {
                                            id: swMa
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: Theme.setSeedHex(swatch.modelData)
                                        }
                                    }
                                }
                                AppColorSwatch {
                                    size: 28
                                    color: Theme.seed
                                    onColorPicked: function (hex) {
                                        if (Theme && Theme.setSeedHex)
                                            Theme.setSeedHex(hex)
                                    }
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                Layout.leftMargin: 4
                                wrapMode: Text.WordWrap
                                text: qsTr("当前 seed：") + (Theme.seed ? Theme.seed.toString() : "—")
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                            }
                        }
                    }

                    AppCard {
                        Layout.fillWidth: true
                        title: qsTr("控件质感")
                        subtitle: qsTr("实心 / 柔填充 / 描边 / 文字 / 危险态，悬停与按下都有反馈")
                        headerIcon: "sliders"
                        padding: Theme.space4
                        contentSpacing: Theme.space3
                        Flow {
                            Layout.fillWidth: true
                            spacing: Theme.space2
                            AppButton {
                                type: "filled"
                                text: qsTr("主操作")
                                icon: "play"
                            }
                            AppButton {
                                type: "tonal"
                                text: qsTr("柔填充")
                                icon: "download"
                            }
                            AppButton {
                                type: "outlined"
                                text: qsTr("描边按钮")
                                icon: "settings"
                            }
                            AppButton {
                                type: "text"
                                text: qsTr("文字按钮")
                            }
                            AppButton {
                                type: "danger-outlined"
                                text: qsTr("删除")
                                icon: "trash"
                            }
                            AppButton {
                                type: "filled"
                                text: qsTr("禁用")
                                enabled: false
                            }
                        }
                        Row {
                            spacing: Theme.space2
                            AppButton {
                                size: "sm"
                                text: qsTr("小号")
                            }
                            AppButton {
                                size: "md"
                                text: qsTr("中号")
                            }
                            AppButton {
                                size: "lg"
                                text: qsTr("大号")
                            }
                            AppButton {
                                type: "outlined"
                                text: qsTr("进行中")
                                loading: true
                            }
                        }
                    }

                    AppCard {
                        Layout.fillWidth: true
                        title: qsTr("终端配色")
                        subtitle: qsTr("写入本地 settings，下次启动保持")
                        headerIcon: "terminal"
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: Theme.space2

                            SettingRow {
                                title: qsTr("颜色方案")
                                description: qsTr("当前：") + (App ? App.terminalScheme : "—")
                                showDivider: false
                                AppComboBox {
                                    id: schemeCombo
                                    Layout.preferredWidth: 240
                                    model: App ? App.terminalSchemeLabels : []
                                    currentIndex: root.schemeIndexOf(App ? App.terminalScheme : "")
                                    onActivated: function (i) {
                                        if (App && App.setTerminalSchemeByIndex)
                                            App.setTerminalSchemeByIndex(i)
                                    }
                                }
                            }

                            Connections {
                                target: App
                                function onTerminalSchemeChanged() {
                                    schemeCombo.currentIndex = root.schemeIndexOf(App.terminalScheme)
                                }
                                function onTerminalSchemeLabelsChanged() {
                                    schemeCombo.model = App.terminalSchemeLabels
                                    schemeCombo.currentIndex = root.schemeIndexOf(App.terminalScheme)
                                }
                            }

                            // 配色方案预览胶囊
                            Flow {
                                Layout.fillWidth: true
                                Layout.leftMargin: 4
                                Layout.rightMargin: 4
                                spacing: 8
                                Repeater {
                                    model: App ? App.terminalSchemeLabels : []
                                    delegate: Rectangle {
                                        required property int index
                                        required property var modelData
                                        readonly property bool selected: schemeCombo.currentIndex === index
                                        width: chipRow.implicitWidth + 16
                                        height: 28
                                        radius: Theme.shapeXs + 1
                                        color: selected
                                               ? Theme.secondaryContainer
                                               : (chipMa.containsMouse ? Theme.itemHover : Theme.surfaceContainerLow)
                                        border.width: selected ? 0 : 1
                                        border.color: Theme.outlineVariant

                                        Row {
                                            id: chipRow
                                            anchors.centerIn: parent
                                            spacing: 6
                                            Rectangle {
                                                width: 10; height: 10; radius: 5
                                                anchors.verticalCenter: parent.verticalCenter
                                                color: {
                                                    var lab = String(modelData || "").toLowerCase()
                                                    if (lab.indexOf("amber") >= 0) return "#F59E0B"
                                                    if (lab.indexOf("matrix") >= 0) return "#22C55E"
                                                    if (lab.indexOf("graphite") >= 0) return "#94A3B8"
                                                    if (lab.indexOf("light") >= 0) return "#CBD5E1"
                                                    return Theme.primary
                                                }
                                            }
                                            Text {
                                                text: {
                                                    var lab = String(modelData || "")
                                                    var m = lab.match(/^([^(]+)/)
                                                    return m ? m[1].trim() : lab
                                                }
                                                color: Theme.onSurfaceColor
                                                font.pixelSize: Theme.fontCaption
                                                font.weight: selected ? Font.DemiBold : Font.Normal
                                                anchors.verticalCenter: parent.verticalCenter
                                            }
                                        }
                                        MouseArea {
                                            id: chipMa
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                if (App && App.setTerminalSchemeByIndex)
                                                    App.setTerminalSchemeByIndex(index)
                                            }
                                        }
                                    }
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                Layout.leftMargin: 4
                                wrapMode: Text.WordWrap
                                text: qsTr("选定方案后不再随界面主题自动切换。可在顶栏随时切换深浅色壳层。")
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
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
