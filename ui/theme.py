"""Obsidian Prism（深空黑曜 / 白昼冷晶）高刷动画引擎、弹簧物理内核与精致自绘控件。"""

from __future__ import annotations

from collections.abc import Callable
import math
import random
import time

from PySide6.QtCore import (
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QPushButton, QStackedWidget, QWidget
from qfluentwidgets import FluentIconBase, Theme, isDarkTheme

# ---------------------------------------------------------------------------
# Obsidian 深空黑曜 / Crystal 白昼冷晶 色彩令牌
# ---------------------------------------------------------------------------

OBSIDIAN_DARK = {
    "bg": "#08090D",
    "sidebar": "#07080B",
    "content": "#0A0C11",
    "card": "#11141C",
    "card_elev": "#151924",
    "card_hover": "#191E2B",
    "card_selected": "#18243A",
    "well": "#0C0E14",
    "border": "rgba(218, 228, 255, 0.085)",
    "border_strong": "rgba(218, 228, 255, 0.16)",
    "border_hex": "#222736",
    "specular": "rgba(255, 255, 255, 0.10)",
    "text": "#F2F4F8",
    "text_secondary": "#C4C9D6",
    "text_muted": "#7E8699",
    "primary": "#669DF6",
    "primary_glow": "#58C4F6",
    "pill_bg": "#10131A",
    "pill_hover": "#1A202E",
    "pill_active_bg": "#1D2A42",
    "pill_active_border": "#608BE2",
    "pill_border": "#242A3B",
    "success": "#4CC39A",
    "success_bg": "#112720",
    "success_border": "#286952",
    "warning": "#F2B84B",
    "warning_bg": "#291F11",
    "warning_border": "#7A571E",
    "danger": "#E5534B",
    "danger_bg": "#2B1417",
    "danger_border": "#8F2D30",
    "plot_bg": "#0B0E15",
    "plot_axis": "#7F899E",
    "plot_grid_alpha": 0.12,
    "curve_pos": "#58C4F6",
    "curve_vel": "#4CC39A",
    "curve_tau": "#F2B84B",
}

CRYSTAL_LIGHT = {
    "bg": "#E1E6EF",
    "sidebar": "#D7DEE9",
    "content": "#E1E6EF",
    "card": "#EFF2F7",
    "card_elev": "#F2F5FA",
    "card_hover": "#E9EEF6",
    "card_selected": "#DCE7F8",
    "well": "#E4E9F2",
    "border": "rgba(15, 23, 42, 0.12)",
    "border_strong": "rgba(15, 23, 42, 0.20)",
    "border_hex": "#C7D0DF",
    "specular": "rgba(255, 255, 255, 0.72)",
    "text": "#182132",
    "text_secondary": "#3B475C",
    "text_muted": "#5E6B82",
    "primary": "#2563EB",
    "primary_glow": "#2563EB",
    "pill_bg": "#E2E8F2",
    "pill_hover": "#D7E0EE",
    "pill_active_bg": "#D1E0FA",
    "pill_active_border": "#3B6FD8",
    "pill_border": "#BFCAD9",
    "success": "#059669",
    "success_bg": "#DCF2E9",
    "success_border": "#59BA95",
    "warning": "#C26A09",
    "warning_bg": "#F5EAD8",
    "warning_border": "#D9A45B",
    "danger": "#CC2B2B",
    "danger_bg": "#F6DFDF",
    "danger_border": "#DF8B8B",
    "plot_bg": "#E8EDF5",
    "plot_axis": "#55627A",
    "plot_grid_alpha": 0.18,
    "curve_pos": "#1D5AD6",
    "curve_vel": "#05825A",
    "curve_tau": "#C26A09",
}

BRAND_BADGE_COLORS: dict[str, tuple[str, str, str, str]] = {
    "DM": ("#1A2945", "#82B6FF", "#DBEAFE", "#1D4ED8"),
    "DJI": ("#251D40", "#BAA5FF", "#EDE9FE", "#6D28D9"),
    "RobStride": ("#122C2D", "#5EEAD4", "#CCFBF1", "#0F766E"),
    "CyberGear": ("#31182A", "#F9A8D4", "#FCE7F3", "#BE185D"),
    "LK": ("#2F2013", "#FDBA74", "#FFEDD5", "#C2410C"),
    "BM": ("#1C2240", "#A5B4FC", "#E0E7FF", "#4338CA"),
    "HT04": ("#2D2512", "#FDE68A", "#FEF3C7", "#B45309"),
}

_FULL_FX_ENABLED = True


def is_full_fx() -> bool:
    return _FULL_FX_ENABLED


def set_full_fx(enabled: bool) -> None:
    global _FULL_FX_ENABLED
    _FULL_FX_ENABLED = enabled


def palette() -> dict[str, str | float]:
    return OBSIDIAN_DARK if isDarkTheme() else CRYSTAL_LIGHT


def ui_font_families() -> list[str]:
    return ["0xProto Nerd Font", "HarmonyOS Sans SC", "Noto Sans SC", "Microsoft YaHei UI"]


def mono_font_families() -> list[str]:
    return ["0xProto Nerd Font Mono", "0xProto Nerd Font", "Cascadia Mono", "Consolas", "HarmonyOS Sans SC"]


def ui_font_css() -> str:
    return ", ".join(f"'{f}'" for f in ui_font_families())


def mono_font_css() -> str:
    return ", ".join(f"'{f}'" for f in mono_font_families())


def make_ui_font(point_size: int = 10, bold: bool = False, mono: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(mono_font_families() if mono else ui_font_families())
    f.setPointSize(point_size)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return f


# ---------------------------------------------------------------------------
# 全局统一高刷动画时钟（自动探测显示器物理刷新率，60~120Hz PreciseTimer 驱动）
# ---------------------------------------------------------------------------

class AnimationClock:
    """全应用唯一高精度动画主时钟：避免多定时器错拍撕裂，按真实 dt 驱动弹簧与光效。"""

    def __init__(self) -> None:
        self._listeners: list[Callable[[float], None]] = []
        self._timer: QTimer | None = None
        self._last_t: float = 0.0
        self._screen_hz: float = 60.0
        self._target_fps: int = 60
        self._measured_fps: float = 60.0
        self._frame_accum: int = 0
        self._fps_t0: float = 0.0

    @property
    def screen_hz(self) -> float:
        return self._screen_hz

    @property
    def target_fps(self) -> int:
        return self._target_fps

    @property
    def measured_fps(self) -> float:
        return self._measured_fps

    def _ensure_timer(self) -> None:
        if self._timer is not None:
            return
        app = QApplication.instance()
        hz = 60.0
        if app is not None and app.primaryScreen() is not None:
            raw_hz = float(app.primaryScreen().refreshRate())
            if raw_hz >= 50.0:
                hz = raw_hz
        self._screen_hz = hz
        # 锁定目标整数帧步（60 / 90 / 120 FPS），避免 1000/120 取整为 8ms 导致 125fps 虚高
        self._target_fps = 120 if hz >= 115.0 else (90 if hz >= 85.0 else 60)
        interval_ms = max(8, int(math.ceil(1000.0 / self._target_fps)))

        t = QTimer(app)
        t.setTimerType(Qt.TimerType.PreciseTimer)
        t.setInterval(interval_ms)
        t.timeout.connect(self._on_tick)
        self._timer = t
        self._last_t = time.perf_counter()
        self._fps_t0 = self._last_t
        t.start()

    def subscribe(self, fn: Callable[[float], None]) -> None:
        self._ensure_timer()
        if fn not in self._listeners:
            self._listeners.append(fn)

    def unsubscribe(self, fn: Callable[[float], None]) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _on_tick(self) -> None:
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_t))
        self._last_t = now
        self._frame_accum += 1
        span = now - self._fps_t0
        if span >= 0.5:
            self._measured_fps = min(float(self._target_fps), self._frame_accum / span)
            self._frame_accum = 0
            self._fps_t0 = now

        for fn in list(self._listeners):
            fn(dt)


ANIM_CLOCK = AnimationClock()


# ---------------------------------------------------------------------------
# 二阶阻尼弹簧物理标量（借鉴 Obsidian Prism motion-engine.js，保证速度与惯性连续）
# ---------------------------------------------------------------------------

class SpringValue:
    """临界/欠阻尼二阶弹簧标量：支持随时打断改目标且速度完全连续无跳变。"""

    __slots__ = ("value", "target", "velocity", "stiffness", "damping", "mass", "eps")

    def __init__(
        self,
        initial: float = 0.0,
        stiffness: float = 380.0,
        damping: float = 28.0,
        mass: float = 1.0,
        eps: float = 0.0015,
    ) -> None:
        self.value = initial
        self.target = initial
        self.velocity = 0.0
        self.stiffness = stiffness
        self.damping = damping
        self.mass = mass
        self.eps = eps

    def set_target(self, target: float) -> None:
        self.target = target

    def snap(self, value: float) -> None:
        self.value = value
        self.target = value
        self.velocity = 0.0

    @property
    def active(self) -> bool:
        return abs(self.target - self.value) > self.eps or abs(self.velocity) > self.eps * 4.0

    def step(self, dt: float) -> bool:
        """按半隐式欧拉分 2 子步推进弹簧，返回当前是否仍在运动。"""
        if not self.active:
            if self.value != self.target:
                self.value = self.target
                self.velocity = 0.0
                return True
            return False
        sub_dt = dt * 0.5
        for _ in range(2):
            force = self.stiffness * (self.target - self.value) - self.damping * self.velocity
            self.velocity += (force / self.mass) * sub_dt
            self.value += self.velocity * sub_dt
        if not self.active:
            self.value = self.target
            self.velocity = 0.0
        return True


def build_global_qss() -> str:
    """将 FluentWindow 骨架、左导航栏与输入/表格控件彻底统一为深空黑曜 / 白昼冷晶质感。"""
    p = palette()
    dark = isDarkTheme()
    input_bg = "rgba(12, 15, 22, 0.88)" if dark else "rgba(230, 235, 244, 0.92)"
    input_hover = "rgba(20, 25, 36, 0.95)" if dark else "rgba(241, 244, 249, 0.98)"
    sel_bg = "rgba(102, 157, 246, 0.20)" if dark else "rgba(37, 99, 235, 0.14)"
    scroll_thumb = "rgba(218, 228, 255, 0.18)" if dark else "rgba(15, 23, 42, 0.20)"
    scroll_hover = "rgba(218, 228, 255, 0.34)" if dark else "rgba(15, 23, 42, 0.36)"
    nav_bg = "rgba(8, 9, 13, 0.82)" if dark else "rgba(214, 221, 233, 0.88)"
    return f"""
    * {{
        font-family: {ui_font_css()};
    }}
    MainWindow, QWidget#MainShell {{
        background-color: transparent;
        color: {p['text']};
        font-family: {ui_font_css()};
    }}
    NavigationInterface, NavigationPanel {{
        background-color: {nav_bg};
        border-right: 1px solid {p['border_hex']};
    }}
    QStackedWidget, QWidget#page_debug, QWidget#page_fleet, QWidget#page_params, QWidget#page_can, QWidget#page_guide {{
        background: transparent;
    }}
    QLabel {{
        color: {p['text']};
        background: transparent;
    }}
    ComboBox, LineEdit {{
        background-color: {input_bg};
        color: {p['text']};
        border: 1px solid {p['border_hex']};
        border-radius: 9px;
        padding: 4px 10px;
        font-family: {mono_font_css()};
    }}
    ComboBox:hover, LineEdit:hover {{
        background-color: {input_hover};
        border: 1px solid {p['pill_active_border']};
    }}
    CompactSpinBox, CompactDoubleSpinBox, SpinBox, DoubleSpinBox {{
        background-color: {input_bg};
        color: {p['text']};
        border: 1px solid {p['border_hex']};
        border-radius: 9px;
        font-family: {mono_font_css()};
    }}
    CompactSpinBox:hover, CompactDoubleSpinBox:hover, SpinBox:hover, DoubleSpinBox:hover {{
        background-color: {input_hover};
        border: 1px solid {p['pill_active_border']};
    }}
    TableWidget {{
        background-color: {p['well']};
        alternate-background-color: {p['card']};
        color: {p['text']};
        border: 1px solid {p['border_hex']};
        border-radius: 10px;
        gridline-color: {p['border_hex']};
        selection-background-color: {sel_bg};
        font-family: {mono_font_css()};
    }}
    QHeaderView::section {{
        background-color: {p['card']};
        color: {p['text_muted']};
        border: none;
        border-bottom: 1px solid {p['border_hex']};
        padding: 7px 8px;
        font-weight: 600;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 6px;
        margin: 2px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {scroll_thumb};
        border-radius: 3px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {scroll_hover};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """


# ---------------------------------------------------------------------------
# Just A Frame 实时联动转子取景框徽标（电机会转，左上角图标里的转子就跟着转！）
# ---------------------------------------------------------------------------

class PrismLogoWidget(QWidget):
    """Just A Frame 动态取景框转子徽标：连接电机后实时同步电机角度旋转。"""

    def __init__(self, size: int = 28, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._prism_angle = 0.0
        self._idle_angle = 24.0
        self._motor_driven = False
        self._motor_angle = SpringValue(24.0, stiffness=260.0, damping=24.0)
        self._glow = SpringValue(0.65, stiffness=180.0, damping=20.0)
        ANIM_CLOCK.subscribe(self._on_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_clock))

    def set_motor_motion(self, angle_deg: float | None, enabled: bool = False) -> None:
        """同步当前选中电机的角度与使能态；传 None 时回到柔和待机慢转。"""
        if angle_deg is None:
            self._motor_driven = False
            self._glow.set_target(0.65)
            return
        self._motor_driven = True
        self._motor_angle.set_target(angle_deg)
        self._glow.set_target(1.25 if enabled else 0.78)

    def _on_clock(self, dt: float) -> None:
        if not self.isVisible():
            return
        dirty = self._glow.step(dt)
        if _FULL_FX_ENABLED:
            self._prism_angle = (self._prism_angle + 32.0 * dt) % 360.0
            dirty = True
        if self._motor_driven:
            dirty = self._motor_angle.step(dt) or dirty
        elif _FULL_FX_ENABLED:
            self._idle_angle = (self._idle_angle + 18.0 * dt) % 360.0
            dirty = True
        if dirty:
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        from ui.icon_factory import paint_just_a_frame_icon

        painter = QPainter(self)
        rotor = self._motor_angle.value if self._motor_driven else self._idle_angle
        paint_just_a_frame_icon(
            painter,
            QRectF(0, 0, float(self.width()), float(self.height())),
            rotor_deg=rotor,
            prism_deg=self._prism_angle,
            active_glow=max(0.4, min(1.4, self._glow.value)),
        )
        painter.end()


# ---------------------------------------------------------------------------
# 120FPS 零闪烁全局明暗慢变渐变遮罩（先锁旧画面再后台换肤，再柔滑由暗到明/由明到暗）
# ---------------------------------------------------------------------------

class ThemeTransitionOverlay(QWidget):
    """零闪烁全局明暗渐变：旧快照先锁定屏幕防止闪屏，待新主题就绪后按余弦 S 曲线 120Hz 慢慢淡出。"""

    finished = Signal()

    def __init__(
        self,
        parent: QWidget,
        old_snapshot: QPixmap,
        to_dark: bool,
        duration_s: float = 0.56,
    ) -> None:
        super().__init__(parent)
        self.setGeometry(parent.rect())
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._old_pm = old_snapshot
        self._to_dark = to_dark
        self._duration = max(0.25, duration_s)
        self._elapsed = 0.0
        self._opacity = 1.0
        self._started = False
        self._done = False
        self._frame_count = 0

        # 构造瞬间立即显示并同步冲刷，确保在底层切换主题前屏幕 100% 锁定在旧画面
        self.show()
        self.raise_()
        self.repaint()

    def start_fade(self) -> None:
        """底层新主题完全渲染就绪后调用，启动 120Hz 柔滑明暗慢变。"""
        if self._started or self._done:
            return
        self._started = True
        self._elapsed = 0.0
        self.raise_()
        ANIM_CLOCK.subscribe(self._on_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_clock))

    @staticmethod
    def _smooth_cosine_fade(t: float) -> float:
        """平滑余弦 S 型明暗曲线（起步轻缓、中段匀速自然、尾段无感融化）。"""
        t = max(0.0, min(1.0, t))
        # smootherstep 叠加余弦，保证一阶/二阶导数首尾均为 0，肉眼毫无起停顿挫感
        ss = t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
        cos_t = 0.5 - 0.5 * math.cos(math.pi * t)
        return 1.0 - (0.55 * ss + 0.45 * cos_t)

    def _on_clock(self, dt: float) -> None:
        if self._done or not self._started:
            return
        self._elapsed += min(dt, 0.020)
        raw = min(1.0, self._elapsed / self._duration)
        self._opacity = self._smooth_cosine_fade(raw)
        self._frame_count += 1
        self.update()
        if raw >= 1.0:
            self._done = True
            ANIM_CLOCK.unsubscribe(self._on_clock)
            self.finished.emit()
            self.hide()
            self.deleteLater()

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        if self._done:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # 1. 绘制缓慢淡出的旧主题画面（底层新主题同步自然浮现）
        if self._opacity > 0.002:
            painter.setOpacity(self._opacity)
            painter.drawPixmap(self.rect(), self._old_pm)

        # 2. 极克制的色温空气感微光罩（中段柔和提亮/沉暗，避免黑白半透明叠加发闷）
        if self._started:
            mid_bell = math.sin(min(1.0, self._elapsed / self._duration) * math.pi) ** 1.4
            veil_alpha = int(26 * mid_bell)
            if veil_alpha > 0:
                painter.setOpacity(1.0)
                veil = QColor(14, 18, 28, veil_alpha) if self._to_dark else QColor(228, 236, 248, veil_alpha)
                painter.fillRect(self.rect(), veil)

        painter.end()


# ---------------------------------------------------------------------------
# 120FPS 弹簧滑动交叉淡入切页容器（用于控制模式选项卡，零硬切！）
# ---------------------------------------------------------------------------

class SmoothStackWidget(QStackedWidget):
    """支持 120Hz 水平轻滑 + 交叉淡入过渡的堆叠容器。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._overlay: _SlideFadeOverlay | None = None

    def setCurrentIndexSmooth(self, index: int) -> None:
        cur = self.currentIndex()
        if index == cur or not (0 <= index < self.count()):
            return
        if not self.isVisible() or not _FULL_FX_ENABLED:
            self.setCurrentIndex(index)
            return

        direction = 1.0 if index > cur else -1.0
        old_pm = self.grab()
        self.setCurrentIndex(index)
        new_pm = self.grab()

        if self._overlay is not None:
            self._overlay.deleteLater()
        self._overlay = _SlideFadeOverlay(self, old_pm, new_pm, direction)


class _SlideFadeOverlay(QWidget):
    def __init__(self, parent: QWidget, old_pm: QPixmap, new_pm: QPixmap, direction: float) -> None:
        super().__init__(parent)
        self.setGeometry(parent.rect())
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._old_pm = old_pm
        self._new_pm = new_pm
        self._dir = direction
        self._sp = SpringValue(0.0, stiffness=420.0, damping=30.0, eps=0.004)
        self._sp.set_target(1.0)
        self.show()
        self.raise_()
        ANIM_CLOCK.subscribe(self._on_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_clock))

    def _on_clock(self, dt: float) -> None:
        moving = self._sp.step(min(dt, 0.025))
        self.update()
        if not moving:
            ANIM_CLOCK.unsubscribe(self._on_clock)
            self.hide()
            self.deleteLater()

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        t = max(0.0, min(1.0, self._sp.value))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        shift = 18.0
        # 旧页轻滑淡出
        painter.setOpacity(max(0.0, 1.0 - t * 1.35))
        painter.drawPixmap(int(-self._dir * shift * t), 0, self._old_pm)
        # 新页弹簧滑入浮现
        painter.setOpacity(t)
        painter.drawPixmap(int(self._dir * shift * (1.0 - t)), 0, self._new_pm)
        painter.end()


# ---------------------------------------------------------------------------
# 黑曜棱镜玻璃卡片（双层精密边缘 + 弹簧惯性鼠标跟随四色棱镜描边！）
# ---------------------------------------------------------------------------

class PrismCard(QWidget):
    """黑曜深空 / 白昼冷晶玻璃卡片，光标划过时四色棱镜流光带物理惯性平滑追随。"""

    def __init__(
        self,
        radius: int = 14,
        accent_top: str | None = None,
        enable_rim: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._radius = float(radius)
        self._accent_top = accent_top
        self._enable_rim = enable_rim
        self._rim_alpha = SpringValue(0.0, stiffness=260.0, damping=28.0)
        self._mx = SpringValue(-999.0, stiffness=220.0, damping=24.0)
        self._my = SpringValue(-999.0, stiffness=220.0, damping=24.0)
        self._has_mouse = False
        self.setMouseTracking(True)
        ANIM_CLOCK.subscribe(self._on_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_clock))

    def set_accent_top(self, color: str | None) -> None:
        self._accent_top = color
        self.update()

    def _on_clock(self, dt: float) -> None:
        if not self.isVisible():
            return
        dirty = self._rim_alpha.step(dt)
        if self._has_mouse:
            dirty = self._mx.step(dt) or dirty
            dirty = self._my.step(dt) or dirty
        if dirty:
            self.update()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        if self._enable_rim and _FULL_FX_ENABLED:
            pos = event.position()
            self._mx.snap(pos.x())
            self._my.snap(pos.y())
            self._has_mouse = True
            self._rim_alpha.set_target(1.0)
        super().enterEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._enable_rim and _FULL_FX_ENABLED:
            pos = event.position()
            if not self._has_mouse:
                self._mx.snap(pos.x())
                self._my.snap(pos.y())
                self._has_mouse = True
            else:
                self._mx.set_target(pos.x())
                self._my.set_target(pos.y())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._rim_alpha.set_target(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = isDarkTheme()
        w, h = float(self.width()), float(self.height())
        rect = QRectF(0.75, 0.75, w - 1.5, h - 1.5)
        r = self._radius

        path = QPainterPath()
        path.addRoundedRect(rect, r, r)

        # 精致半透明玻璃层次（深空黑曜 / 浅灰雾面冷晶，柔和护眼不刺眼）
        bg_grad = QLinearGradient(0, 0, 0, h)
        if dark:
            bg_grad.setColorAt(0.0, QColor(19, 23, 33, 214))
            bg_grad.setColorAt(0.45, QColor(14, 17, 25, 204))
            bg_grad.setColorAt(1.0, QColor(11, 13, 20, 216))
        else:
            bg_grad.setColorAt(0.0, QColor(242, 245, 250, 228))
            bg_grad.setColorAt(0.5, QColor(236, 240, 247, 222))
            bg_grad.setColorAt(1.0, QColor(231, 236, 244, 228))
        painter.fillPath(path, bg_grad)

        painter.save()
        painter.setClipPath(path)

        # 顶部 1px 镜面折射高光线（浅色模式柔和微亮，不刺眼）
        spec_grad = QLinearGradient(0, 0, w, 0)
        spec_alpha = 34 if dark else 175
        spec_grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        spec_grad.setColorAt(0.18, QColor(255, 255, 255, spec_alpha))
        spec_grad.setColorAt(0.82, QColor(255, 255, 255, spec_alpha))
        spec_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(QPen(spec_grad, 1.0))
        painter.drawLine(QPointF(r * 0.4, 1.25), QPointF(w - r * 0.4, 1.25))

        # 卡片内部柔和光标微光照（极克制，模拟玻璃反射）
        alpha_v = max(0.0, min(1.0, self._rim_alpha.value))
        if self._enable_rim and _FULL_FX_ENABLED and alpha_v > 0.02 and self._has_mouse:
            spot = QRadialGradient(QPointF(self._mx.value, self._my.value), max(120.0, min(220.0, w * 0.35)))
            spot.setColorAt(0.0, QColor(120, 185, 255, int((18 if dark else 14) * alpha_v)))
            spot.setColorAt(1.0, QColor(120, 185, 255, 0))
            painter.fillRect(self.rect(), spot)

        # 顶部状态渐变流光细带（两端自然羽化）
        if self._accent_top:
            bar_grad = QLinearGradient(0, 0, w, 0)
            c = QColor(self._accent_top)
            c_edge = QColor(c)
            c_edge.setAlpha(0)
            c_mid = QColor(c)
            c_mid.setAlpha(220)
            bar_grad.setColorAt(0.0, c_edge)
            bar_grad.setColorAt(0.14, c_mid)
            bar_grad.setColorAt(0.86, c_mid)
            bar_grad.setColorAt(1.0, c_edge)
            painter.fillRect(QRectF(0, 0, w, 2.2), bar_grad)
        painter.restore()

        # 基础精细玻璃描边
        base_border = QColor(218, 228, 255, 24) if dark else QColor(15, 23, 42, 24)
        painter.setPen(QPen(base_border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        # 弹簧追随四色棱镜描边流光（Prism Rim）
        if self._enable_rim and _FULL_FX_ENABLED and alpha_v > 0.02 and self._has_mouse:
            rad = max(135.0, min(260.0, w * 0.45))
            rim = QRadialGradient(QPointF(self._mx.value, self._my.value), rad)
            a_hi = int(210 * alpha_v)
            a_mid = int(145 * alpha_v)
            a_lo = int(80 * alpha_v)
            if dark:
                rim.setColorAt(0.00, QColor(245, 250, 255, a_hi))
                rim.setColorAt(0.22, QColor(92, 198, 252, a_hi))
                rim.setColorAt(0.50, QColor(155, 114, 203, a_mid))
                rim.setColorAt(0.76, QColor(234, 67, 53, a_lo))
                rim.setColorAt(1.00, QColor(251, 188, 4, 0))
            else:
                rim.setColorAt(0.00, QColor(37, 99, 235, int(185 * alpha_v)))
                rim.setColorAt(0.36, QColor(124, 58, 237, int(125 * alpha_v)))
                rim.setColorAt(0.74, QColor(234, 67, 53, int(65 * alpha_v)))
                rim.setColorAt(1.00, QColor(217, 119, 6, 0))
            painter.setPen(QPen(rim, 1.45))
            painter.drawPath(path)

        painter.end()


# ---------------------------------------------------------------------------
# 二阶弹簧驱动 Obsidian 药丸胶囊按钮（连续动量、丝滑手感和微光边框）
# ---------------------------------------------------------------------------

class PrismPillButton(QPushButton):
    """二阶弹簧药丸胶囊按钮：120fps 悬停色阶插值 + 真实弹簧按压弹性回弹。"""

    TONES_DARK: dict[str, tuple[str, str, str, str, str]] = {
        "neutral": ("#121621", "#1B2132", "#262D40", "#4A597D", "#D9DFEC"),
        "primary": ("#192847", "#233A68", "#4D7CD8", "#7FB0FF", "#F0F6FF"),
        "success": ("#102820", "#163B2F", "#2B785B", "#4CC39A", "#D2FBEB"),
        "warning": ("#2B1E0F", "#3C2A14", "#8D5D1E", "#F2B84B", "#FEEBC8"),
        "danger": ("#2F1418", "#431B20", "#A6333A", "#F26464", "#FFE4E4"),
        "muted": ("#141822", "#1E2433", "#2B3245", "#4D5872", "#B5BDCE"),
    }

    TONES_LIGHT: dict[str, tuple[str, str, str, str, str]] = {
        "neutral": ("#E3E8F1", "#D6DFEC", "#BCC7D9", "#879BBD", "#1E293B"),
        "primary": ("#2B63D9", "#1F51BE", "#2B63D9", "#1B439E", "#F5F8FF"),
        "success": ("#D8EFE5", "#C5E6D8", "#48AE89", "#05825A", "#064E3B"),
        "warning": ("#F3E6D3", "#EAD6BA", "#D49546", "#B8640B", "#7C3B0B"),
        "danger": ("#C93131", "#B02525", "#C93131", "#911D1D", "#FFF5F5"),
        "muted": ("#DCE2EC", "#CFD8E6", "#B9C4D6", "#8A99B2", "#334155"),
    }

    def __init__(
        self,
        text: str,
        icon: FluentIconBase | None = None,
        tone: str = "neutral",
        height: int = 34,
        pill: bool = True,
        checkable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self._tone = tone
        self._pill = pill
        self._fluent_icon = icon
        self._hover_sp = SpringValue(0.0, stiffness=420.0, damping=30.0)
        self._scale_sp = SpringValue(1.0, stiffness=480.0, damping=22.0)

        self.setFixedHeight(height)
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(make_ui_font(9, bold=(tone != "neutral")))
        self._refresh_icon()
        self.toggled.connect(lambda _: self.update())

        ANIM_CLOCK.subscribe(self._on_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_clock))

    def _on_clock(self, dt: float) -> None:
        if not self.isVisible():
            return
        d1 = self._hover_sp.step(dt)
        d2 = self._scale_sp.step(dt)
        if d1 or d2:
            self.update()

    def set_tone(self, tone: str, icon: FluentIconBase | None = None) -> None:
        self._tone = tone
        if icon is not None:
            self._fluent_icon = icon
        self._refresh_icon()
        self.update()

    def _refresh_icon(self) -> None:
        if self._fluent_icon is None:
            return
        dark = isDarkTheme()
        use_white = dark or self._tone in ("primary", "danger")
        self.setIcon(self._fluent_icon.icon(Theme.DARK if use_white else Theme.LIGHT))

    def apply_theme(self) -> None:
        self._refresh_icon()
        self.update()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hover_sp.set_target(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hover_sp.set_target(0.0)
        self._scale_sp.set_target(1.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        self._scale_sp.set_target(0.95)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        self._scale_sp.set_target(1.0)
        super().mouseReleaseEvent(event)

    def sizeHint(self):  # type: ignore[override]
        fm = self.fontMetrics()
        tw = fm.horizontalAdvance(self.text())
        iw = 16 if not self.icon().isNull() else 0
        gap = 6 if (iw and tw) else 0
        if tw == 0:
            return super().sizeHint()
        return QRectF(0, 0, tw + iw + gap + 30, self.height()).toRect().size()

    def minimumSizeHint(self):  # type: ignore[override]
        return self.sizeHint()

    @staticmethod
    def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
        t = max(0.0, min(1.0, t))
        return QColor(
            int(c1.red() + (c2.red() - c1.red()) * t),
            int(c1.green() + (c2.green() - c1.green()) * t),
            int(c1.blue() + (c2.blue() - c1.blue()) * t),
            int(c1.alpha() + (c2.alpha() - c1.alpha()) * t),
        )

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        dark = isDarkTheme()
        table = self.TONES_DARK if dark else self.TONES_LIGHT
        tone = "primary" if (self.isCheckable() and self.isChecked() and self._tone == "neutral") else self._tone
        bg_hex, hov_hex, bd_hex, act_bd_hex, txt_hex = table.get(tone, table["neutral"])

        t = 1.0 if (self.isCheckable() and self.isChecked()) else max(0.0, min(1.0, self._hover_sp.value))
        bg = self._lerp_color(QColor(bg_hex), QColor(hov_hex), t)
        bd = self._lerp_color(QColor(bd_hex), QColor(act_bd_hex), t)
        txt = QColor(txt_hex)
        if not self.isEnabled():
            bg.setAlpha(110)
            txt.setAlpha(120)

        w, h = float(self.width()), float(self.height())
        sc = max(0.90, min(1.06, self._scale_sp.value))
        painter.translate(w / 2.0, h / 2.0)
        painter.scale(sc, sc)
        painter.translate(-w / 2.0, -h / 2.0)

        rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
        r = (h - 2.0) / 2.0 if self._pill else 9.0

        # 语义胶囊微外晕光（悬停或高亮态泛出极细腻柔光）
        if dark and t > 0.15 and tone != "neutral" and tone != "muted":
            glow_c = QColor(act_bd_hex)
            glow_c.setAlpha(int(48 * t))
            painter.setPen(QPen(glow_c, 3.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, r, r)

        painter.setPen(QPen(bd, 1.15 if t > 0.4 else 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, r, r)

        if dark and self.isEnabled():
            hl = QPainterPath()
            hl.addRoundedRect(rect.adjusted(1.5, 0.9, -1.5, -h * 0.48), r, r)
            painter.fillPath(hl, QColor(255, 255, 255, int(11 + 12 * t)))

        font = make_ui_font(9, bold=(t > 0.4 or tone != "neutral"))
        painter.setFont(font)
        fm = painter.fontMetrics()
        text = self.text()
        tw = fm.horizontalAdvance(text)
        has_icon = not self.icon().isNull()
        icon_sz = 14 if has_icon else 0
        gap = 6 if (has_icon and text) else 0
        total_w = icon_sz + gap + tw
        start_x = (w - total_w) / 2.0

        if has_icon:
            pix = self.icon().pixmap(icon_sz, icon_sz)
            painter.drawPixmap(int(start_x), int((h - icon_sz) / 2.0), pix)
            start_x += icon_sz + gap

        if text:
            painter.setPen(txt)
            painter.drawText(QRectF(start_x, 0, tw + 2, h), Qt.AlignmentFlag.AlignVCenter, text)

        painter.end()


# ---------------------------------------------------------------------------
# 二阶弹簧滑动胶囊分段切换器（120fps 连续物理过冲滑移）
# ---------------------------------------------------------------------------

class PrismSegmentBar(QWidget):
    """由真二阶弹簧驱动的 Obsidian 胶囊分段控制器，连续切换无打断卡顿。"""

    currentItemChanged = Signal(str)

    def __init__(self, height: int = 34, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._keys: list[str] = []
        self._labels: list[str] = []
        self._current_idx = 0
        self._hover_idx = -1
        self._x_sp = SpringValue(3.0, stiffness=430.0, damping=28.0)
        self._w_sp = SpringValue(64.0, stiffness=430.0, damping=30.0)
        self.setFont(make_ui_font(9, bold=True))
        self.setFixedHeight(height)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        ANIM_CLOCK.subscribe(self._on_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_clock))

    def _on_clock(self, dt: float) -> None:
        if not self.isVisible():
            return
        d1 = self._x_sp.step(dt)
        d2 = self._w_sp.step(dt)
        if d1 or d2:
            self.update()

    def addItem(self, key: str, label: str) -> None:
        self._keys.append(key)
        self._labels.append(label)
        self._update_fixed_width()
        self._snap_pill()
        self.update()

    def currentKey(self) -> str:
        return self._keys[self._current_idx] if self._keys else ""

    def setCurrentItem(self, key: str, animate: bool = True) -> None:
        if key not in self._keys:
            return
        idx = self._keys.index(key)
        if idx == self._current_idx:
            return
        self._current_idx = idx
        if animate:
            self._aim_pill()
        else:
            self._snap_pill()
        self.update()

    def _item_widths(self) -> list[int]:
        fm = self.fontMetrics()
        return [max(54, fm.horizontalAdvance(t) + 20) for t in self._labels]

    def _calc_width(self) -> int:
        widths = self._item_widths()
        return sum(widths) + 6 if widths else 64

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(self._calc_width(), self.height())

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        return self.sizeHint()

    def _item_rects(self) -> list[QRectF]:
        if not self._labels:
            return []
        widths = self._item_widths()
        content_w = max(1, sum(widths))
        scale = (self.width() - 6) / content_w if self.width() > 20 else 1.0
        rects: list[QRectF] = []
        x = 3.0
        h = float(self.height()) - 6.0
        for w in widths:
            rw = w * scale
            rects.append(QRectF(x, 3.0, rw, h))
            x += rw
        return rects

    def _update_fixed_width(self) -> None:
        self.setFixedWidth(self._calc_width())
        self.updateGeometry()

    def _snap_pill(self) -> None:
        rects = self._item_rects()
        if 0 <= self._current_idx < len(rects):
            self._x_sp.snap(rects[self._current_idx].x())
            self._w_sp.snap(rects[self._current_idx].width())

    def _aim_pill(self) -> None:
        rects = self._item_rects()
        if 0 <= self._current_idx < len(rects):
            self._x_sp.set_target(rects[self._current_idx].x())
            self._w_sp.set_target(rects[self._current_idx].width())

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        self._snap_pill()
        super().resizeEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        pos = event.position()
        new_hover = -1
        for i, rc in enumerate(self._item_rects()):
            if rc.contains(pos):
                new_hover = i
                break
        if new_hover != self._hover_idx:
            self._hover_idx = new_hover
            self.update()

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hover_idx = -1
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            for i, rc in enumerate(self._item_rects()):
                if rc.contains(pos) and i != self._current_idx:
                    self._current_idx = i
                    self._aim_pill()
                    self.currentItemChanged.emit(self._keys[i])
                    break
        super().mouseReleaseEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = isDarkTheme()
        p = palette()
        w, h = float(self.width()), float(self.height())
        r = h / 2.0

        track_bg = QColor("#0C0E15") if dark else QColor("#D7DFEC")
        track_bd = QColor(218, 228, 255, 26) if dark else QColor(15, 23, 42, 28)
        painter.setPen(QPen(track_bd, 1.0))
        painter.setBrush(track_bg)
        painter.drawRoundedRect(QRectF(0.6, 0.6, w - 1.2, h - 1.2), r, r)

        rects = self._item_rects()
        if 0 <= self._hover_idx < len(rects) and self._hover_idx != self._current_idx:
            hrc = rects[self._hover_idx]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 16 if dark else 145))
            painter.drawRoundedRect(hrc, hrc.height() / 2.0, hrc.height() / 2.0)

        if rects:
            prc = QRectF(self._x_sp.value, 3.0, self._w_sp.value, h - 6.0)
            pr = prc.height() / 2.0
            pill_bg = QColor(str(p["pill_active_bg"]))
            pill_bd = QColor(str(p["pill_active_border"]))
            painter.setPen(QPen(pill_bd, 1.25))
            painter.setBrush(pill_bg)
            painter.drawRoundedRect(prc, pr, pr)

        for i, rc in enumerate(rects):
            is_sel = i == self._current_idx
            painter.setFont(make_ui_font(9, bold=is_sel))
            if is_sel:
                txt_c = QColor("#F4F7FF") if dark else QColor("#1D4ED8")
            elif i == self._hover_idx:
                txt_c = QColor(str(p["text"]))
            else:
                txt_c = QColor(str(p["text_muted"]))
            painter.setPen(txt_c)
            painter.drawText(rc, Qt.AlignmentFlag.AlignCenter, self._labels[i])

        painter.end()


# ---------------------------------------------------------------------------
# 羽化极光字符矩阵波纹背景（1/4 轻光场 + SourceIn 无级染色合成，120fps 零卡顿！）
# ---------------------------------------------------------------------------

class AmbientMatrixBackdrop(QWidget):
    """无硬边、羽化极光染色的 120fps 动态等宽字符矩阵波纹背景。"""

    _GLYPHS = "0123456789ABCDEFabcdefx:+-=/.·"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._mask_cache: QPixmap | None = None
        self._dim_cache: QPixmap | None = None
        self._light_buf: QPixmap | None = None
        self._lit_layer: QPixmap | None = None
        self._cache_dark: bool | None = None

        self._time = 0.0
        self._bg_accum = 0.0
        self._ripples: list[list[float]] = []  # [x, y, radius, alpha, hue_idx]
        self._mx = SpringValue(-1000.0, stiffness=120.0, damping=20.0)
        self._my = SpringValue(-1000.0, stiffness=120.0, damping=20.0)
        self._mouse_glow = SpringValue(0.0, stiffness=140.0, damping=22.0)

        ANIM_CLOCK.subscribe(self._on_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_clock))

    def set_pointer(self, x: float, y: float) -> None:
        if not _FULL_FX_ENABLED:
            return
        if self._mouse_glow.value < 0.02:
            self._mx.snap(x)
            self._my.snap(y)
        else:
            self._mx.set_target(x)
            self._my.set_target(y)
        self._mouse_glow.set_target(1.0)

    def clear_pointer(self) -> None:
        self._mouse_glow.set_target(0.0)

    def trigger_ripple(self, x: float, y: float) -> None:
        if not _FULL_FX_ENABLED:
            return
        if len(self._ripples) >= 4:
            self._ripples.pop(0)
        self._ripples.append([x, y, 16.0, 1.0, float(len(self._ripples) % 3)])

    def invalidate_cache(self) -> None:
        self._mask_cache = None
        self._dim_cache = None
        self._light_buf = None
        self._lit_layer = None
        self.update()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        self.invalidate_cache()
        super().resizeEvent(event)

    def _on_clock(self, dt: float) -> None:
        if not _FULL_FX_ENABLED or not self.isVisible():
            return
        self._time += dt
        self._mx.step(dt)
        self._my.step(dt)
        self._mouse_glow.step(dt)
        alive: list[list[float]] = []
        for rp in self._ripples:
            rp[2] += 290.0 * dt
            rp[3] -= 0.72 * dt
            if rp[3] > 0.015:
                alive.append(rp)
        self._ripples = alive
        # 背景字符波纹固定 60fps 独立节流重绘（不拉低 120Hz 前景弹簧与按钮帧率，且 CPU 占用减半）
        self._bg_accum += dt
        if self._bg_accum >= (1.0 / 60.0):
            self._bg_accum = 0.0
            self.update()

    def _ensure_caches(self) -> None:
        dark = isDarkTheme()
        w, h = self.width(), self.height()
        if w <= 16 or h <= 16:
            return
        if (
            self._mask_cache is not None
            and self._cache_dark == dark
            and self._mask_cache.width() == w
            and self._mask_cache.height() == h
        ):
            return

        from PySide6.QtGui import QFontMetricsF

        rng = random.Random(20261222)
        font = make_ui_font(7, mono=True)
        fm = QFontMetricsF(font)
        # 按实际字符步进宽度精确计算列数，保证从最左侧到最右侧 100% 铺满整个窗口不留白边
        char_w = max(4.0, fm.horizontalAdvance("0"))
        step_y = max(13, int(round(fm.height() + 2.5)))
        cols = int(math.ceil(w / char_w)) + 6
        rows = int(math.ceil(h / step_y)) + 2
        lines = ["".join(rng.choice(self._GLYPHS) for _ in range(cols)) for _ in range(rows)]

        # 1. 纯白精细密集字符 Alpha 遮罩（全窗口 100% 铺满）
        mask_pm = QPixmap(w, h)
        mask_pm.fill(Qt.GlobalColor.transparent)
        pm = QPainter(mask_pm)
        pm.setFont(font)
        pm.setPen(QColor(255, 255, 255, 255))
        for r, txt in enumerate(lines):
            pm.drawText(0, int(fm.ascent()) + r * step_y, txt)
        pm.end()

        # 2. 低对比度底纹字符（全屏均匀覆盖，边缘仅极轻微柔和过渡不消失）
        dim_pm = QPixmap(w, h)
        dim_pm.fill(Qt.GlobalColor.transparent)
        pd = QPainter(dim_pm)
        pd.drawPixmap(0, 0, mask_pm)
        pd.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        vig = QRadialGradient(QPointF(w * 0.50, h * 0.50), math.hypot(w, h) * 0.58)
        if dark:
            vig.setColorAt(0.0, QColor(168, 188, 224, 42))
            vig.setColorAt(0.75, QColor(148, 168, 208, 34))
            vig.setColorAt(1.0, QColor(126, 146, 186, 22))
        else:
            vig.setColorAt(0.0, QColor(42, 62, 98, 36))
            vig.setColorAt(0.75, QColor(54, 76, 114, 28))
            vig.setColorAt(1.0, QColor(68, 88, 124, 18))
        pd.fillRect(0, 0, w, h, vig)
        pd.end()

        self._mask_cache = mask_pm
        self._dim_cache = dim_pm
        self._light_buf = QPixmap(max(32, w // 4), max(32, h // 4))
        self._lit_layer = QPixmap(w, h)
        self._cache_dark = dark

    def _draw_ring_wave(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        radius: float,
        band_width: float,
        color: QColor,
        intensity: float,
    ) -> None:
        """在 1/4 光场缓冲中绘制一道无级羽化环形波纹。"""
        outer = max(8.0, radius + band_width)
        inner_stop = max(0.0, (radius - band_width) / outer)
        mid_stop = max(0.01, min(0.99, radius / outer))
        grad = QRadialGradient(QPointF(cx, cy), outer)
        c0 = QColor(color)
        c0.setAlpha(0)
        cm = QColor(color)
        cm.setAlpha(int(max(0, min(255, 225 * intensity))))
        grad.setColorAt(0.0, c0)
        grad.setColorAt(inner_stop, c0)
        grad.setColorAt(mid_stop, cm)
        grad.setColorAt(1.0, c0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawEllipse(QPointF(cx, cy), outer, outer)

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        w, h = float(self.width()), float(self.height())
        if w <= 16 or h <= 16:
            return
        self._ensure_caches()
        dark = isDarkTheme()
        t = self._time

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1. 深空黑曜 / 柔雾冷灰纯净底座
        painter.fillRect(self.rect(), QColor("#08090D") if dark else QColor("#DFE5EE"))

        # 2. 两团丝滑慢呼吸环境极光（钴蓝冷光 + 鸢尾琥珀折射）
        dx = math.sin(t * 0.35) * 52.0
        dy = math.cos(t * 0.28) * 34.0

        g1 = QRadialGradient(QPointF(w * 0.24 + dx, h * 0.80 + dy), max(w, h) * 0.60)
        if dark:
            g1.setColorAt(0.0, QColor(42, 132, 248, 72))
            g1.setColorAt(0.45, QColor(24, 72, 178, 32))
            g1.setColorAt(1.0, QColor(8, 9, 13, 0))
        else:
            g1.setColorAt(0.0, QColor(74, 128, 214, 34))
            g1.setColorAt(0.55, QColor(138, 168, 216, 14))
            g1.setColorAt(1.0, QColor(223, 229, 238, 0))
        painter.fillRect(self.rect(), g1)

        g2 = QRadialGradient(QPointF(w * 0.82 - dx * 0.7, h * 0.30 - dy), max(w, h) * 0.52)
        if dark:
            g2.setColorAt(0.0, QColor(155, 114, 214, 52))
            g2.setColorAt(0.42, QColor(228, 132, 28, 28))
            g2.setColorAt(1.0, QColor(8, 9, 13, 0))
        else:
            g2.setColorAt(0.0, QColor(132, 108, 196, 26))
            g2.setColorAt(0.5, QColor(196, 158, 98, 12))
            g2.setColorAt(1.0, QColor(223, 229, 238, 0))
        painter.fillRect(self.rect(), g2)

        # 3. 底层羽化幽暗字符矩阵
        if self._dim_cache is not None:
            painter.drawPixmap(0, 0, self._dim_cache)

        # 4. 完整光效：在 1/4 极速光场缓冲绘制同心扩散波环 + 光标柔和光斑，再用 SourceIn 染亮字符（零硬边！）
        if (
            _FULL_FX_ENABLED
            and self._mask_cache is not None
            and self._light_buf is not None
            and self._lit_layer is not None
        ):
            lw, lh = float(self._light_buf.width()), float(self._light_buf.height())
            sx, sy = lw / w, lh / h
            self._light_buf.fill(Qt.GlobalColor.transparent)
            pl = QPainter(self._light_buf)
            pl.setRenderHint(QPainter.RenderHint.Antialiasing)
            pl.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)

            # 两道循环向外荡开的深海声呐/棱镜波环
            max_r = math.hypot(lw, lh) * 0.72
            r1 = ((t * 36.0) % max_r)
            f1 = math.sin((r1 / max_r) * math.pi)
            self._draw_ring_wave(
                pl,
                lw * 0.34,
                lh * 0.54,
                r1,
                46.0,
                QColor("#62C8FF") if dark else QColor("#2563EB"),
                0.78 * f1,
            )

            r2 = (((t * 29.0) + max_r * 0.52) % max_r)
            f2 = math.sin((r2 / max_r) * math.pi)
            self._draw_ring_wave(
                pl,
                lw * 0.72,
                lh * 0.42,
                r2,
                42.0,
                QColor("#B388FF") if dark else QColor("#7C3AED"),
                0.62 * f2,
            )

            # 鼠标柔和追随微光斑（鼠标在窗口内滑动时附近字符如星辰点亮）
            mg = max(0.0, min(1.0, self._mouse_glow.value))
            if mg > 0.02:
                mx, my = self._mx.value * sx, self._my.value * sy
                mrad = 58.0
                mg_grad = QRadialGradient(QPointF(mx, my), mrad)
                mc = QColor(145, 212, 255, int((150 if dark else 95) * mg))
                mg_grad.setColorAt(0.0, mc)
                mg_grad.setColorAt(1.0, QColor(145, 212, 255, 0))
                pl.setPen(Qt.PenStyle.NoPen)
                pl.setBrush(mg_grad)
                pl.drawEllipse(QPointF(mx, my), mrad, mrad)

            # 点击激发的清脆同心数据水波环
            ripple_colors = (QColor("#64D2FF"), QColor("#A78BFA"), QColor("#F5B952"))
            for rx, ry, rrad, ralpha, hidx in self._ripples:
                self._draw_ring_wave(
                    pl,
                    rx * sx,
                    ry * sy,
                    rrad * sx,
                    24.0,
                    ripple_colors[int(hidx) % 3],
                    ralpha * 0.95,
                )
            pl.end()

            # 把 1/4 柔光场放大并通过 SourceIn 仅透印在精细字符笔画上
            self._lit_layer.fill(Qt.GlobalColor.transparent)
            pc = QPainter(self._lit_layer)
            pc.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            pc.drawPixmap(0, 0, self._mask_cache)
            pc.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            pc.drawPixmap(self._lit_layer.rect(), self._light_buf)
            pc.end()

            painter.drawPixmap(0, 0, self._lit_layer)

        painter.end()


# ---------------------------------------------------------------------------
# 呼吸脉冲状态灯（接管至全局高刷时钟）
# ---------------------------------------------------------------------------

class PulseDot(QWidget):
    """抗锯齿状态呼吸光点，由全局 120Hz 时钟平滑推进。"""

    def __init__(self, size: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size + 8, size + 8)
        self._dot_size = size
        self._color = QColor("#64748B")
        self._pulsing = False
        self._phase = 0.0
        self._speed = 3.8
        ANIM_CLOCK.subscribe(self._on_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_clock))

    def set_status(self, color: str, pulsing: bool, fast: bool = False) -> None:
        new_color = QColor(color)
        new_speed = 8.2 if fast else 3.6
        if (
            new_color == self._color
            and pulsing == self._pulsing
            and abs(new_speed - self._speed) <= 1e-3
        ):
            return
        self._color = new_color
        self._pulsing = pulsing
        self._speed = new_speed
        if not pulsing:
            self._phase = 0.0
        self.update()

    def _on_clock(self, dt: float) -> None:
        if not self._pulsing or not _FULL_FX_ENABLED or not self.isVisible():
            return
        self._phase = (self._phase + self._speed * dt) % (2.0 * math.pi)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r = self._dot_size / 2.0

        if self._pulsing and _FULL_FX_ENABLED:
            wave = 0.5 + 0.5 * math.sin(self._phase)
            halo = QColor(self._color)
            halo.setAlpha(int(36 + 88 * wave))
            hr = r + 1.3 + 2.8 * wave
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QRectF(cx - hr, cy - hr, hr * 2, hr * 2))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
        painter.end()
