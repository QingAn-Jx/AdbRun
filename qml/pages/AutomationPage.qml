import QtQuick
import QtQuick.Layouts
import "../Controls"
import "../Components"

/**
 * 自动化工作台——结构沿用旧 Widgets 版自动化对话框（已移除）：
 * 页头 · 来源 + 指标 · 命令条 · 用例表。
 * CSV / 快捷指令批量运行，按 PASS/FAIL 做期望匹配。
 */
Item {
    id: root

    readonly property var listModel: App && App.automationModel ? App.automationModel : null
    readonly property int caseCount: App && App.automationCaseCount !== undefined
                                     ? App.automationCaseCount : 0
    readonly property int passedCount: App && App.automationPassedCount !== undefined
                                       ? App.automationPassedCount : 0
    readonly property int failedCount: App && App.automationFailedCount !== undefined
                                        ? App.automationFailedCount : 0
    readonly property int pendingCount: Math.max(0, caseCount - passedCount - failedCount)
    readonly property int completedCount: Math.max(0, passedCount + failedCount)
    readonly property real completionRate: caseCount > 0
                                           ? Math.min(1, completedCount / caseCount)
                                           : 0
    readonly property int activeSegmentCount: (passedCount > 0 ? 1 : 0)
                                             + (failedCount > 0 ? 1 : 0)
                                             + (pendingCount > 0 ? 1 : 0)
    readonly property bool running: App && App.automationActive === true
    readonly property string statusText: App && App.automationStatusText
                                         ? App.automationStatusText
                                         : qsTr("先加载快捷指令或导入 CSV，再开始跑命令。")
    readonly property string sourceTitle: App && App.automationSourceTitle
                                          ? App.automationSourceTitle : ""
    readonly property string sourceMeta: App && App.automationSourceMeta
                                         ? App.automationSourceMeta : ""
    readonly property bool canExport: App && App.automationCanExport === true
    readonly property string notice: App && App.automationNotice ? App.automationNotice : ""
    readonly property string noticeTone: App && App.automationNoticeTone
                                         ? App.automationNoticeTone : "info"
    readonly property bool hasSource: sourceTitle.length > 0
    /** 至少一条用例跑完才为真——避免假的 0% 通过率。 */
    readonly property bool hasResults: completedCount > 0
    readonly property real passRate: {
        var done = passedCount + failedCount
        if (done <= 0)
            return 0
        return passedCount / done
    }
    readonly property string passRateCenterText: hasResults
                                                 ? (Math.round(passRate * 100) + "%")
                                                 : "—"
    readonly property string passRateCenterSub: hasResults
                                                ? qsTr("通过率")
                                                : qsTr("暂无")

    function resultTone(status) {
        if (status === "pass") return "success"
        if (status === "fail") return "danger"
        if (status === "running") return "info"
        return "neutral"
    }

    function resultLabel(status, resultText) {
        if (resultText && resultText.length > 0)
            return resultText
        if (status === "pass") return "PASS"
        if (status === "fail") return "FAIL"
        if (status === "running") return qsTr("执行中")
        return qsTr("待执行")
    }

    function rowPlate(status) {
        if (status === "running")
            return Theme.isDark ? Qt.rgba(Theme.info.r, Theme.info.g, Theme.info.b, 0.12)
                                : Qt.rgba(Theme.info.r, Theme.info.g, Theme.info.b, 0.07)
        if (status === "fail")
            return Theme.isDark ? Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b, 0.10)
                                : Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b, 0.05)
        if (status === "pass")
            return Theme.isDark ? Qt.rgba(Theme.success.r, Theme.success.g, Theme.success.b, 0.10)
                                : Qt.rgba(Theme.success.r, Theme.success.g, Theme.success.b, 0.05)
        return "transparent"
    }

    function metricTone(tone) {
        if (tone === "success") return Theme.success
        if (tone === "danger") return Theme.danger
        if (tone === "info") return Theme.info
        return Theme.primary
    }

    PageShell {
        anchors.fill: parent

        PageHero {
            Layout.fillWidth: true
            Layout.maximumHeight: 56
            title: qsTr("批量执行 ADB 命令")
            subtitle: qsTr("从快捷指令或 CSV 生成批量命令，执行过程和结果都留在同一页里看")
            icon: "play"
            iconTone: "primary"

            // P3：页头里只放一条紧凑摘要——有结果后才显示 PASS/FAIL
            Row {
                spacing: 6
                StatPill {
                    label: qsTr("命令")
                    value: String(root.caseCount)
                    tone: "primary"
                    emphasized: root.caseCount > 0
                }
                StatPill {
                    // 隐藏时彻底收起，Flow/Row 才不会给它留空位
                    visible: root.hasResults || root.running
                    width: visible ? implicitWidth : 0
                    height: visible ? implicitHeight : 0
                    opacity: visible ? 1 : 0
                    label: "PASS"
                    value: String(root.passedCount)
                    tone: "success"
                    emphasized: root.passedCount > 0
                }
                StatPill {
                    visible: root.hasResults || root.running
                    width: visible ? implicitWidth : 0
                    height: visible ? implicitHeight : 0
                    opacity: visible ? 1 : 0
                    label: "FAIL"
                    value: String(root.failedCount)
                    tone: "danger"
                    emphasized: root.failedCount > 0
                }
            }
        }

        // 来源 + 指标——窄时上下叠；并排时两张卡片共用同一高度
        GridLayout {
            id: metricsRow
            Layout.fillWidth: true
            Layout.fillHeight: false
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            Layout.topMargin: 2
            Layout.bottomMargin: 0
            // 高度由内容决定；成对卡片锁到两者中较高的那张（避免一高一矮）
            readonly property real sourceContentH: sourceCardCol.implicitHeight + 24
            readonly property real metricsContentH: metricsCardCol.implicitHeight + 24
            readonly property real pairCardH: Math.max(sourceContentH, metricsContentH)
            Layout.preferredHeight: columns === 1
                                    ? (sourceContentH + metricsContentH + rowSpacing)
                                    : pairCardH
            Layout.maximumHeight: columns === 1 ? 240 : Math.max(pairCardH, 1)
            Layout.minimumHeight: 72
            columns: width < 560 ? 1 : 2
            columnSpacing: 10
            rowSpacing: 8

            // 来源卡片——并排时高度与指标卡对齐
            Rectangle {
                id: sourceCard
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.alignment: Qt.AlignTop
                Layout.preferredHeight: metricsRow.columns === 1
                                        ? metricsRow.sourceContentH
                                        : metricsRow.pairCardH
                Layout.maximumHeight: metricsRow.columns === 1
                                      ? metricsRow.sourceContentH
                                      : metricsRow.pairCardH
                implicitHeight: metricsRow.sourceContentH
                radius: Theme.shapeSm + 2
                color: Theme.isDark ? Theme.surfaceContainerHigh : Qt.rgba(0, 0, 0, 0.03)
                border.width: 0
                clip: true

                ColumnLayout {
                    id: sourceCardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 12
                    spacing: 8

                    Text {
                        text: qsTr("命令来源")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontLabel
                        font.weight: Font.DemiBold
                    }

                    Flow {
                        Layout.fillWidth: true
                        spacing: 8

                        AppButton {
                            type: "tonal"
                            size: "sm"
                            text: qsTr("加载指令")
                            icon: "list"
                            enabled: !root.running
                            onClicked: if (App && App.loadAutomationFromQuickCommands)
                                           App.loadAutomationFromQuickCommands()
                        }
                        AppButton {
                            type: "outlined"
                            size: "sm"
                            text: qsTr("导入 CSV")
                            icon: "upload"
                            enabled: !root.running
                            onClicked: if (App && App.importAutomationCsv)
                                           App.importAutomationCsv()
                        }
                        AppButton {
                            type: "text"
                            size: "sm"
                            text: qsTr("导出示例")
                            icon: "download"
                            enabled: !root.running
                            onClicked: if (App && App.exportAutomationSampleCsv)
                                           App.exportAutomationSampleCsv()
                        }
                        AppButton {
                            type: "text"
                            size: "sm"
                            text: qsTr("清空")
                            icon: "trash"
                            enabled: !root.running && root.caseCount > 0
                            onClicked: if (App && App.clearAutomationCases)
                                           App.clearAutomationCases()
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: sourceCol.implicitHeight + 16
                        radius: Theme.shapeSm
                        color: root.hasSource
                               ? (Theme.isDark
                                  ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.10)
                                  : Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.06))
                               : (Theme.isDark ? Qt.rgba(1, 1, 1, 0.03) : Qt.rgba(0, 0, 0, 0.02))
                        border.width: 1
                        border.color: root.hasSource
                                      ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b,
                                                Theme.isDark ? 0.28 : 0.16)
                                      : (Theme.isDark ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(0, 0, 0, 0.04))
                        clip: true

                        ColumnLayout {
                            id: sourceCol
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            spacing: 2

                            Text {
                                Layout.fillWidth: true
                                text: root.hasSource ? root.sourceTitle : qsTr("还没加载测试源")
                                color: Theme.onSurfaceColor
                                font.pixelSize: Theme.fontBody
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                text: root.hasSource
                                      ? root.sourceMeta
                                      : qsTr("可以从快捷指令里选分组生成，也可以导入带 command / expected 的 CSV。")
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                wrapMode: Text.WordWrap
                                maximumLineCount: 2
                                elide: Text.ElideRight
                            }
                        }
                    }

                    AppInfoBar {
                        Layout.fillWidth: true
                        visible: root.notice.length > 0
                        severity: root.noticeTone === "error" ? "error"
                                  : (root.noticeTone === "success" ? "success" : "info")
                        title: root.noticeTone === "error" ? qsTr("注意")
                               : (root.noticeTone === "success" ? qsTr("完成") : qsTr("提示"))
                        message: root.notice
                        closable: false
                    }
                }
            }

            // 指标卡片——并排时与来源卡同高；环图用紧凑尺寸
            Rectangle {
                id: metricsCard
                Layout.fillWidth: true
                Layout.preferredWidth: metricsRow.columns === 1 ? 1 : 280
                Layout.minimumWidth: metricsRow.columns === 1 ? 0 : 200
                Layout.maximumWidth: metricsRow.columns === 1 ? 100000 : 320
                Layout.alignment: Qt.AlignTop
                Layout.preferredHeight: metricsRow.columns === 1
                                        ? metricsRow.metricsContentH
                                        : metricsRow.pairCardH
                Layout.maximumHeight: metricsRow.columns === 1
                                      ? metricsRow.metricsContentH
                                      : metricsRow.pairCardH
                implicitHeight: metricsRow.metricsContentH
                radius: Theme.shapeSm + 2
                color: Theme.isDark ? Theme.surfaceContainerHigh : Qt.rgba(0, 0, 0, 0.03)
                border.width: 0
                clip: true

                ColumnLayout {
                    id: metricsCardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    spacing: 6

                    Text {
                        Layout.fillWidth: true
                        text: qsTr("执行概览")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontLabel
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }

                    // 空：短占位
                    RowLayout {
                        Layout.fillWidth: true
                        visible: root.caseCount <= 0
                        spacing: 8
                        AppIcon {
                            name: "chart"
                            size: 20
                            color: Theme.onSurfaceVariantColor
                            opacity: 0.55
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("加载指令或 CSV 后显示进度。")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                    }

                    // 已加载：矢量环图（Shape）+ 进度——环的尺寸要让中心文字可读
                    RowLayout {
                        Layout.fillWidth: true
                        visible: root.caseCount > 0
                        spacing: 12

                        Item {
                            // 约 76px，内孔够放下「— / 通过率」，描边不会被裁
                            Layout.preferredWidth: 76
                            Layout.preferredHeight: 76
                            Layout.minimumWidth: 76
                            Layout.minimumHeight: 76
                            Layout.alignment: Qt.AlignVCenter

                            AppDonutChart {
                                anchors.fill: parent
                                compact: true
                                showLegend: false
                                animated: Theme.animationEnabled
                                lineWidth: 9
                                gapAngle: root.activeSegmentCount <= 1 ? 0 : 2.4
                                // 第一条结果出来前显示长破折号；副标签只在内孔放得下时显示
                                centerText: root.passRateCenterText
                                centerSubtext: root.passRateCenterSub
                                segments: [
                                    { value: Math.max(0, root.passedCount), label: "PASS", tone: "success" },
                                    { value: Math.max(0, root.failedCount), label: "FAIL", tone: "danger" },
                                    { value: Math.max(0, root.pendingCount), label: qsTr("待执行"), tone: "info" }
                                ]
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            spacing: 4

                            Text {
                                Layout.fillWidth: true
                                text: qsTr("已完成 %1 / %2").arg(root.completedCount).arg(root.caseCount)
                                color: Theme.onSurfaceColor
                                font.pixelSize: Theme.fontBody
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                text: root.running
                                      ? qsTr("正在执行，结果会实时刷新")
                                      : (root.completedCount <= 0
                                         ? qsTr("等待开始执行")
                                         : (root.pendingCount > 0
                                            ? qsTr("还有 %1 条待执行").arg(root.pendingCount)
                                            : qsTr("本轮已完成")))
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                wrapMode: Text.WordWrap
                                maximumLineCount: 1
                                elide: Text.ElideRight
                            }
                            AppProgressBar {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 7
                                value: root.completionRate
                                showPercent: false
                                quiet: root.completedCount <= 0
                                tone: root.failedCount > 0 ? "danger" : "success"
                                showSheen: root.running
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("完成度")
                                    color: Theme.onSurfaceVariantColor
                                    font.pixelSize: Theme.fontCaption
                                    elide: Text.ElideRight
                                }
                                Text {
                                    text: Math.round(root.completionRate * 100) + "%"
                                    color: root.metricTone(root.failedCount > 0 ? "danger" : "success")
                                    font.pixelSize: Theme.fontCaption
                                    font.weight: Font.DemiBold
                                }
                            }
                        }
                    }
                }
            }
        }

        // 命令条——用首选尺寸，绝不能收到主按钮高度以下（P0）
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(48, autoStrip.implicitHeight + 20)
            Layout.minimumHeight: 48
            Layout.fillHeight: false

            Rectangle {
                id: autoStripPlate
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                anchors.topMargin: 6
                anchors.bottomMargin: 2
                radius: Theme.shapeSm + 2
                color: Theme.isDark ? Theme.surfaceContainerHigh : Qt.rgba(0, 0, 0, 0.03)
                border.width: 0
                clip: true

                Flow {
                    id: autoStrip
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: 10
                    anchors.rightMargin: 8
                    spacing: 8

                    AppBadge {
                        text: root.running ? qsTr("执行中")
                              : (root.caseCount > 0 ? qsTr("就绪") : qsTr("未加载"))
                        tone: root.running ? "warning"
                              : (root.caseCount > 0 ? "success" : "info")
                        variant: "subtle"
                    }

                    Text {
                        width: Math.min(240, Math.max(80, autoStripPlate.width * 0.30))
                        text: root.statusText
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontCaption
                        elide: Text.ElideRight
                        height: 28
                        verticalAlignment: Text.AlignVCenter
                    }

                    AppButton {
                        type: "text"
                        size: "sm"
                        text: qsTr("导出报告")
                        icon: "export"
                        enabled: root.canExport && !root.running
                        onClicked: if (App && App.exportAutomationReport)
                                       App.exportAutomationReport()
                    }

                    AppButton {
                        visible: root.running
                        type: "outlined"
                        size: "sm"
                        text: qsTr("停止")
                        icon: "stop"
                        onClicked: if (App && App.stopAutomation) App.stopAutomation()
                    }

                    AppButton {
                        type: "filled"
                        size: "sm"
                        text: root.running ? qsTr("执行中…") : qsTr("开始执行")
                        icon: root.running ? "activity" : "play"
                        enabled: root.running || root.caseCount > 0
                        onClicked: {
                            if (root.running)
                                return
                            if (App && App.startAutomation)
                                App.startAutomation()
                        }
                    }
                }
            }
        }

        // 表格卡片——始终占住剩余空间，并有硬下限（P0）
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 160
            Layout.preferredHeight: 220
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            Layout.bottomMargin: 12
            Layout.topMargin: 4

            Rectangle {
                anchors.fill: parent
                radius: Theme.shapeSm + 2
                color: Theme.isDark ? Theme.surfaceContainerHigh : Qt.rgba(0, 0, 0, 0.025)
                border.width: 0
                clip: true

                // 表头
                Item {
                    id: tableHeader
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: 40

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 14
                        anchors.rightMargin: 14
                        spacing: 8

                        Text {
                            text: qsTr("命令列表")
                            color: Theme.onSurfaceColor
                            font.pixelSize: Theme.fontLabel
                            font.weight: Font.DemiBold
                            Layout.alignment: Qt.AlignVCenter
                        }
                        AppBadge {
                            text: root.caseCount + qsTr(" 条")
                            tone: "neutral"
                            variant: "subtle"
                            Layout.alignment: Qt.AlignVCenter
                        }
                        Item { Layout.fillWidth: true }
                        Text {
                            text: root.caseCount > 0
                                  ? qsTr("双击描述 / 命令 / 期望可编辑")
                                  : qsTr("加载测试源后，这里会显示准备执行的命令")
                            color: Theme.onSurfaceVariantColor
                            font.pixelSize: Theme.fontCaption
                            elide: Text.ElideRight
                            Layout.alignment: Qt.AlignVCenter
                            Layout.maximumWidth: parent.width * 0.45
                        }
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 1
                        color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(0, 0, 0, 0.04)
                    }
                }

                // 空状态
                ColumnLayout {
                    anchors.centerIn: parent
                    anchors.verticalCenterOffset: 12
                    visible: root.caseCount <= 0
                    spacing: 10
                    width: Math.min(360, parent.width - 48)

                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter
                        width: 56
                        height: 56
                        radius: 16
                        color: Theme.isDark
                               ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.14)
                               : Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.08)
                        AppIcon {
                            anchors.centerIn: parent
                            name: "play"
                            size: 26
                            color: Theme.primary
                        }
                    }
                    Text {
                        Layout.alignment: Qt.AlignHCenter
                        text: qsTr("还没有命令")
                        color: Theme.onSurfaceColor
                        font.pixelSize: Theme.fontBody
                        font.weight: Font.DemiBold
                    }
                    Text {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        text: qsTr("点「加载指令」从快捷指令分组生成，或「导入 CSV」加载外部脚本。")
                        color: Theme.onSurfaceVariantColor
                        font.pixelSize: Theme.fontCaption
                    }
                    Row {
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 8
                        AppButton {
                            type: "filled"
                            size: "sm"
                            text: qsTr("加载指令")
                            icon: "list"
                            onClicked: if (App && App.loadAutomationFromQuickCommands)
                                           App.loadAutomationFromQuickCommands()
                        }
                        AppButton {
                            type: "outlined"
                            size: "sm"
                            text: qsTr("导入 CSV")
                            icon: "upload"
                            onClicked: if (App && App.importAutomationCsv)
                                           App.importAutomationCsv()
                        }
                    }
                }

                // 列标签 + 列表
                ColumnLayout {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: tableHeader.bottom
                    anchors.bottom: parent.bottom
                    spacing: 0
                    visible: root.caseCount > 0

                    Item {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 30
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 14
                            anchors.rightMargin: 14
                            spacing: 8
                            Text {
                                Layout.preferredWidth: 36
                                text: "#"
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                font.weight: Font.DemiBold
                                horizontalAlignment: Text.AlignHCenter
                            }
                            Text {
                                Layout.preferredWidth: parent.width * 0.18
                                text: qsTr("描述")
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                font.weight: Font.DemiBold
                            }
                            Text {
                                Layout.fillWidth: true
                                text: qsTr("命令")
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                font.weight: Font.DemiBold
                            }
                            Text {
                                Layout.preferredWidth: 100
                                text: qsTr("期望")
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                font.weight: Font.DemiBold
                            }
                            Text {
                                Layout.preferredWidth: 72
                                text: qsTr("结果")
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                font.weight: Font.DemiBold
                                horizontalAlignment: Text.AlignHCenter
                            }
                            Text {
                                Layout.preferredWidth: 140
                                text: qsTr("输出摘要")
                                color: Theme.onSurfaceVariantColor
                                font.pixelSize: Theme.fontCaption
                                font.weight: Font.DemiBold
                            }
                        }
                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 1
                            color: Theme.isDark ? Qt.rgba(1, 1, 1, 0.04) : Qt.rgba(0, 0, 0, 0.03)
                        }
                    }

                    ListView {
                        id: caseList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: root.listModel
                        boundsBehavior: Flickable.StopAtBounds
                        spacing: 0

                        AppScrollBar {
                            flickable: caseList
                            vertical: true
                        }

                        delegate: Item {
                            id: rowRoot
                            width: caseList.width
                            height: 44

                            required property int index
                            required property string description
                            required property string command
                            required property string expected
                            required property string result
                            required property string output
                            required property string rowStatus

                            property bool hovered: rowMouse.containsMouse
                            property string editField: ""

                            Rectangle {
                                anchors.fill: parent
                                color: {
                                    var plate = root.rowPlate(rowRoot.rowStatus)
                                    if (plate !== "transparent")
                                        return plate
                                    if (rowRoot.hovered)
                                        return Theme.itemHover
                                    return index % 2 === 1
                                           ? (Theme.isDark ? Qt.rgba(1, 1, 1, 0.015) : Qt.rgba(0, 0, 0, 0.012))
                                           : "transparent"
                                }

                                MouseArea {
                                    id: rowMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton
                                    onDoubleClicked: function (mouse) {
                                        if (root.running)
                                            return
                                        // 按 x 粗略命中可编辑列
                                        var x = mouse.x
                                        // 跳过序号列（36+14 边距 ≈ 50）
                                        if (x < 50)
                                            return
                                        if (x < 50 + caseList.width * 0.18)
                                            rowRoot.beginEdit("description")
                                        else if (x < caseList.width - 14 - 140 - 72 - 100)
                                            rowRoot.beginEdit("command")
                                        else if (x < caseList.width - 14 - 140 - 72)
                                            rowRoot.beginEdit("expected")
                                    }
                                }

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 14
                                    anchors.rightMargin: 14
                                    spacing: 8

                                    Text {
                                        Layout.preferredWidth: 36
                                        text: String(index + 1)
                                        color: Theme.onSurfaceVariantColor
                                        font.pixelSize: Theme.fontCaption
                                        horizontalAlignment: Text.AlignHCenter
                                        elide: Text.ElideRight
                                    }

                                    // 描述
                                    Item {
                                        Layout.preferredWidth: caseList.width * 0.18
                                        Layout.fillHeight: true
                                        Text {
                                            anchors.fill: parent
                                            anchors.verticalCenter: parent.verticalCenter
                                            visible: rowRoot.editField !== "description"
                                            text: rowRoot.description
                                            color: Theme.onSurfaceColor
                                            font.pixelSize: Theme.fontCaption
                                            elide: Text.ElideRight
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                        TextInput {
                                            id: descEdit
                                            anchors.fill: parent
                                            anchors.topMargin: 5
                                            anchors.bottomMargin: 5
                                            visible: rowRoot.editField === "description"
                                            text: rowRoot.description
                                            color: Theme.onSurfaceColor
                                            font.pixelSize: Theme.fontCaption
                                            verticalAlignment: TextInput.AlignVCenter
                                            topPadding: 0
                                            bottomPadding: 0
                                            selectByMouse: true
                                            clip: true
                                            selectionColor: Theme.primaryContainer
                                            selectedTextColor: Theme.onPrimaryContainerColor
                                            onAccepted: rowRoot.commitEdit("description", text)
                                            onActiveFocusChanged: {
                                                if (!activeFocus && rowRoot.editField === "description")
                                                    rowRoot.commitEdit("description", text)
                                            }
                                            Keys.onEscapePressed: rowRoot.cancelEdit()
                                        }
                                    }

                                    // 命令
                                    Item {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        Text {
                                            anchors.fill: parent
                                            visible: rowRoot.editField !== "command"
                                            text: rowRoot.command
                                            color: Theme.onSurfaceColor
                                            font.pixelSize: Theme.fontCaption
                                            font.family: "Consolas"
                                            elide: Text.ElideRight
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                        TextInput {
                                            id: cmdEdit
                                            anchors.fill: parent
                                            anchors.topMargin: 5
                                            anchors.bottomMargin: 5
                                            visible: rowRoot.editField === "command"
                                            text: rowRoot.command
                                            color: Theme.onSurfaceColor
                                            font.pixelSize: Theme.fontCaption
                                            font.family: "Consolas"
                                            verticalAlignment: TextInput.AlignVCenter
                                            topPadding: 0
                                            bottomPadding: 0
                                            selectByMouse: true
                                            clip: true
                                            selectionColor: Theme.primaryContainer
                                            selectedTextColor: Theme.onPrimaryContainerColor
                                            onAccepted: rowRoot.commitEdit("command", text)
                                            onActiveFocusChanged: {
                                                if (!activeFocus && rowRoot.editField === "command")
                                                    rowRoot.commitEdit("command", text)
                                            }
                                            Keys.onEscapePressed: rowRoot.cancelEdit()
                                        }
                                    }

                                    // 期望
                                    Item {
                                        Layout.preferredWidth: 100
                                        Layout.fillHeight: true
                                        Text {
                                            anchors.fill: parent
                                            visible: rowRoot.editField !== "expected"
                                            text: rowRoot.expected || "—"
                                            color: rowRoot.expected.length > 0
                                                   ? Theme.onSurfaceColor
                                                   : Theme.onSurfaceVariantColor
                                            font.pixelSize: Theme.fontCaption
                                            elide: Text.ElideRight
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                        TextInput {
                                            id: expEdit
                                            anchors.fill: parent
                                            anchors.topMargin: 5
                                            anchors.bottomMargin: 5
                                            visible: rowRoot.editField === "expected"
                                            text: rowRoot.expected
                                            color: Theme.onSurfaceColor
                                            font.pixelSize: Theme.fontCaption
                                            verticalAlignment: TextInput.AlignVCenter
                                            topPadding: 0
                                            bottomPadding: 0
                                            selectByMouse: true
                                            clip: true
                                            selectionColor: Theme.primaryContainer
                                            selectedTextColor: Theme.onPrimaryContainerColor
                                            onAccepted: rowRoot.commitEdit("expected", text)
                                            onActiveFocusChanged: {
                                                if (!activeFocus && rowRoot.editField === "expected")
                                                    rowRoot.commitEdit("expected", text)
                                            }
                                            Keys.onEscapePressed: rowRoot.cancelEdit()
                                        }
                                    }

                                    Item {
                                        Layout.preferredWidth: 72
                                        Layout.fillHeight: true
                                        AppBadge {
                                            anchors.centerIn: parent
                                            text: root.resultLabel(rowRoot.rowStatus, rowRoot.result)
                                            tone: root.resultTone(rowRoot.rowStatus)
                                            variant: rowRoot.rowStatus === "pending" ? "subtle" : "solid"
                                        }
                                    }

                                    Text {
                                        Layout.preferredWidth: 140
                                        text: rowRoot.output || ""
                                        color: Theme.onSurfaceVariantColor
                                        font.pixelSize: Theme.fontCaption
                                        elide: Text.ElideRight
                                        verticalAlignment: Text.AlignVCenter
                                    }
                                }
                            }

                            function beginEdit(field) {
                                if (root.running)
                                    return
                                editField = field
                                Qt.callLater(function () {
                                    if (field === "description") {
                                        descEdit.forceActiveFocus()
                                        descEdit.selectAll()
                                    } else if (field === "command") {
                                        cmdEdit.forceActiveFocus()
                                        cmdEdit.selectAll()
                                    } else if (field === "expected") {
                                        expEdit.forceActiveFocus()
                                        expEdit.selectAll()
                                    }
                                })
                            }

                            function commitEdit(field, value) {
                                if (editField !== field)
                                    return
                                editField = ""
                                if (App && App.setAutomationCaseField)
                                    App.setAutomationCaseField(index, field, value)
                            }

                            function cancelEdit() {
                                editField = ""
                            }
                        }
                    }
                }
            }
        }
    }
}
