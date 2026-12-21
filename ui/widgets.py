"""Obsidian Prism 风格可复用组件：棱镜遥测卡、黑曜电机卡、发光示波器与遮罩向导弹窗。"""

from __future__ import annotations

import math

import pyqtgraph as pg
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen, QWheelEvent
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    CompactDoubleSpinBox,
    CompactSpinBox,
    FluentIcon,
    FluentIconBase,
    IconWidget,
    LineEdit,
    MessageBoxBase,
    RadioButton,
    StrongBodyLabel,
    SubtitleLabel,
    SwitchButton,
    TransparentToolButton,
    isDarkTheme,
)

from core.can_types import MotorBrand, MotorConfig
from core.manager import MotorRecord
from core.presets import MOTOR_PRESETS, PRESET_BY_KEY, make_config_from_preset
from ui.theme import (
    ANIM_CLOCK,
    BRAND_BADGE_COLORS,
    PrismCard,
    PrismPillButton,
    PulseDot,
    SpringValue,
    make_ui_font,
    mono_font_css,
    palette,
)

RAD_TO_DEG = 180.0 / math.pi
RAD_S_TO_RPM = 60.0 / (2.0 * math.pi)

# 示波器缩放上下限（供滚轮交互与单元测试共用）
SCOPE_MIN_X_SPAN = 0.05
SCOPE_MAX_X_SPAN = 600.0
SCOPE_MIN_Y_SPAN = 1e-3
SCOPE_MAX_Y_SPAN = 1e6


class TelemetryCard(PrismCard):
    """黑曜棱镜遥测大卡片：顶部流光细带 + 矢量图标 + 等宽防抖大字 + 鼠标棱镜描边。"""

    def __init__(
        self,
        title: str,
        icon: FluentIconBase,
        accent_color: str = "#58C4F6",
        unit: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(radius=13, accent_top=accent_color, enable_rim=True, parent=parent)
        self._accent = accent_color
        self.setFixedHeight(96)

        body = QVBoxLayout(self)
        body.setContentsMargins(14, 11, 14, 10)
        body.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.icon_w = IconWidget(icon, self)
        self.icon_w.setFixedSize(13, 13)
        self.title_lbl = QLabel(title, self)
        top.addWidget(self.icon_w)
        top.addWidget(self.title_lbl)
        top.addStretch()
        body.addLayout(top)

        val_row = QHBoxLayout()
        val_row.setSpacing(5)
        self.value_lbl = QLabel("--", self)
        self.unit_lbl = QLabel(unit, self)
        self.unit_lbl.setAlignment(Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft)
        val_row.addWidget(self.value_lbl)
        val_row.addWidget(self.unit_lbl)
        val_row.addStretch()
        body.addLayout(val_row)

        self.sub_lbl = QLabel("", self)
        body.addWidget(self.sub_lbl)
        self.apply_theme()

    def apply_theme(self, value_accent: str | None = None) -> None:
        p = palette()
        color = value_accent or str(p["text"])
        self.value_lbl.setStyleSheet(
            f"font-family: {mono_font_css()}; font-size: 21px; font-weight: 700; color: {color}; background: transparent;"
        )
        self.title_lbl.setStyleSheet(
            f"color: {p['text_muted']}; font-size: 11px; font-weight: 600; background: transparent;"
        )
        self.unit_lbl.setStyleSheet(
            f"font-family: {mono_font_css()}; color: {p['text_muted']}; font-size: 11.5px; font-weight: 600; padding-bottom: 3px; background: transparent;"
        )
        self.sub_lbl.setStyleSheet(
            f"font-family: {mono_font_css()}; color: {p['text_muted']}; font-size: 10.5px; background: transparent;"
        )
        self.update()

    def set_value(self, value_text: str, unit: str | None = None, sub: str = "", accent: str | None = None) -> None:
        self.value_lbl.setText(value_text)
        if unit is not None:
            self.unit_lbl.setText(unit)
        self.sub_lbl.setText(sub)
        self.set_accent_top(accent or self._accent)
        self.apply_theme(accent)


class MotorItemCard(PrismCard):
    """右侧黑曜棱镜电机卡片：平滑选中高亮边框 + 呼吸状态灯 + 品牌胶囊 + 等宽角度。"""

    selected_signal = Signal(str)

    def __init__(self, uid: str, parent: QWidget | None = None) -> None:
        super().__init__(radius=12, accent_top=None, enable_rim=True, parent=parent)
        self.uid = uid
        self._selected = False
        self._status_color = "#64748B"
        self._sel_sp = SpringValue(0.0, stiffness=380.0, damping=28.0)
        self.setFixedHeight(74)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        ANIM_CLOCK.subscribe(self._on_sel_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_sel_clock))

        root = QHBoxLayout(self)
        root.setContentsMargins(12, 9, 12, 9)
        root.setSpacing(8)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.dot = PulseDot(8, self)
        self.name_lbl = QLabel("", self)
        self.badge_lbl = QLabel("", self)
        self.badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.dot)
        top.addWidget(self.name_lbl, 1)
        top.addWidget(self.badge_lbl)
        col.addLayout(top)

        bot = QHBoxLayout()
        bot.setSpacing(8)
        self.meta_lbl = QLabel("", self)
        self.pos_lbl = QLabel("--", self)
        self.pos_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bot.addWidget(self.meta_lbl, 1)
        bot.addWidget(self.pos_lbl)
        col.addLayout(bot)

        root.addLayout(col, 1)
        self.apply_theme()

    def set_selected(self, selected: bool) -> None:
        if self._selected == selected:
            return
        self._selected = selected
        self._sel_sp.set_target(1.0 if selected else 0.0)

    def _on_sel_clock(self, dt: float) -> None:
        if self.isVisible() and self._sel_sp.step(dt):
            self.update()

    def apply_theme(self) -> None:
        p = palette()
        self.name_lbl.setStyleSheet(f"color: {p['text']}; font-size: 13px; font-weight: 700; background: transparent;")
        self.meta_lbl.setStyleSheet(f"color: {p['text_muted']}; font-size: 11px; background: transparent;")
        self.pos_lbl.setStyleSheet(
            f"font-family: {mono_font_css()}; color: {p['primary_glow']}; font-size: 14px; font-weight: 700; background: transparent;"
        )
        self.update()

    def update_record(self, rec: MotorRecord, use_deg_rpm: bool) -> None:
        cfg = rec.config
        st = rec.state
        self.name_lbl.setText(cfg.name)

        d_bg, d_fg, l_bg, l_fg = BRAND_BADGE_COLORS.get(
            cfg.brand.value, ("#1F2433", "#C4C4CE", "#E2E8F0", "#334155")
        )
        bg_b, fg_b = (d_bg, d_fg) if isDarkTheme() else (l_bg, l_fg)
        self.badge_lbl.setText(cfg.brand.value)
        self.badge_lbl.setStyleSheet(
            f"background: {bg_b}; color: {fg_b}; font-size: 10px; font-weight: 700; padding: 2px 8px; border-radius: 9px;"
        )

        pos_txt = f"{st.pos_rad * RAD_TO_DEG:+.1f}°" if use_deg_rpm else f"{st.pos_rad:+.2f} rad"
        self.pos_lbl.setText(pos_txt)
        id_txt = f"0x{cfg.tx_id:X}" if cfg.brand not in (MotorBrand.DJI, MotorBrand.LK, MotorBrand.BM) else f"#{cfg.tx_id}"
        self.meta_lbl.setText(f"{id_txt} · {st.state_text} · {st.mos_temp_c:.0f}℃")

        if st.has_fault:
            self._status_color = "#E5534B"
            self.dot.set_status(self._status_color, pulsing=True, fast=True)
        elif st.enabled:
            self._status_color = "#4CC39A"
            self.dot.set_status(self._status_color, pulsing=True, fast=False)
        elif st.online:
            self._status_color = "#669DF6"
            self.dot.set_status(self._status_color, pulsing=False)
        else:
            self._status_color = "#64748B"
            self.dot.set_status(self._status_color, pulsing=False)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)

        # 选中态柔和蓝曜内洗 + 清晰冰蓝边框（由 120Hz 弹簧连续驱动）
        sel_t = max(0.0, min(1.0, self._sel_sp.value))
        if sel_t > 0.01:
            dark = isDarkTheme()
            wash = QColor(102, 157, 246, int((28 if dark else 22) * sel_t))
            path = QPainterPath()
            path.addRoundedRect(rect, 12.0, 12.0)
            painter.fillPath(path, wash)
            bd = QColor(96, 139, 226, int(235 * sel_t))
            painter.setPen(QPen(bd, 1.4))
            painter.drawPath(path)

        # 左侧状态光条（带轻微柔光）
        bar_rect = QRectF(2.5, 14.0, 3.0, self.height() - 28.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._status_color))
        painter.drawRoundedRect(bar_rect, 1.5, 1.5)
        painter.end()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.selected_signal.emit(self.uid)
        super().mouseReleaseEvent(event)


class _ScopeZoomFilter(QObject):
    """独立事件过滤器：拦截示波器滚轮与双击，不干扰外层 PrismCard 鼠标流光。"""

    def __init__(self, scope: MotorScopeWidget) -> None:
        super().__init__(scope)
        self._scope = scope

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()
        if etype == QEvent.Type.Wheel and isinstance(event, QWheelEvent):
            return self._scope._handle_wheel(event)
        if etype == QEvent.Type.MouseButtonDblClick and isinstance(event, QMouseEvent):
            return self._scope._handle_double_click(event)
        return False


class MotorScopeWidget(PrismCard):
    """黑曜棱镜实时示波器：深空发光轨迹、胶囊通道切换与单轴/双轴独立滚轮缩放。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(radius=14, accent_top=None, enable_rim=True, parent=parent)
        self._paused = False
        self._use_deg_rpm = True

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.title_lbl = StrongBodyLabel("实时波形示波器", self)
        bar.addWidget(self.title_lbl)
        bar.addSpacing(6)

        self.pill_pos = PrismPillButton("● 位置", tone="primary", height=26, checkable=True, parent=self)
        self.pill_pos.setChecked(True)
        self.pill_vel = PrismPillButton("● 速度", tone="success", height=26, checkable=True, parent=self)
        self.pill_vel.setChecked(True)
        self.pill_tau = PrismPillButton("● 力矩/电流", tone="warning", height=26, checkable=True, parent=self)
        self.pill_tau.setChecked(True)

        for pill in (self.pill_pos, self.pill_vel, self.pill_tau):
            pill.toggled.connect(self._apply_visibility)
            bar.addWidget(pill)

        bar.addStretch()

        self.btn_pause = TransparentToolButton(FluentIcon.PAUSE, self)
        self.btn_pause.setCheckable(True)
        self.btn_pause.setToolTip("暂停 / 继续波形刷新")
        self.btn_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pause.toggled.connect(self._on_pause_toggled)

        self.btn_fit = TransparentToolButton(FluentIcon.FIT_PAGE, self)
        self.btn_fit.setToolTip("自动适配视野（或双击画布复位）")
        self.btn_fit.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_clear = TransparentToolButton(FluentIcon.BROOM, self)
        self.btn_clear.setToolTip("清空当前波形历史")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)

        bar.addWidget(self.btn_pause)
        bar.addWidget(self.btn_fit)
        bar.addWidget(self.btn_clear)
        layout.addLayout(bar)

        pg.setConfigOptions(antialias=True)
        self.plot = pg.PlotWidget(parent=self)
        self.plot.setFrameShape(QFrame.Shape.NoFrame)
        self.plot.setLabel("bottom", "时间", units="s")
        self.plot.getAxis("left").setWidth(56)
        self.plot.setMinimumHeight(210)
        self._legend = self.plot.addLegend(offset=(12, 10), brush=pg.mkBrush(0, 0, 0, 0), pen=pg.mkPen(None))
        layout.addWidget(self.plot, 1)

        # 双层荧光曲线（底层宽柔光余晖 + 顶层锐利主线）
        self.glow_pos = self.plot.plot([], [])
        self.glow_vel = self.plot.plot([], [])
        self.glow_tau = self.plot.plot([], [])
        self.curve_pos = self.plot.plot([], [], name="位置")
        self.curve_vel = self.plot.plot([], [], name="速度")
        self.curve_tau = self.plot.plot([], [], name="力矩/电流")

        self.btn_fit.clicked.connect(self._reset_all_axes)
        self._follow_x_span: float | None = None
        self._zoom_filter = _ScopeZoomFilter(self)
        self.plot.viewport().installEventFilter(self._zoom_filter)
        self.apply_theme()

    def apply_theme(self) -> None:
        p = palette()
        self.plot.setBackground(str(p["plot_bg"]))
        self.plot.showGrid(x=True, y=True, alpha=float(p["plot_grid_alpha"]))
        axis_pen = pg.mkPen(str(p["border_hex"]), width=1)
        text_pen = pg.mkPen(str(p["plot_axis"]))
        for name in ("bottom", "left"):
            ax = self.plot.getAxis(name)
            ax.setPen(axis_pen)
            ax.setTextPen(text_pen)
            ax.setTickFont(make_ui_font(8, mono=True))

        c_pos = QColor(str(p["curve_pos"]))
        c_vel = QColor(str(p["curve_vel"]))
        c_tau = QColor(str(p["curve_tau"]))
        dark = isDarkTheme()

        self.glow_pos.setPen(pg.mkPen(QColor(c_pos.red(), c_pos.green(), c_pos.blue(), 48 if dark else 30), width=6.0))
        self.glow_vel.setPen(pg.mkPen(QColor(c_vel.red(), c_vel.green(), c_vel.blue(), 42 if dark else 26), width=5.5))
        self.glow_tau.setPen(pg.mkPen(QColor(c_tau.red(), c_tau.green(), c_tau.blue(), 40 if dark else 26), width=5.5))

        self.curve_pos.setPen(pg.mkPen(c_pos, width=2.1))
        self.curve_pos.setFillLevel(0)
        self.curve_pos.setBrush(pg.mkBrush(c_pos.red(), c_pos.green(), c_pos.blue(), 22 if dark else 16))

        self.curve_vel.setPen(pg.mkPen(c_vel, width=1.9))
        self.curve_vel.setFillLevel(0)
        self.curve_vel.setBrush(pg.mkBrush(c_vel.red(), c_vel.green(), c_vel.blue(), 16 if dark else 12))

        self.curve_tau.setPen(pg.mkPen(c_tau, width=1.9))

        for pill in (self.pill_pos, self.pill_vel, self.pill_tau):
            pill.apply_theme()
        self.update()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.plot.viewport().removeEventFilter(self._zoom_filter)
        self.plot.close()
        super().closeEvent(event)

    def _reset_all_axes(self) -> None:
        self._follow_x_span = None
        self.plot.getViewBox().enableAutoRange(x=True, y=True)

    def _zoom_axis(self, axis: str, anchor: float, steps: float) -> None:
        vb = self.plot.getViewBox()
        xr, yr = vb.viewRange()
        cur_lo, cur_hi = xr if axis == "x" else yr
        span = max(cur_hi - cur_lo, 1e-9)
        factor = 0.85 ** steps
        min_span, max_span = (
            (SCOPE_MIN_X_SPAN, SCOPE_MAX_X_SPAN)
            if axis == "x"
            else (SCOPE_MIN_Y_SPAN, SCOPE_MAX_Y_SPAN)
        )
        new_span = max(min_span, min(max_span, span * factor))
        ratio = (anchor - cur_lo) / span
        new_lo = anchor - ratio * new_span
        new_hi = new_lo + new_span
        if axis == "x":
            vb.setXRange(new_lo, new_hi, padding=0.0)
            self._follow_x_span = new_span
        else:
            vb.setYRange(new_lo, new_hi, padding=0.0)

    def _hit_zone(self, scene_pos: QPointF) -> str:
        vb_rect = self.plot.getViewBox().sceneBoundingRect()
        if scene_pos.x() < vb_rect.left() and vb_rect.top() <= scene_pos.y() <= vb_rect.bottom():
            return "left"
        if scene_pos.y() > vb_rect.bottom() and vb_rect.left() <= scene_pos.x() <= vb_rect.right():
            return "bottom"
        if vb_rect.contains(scene_pos):
            return "plot"
        return "other"

    def _handle_wheel(self, event: QWheelEvent) -> bool:
        scene_pos = self.plot.mapToScene(event.position().toPoint())
        zone = self._hit_zone(scene_pos)
        if zone == "other":
            return False

        delta = event.angleDelta()
        raw_delta = delta.y() if delta.y() != 0 else delta.x()
        if raw_delta == 0:
            return True
        steps = raw_delta / 120.0
        anchor = self.plot.getViewBox().mapSceneToView(scene_pos)
        mods = event.modifiers()

        if zone == "bottom":
            self._zoom_axis("x", anchor.x(), steps)
        elif zone == "left":
            self._zoom_axis("y", anchor.y(), steps)
        elif mods & Qt.KeyboardModifier.ControlModifier:
            self._zoom_axis("x", anchor.x(), steps)
        elif mods & Qt.KeyboardModifier.ShiftModifier:
            self._zoom_axis("y", anchor.y(), steps)
        else:
            self._zoom_axis("x", anchor.x(), steps)
            self._zoom_axis("y", anchor.y(), steps)
        event.accept()
        return True

    def _handle_double_click(self, event: QMouseEvent) -> bool:
        scene_pos = self.plot.mapToScene(event.position().toPoint())
        zone = self._hit_zone(scene_pos)
        vb = self.plot.getViewBox()
        if zone == "left":
            vb.enableAutoRange(y=True)
            event.accept()
            return True
        if zone == "bottom":
            self._follow_x_span = None
            vb.enableAutoRange(x=True)
            event.accept()
            return True
        if zone == "plot":
            self._reset_all_axes()
            event.accept()
            return True
        return False

    def set_unit_mode(self, use_deg_rpm: bool) -> None:
        self._use_deg_rpm = use_deg_rpm

    def _on_pause_toggled(self, checked: bool) -> None:
        self._paused = checked
        self.btn_pause.setIcon(FluentIcon.PLAY if checked else FluentIcon.PAUSE)

    def _apply_visibility(self) -> None:
        vp, vv, vt = self.pill_pos.isChecked(), self.pill_vel.isChecked(), self.pill_tau.isChecked()
        self.curve_pos.setVisible(vp)
        self.glow_pos.setVisible(vp)
        self.curve_vel.setVisible(vv)
        self.glow_vel.setVisible(vv)
        self.curve_tau.setVisible(vt)
        self.glow_tau.setVisible(vt)

    def update_data(self, ts: list[float], pos: list[float], vel: list[float], tau: list[float]) -> None:
        if self._paused:
            return
        if not ts:
            for c in (self.curve_pos, self.curve_vel, self.curve_tau, self.glow_pos, self.glow_vel, self.glow_tau):
                c.setData([], [])
            return
        if self._use_deg_rpm:
            pos_disp = [p * RAD_TO_DEG for p in pos]
            vel_disp = [v * RAD_S_TO_RPM for v in vel]
        else:
            pos_disp = pos
            vel_disp = vel
        self.glow_pos.setData(ts, pos_disp)
        self.glow_vel.setData(ts, vel_disp)
        self.glow_tau.setData(ts, tau)
        self.curve_pos.setData(ts, pos_disp)
        self.curve_vel.setData(ts, vel_disp)
        self.curve_tau.setData(ts, tau)
        if self._follow_x_span is not None:
            latest = ts[-1]
            self.plot.getViewBox().setXRange(latest - self._follow_x_span, latest, padding=0.0)


class AddMotorDialog(MessageBoxBase):
    """现代遮罩弹窗：按品牌型号预设一键添加电机。"""

    def __init__(self, existing_count: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._existing_count = existing_count
        self.widget.setMinimumWidth(480)

        p = palette()
        self.viewLayout.addWidget(SubtitleLabel("添加电机", self))

        tip = BodyLabel("选择型号预设并核对电机 ID，协议量程与保守安全限幅将自动填入。", self)
        tip.setWordWrap(True)
        tip.setStyleSheet(
            f"background: {p['pill_active_bg']}; color: {p['text']}; border: 1px solid {p['pill_active_border']};"
            "border-radius: 10px; padding: 8px 12px; font-size: 12px;"
        )
        self.viewLayout.addWidget(tip)

        form = QFormLayout()
        form.setSpacing(10)

        self.preset_combo = ComboBox(self)
        for preset in MOTOR_PRESETS:
            self.preset_combo.addItem(preset.label, userData=preset.key)
        form.addRow(BodyLabel("电机型号:", self), self.preset_combo)

        self.summary_lbl = CaptionLabel("", self)
        self.summary_lbl.setWordWrap(True)
        form.addRow(CaptionLabel("参数说明:", self), self.summary_lbl)

        self.name_edit = LineEdit(self)
        form.addRow(BodyLabel("显示名称:", self), self.name_edit)

        self.tx_spin = CompactSpinBox(self)
        self.tx_spin.setRange(0, 0x7FF)
        self.tx_spin.setMinimumWidth(140)
        form.addRow(BodyLabel("电机 / 发送 ID:", self), self.tx_spin)

        self.rx_spin = CompactSpinBox(self)
        self.rx_spin.setRange(0, 0x7FF)
        self.rx_spin.setDisplayIntegerBase(16)
        self.rx_spin.setPrefix("0x")
        self.rx_spin.setMinimumWidth(140)
        form.addRow(BodyLabel("反馈 CAN ID:", self), self.rx_spin)

        self.reverse_switch = SwitchButton(self)
        self.reverse_switch.setOnText("已反转")
        self.reverse_switch.setOffText("默认方向")
        form.addRow(BodyLabel("方向反转:", self), self.reverse_switch)

        self.safe_torque_spin = CompactDoubleSpinBox(self)
        self.safe_torque_spin.setRange(0.2, 120.0)
        self.safe_torque_spin.setSingleStep(0.5)
        self.safe_torque_spin.setSuffix(" N·m/A")
        self.safe_torque_spin.setMinimumWidth(156)
        form.addRow(BodyLabel("安全出力上限:", self), self.safe_torque_spin)

        self.viewLayout.addLayout(form)

        self.yesButton.setText("确认添加")
        self.cancelButton.setText("取消")

        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        self.tx_spin.valueChanged.connect(self._on_tx_changed)
        self._on_preset_changed()

    def _on_preset_changed(self) -> None:
        key = self.preset_combo.currentData()
        preset = PRESET_BY_KEY[key]
        self.summary_lbl.setText(preset.summary)
        if preset.brand in (MotorBrand.DJI, MotorBrand.LK, MotorBrand.BM):
            self.tx_spin.setDisplayIntegerBase(10)
            self.tx_spin.setPrefix("#")
            self.tx_spin.setRange(1, 32 if preset.brand == MotorBrand.LK else 8)
        else:
            self.tx_spin.setDisplayIntegerBase(16)
            self.tx_spin.setPrefix("0x")
            self.tx_spin.setRange(0, 0x7FF)
        self.tx_spin.setValue(preset.default_tx_id)
        self.rx_spin.setValue(preset.default_rx_id)
        self.name_edit.setText(f"{preset.model} #{preset.default_tx_id}")
        self.safe_torque_spin.setValue(preset.limits.safe_torque_nm)

    def _on_tx_changed(self, val: int) -> None:
        key = self.preset_combo.currentData()
        preset = PRESET_BY_KEY[key]
        if preset.brand == MotorBrand.DJI:
            base = 0x205 if preset.proto_variant.startswith("gm6020") else 0x201
            self.rx_spin.setValue(base + max(0, val - 1))
        elif preset.brand == MotorBrand.LK:
            self.rx_spin.setValue(0x140 + val)
        elif preset.brand == MotorBrand.BM:
            self.rx_spin.setValue(0x96 + val)
        elif preset.brand == MotorBrand.DM:
            self.rx_spin.setValue(0x10 + (val & 0x0F))
        elif preset.proto_variant == "private":
            self.rx_spin.setValue(val)

    def build_config(self) -> MotorConfig:
        key = self.preset_combo.currentData()
        uid = f"{key}_{self.tx_spin.value()}_{self._existing_count + 1}"
        cfg = make_config_from_preset(
            key,
            uid=uid,
            name=self.name_edit.text().strip() or None,
            tx_id=self.tx_spin.value(),
            rx_id=self.rx_spin.value(),
        )
        cfg.reverse = self.reverse_switch.isChecked()
        cfg.limits.safe_torque_nm = self.safe_torque_spin.value()
        return cfg


class ZeroCalibrationDialog(MessageBoxBase):
    """现代遮罩安全标零向导。"""

    def __init__(self, motor_name: str, supports_hw_zero: bool, current_deg: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._supports_hw = supports_hw_zero
        self.widget.setMinimumWidth(460)
        p = palette()

        self.viewLayout.addWidget(SubtitleLabel(f"安全标定零点 · {motor_name}", self))

        steps = QLabel(
            "<b>操作前 3 步确认：</b><br>"
            "1. 确认后软件将<b>先自动失能电机</b>，确保输出轴完全放松。<br>"
            "2. 请手动将机构摆放到设计<b>机械零位</b>并扶稳保持静止。<br>"
            "3. 标零完成后，当前位置将立刻归零至 <b>0.00°</b>。",
            self,
        )
        steps.setWordWrap(True)
        steps.setStyleSheet(
            f"background: {p['warning_bg']}; color: {p['warning']}; border: 1px solid {p['warning_border']};"
            "border-radius: 10px; padding: 10px 12px; font-size: 12.5px;"
        )
        self.viewLayout.addWidget(steps)

        cur_row = QHBoxLayout()
        cur_row.addWidget(BodyLabel("当前实时角度：", self))
        angle_lbl = QLabel(f"{current_deg:+.2f}°", self)
        angle_lbl.setStyleSheet(
            f"font-family: {mono_font_css()}; font-size: 18px; font-weight: 700; color: {p['primary_glow']}; background: transparent;"
        )
        cur_row.addWidget(angle_lbl)
        cur_row.addStretch()
        self.viewLayout.addLayout(cur_row)

        self.rb_hw = RadioButton("写入电机内部硬件零点（掉电永久保存，推荐用于达妙 / 灵足 / 小米 / 海泰）", self)
        self.rb_sw = RadioButton("仅记录软件零点偏置（不写 Flash，适用于大疆 / 瓴控或临时测试）", self)
        if supports_hw_zero:
            self.rb_hw.setChecked(True)
        else:
            self.rb_hw.setEnabled(False)
            self.rb_sw.setChecked(True)
        self.viewLayout.addWidget(self.rb_hw)
        self.viewLayout.addWidget(self.rb_sw)

        self.yesButton.setText("确认当前位置为零点")
        self.cancelButton.setText("取消")

    @property
    def use_hardware_zero(self) -> bool:
        return self._supports_hw and self.rb_hw.isChecked()
