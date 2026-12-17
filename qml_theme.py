"""
ADBRUN 的 QML 主题和 Windows 无边框外壳辅助。

由早期 QML 样板整理而来，供产品使用。QML 只绑定 Theme.* 令牌。
入口是 run_qml.py，不是这个模块。
"""
from __future__ import annotations

import sys

from PySide6.QtCore import (
    QAbstractNativeEventFilter,
    QObject,
    QTimer,
    Property,
    Signal,
    Slot,
    Qt,
)
from PySide6.QtGui import QColor, QGuiApplication, QFont

UI_GRADIENT_ENABLED_SETTINGS_KEY = "ui_gradient_enabled"
UI_ACCENT_SEED_SETTINGS_KEY = "ui_accent_seed"


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = _clamp(t)
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def _lin(c: float) -> float:
    """把 0–1 的 sRGB 通道转成线性光（WCAG）。"""
    c = _clamp(c)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _rel_luminance(c: QColor) -> float:
    r, g, b = c.redF(), c.greenF(), c.blueF()
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _contrast_ratio(a: QColor, b: QColor) -> float:
    la, lb = _rel_luminance(a), _rel_luminance(b)
    lighter, darker = max(la, lb), min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


def _hsv(h: float, s: float, v: float, a: float = 1.0) -> QColor:
    c = QColor.fromHsvF(_clamp(h), _clamp(s), _clamp(v), _clamp(a))
    return c if c.isValid() else QColor(0, 0, 0)


def _install_ui_font(app: QGuiApplication) -> None:
    """挑一款系统已注册的中文界面字体，不要去加载 TTC 文件。

    对 msyh.ttc / Noto VF 调 `QFontDatabase.addApplicationFont`，冷盘上常常要
    超过一秒，还会挡住第一扇窗口。这些字体族系统里已经注册过；`setFamilies` 就够。
    """
    font = QFont()
    font.setFamilies(
        [
            "Microsoft YaHei UI",
            "Microsoft YaHei",
            "Noto Sans SC",
            "Noto Sans CJK SC",
            "DengXian",
            "SimHei",
            "Segoe UI",
            "Sans Serif",
        ]
    )
    font.setPointSize(10)
    font.setStyleHint(QFont.SansSerif)
    app.setFont(font)


def _normalize_seed(seed: QColor) -> tuple[float, float, float]:
    """把任意 seed 整理到可生成完整色板的区间（灰、荧光、过暗都能兜住）。"""
    h, s, v, _ = seed.getHsvF()
    if s < 0.08:
        h = 0.60  # 灰 seed 默认落到冷静的钴蓝
    s = max(s, 0.32)
    if v < 0.18:
        v = 0.42
    elif v > 0.985:
        v = 0.72
    if s > 0.92 and 0.35 < v < 0.85:
        s = 0.82
    return h, s, v


def _best_on_color(bg: QColor, h: float, prefer_light: bool | None = None) -> QColor:
    """给 on-* 文字挑和背景大约 4.5:1 的对比；用柔白 / 柔墨，不用纯黑。"""
    light = _hsv(h, 0.04, 0.99)          # 柔白（产品用墨）
    dark = _hsv(h, 0.08, 0.16)           # 柔炭灰，不是 #000
    pure_w = QColor("#FFFFFF")
    pure_b = QColor("#141414")

    if prefer_light is True:
        candidates = [light, pure_w, dark, pure_b]
    elif prefer_light is False:
        candidates = [dark, pure_b, light, pure_w]
    else:
        # 自动：中暗底板上优先浅色字（实心主按钮的产品观感）
        candidates = (
            [light, pure_w, dark, pure_b]
            if _rel_luminance(bg) < 0.55
            else [dark, pure_b, light, pure_w]
        )

    best = max(candidates, key=lambda c: _contrast_ratio(c, bg))
    if _contrast_ratio(best, bg) < 4.5:
        best = pure_w if _rel_luminance(bg) < 0.45 else pure_b
    return best


def _ensure_contrast(fg: QColor, bg: QColor, min_ratio: float = 4.5) -> QColor:
    """把前景明度往黑或白推，直到对比够，或已经推到头。"""
    if _contrast_ratio(fg, bg) >= min_ratio:
        return fg
    h, s, v, a = fg.getHsvF()
    bg_l = _rel_luminance(bg)
    # 浅底加深，深底提亮
    step = -0.04 if bg_l > 0.45 else 0.04
    for _ in range(24):
        v = _clamp(v + step)
        trial = _hsv(h, s, v, a)
        if _contrast_ratio(trial, bg) >= min_ratio:
            return trial
        if v <= 0.02 or v >= 0.98:
            break
    return _best_on_color(bg, h)


def _solid_primary_with_light_label(
    h: float, s: float, v: float, *, is_dark: bool
) -> tuple[QColor, QColor]:
    """实心主按钮配色对：品牌底板 + 浅色 onPrimary。

    浅色主题从 seed 出发，只有白字对比不足时才压暗，避免把蓝色一律压成海军蓝；
    深色主题把明度收到中等区间，白字站得住，又不会像霓虹一样抢内容。
    """
    on_light = _hsv(h, 0.04, 0.99)
    pure_w = QColor("#FFFFFF")

    if is_dark:
        ps = min(s, 0.90)
        pv = min(max(v * 0.86, 0.60), 0.82)
    else:
        ps = s
        pv = v

    primary = _hsv(h, ps, pv)
    target = 4.6
    for _ in range(40):
        if _contrast_ratio(on_light, primary) >= target:
            return primary, on_light
        if _contrast_ratio(pure_w, primary) >= target:
            return primary, pure_w
        hh, ss, vv, _ = primary.getHsvF()
        if vv > 0.22:
            vv = _clamp(vv - 0.025)
        else:
            ss = _clamp(ss + 0.02)
        primary = _hsv(hh, ss, vv)

    on = pure_w if _contrast_ratio(pure_w, primary) >= _contrast_ratio(on_light, primary) else on_light
    return primary, on


def _derive_from_seed(seed: QColor, is_dark: bool) -> dict[str, str]:
    """seed 推导整套语义色板。

    表面阶梯保持低彩度中性色（避免整窗染成同一色），强调色保留 seed 的活性；
    primary 给白字实心按钮，accent 给图标 / 指示条 / 选中态，两者分工。
    """
    h, s, v = _normalize_seed(seed)
    primary, on_primary = _solid_primary_with_light_label(h, s, v, is_dark=is_dark)

    if is_dark:
        primary_container = _hsv(h, _clamp(s * 0.36), 0.30)
        on_primary_container = _ensure_contrast(
            _hsv(h, _clamp(s * 0.16), 0.94), primary_container, 4.5
        )
        secondary_container = _mix(_hsv(h, 0.010, 0.132), _hsv(h, s, v), 0.22)
        on_secondary_container = _ensure_contrast(
            _hsv(h, _clamp(s * 0.12), 0.94), secondary_container, 4.5
        )

        # 深色石墨阶梯：画布 -> 卡片 -> 容器 -> 内条，靠明度分层，只留极低色相染色
        bg = _hsv(h, 0.010, 0.070)
        surf_low = _hsv(h, 0.010, 0.108)
        surf_lowest = _hsv(h, 0.010, 0.094)
        surf = _hsv(h, 0.008, 0.118)
        surf_high = _hsv(h, 0.008, 0.155)
        surf_highest = _hsv(h, 0.006, 0.190)
        surf_toolbar = _hsv(h, 0.008, 0.138)
        terminal_well = _hsv(h, 0.012, 0.086)
        on_surf = _ensure_contrast(_hsv(h, 0.004, 0.955), bg, 10.0)
        on_var = _ensure_contrast(_hsv(h, 0.008, 0.70), bg, 4.5)
        outline = _hsv(h, 0.012, 0.38)
        outline_var = _hsv(h, 0.010, 0.215)
        item_hover = QColor(255, 255, 255, 12)
        item_press = QColor(255, 255, 255, 20)
        item_check = QColor(255, 255, 255, 28)
        shadow = QColor(0, 0, 0, 80)
        scrim = QColor(0, 0, 0, 150)
        danger = _hsv(4 / 360, 0.64, 0.90)
        success = _hsv(152 / 360, 0.58, 0.72)
        warning = _hsv(40 / 360, 0.72, 0.84)
        info = _hsv(202 / 360, 0.58, 0.80)
        window_border = _mix(bg, QColor("#FFFFFF"), 0.16)
        window = bg
        window_active = bg
        card_outline = _mix(surf_lowest, QColor("#FFFFFF"), 0.10)
        sheen_light = QColor(255, 255, 255, 40)
        sheen_shade = QColor(0, 0, 0, 28)
    else:
        primary_container = _hsv(h, _clamp(s * 0.12), 0.96)
        on_primary_container = _ensure_contrast(
            _hsv(h, _clamp(s * 0.52), 0.22), primary_container, 4.5
        )
        secondary_container = _mix(QColor("#FFFFFF"), _hsv(h, s, v), 0.16)
        on_secondary_container = _ensure_contrast(
            _hsv(h, _clamp(s * 0.42), 0.28), secondary_container, 4.5
        )

        # 浅色纸感阶梯：冷灰画布 -> 半亮外壳 -> 纯白卡片，靠明度 + 轻阴影分层
        bg = _hsv(h, 0.012, 0.956)
        surf_lowest = QColor("#FFFFFF")
        surf_low = _hsv(h, 0.010, 0.984)
        surf = _hsv(h, 0.014, 0.950)
        surf_high = _hsv(h, 0.016, 0.930)
        surf_highest = _hsv(h, 0.018, 0.905)
        surf_toolbar = _hsv(h, 0.014, 0.966)
        terminal_well = _hsv(h, 0.006, 0.995)
        on_surf = _hsv(h, 0.16, 0.105)
        on_var = _hsv(h, 0.10, 0.43)
        outline = _hsv(h, 0.04, 0.64)
        outline_var = _hsv(h, 0.035, 0.885)
        item_hover = QColor(0, 0, 0, 5)
        item_press = QColor(0, 0, 0, 9)
        item_check = QColor(0, 0, 0, 14)
        shadow = QColor(0, 0, 0, 24)
        scrim = QColor(0, 0, 0, 52)
        danger = QColor("#C81E1E")
        success = QColor("#0F7A32")
        warning = QColor("#A14A07")
        info = QColor("#0369A1")
        window_border = _hsv(h, 0.04, 0.86)
        window = bg
        window_active = bg
        card_outline = QColor("#E4E7EE")
        sheen_light = QColor(255, 255, 255, 54)
        sheen_shade = QColor(0, 0, 0, 16)

    # 换 seed 后各表面亮度会变，正文/次要文字逐个守住 4.5:1
    for text_surface in (bg, surf_lowest, surf_low, surf, surf_high, surf_highest,
                         surf_toolbar, terminal_well):
        on_surf = _ensure_contrast(on_surf, text_surface, 4.5)
        on_var = _ensure_contrast(on_var, text_surface, 4.5)

    # 图标 / 指示条 / 链接用的活性强调色：比实心 primary 更鲜，和 success 绿拉开色相
    if is_dark:
        accent = _hsv(h, _clamp(s * 0.70), 0.88)
        accent = _ensure_contrast(accent, surf_lowest, 4.5)
    else:
        accent = _hsv(h, min(0.95, s * 1.05), min(v, 0.92))
        # 浅色下过亮的天青/青绿会掉到 3:1 以下，保住图标和指示条的可见度
        accent = _ensure_contrast(accent, surf_lowest, 3.2)

    if _rel_luminance(on_primary) < 0.5 and _contrast_ratio(QColor("#FFFFFF"), primary) >= 3.0:
        on_primary = _hsv(h, 0.04, 0.99)
    on_primary = _ensure_contrast(on_primary, primary, 3.5)

    if is_dark:
        on_danger = _hsv(danger.getHsvF()[0], 0.62, 0.24)
    else:
        on_danger = QColor("#FFFFFF")

    # 淡色底上的强调文字（outlined / text 按钮、链接），保证落在卡片上 >= 4.5:1
    if is_dark:
        on_primary_tint = _ensure_contrast(accent, surf_lowest, 4.5)
    else:
        wash = _mix(surf_lowest, primary, 0.12)
        on_primary_tint = _ensure_contrast(primary, wash, 4.5)

    def n(c: QColor) -> str:
        if c.alpha() < 255:
            return c.name(QColor.NameFormat.HexArgb)
        return c.name(QColor.NameFormat.HexRgb)

    return {
        "primary": n(primary),
        "accent": n(accent),
        "onPrimary": n(on_primary),
        "primaryContainer": n(primary_container),
        "onPrimaryContainer": n(on_primary_container),
        "onPrimaryTint": n(on_primary_tint),
        "secondaryContainer": n(secondary_container),
        "onSecondaryContainer": n(on_secondary_container),
        "background": n(bg),
        "onBackground": n(on_surf),
        "surface": n(bg),
        "onSurface": n(on_surf),
        "onSurfaceVariant": n(on_var),
        "surfaceContainerLowest": n(surf_lowest),
        "surfaceContainerLow": n(surf_low),
        "surfaceContainer": n(surf),
        "surfaceContainerHigh": n(surf_high),
        "surfaceContainerHighest": n(surf_highest),
        "surfaceToolbar": n(surf_toolbar),
        "terminalWell": n(terminal_well),
        "outline": n(outline),
        "outlineVariant": n(outline_var),
        "cardOutline": n(card_outline),
        "itemHover": n(item_hover),
        "itemPress": n(item_press),
        "itemCheck": n(item_check),
        "shadow": n(shadow),
        "scrim": n(scrim),
        "sheenLight": n(sheen_light),
        "sheenShade": n(sheen_shade),
        "windowBackground": n(window),
        "windowActiveBackground": n(window_active),
        "windowBorder": n(window_border),
        "danger": n(danger),
        "onDanger": n(on_danger),
        "success": n(success),
        "warning": n(warning),
        "info": n(info),
        "navIndicator": n(primary),
        **_gradient_tokens(h, s, v, primary, bg, is_dark, n),
    }


def _gradient_tokens(
    h: float,
    s: float,
    v: float,
    primary: QColor,
    bg: QColor,
    is_dark: bool,
    n,
) -> dict[str, str]:
    """
    画布上的环境光：一层近乎中性的浅色斜向雾面 + 两团同族柔光。

    这是工具类应用的画布，不是海报：渐变只负责"光从左上过来"，不能把
    整窗压暗，也不能让画布比关闭渐变时的纯色底更沉。

    配色约束：
      - 明度沿对角线单调下降，且终点亮度≈关闭渐变时的 background：
        打开渐变只会把左上提亮，右下不额外压深。
      - 彩度压到 0.04~0.07，色相只做 ±10° 左右的小幅偏移；远看是中性
        冷灰，近看才有一点品牌青，不会盖过终端和卡片。
      - 中间色标取两端的 RGB 线性插值：三点共线，46% 处不会浮出折点。
      - 光斑几乎等同白色，只做柔光；不制造彩色斑点，也不引入补色。
    """
    if is_dark:
        # 单光源：左上微微抬起，右下收回到画布本身的深度。
        hc = (h + 0.015) % 1.0
        hw = (h - 0.028) % 1.0
        orb_a = _hsv(hc, _clamp(s * 0.36), 0.235)
        orb_b = _hsv(h, _clamp(s * 0.30), 0.205)
        orb_c = _hsv(hw, _clamp(s * 0.32), 0.220)
        g_bg0 = _hsv(hc, _clamp(s * 0.32), 0.145)
        g_bg2 = _hsv(hw, _clamp(s * 0.34), 0.100)
        g_sf0 = _hsv(h, 0.012, 0.175)
        g_sf1 = g_sf0
        g_nv1 = bg
        g_pr0 = primary
        g_pr1 = primary
        g_pr2 = primary
    else:
        # 浅色：近白的冷青 → 与纯色画布同亮度的中性浅灰青。
        # 整体亮度对齐 background（约 L 0.85）：开渐变不会改变整窗明暗，
        # 只在左上多一层光；页面壳仍能靠 1.04 左右的对比和阴影浮起来。
        hc = (h + 0.022) % 1.0   # 约 194°：冷青
        hw = (h - 0.025) % 1.0   # 约 183°：品牌青本身
        orb_a = _hsv(hc, 0.045, 0.995)
        orb_b = _hsv(h, 0.035, 0.995)
        orb_c = _hsv(hw, 0.050, 0.995)
        g_bg0 = _hsv(hc, 0.055, 0.958)
        g_bg2 = _hsv(hw, 0.075, 0.938)
        g_sf0 = QColor("#FFFFFF")
        g_sf1 = QColor("#FFFFFF")
        g_nv1 = QColor("#FAFAFA")
        g_pr0 = primary
        g_pr1 = primary
        g_pr2 = primary

    # 与 QML 的 0.46 停点对齐，保证三个色标共线 → 不会出现可见的折点。
    g_bg1 = _mix(g_bg0, g_bg2, 0.46)
    g_nv0 = _mix(bg, orb_a, 0.06) if is_dark else QColor("#FFFFFF")

    return {
        "gradientOrbA": n(orb_a),
        "gradientOrbB": n(orb_b),
        "gradientOrbC": n(orb_c),
        "gradientBgStart": n(g_bg0),
        "gradientBgMid": n(g_bg1),
        "gradientBgEnd": n(g_bg2),
        "gradientSurfaceStart": n(g_sf0),
        "gradientSurfaceEnd": n(g_sf1),
        "gradientNavStart": n(g_nv0),
        "gradientNavEnd": n(g_nv1),
        "gradientPrimaryStart": n(g_pr0),
        "gradientPrimaryMid": n(g_pr1),
        "gradientPrimaryEnd": n(g_pr2),
    }


class Theme(QObject):
    """语义令牌。QML 只绑定 Theme.*，控件里不要写死品牌色十六进制。"""

    changed = Signal()
    modeChanged = Signal()
    isDarkChanged = Signal()
    animationEnabledChanged = Signal()
    gradientEnabledChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._mode = "system"
        # 沉稳的青绿色：透气、清新（welcome-dna 清新），不用 MD3 紫 / Fluent 蓝的套话色
        self._seed = self._load_seed()
        self._animation_enabled = True
        # 画布上多段柔品牌色罩。卡片保持实心。
        self._gradient_enabled = self._load_gradient_enabled()
        self._system_dark = False
        self._scheme: dict[str, str] = {}

        app = QGuiApplication.instance()
        if app is not None:
            hints = app.styleHints()
            if hints is not None and hasattr(hints, "colorScheme"):
                try:
                    self._system_dark = hints.colorScheme() == Qt.ColorScheme.Dark
                except Exception:
                    self._system_dark = False
                if hasattr(hints, "colorSchemeChanged"):
                    try:
                        hints.colorSchemeChanged.connect(self._on_system_scheme)
                    except Exception:
                        pass
        self._refresh()

    def _on_system_scheme(self, scheme) -> None:
        try:
            dark = scheme == Qt.ColorScheme.Dark
        except Exception:
            dark = int(scheme) == 1 if scheme is not None else False
        if self._system_dark != dark:
            self._system_dark = dark
            if self._mode == "system":
                old = self.isDark
                self._refresh()
                if old != self.isDark:
                    self.isDarkChanged.emit()

    def _resolve_dark(self) -> bool:
        if self._mode == "dark":
            return True
        if self._mode == "light":
            return False
        return self._system_dark

    def _refresh(self) -> None:
        self._scheme = _derive_from_seed(self._seed, self._resolve_dark())
        self.changed.emit()

    def _c(self, key: str, fallback: str) -> QColor:
        raw = self._scheme.get(key) or fallback
        color = QColor(raw)
        return color if color.isValid() else QColor(fallback)

    def getMode(self) -> str:
        return self._mode

    def getIsDark(self) -> bool:
        return self._resolve_dark()

    def getAnimationEnabled(self) -> bool:
        return self._animation_enabled

    def getGradientEnabled(self) -> bool:
        return self._gradient_enabled

    def getSeed(self) -> QColor:
        return QColor(self._seed)

    @Slot(str)
    def setMode(self, mode: str) -> None:
        mode = (mode or "system").lower()
        if mode not in ("light", "dark", "system"):
            mode = "system"
        if self._mode == mode:
            return
        old_dark = self._resolve_dark()
        self._mode = mode
        self.modeChanged.emit()
        self._refresh()
        if old_dark != self._resolve_dark():
            self.isDarkChanged.emit()

    @Slot(str)
    def setSeedHex(self, hex_color: str) -> None:
        color = QColor(hex_color)
        if not color.isValid() or self._seed.name() == color.name():
            return
        self._seed = color
        self._persist_seed(color.name())
        self.changed.emit()  # 种子色显示
        self._refresh()

    def _load_seed(self) -> QColor:
        """读取上次保存的强调色；旧配置没有这个键时用默认钴蓝。"""
        try:
            from terminal_app.config.app_config import load_app_section

            settings = load_app_section("settings", {})
            if isinstance(settings, dict):
                raw = str(settings.get(UI_ACCENT_SEED_SETTINGS_KEY) or "").strip()
                color = QColor(raw)
                if color.isValid():
                    return color
        except Exception:
            pass
        return QColor("#3B82F6")

    def _persist_seed(self, hex_color: str) -> None:
        try:
            from terminal_app.config.app_config import load_app_section, save_app_section

            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            if settings.get(UI_ACCENT_SEED_SETTINGS_KEY) == hex_color:
                return
            settings[UI_ACCENT_SEED_SETTINGS_KEY] = hex_color
            save_app_section("settings", settings)
        except Exception:
            pass

    @Slot(bool)
    def setAnimationEnabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self._animation_enabled == enabled:
            return
        self._animation_enabled = enabled
        self.animationEnabledChanged.emit()

    @Slot(bool)
    def setGradientEnabled(self, enabled: bool) -> None:
        """开关环境画布罩色。卡片和外壳保持实心。"""
        enabled = bool(enabled)
        if self._gradient_enabled == enabled:
            return
        self._gradient_enabled = enabled
        self._persist_gradient_enabled(enabled)
        self.gradientEnabledChanged.emit()
        # 表面在渐变和实心之间重新绑定；同时通知用色的一方
        self.changed.emit()

    def _load_gradient_enabled(self) -> bool:
        try:
            from terminal_app.config.app_config import load_app_section

            settings = load_app_section("settings", {})
            if isinstance(settings, dict) and UI_GRADIENT_ENABLED_SETTINGS_KEY in settings:
                return bool(settings.get(UI_GRADIENT_ENABLED_SETTINGS_KEY))
        except Exception:
            pass
        return False

    def _persist_gradient_enabled(self, enabled: bool) -> None:
        try:
            from terminal_app.config.app_config import load_app_section, save_app_section

            settings = load_app_section("settings", {})
            if not isinstance(settings, dict):
                settings = {}
            next_value = bool(enabled)
            if settings.get(UI_GRADIENT_ENABLED_SETTINGS_KEY) == next_value:
                return
            settings[UI_GRADIENT_ENABLED_SETTINGS_KEY] = next_value
            save_app_section("settings", settings)
        except Exception:
            pass

    # --- 颜色 ---
    def gPrimary(self) -> QColor:
        return self._c("primary", "#3371D6")

    def gAccent(self) -> QColor:
        """图标 / 指示条 / 选中态用的活性强调色。"""
        return self._c("accent", "#3B82F6")

    def gOnPrimaryTint(self) -> QColor:
        """淡色底上的强调文字（按钮 text / outlined、链接）。"""
        return self._c("onPrimaryTint", "#2E66C2")

    def gOnPrimary(self) -> QColor:
        return self._c("onPrimary", "#F7FFFE")

    def gPrimaryContainer(self) -> QColor:
        return self._c("primaryContainer", "#D4F5F1")

    def gOnPrimaryContainer(self) -> QColor:
        return self._c("onPrimaryContainer", "#0A3D38")

    def gSecondaryContainer(self) -> QColor:
        return self._c("secondaryContainer", "#E8F7F5")

    def gOnSecondaryContainer(self) -> QColor:
        return self._c("onSecondaryContainer", "#0F2E2B")

    def gBackground(self) -> QColor:
        # passion8 浅色 --background #fff
        return self._c("background", "#FFFFFF")

    def gOnBackground(self) -> QColor:
        # passion8 --foreground #0a0a0a 的对应墨色
        return self._c("onBackground", "#0A0A0A")

    def gSurface(self) -> QColor:
        return self._c("surface", "#FFFFFF")

    def gOnSurface(self) -> QColor:
        return self._c("onSurface", "#0A0A0A")

    def gOnSurfaceVariant(self) -> QColor:
        # passion8 --muted-foreground #606060 的对应灰字
        return self._c("onSurfaceVariant", "#606060")

    def gSurfaceContainerLowest(self) -> QColor:
        return self._c("surfaceContainerLowest", "#FFFFFF")

    def gSurfaceContainerLow(self) -> QColor:
        return self._c("surfaceContainerLow", "#FAFAFA")

    def gSurfaceContainer(self) -> QColor:
        # passion8 --muted #f5f5f5 的对应槽色
        return self._c("surfaceContainer", "#F5F5F5")

    def gSurfaceContainerHigh(self) -> QColor:
        return self._c("surfaceContainerHigh", "#F0F0F0")

    def gSurfaceContainerHighest(self) -> QColor:
        return self._c("surfaceContainerHighest", "#EBEBEB")

    def gTerminalWell(self) -> QColor:
        return self._c("terminalWell", "#1A1C1C")

    def gSurfaceToolbar(self) -> QColor:
        # 窗格标题条：深色提亮、浅色压暗，与正文形成台阶。
        return self._c("surfaceToolbar", "#F7FAF9")

    def gTerminalWellHex(self) -> str:
        return self.gTerminalWell().name(QColor.NameFormat.HexRgb)

    def gOutline(self) -> QColor:
        return self._c("outline", "#6F7876")

    def gOutlineVariant(self) -> QColor:
        return self._c("outlineVariant", "#E7EAF0")

    def gCardOutline(self) -> QColor:
        """卡片描边：浅色几乎不可见，深色给 1px 低对比高光边。"""
        return self._c("cardOutline", "#E4E7EE")

    def gSheenLight(self) -> QColor:
        return self._c("sheenLight", "#36FFFFFF")

    def gSheenShade(self) -> QColor:
        return self._c("sheenShade", "#10000000")

    def gItemHover(self) -> QColor:
        return self._c("itemHover", "#14000000")

    def gItemPress(self) -> QColor:
        return self._c("itemPress", "#1F000000")

    def gItemCheck(self) -> QColor:
        return self._c("itemCheck", "#28000000")

    def gShadow(self) -> QColor:
        return self._c("shadow", "#30000000")

    def gScrim(self) -> QColor:
        return self._c("scrim", "#50000000")

    def gWindowBackground(self) -> QColor:
        return self._c("windowBackground", "#FFFFFF")

    def gWindowActiveBackground(self) -> QColor:
        return self._c("windowActiveBackground", "#FFFFFF")

    def gWindowBorder(self) -> QColor:
        # 不透明的 1px 边板色；窗口和桌面的分隔优先靠 DWM 阴影
        return self._c("windowBorder", "#E0E0E0")

    def gDanger(self) -> QColor:
        # passion8 --destructive 的对应危险色
        return self._c("danger", "#C4312A")

    def gOnDanger(self) -> QColor:
        """压在 danger 实心底板上的墨色。深色下 danger 是浅红，必须换深红墨，
        白色字压浅红只有 2.4:1（MD3 深色 error / onError 也是这个配法）。"""
        return self._c("onDanger", "#FDF6F5")

    def gSuccess(self) -> QColor:
        # passion8 --success 的对应成功色
        return self._c("success", "#009767")

    def gWarning(self) -> QColor:
        # passion8 --warning 的对应警告色
        return self._c("warning", "#CD8900")

    def gInfo(self) -> QColor:
        return self._c("info", "#0369A1")

    # --- 环境罩色光斑 + 旧渐变色标（gradientEnabled 时用） ---
    def gGradientOrbA(self) -> QColor:
        return self._c("gradientOrbA", "#F4FCFD")

    def gGradientOrbB(self) -> QColor:
        return self._c("gradientOrbB", "#F6FCFC")

    def gGradientOrbC(self) -> QColor:
        return self._c("gradientOrbC", "#F4FCFB")

    def gGradientBgStart(self) -> QColor:
        return self._c("gradientBgStart", "#E7F4F4")

    def gGradientBgMid(self) -> QColor:
        return self._c("gradientBgMid", "#E2F1EF")

    def gGradientBgEnd(self) -> QColor:
        return self._c("gradientBgEnd", "#DDEFEB")

    def gGradientSurfaceStart(self) -> QColor:
        return self._c("gradientSurfaceStart", "#FFFFFF")

    def gGradientSurfaceEnd(self) -> QColor:
        return self._c("gradientSurfaceEnd", "#FFFFFF")

    def gGradientNavStart(self) -> QColor:
        return self._c("gradientNavStart", "#FFFFFF")

    def gGradientNavEnd(self) -> QColor:
        return self._c("gradientNavEnd", "#FAFAFA")

    def gGradientPrimaryStart(self) -> QColor:
        return self._c("gradientPrimaryStart", "#3371D6")

    def gGradientPrimaryMid(self) -> QColor:
        return self._c("gradientPrimaryMid", "#3371D6")

    def gGradientPrimaryEnd(self) -> QColor:
        return self._c("gradientPrimaryEnd", "#3371D6")

    # --- 布局 / 字号 / 动效（常量，形态语言：柔和 MD3） ---
    def space1(self) -> int:
        return 4

    def space2(self) -> int:
        return 8

    def space3(self) -> int:
        return 12

    def space4(self) -> int:
        return 16

    def space5(self) -> int:
        return 20

    def space6(self) -> int:
        return 24

    def space8(self) -> int:
        return 32

    def navWidth(self) -> int:
        # 展开的抽屉——图标加文字都放得下，不用挤到省略
        return 240

    def navCollapsedWidth(self) -> int:
        # 图标轨——layout-and-surfaces：窄轨 / 收起轨
        return 68

    def pageMaxWidth(self) -> int:
        # passion8 管理页内容比纯表单栏更宽，留出呼吸
        return 960

    def scrollGutter(self) -> int:
        """页面滚动条右侧预留的一条，滑块才不会压在卡片上。

        对齐 AppScrollBar 厚度（10）+ edgeMargin（2）+ 2px 空隙。
        """
        return 14

    def titleBarHeight(self) -> int:
        # 紧凑的桌面外壳：放得下模式芯片，─□× 的点击区也是全高。
        # （Fluent 标题栏常常 32–40；工具更喜欢 36，视觉中心更稳。）
        return 36

    def workbenchChromeH(self) -> int:
        """工作台顶带：SessionTabBar、侧栏标题 / 搜索、终端外壳。"""
        return 36

    def fontTitle(self) -> int:
        return 24

    def fontHeadline(self) -> int:
        return 17

    def fontTitleSmall(self) -> int:
        return 15

    def fontBody(self) -> int:
        return 13

    def fontLabel(self) -> int:
        return 12

    def fontCaption(self) -> int:
        return 11

    def shapeXs(self) -> int:
        # passion8 圆角档：sm 大约 0.3–0.5rem 这一族，给芯片 / 紧凑控件
        return 6

    def shapeSm(self) -> int:
        return 8

    def shapeMd(self) -> int:
        # 卡片 / 面板——靠近 passion8 --radius-md（1rem 基准下大约 0.8rem）
        return 14

    def shapeLg(self) -> int:
        # 对话框 / 头图底板——passion8 --radius 1rem
        return 16

    def shapeFull(self) -> int:
        return 999

    def stateHover(self) -> float:
        return 0.08

    def stateFocus(self) -> float:
        return 0.12

    def statePressed(self) -> float:
        return 0.12

    def motionShortMs(self) -> int:
        # 偏 Fluent 的微交互（手感 120–200）
        return 140

    def motionMediumMs(self) -> int:
        # 面板 / 页面 / 页签指示条
        return 220

    def elevCard(self) -> int:
        # 卡片上的柔环境抬起（两种主题都有）——不要平切的缺口
        return 1 if self._resolve_dark() else 2

    def elevRaised(self) -> int:
        return 2 if self._resolve_dark() else 3

    # 桌面密度阶梯（控件手感 26–34 的工具档；MD3 默认主按钮 40）
    # sm：工具栏 / 紧凑表格 · md：表单 / 导航 · lg：对话框主按钮
    def controlHeightSm(self) -> int:
        return 30

    def controlHeightMd(self) -> int:
        return 36

    def controlHeightLg(self) -> int:
        return 40

    mode = Property(str, getMode, notify=modeChanged)
    isDark = Property(bool, getIsDark, notify=isDarkChanged)
    animationEnabled = Property(bool, getAnimationEnabled, notify=animationEnabledChanged)
    gradientEnabled = Property(bool, getGradientEnabled, notify=gradientEnabledChanged)
    seed = Property(QColor, getSeed, notify=changed)

    primary = Property(QColor, gPrimary, notify=changed)
    accent = Property(QColor, gAccent, notify=changed)
    onPrimaryColor = Property(QColor, gOnPrimary, notify=changed)
    onPrimaryTintColor = Property(QColor, gOnPrimaryTint, notify=changed)
    primaryContainer = Property(QColor, gPrimaryContainer, notify=changed)
    onPrimaryContainerColor = Property(QColor, gOnPrimaryContainer, notify=changed)
    secondaryContainer = Property(QColor, gSecondaryContainer, notify=changed)
    onSecondaryContainerColor = Property(QColor, gOnSecondaryContainer, notify=changed)
    background = Property(QColor, gBackground, notify=changed)
    onBackgroundColor = Property(QColor, gOnBackground, notify=changed)
    surface = Property(QColor, gSurface, notify=changed)
    onSurfaceColor = Property(QColor, gOnSurface, notify=changed)
    onSurfaceVariantColor = Property(QColor, gOnSurfaceVariant, notify=changed)
    surfaceContainerLowest = Property(QColor, gSurfaceContainerLowest, notify=changed)
    surfaceContainerLow = Property(QColor, gSurfaceContainerLow, notify=changed)
    surfaceContainer = Property(QColor, gSurfaceContainer, notify=changed)
    surfaceContainerHigh = Property(QColor, gSurfaceContainerHigh, notify=changed)
    surfaceContainerHighest = Property(QColor, gSurfaceContainerHighest, notify=changed)
    surfaceToolbar = Property(QColor, gSurfaceToolbar, notify=changed)
    terminalWell = Property(QColor, gTerminalWell, notify=changed)
    terminalWellHex = Property(str, gTerminalWellHex, notify=changed)
    outline = Property(QColor, gOutline, notify=changed)
    outlineVariant = Property(QColor, gOutlineVariant, notify=changed)
    cardOutline = Property(QColor, gCardOutline, notify=changed)
    sheenLight = Property(QColor, gSheenLight, notify=changed)
    sheenShade = Property(QColor, gSheenShade, notify=changed)
    itemHover = Property(QColor, gItemHover, notify=changed)
    itemPress = Property(QColor, gItemPress, notify=changed)
    itemCheck = Property(QColor, gItemCheck, notify=changed)
    shadow = Property(QColor, gShadow, notify=changed)
    scrim = Property(QColor, gScrim, notify=changed)
    windowBackground = Property(QColor, gWindowBackground, notify=changed)
    windowActiveBackground = Property(QColor, gWindowActiveBackground, notify=changed)
    windowBorder = Property(QColor, gWindowBorder, notify=changed)
    danger = Property(QColor, gDanger, notify=changed)
    onDangerColor = Property(QColor, gOnDanger, notify=changed)
    success = Property(QColor, gSuccess, notify=changed)
    warning = Property(QColor, gWarning, notify=changed)
    info = Property(QColor, gInfo, notify=changed)

    gradientOrbA = Property(QColor, gGradientOrbA, notify=changed)
    gradientOrbB = Property(QColor, gGradientOrbB, notify=changed)
    gradientOrbC = Property(QColor, gGradientOrbC, notify=changed)
    gradientBgStart = Property(QColor, gGradientBgStart, notify=changed)
    gradientBgMid = Property(QColor, gGradientBgMid, notify=changed)
    gradientBgEnd = Property(QColor, gGradientBgEnd, notify=changed)
    gradientSurfaceStart = Property(QColor, gGradientSurfaceStart, notify=changed)
    gradientSurfaceEnd = Property(QColor, gGradientSurfaceEnd, notify=changed)
    gradientNavStart = Property(QColor, gGradientNavStart, notify=changed)
    gradientNavEnd = Property(QColor, gGradientNavEnd, notify=changed)
    gradientPrimaryStart = Property(QColor, gGradientPrimaryStart, notify=changed)
    gradientPrimaryMid = Property(QColor, gGradientPrimaryMid, notify=changed)
    gradientPrimaryEnd = Property(QColor, gGradientPrimaryEnd, notify=changed)

    space1 = Property(int, space1, constant=True)
    space2 = Property(int, space2, constant=True)
    space3 = Property(int, space3, constant=True)
    space4 = Property(int, space4, constant=True)
    space5 = Property(int, space5, constant=True)
    space6 = Property(int, space6, constant=True)
    space8 = Property(int, space8, constant=True)
    navWidth = Property(int, navWidth, constant=True)
    navCollapsedWidth = Property(int, navCollapsedWidth, constant=True)
    pageMaxWidth = Property(int, pageMaxWidth, constant=True)
    scrollGutter = Property(int, scrollGutter, constant=True)
    titleBarHeight = Property(int, titleBarHeight, constant=True)
    workbenchChromeH = Property(int, workbenchChromeH, constant=True)
    controlHeightSm = Property(int, controlHeightSm, constant=True)
    controlHeightMd = Property(int, controlHeightMd, constant=True)
    controlHeightLg = Property(int, controlHeightLg, constant=True)
    fontTitle = Property(int, fontTitle, constant=True)
    fontHeadline = Property(int, fontHeadline, constant=True)
    fontTitleSmall = Property(int, fontTitleSmall, constant=True)
    fontBody = Property(int, fontBody, constant=True)
    fontLabel = Property(int, fontLabel, constant=True)
    fontCaption = Property(int, fontCaption, constant=True)
    shapeXs = Property(int, shapeXs, constant=True)
    shapeSm = Property(int, shapeSm, constant=True)
    shapeMd = Property(int, shapeMd, constant=True)
    shapeLg = Property(int, shapeLg, constant=True)
    shapeFull = Property(int, shapeFull, constant=True)
    stateHover = Property(float, stateHover, constant=True)
    stateFocus = Property(float, stateFocus, constant=True)
    statePressed = Property(float, statePressed, constant=True)
    motionShortMs = Property(int, motionShortMs, constant=True)
    motionMediumMs = Property(int, motionMediumMs, constant=True)
    elevCard = Property(int, elevCard, notify=isDarkChanged)
    elevRaised = Property(int, elevRaised, notify=isDarkChanged)


def _colorref(c: QColor) -> int:
    """给 DwmSetWindowAttribute 边框色用的 COLORREF，格式 0x00BBGGRR。"""
    return int(c.red()) | (int(c.green()) << 8) | (int(c.blue()) << 16)


class _WinFramelessFilter(QAbstractNativeEventFilter):
    """去掉系统标题栏，同时保留 WS_CAPTION 和厚边框。

    QML Window 只有 FramelessWindowHint；apply_win_shell 会把 WS_CAPTION 加回去，
    Aero Snap 和任务栏缩略图才还能用。没有 WM_NCCALCSIZE 的话，有些机器上
    Windows 仍会画出原生标题栏（常见于桌面机 / Win11 24H2）。

    最大化必须铺满工作区，做法同旧 Widgets 版窗口（该模块已移除）：
      · WM_GETMINMAXINFO → 外框最大矩形按边框厚度超出工作区
      · WM_NCCALCSIZE → DefWindowProc 保留左 / 右 / 下边框；顶边还给自定义
        标题栏；最大化时只补顶边（不是四边都补）

    注意：DefWindowProcW 的返回类型必须是 c_ssize_t，LPARAM 用指针宽度——
    有些构建里 wintypes.LPARAM 是有符号 32 位，会截断 64 位的 lParam。
    """

    WM_NCCALCSIZE = 0x0083
    WM_GETMINMAXINFO = 0x0024
    DWMWA_VISIBLE_FRAME_BORDER_THICKNESS = 37
    SM_CXFRAME = 32
    SM_CYFRAME = 33
    SM_CXPADDEDBORDER = 92
    MONITOR_DEFAULTTONEAREST = 2

    def __init__(self, hwnd: int, window=None) -> None:
        super().__init__()
        self._hwnd = int(hwnd)
        self._window = window  # QQuickWindow——给 GETMINMAXINFO 用的最小尺寸
        self._params_type = None
        self._minmax_types = None

    def nativeEventFilter(self, eventType, message):  # noqa: N802
        et = eventType
        if isinstance(et, (bytes, bytearray)):
            et = bytes(et).decode("latin1", errors="ignore")
        elif not isinstance(et, str):
            try:
                et = bytes(et).decode("latin1", errors="ignore")
            except Exception:
                return False
        if et not in ("windows_generic_MSG", "windows_dispatcher_MSG"):
            return False

        try:
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(int(message))
            if int(msg.hWnd) != self._hwnd:
                return False
            mid = int(msg.message)
            hwnd = int(msg.hWnd)
            wparam = int(msg.wParam)
            lparam = int(msg.lParam)

            if mid == self.WM_NCCALCSIZE:
                result = self._nccalcsize(hwnd, wparam, lparam)
                if result is None:
                    return False
                return True, result

            if mid == self.WM_GETMINMAXINFO:
                result = self._getminmaxinfo(hwnd, lparam)
                if result is None:
                    return False
                return True, result

            return False
        except Exception:
            return False

    def _def_window_proc(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        import ctypes
        from ctypes import wintypes

        proc = ctypes.windll.user32.DefWindowProcW
        proc.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        proc.restype = ctypes.c_ssize_t
        return int(proc(hwnd, message, wparam, lparam))

    def _frame_thickness(self, hwnd: int, *, horizontal: bool) -> int:
        from ctypes import windll

        user32 = windll.user32
        metric = self.SM_CXFRAME if horizontal else self.SM_CYFRAME
        get_for_dpi = getattr(user32, "GetSystemMetricsForDpi", None)
        dpi = 96
        try:
            dpi = int(user32.GetDpiForWindow(hwnd)) or 96
        except Exception:
            pass
        try:
            if get_for_dpi is not None:
                return max(
                    1,
                    int(get_for_dpi(metric, dpi))
                    + int(get_for_dpi(self.SM_CXPADDEDBORDER, dpi)),
                )
            return max(
                1,
                int(user32.GetSystemMetrics(metric))
                + int(user32.GetSystemMetrics(self.SM_CXPADDEDBORDER)),
            )
        except Exception:
            return 8

    def _visible_border(self, hwnd: int) -> int:
        try:
            from ctypes import byref, c_uint, sizeof, windll

            visible_border = c_uint(0)
            hr = windll.dwmapi.DwmGetWindowAttribute(
                hwnd,
                self.DWMWA_VISIBLE_FRAME_BORDER_THICKNESS,
                byref(visible_border),
                sizeof(visible_border),
            )
            if hr == 0 and visible_border.value:
                return int(visible_border.value)
        except Exception:
            pass
        return 0

    def _visibility_code(self) -> int:
        """把 QWindow.Visibility 收成 int。PySide6 可能返回不能直接 int() 的枚举。

        Windowed=2，Minimized=3，Maximized=4，FullScreen=5。
        """
        win = self._window
        if win is None:
            return 0
        try:
            v = win.visibility()
        except Exception:
            return 0
        try:
            return int(v)
        except Exception:
            pass
        try:
            return int(getattr(v, "value", 0))
        except Exception:
            pass
        name = str(v)
        if "FullScreen" in name:
            return 5
        if "Maximized" in name:
            return 4
        if "Minimized" in name:
            return 3
        if "Windowed" in name:
            return 2
        return 0

    def _is_fullscreen(self) -> bool:
        return self._visibility_code() == 5

    def _work_area(self, hwnd: int):
        """返回显示器工作区 RECT；拿不到就返回 None。"""
        try:
            import ctypes
            from ctypes import byref, windll
            from ctypes import wintypes

            mon = windll.user32.MonitorFromWindow(
                hwnd, self.MONITOR_DEFAULTTONEAREST
            )
            if not mon:
                return None

            class MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD),
                ]

            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if not windll.user32.GetMonitorInfoW(mon, byref(mi)):
                return None
            return mi.rcWork
        except Exception:
            return None

    def _rect_matches_work(
        self, left: int, top: int, right: int, bottom: int, work, tol: int = 4
    ) -> bool:
        if work is None:
            return False
        return (
            abs(left - int(work.left)) <= tol
            and abs(top - int(work.top)) <= tol
            and abs(right - int(work.right)) <= tol
            and abs(bottom - int(work.bottom)) <= tol
        )

    def _is_maximized_state(self, hwnd: int, proposed=None) -> bool:
        """外壳应当铺满工作区时返回 True。

        QML 的 QWindow.showMaximized() 常常已经按工作区定了尺寸，却没有
        设上 WS_MAXIMIZE，所以 IsZoomed() 仍是 False。NCCALCSIZE 也可能在
        Qt Visibility 变成 Maximized 之前就到了——所以拿提议的外框矩形
        去对显示器工作区。
        """
        from ctypes import byref, windll
        from ctypes import wintypes

        if self._visibility_code() in (4, 5):
            return True
        try:
            if bool(windll.user32.IsZoomed(hwnd)):
                return True
        except Exception:
            pass
        try:
            style = int(windll.user32.GetWindowLongW(hwnd, -16))
            if style & 0x01000000:  # WS_MAXIMIZE 最大化样式
                return True
        except Exception:
            pass

        work = self._work_area(hwnd)
        if proposed is not None:
            try:
                if self._rect_matches_work(
                    int(proposed.left),
                    int(proposed.top),
                    int(proposed.right),
                    int(proposed.bottom),
                    work,
                ):
                    return True
            except Exception:
                pass

        # 当前窗口矩形 ≈ 工作区（Qt 式最大化稳定之后）
        try:
            wr = wintypes.RECT()
            if not windll.user32.GetWindowRect(hwnd, byref(wr)):
                return False
            return self._rect_matches_work(
                int(wr.left), int(wr.top), int(wr.right), int(wr.bottom), work
            )
        except Exception:
            return False

    def _nccalcsize(self, hwnd: int, wparam: int, lparam: int) -> int | None:
        """保留原生左 / 右 / 下边框，去掉标题栏；最大化时铺满工作区。"""
        if not lparam:
            return None

        from ctypes import POINTER, Structure, c_void_p, cast, windll
        from ctypes import wintypes

        if self._params_type is None:

            class NCCALCSIZE_PARAMS(Structure):
                _fields_ = [
                    ("rgrc", wintypes.RECT * 3),
                    ("lppos", c_void_p),
                ]

            self._params_type = NCCALCSIZE_PARAMS

        if wparam:
            params = cast(lparam, POINTER(self._params_type)).contents
            client_rect = params.rgrc[0]
        else:
            client_rect = cast(lparam, POINTER(wintypes.RECT)).contents

        original_left = int(client_rect.left)
        original_top = int(client_rect.top)
        original_right = int(client_rect.right)
        original_bottom = int(client_rect.bottom)

        is_fullscreen = self._is_fullscreen()
        win_zoomed = False
        try:
            win_zoomed = bool(windll.user32.IsZoomed(hwnd))
        except Exception:
            win_zoomed = False

        # 用提议的外框矩形，才能在 NCCALCSIZE 进行中认出最大化
        # （这一刻 Qt Visibility 可能还是 Windowed）。
        is_maximized = self._is_maximized_state(hwnd, client_rect)

        if is_fullscreen:
            # 真正全屏：客户区等于提议的外框矩形，不留边框内缩。
            return 0

        if is_maximized and not win_zoomed:
            # Qt 式最大化：外框已经等于工作区，但 IsZoomed 是 false，
            # DefWindowProc 仍会切掉左 / 右 / 下，留下一条看得见的缝。
            # 客户区就用完整的提议矩形。
            client_rect.left = original_left
            client_rect.top = original_top
            client_rect.right = original_right
            client_rect.bottom = original_bottom
            return 0

        # 还原状态（或真正的 WS_MAXIMIZE，外框已经超出）：
        # DefWindowProc 保住稳定的左 / 右 / 下系统边框。
        original_result = self._def_window_proc(
            hwnd, self.WM_NCCALCSIZE, wparam, lparam
        )
        if original_result != 0:
            return original_result

        # 把提议的顶边还回去，自定义标题栏才占得住标题条。
        client_rect.top = original_top

        if win_zoomed:
            # 只补顶边（自动隐藏任务栏 / 显示器边缘）。左 / 右 / 下已经由
            # DefWindowProc 内缩；GETMINMAXINFO 向外超一点，客户区才能铺满。
            client_rect.top += self._frame_thickness(hwnd, horizontal=False)
        else:
            # Win11 细 DWM 边，盖在厚边框客户区上（还原路径）。
            border = self._visible_border(hwnd)
            if border:
                client_rect.top += border
                client_rect.bottom += border

        # QWindowKit 返回 0：原点一动，WVR_REDRAW 可能把内容画歪。
        return 0

    def _getminmaxinfo(self, hwnd: int, lparam: int) -> int | None:
        """把最大外框放大，DefWindowProc 扣掉边框后仍能铺满工作区。

        不这样做的话，最大化的厚边框窗口会在右 / 下（常常还有顶）留下
        一条边框宽的缝——就是那种经典的“没铺满屏幕”。
        """
        if not lparam:
            return None

        import ctypes
        from ctypes import wintypes

        if self._minmax_types is None:

            class POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

            class MINMAXINFO(ctypes.Structure):
                _fields_ = [
                    ("ptReserved", POINT),
                    ("ptMaxSize", POINT),
                    ("ptMaxPosition", POINT),
                    ("ptMinTrackSize", POINT),
                    ("ptMaxTrackSize", POINT),
                ]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD),
                ]

            self._minmax_types = (POINT, MINMAXINFO, MONITORINFO)

        _POINT, MINMAXINFO, MONITORINFO = self._minmax_types
        user32 = ctypes.windll.user32

        monitor = user32.MonitorFromWindow(hwnd, self.MONITOR_DEFAULTTONEAREST)
        if not monitor:
            return None

        monitor_info = MONITORINFO()
        monitor_info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(monitor_info)):
            return None

        # 先让 DefWindowProc 填好默认值（拖拽缩放用的跟踪尺寸）。
        default_result = self._def_window_proc(
            hwnd, self.WM_GETMINMAXINFO, 0, lparam
        )

        mmi = ctypes.cast(lparam, ctypes.POINTER(MINMAXINFO)).contents
        frame_x = self._frame_thickness(hwnd, horizontal=True)
        frame_y = self._frame_thickness(hwnd, horizontal=False)
        mon = monitor_info.rcMonitor
        work = monitor_info.rcWork

        mmi.ptMaxPosition.x = int(work.left - mon.left - frame_x)
        mmi.ptMaxPosition.y = int(work.top - mon.top - frame_y)
        mmi.ptMaxSize.x = int(work.right - work.left + frame_x * 2)
        mmi.ptMaxSize.y = int(work.bottom - work.top + frame_y * 2)

        win = self._window
        if win is not None:
            try:
                min_w = int(win.minimumWidth())
                min_h = int(win.minimumHeight())
                mmi.ptMinTrackSize.x = max(int(mmi.ptMinTrackSize.x), min_w)
                mmi.ptMinTrackSize.y = max(int(mmi.ptMinTrackSize.y), min_h)
            except Exception:
                pass

        return default_result


def _logical_px(value: int, dpr: float) -> int:
    """物理像素转逻辑像素，0.5 进一（Python 的银行家舍入会把 0.5 丢掉）。"""
    return max(0, int((int(value) / max(1.0, float(dpr))) + 0.5))


def _window_visibility_code(window) -> int:
    """QWindow.Visibility 收成 int（PySide6 枚举可能不能直接 int()）。"""
    if window is None:
        return 0
    try:
        v = window.visibility()
    except Exception:
        return 0
    try:
        return int(v)
    except Exception:
        pass
    try:
        return int(getattr(v, "value", 0))
    except Exception:
        pass
    name = str(v)
    if "FullScreen" in name:
        return 5
    if "Maximized" in name:
        return 4
    if "Minimized" in name:
        return 3
    if "Windowed" in name:
        return 2
    return 0


def _measure_native_frame_insets(window) -> tuple[int, int, int, int]:
    """返回 (left, top, right, bottom) 内缩，单位是逻辑像素。

    厚边框窗口的原生客户区比 QWindow 几何更小。QML 仍按外框宽高排版，
    不在外壳布局里把这块损失预留出来，后沿就会被裁掉（旧 Widgets 版
    layout_mixin 也是这么预留的，那个模块已移除）。
    """
    if sys.platform != "win32":
        return (0, 0, 0, 0)
    try:
        from ctypes import byref, windll
        from ctypes import wintypes

        hwnd = int(window.winId())
        if not hwnd:
            return (0, 0, 0, 0)

        # 最大化 / 全屏：没有厚边框客户区损失要补。
        # QWindow.Visibility 取值：Windowed=2，Minimized=3，Maximized=4，FullScreen=5
        # PySide6 可能返回不能直接 int() 的枚举；QML showMaximized() 时
        # IsZoomed 常常是 false——先信 Visibility。
        vis = _window_visibility_code(window)
        if vis in (4, 5):
            return (0, 0, 0, 0)
        try:
            if bool(windll.user32.IsZoomed(hwnd)):
                return (0, 0, 0, 0)
        except Exception:
            pass

        wr = wintypes.RECT()
        cr = wintypes.RECT()
        if not windll.user32.GetWindowRect(hwnd, byref(wr)):
            return (0, 0, 0, 0)
        if not windll.user32.GetClientRect(hwnd, byref(cr)):
            return (0, 0, 0, 0)

        tl = wintypes.POINT(cr.left, cr.top)
        br = wintypes.POINT(cr.right, cr.bottom)
        if not windll.user32.ClientToScreen(hwnd, byref(tl)):
            return (0, 0, 0, 0)
        if not windll.user32.ClientToScreen(hwnd, byref(br)):
            return (0, 0, 0, 0)

        left = int(tl.x - wr.left)
        top = int(tl.y - wr.top)
        right = int(wr.right - br.x)
        bottom = int(wr.bottom - br.y)

        try:
            dpr = float(window.devicePixelRatio())
        except Exception:
            dpr = 1.0

        # 拆到逻辑边时保住物理损失的总和。
        h_total = _logical_px(left + right, dpr)
        v_total = _logical_px(top + bottom, dpr)
        logical_left = min(h_total, _logical_px(left, dpr))
        logical_right = max(0, h_total - logical_left)
        logical_top = min(v_total, _logical_px(top, dpr))
        logical_bottom = max(0, v_total - logical_top)
        return (logical_left, logical_top, logical_right, logical_bottom)
    except Exception:
        return (0, 0, 0, 0)


def sync_frame_content_margins(window) -> None:
    """把原生边框损失推进 QML 的后沿留白（只补右和下）。

    客户区原点已经被左 / 上非客户区挪过；这两边再补一次，
    外壳会挪两次，关闭按钮和右侧卡片就会被裁掉。
    """
    if window is None:
        return
    left, top, right, bottom = _measure_native_frame_insets(window)
    # 后沿预留 = 整轴损失（左+右，上+下）。
    pad_right = max(0, int(left) + int(right))
    pad_bottom = max(0, int(top) + int(bottom))
    try:
        if int(window.property("framePadRight") or 0) != pad_right:
            window.setProperty("framePadRight", pad_right)
        if int(window.property("framePadBottom") or 0) != pad_bottom:
            window.setProperty("framePadBottom", pad_bottom)
    except Exception:
        try:
            window.setProperty("framePadRight", pad_right)
            window.setProperty("framePadBottom", pad_bottom)
        except Exception:
            pass


def apply_win_shell(window, theme: Theme | None = None, app: QGuiApplication | None = None) -> None:
    """对齐原生 Qt / Win11 窗口圆角（走 DWM 裁切那条路，旧 layout_mixin 已移除）。

    原生 Qt 看着顺、早先无边框路径看着锯齿，原因是：
      原生：不透明客户区 + DWM 管轮廓（ROUND + 系统边框）。
      差的无边框：透明根节点 / QML 圆角 / COLOR_NONE 和 DWM 对着干——
      双边、台阶、缺角。

    做法（和旧 Widgets 主窗口一致，旧窗口已移除）：
      不透明 QML 根 · DWMWCP_ROUND · 和底板同色的边 · 阴影边距
      · systemCorners 时 QML chromeRadius = 0（不要第二道客户区圆弧）

    同时装上 WM_NCCALCSIZE、WM_GETMINMAXINFO 和 framePad 同步。
    """
    if sys.platform != "win32":
        return
    try:
        from ctypes import Structure, byref, c_int, c_uint, sizeof, windll

        hwnd = int(window.winId())

        class MARGINS(Structure):
            _fields_ = [
                ("cxLeftWidth", c_int),
                ("cxRightWidth", c_int),
                ("cyTopHeight", c_int),
                ("cyBottomHeight", c_int),
            ]

        # 只为阴影延伸边框：底边 1px 就够 DWM 投影。
        # 四边都延 1px 会把客户区边缘柔进桌面（看起来像发糊的无边框）。
        # 完全不要 MARGINS(-1) 那种玻璃。
        windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, byref(MARGINS(0, 0, 0, 1)))

        # Win11 原生路径：DWM 裁切并合成 HWND 轮廓。
        # 和 QWidget + DWMWCP_ROUND 的效果一样（DWM 自己画圆角）。
        # 不要再画一块透明的 QML 圆角底板——那会和 DWM 对着干。
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        DWMWCP_ROUND = 2  # 标准圆角（大约 8px），系统合成
        system_corners = False
        try:
            corner = c_int(DWMWCP_ROUND)
            hr = windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, byref(corner), sizeof(corner)
            )
            system_corners = hr == 0
        except Exception:
            system_corners = False

        # 强制打开 DWM 非客户区外壳（边框 / 阴影）——原生窗口就是这么做的。
        DWMWA_NCRENDERING_POLICY = 2
        DWMNCRP_ENABLED = 2
        try:
            policy = c_int(DWMNCRP_ENABLED)
            windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_NCRENDERING_POLICY, byref(policy), sizeof(policy)
            )
        except Exception:
            pass

        # 和底板同色的边（不是 COLOR_NONE）：原生 Win11 留一条 DWM 能融进去的边；
        # 纯 COLOR_NONE 常常看起来像硬切的像素。
        DWMWA_BORDER_COLOR = 34
        DWMWA_CAPTION_COLOR = 35
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        caption_q = theme.gWindowBackground() if theme is not None else QColor("#FFFFFF")
        try:
            border_ref = c_uint(_colorref(caption_q))
            windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_BORDER_COLOR, byref(border_ref), sizeof(border_ref)
            )
        except Exception:
            pass
        try:
            cap_ref = c_uint(_colorref(caption_q))
            windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_CAPTION_COLOR, byref(cap_ref), sizeof(cap_ref)
            )
        except Exception:
            pass
        # 沉浸式深色模式让 Win11 边框 / 标题材质跟着主题走
        if theme is not None:
            try:
                dark = c_int(1 if theme.getIsDark() else 0)
                windll.dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    DWMWA_USE_IMMERSIVE_DARK_MODE,
                    byref(dark),
                    sizeof(dark),
                )
            except Exception:
                pass

        gwl_style = -16
        ws_caption = 0x00C00000
        ws_thickframe = 0x00040000
        ws_minimizebox = 0x00020000
        ws_maximizebox = 0x00010000
        ws_sysmenu = 0x00080000
        get_long = getattr(windll.user32, "GetWindowLongPtrW", None) or windll.user32.GetWindowLongW
        set_long = getattr(windll.user32, "SetWindowLongPtrW", None) or windll.user32.SetWindowLongW
        style = int(get_long(hwnd, gwl_style))
        # 保留 CAPTION，吸附和任务栏才还在；视觉上的顶栏用 NCCALCSIZE 去掉。
        set_long(
            hwnd,
            gwl_style,
            style
            | ws_caption
            | ws_thickframe
            | ws_minimizebox
            | ws_maximizebox
            | ws_sysmenu,
        )
        # SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED（不挪、不改大小、不改层、不激活、刷新边框）
        windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)

        # 告诉 QML：轮廓归 DWM，客户区圆角丢掉（不要圆两次）。
        try:
            window.setProperty("systemCorners", bool(system_corners))
        except Exception:
            pass

        # 在 FRAMECHANGED 之前装上过滤器，下一次布局的顶边才只算客户区。
        # 把 window 传进去，GETMINMAXINFO 才能尊重 minimumWidth / Height。
        host = app if app is not None else QGuiApplication.instance()
        if host is not None:
            filt = _WinFramelessFilter(hwnd, window)
            host.installNativeEventFilter(filt)
            # 进程活着就留着（过滤器没有挂到 QObject 父对象上）。
            host._win_frameless_filter = filt  # noqa: SLF001
            # 过滤器已经挂上，强制重算一次非客户区。
            windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)

        # 客户区损失 → QML 后沿留白（关闭按钮 / 卡片留在里面）。
        def _sync_pads() -> None:
            sync_frame_content_margins(window)

        _sync_pads()
        QTimer.singleShot(0, _sync_pads)
        QTimer.singleShot(50, _sync_pads)
        try:
            window.widthChanged.connect(lambda *_: QTimer.singleShot(0, _sync_pads))
            window.heightChanged.connect(lambda *_: QTimer.singleShot(0, _sync_pads))
            window.visibilityChanged.connect(lambda *_: QTimer.singleShot(0, _sync_pads))
            window.screenChanged.connect(lambda *_: QTimer.singleShot(0, _sync_pads))
        except Exception:
            pass

        # 主题种子 / 模式一变，DWM 边框 / 标题 / 深色模式跟着对齐
        if theme is not None:

            def _sync_chrome() -> None:
                try:
                    # 和底板同色的边（DWM ROUND 用的原生式边缘）
                    plate = theme.gWindowBackground()
                    ref = c_uint(_colorref(plate))
                    windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, DWMWA_BORDER_COLOR, byref(ref), sizeof(ref)
                    )
                except Exception:
                    pass
                try:
                    cap = c_uint(_colorref(theme.gWindowBackground()))
                    windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, DWMWA_CAPTION_COLOR, byref(cap), sizeof(cap)
                    )
                except Exception:
                    pass
                try:
                    dark = c_int(1 if theme.getIsDark() else 0)
                    windll.dwmapi.DwmSetWindowAttribute(
                        hwnd,
                        DWMWA_USE_IMMERSIVE_DARK_MODE,
                        byref(dark),
                        sizeof(dark),
                    )
                except Exception:
                    pass
                # 主题变了之后再钉一次 ROUND（有些构建会把偏好清掉）
                try:
                    corner = c_int(2)  # DWMWCP_ROUND 标准圆角
                    windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, 33, byref(corner), sizeof(corner)
                    )
                except Exception:
                    pass

            try:
                theme.changed.connect(_sync_chrome)
                theme.isDarkChanged.connect(_sync_chrome)
            except Exception:
                pass
    except Exception:
        # 非 Windows 或受限环境：只留客户区发丝线
        pass



def install_ui_font(app: QGuiApplication) -> None:
    """给产品入口用的公开别名。"""
    _install_ui_font(app)
