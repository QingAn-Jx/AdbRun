import QtQuick
import Qt5Compat.GraphicalEffects

/**
 * 画布底色：工具窗口的一层"冷光"。
 *
 * 左上近白的冷青，沿对角线缓慢过渡到与纯色画布同亮度的中性浅灰青；
 * 两团柔光几乎等同白色，只把光感铺松，不制造色块。卡片和外框保持实色。
 */
Item {
    id: root
    anchors.fill: parent
    visible: Theme.gradientEnabled
    z: 0
    enabled: false
    clip: true
    opacity: Theme.gradientEnabled ? 1 : 0
    Behavior on opacity {
        enabled: Theme.animationEnabled
        NumberAnimation { duration: Theme.motionMediumMs; easing.type: Easing.OutCubic }
    }

    // 工具画布：柔光只做很轻的一层环境光，强度过高会让浅色底发灰。
    readonly property real _bloom: Theme.isDark ? 0.24 : 0.22
    readonly property real _bloomB: Theme.isDark ? 0.17 : 0.14

    LinearGradient {
        anchors.fill: parent
        start: Qt.point(0, 0)
        // 渐变轴铺到真正的右下角；原来停在 92% / 88%，
        // 右侧和底部边缘会被夹成一块纯末端色，看着像右下角发深。
        end: Qt.point(parent.width, parent.height)
        gradient: Gradient {
            GradientStop { position: 0.00; color: Theme.gradientBgStart }
            GradientStop { position: 0.46; color: Theme.gradientBgMid }
            GradientStop { position: 1.00; color: Theme.gradientBgEnd }
        }
    }

    Item {
        width: parent.width * 1.05
        height: parent.height * 1.20
        x: -width * 0.30
        y: -height * 0.28
        opacity: root._bloom

        RadialGradient {
            anchors.fill: parent
            horizontalRadius: width * 0.52
            verticalRadius: height * 0.48
            gradient: Gradient {
                GradientStop {
                    position: 0.00
                    color: Qt.rgba(Theme.gradientOrbA.r, Theme.gradientOrbA.g, Theme.gradientOrbA.b, 0.38)
                }
                GradientStop {
                    position: 0.42
                    color: Qt.rgba(Theme.gradientOrbA.r, Theme.gradientOrbA.g, Theme.gradientOrbA.b, 0.16)
                }
                GradientStop {
                    position: 0.72
                    color: Qt.rgba(Theme.gradientOrbA.r, Theme.gradientOrbA.g, Theme.gradientOrbA.b, 0.05)
                }
                GradientStop { position: 1.0; color: Qt.rgba(Theme.gradientOrbA.r, Theme.gradientOrbA.g, Theme.gradientOrbA.b, 0) }
            }
        }
    }

    Item {
        width: parent.width * 0.98
        height: parent.height * 1.15
        x: parent.width * 0.32
        y: -height * 0.22
        opacity: root._bloomB

        RadialGradient {
            anchors.fill: parent
            horizontalRadius: width * 0.50
            verticalRadius: height * 0.46
            gradient: Gradient {
                GradientStop {
                    position: 0.00
                    color: Qt.rgba(Theme.gradientOrbC.r, Theme.gradientOrbC.g, Theme.gradientOrbC.b, 0.34)
                }
                GradientStop {
                    position: 0.40
                    color: Qt.rgba(Theme.gradientOrbB.r, Theme.gradientOrbB.g, Theme.gradientOrbB.b, 0.13)
                }
                GradientStop {
                    position: 0.70
                    color: Qt.rgba(Theme.gradientOrbB.r, Theme.gradientOrbB.g, Theme.gradientOrbB.b, 0.04)
                }
                GradientStop { position: 1.0; color: Qt.rgba(Theme.gradientOrbB.r, Theme.gradientOrbB.g, Theme.gradientOrbB.b, 0) }
            }
        }
    }
}
