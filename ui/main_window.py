"""RM Motor Studio 主窗口：Obsidian Prism（深空黑曜 / 白昼冷晶）灵动桌面工作台。"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QEvent, QObject, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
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
    FluentWindow,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    MessageBox,
    NavigationItemPosition,
    Slider,
    SmoothScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
    SwitchButton,
    TableWidget,
    Theme,
    TransparentToolButton,
    isDarkTheme,
    setTheme,
    setThemeColor,
)

from core.can_types import (
    AdapterKind,
    CAN_BAUDRATES,
    CANFrame,
    ControlCommand,
    ControlMode,
    MotorBrand,
)
from core.manager import MotorManager, MotorRecord
from core.protocols import DM_PARAM_SPECS, ROBSTRIDE_PARAM_SPECS, ParamSpec
from core.transport import list_serial_ports
from ui.icon_factory import build_app_qicon
from ui.theme import (
    ANIM_CLOCK,
    AmbientMatrixBackdrop,
    PrismCard,
    PrismLogoWidget,
    PrismPillButton,
    PrismSegmentBar,
    PulseDot,
    SmoothStackWidget,
    SpringValue,
    ThemeTransitionOverlay,
    build_global_qss,
    mono_font_css,
    palette,
    set_full_fx,
    ui_font_css,
)
from ui.widgets import (
    AddMotorDialog,
    MotorItemCard,
    MotorScopeWidget,
    RAD_S_TO_RPM,
    RAD_TO_DEG,
    TelemetryCard,
    ZeroCalibrationDialog,
)

DEG_TO_RAD = math.pi / 180.0
RPM_TO_RAD_S = (2.0 * math.pi) / 60.0


class _WindowPointerFilter(QObject):
    """全局指针嗅探器：将鼠标在任意子控件上的移动与点击同步到背景极光字符波纹。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._win = window

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()
        if etype == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            if watched is self._win or (isinstance(watched, QWidget) and watched.window() is self._win):
                pt = self._win.mapFromGlobal(event.globalPosition().toPoint())
                self._win.backdrop.set_pointer(float(pt.x()), float(pt.y()))
        elif etype == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if watched is self._win or (isinstance(watched, QWidget) and watched.window() is self._win):
                pt = self._win.mapFromGlobal(event.globalPosition().toPoint())
                self._win.backdrop.trigger_ripple(float(pt.x()), float(pt.y()))
        return False


class MainWindow(FluentWindow):
    """Obsidian Prism 风格通用 USB-CAN 多电机调试主窗口（默认深空黑曜，支持白昼冷晶）。"""

    def __init__(self) -> None:
        super().__init__()
        # 默认采用 Obsidian 深空黑曜（与参考外观一致），支持一键切白昼冷晶
        setTheme(Theme.DARK)
        setThemeColor("#669DF6")

        self.setWindowTitle("Just A Frame · RM Motor Studio")
        self.setWindowIcon(build_app_qicon())
        self.resize(1440, 890)
        self.setMinimumSize(1180, 740)
        self.navigationInterface.setExpandWidth(178)
        self.navigationInterface.setCollapsible(True)

        self.manager = MotorManager()
        self._selected_uid: str | None = None
        self._use_deg_rpm = True
        self._can_log_paused = False
        self._syncing_slider = False
        self._last_param_uid: str | None = None
        self._sidebar_expanded = True
        self._motor_cards: dict[str, MotorItemCard] = {}
        self._pill_buttons: list[PrismPillButton] = []

        self._init_shell_layout()
        self._init_pages()
        self._bind_shortcuts()
        self._refresh_serial_ports()
        self._apply_theme_styles()

        # 60Hz 精密遥测与波形刷新（对齐物理高刷，示波器曲线丝滑推进；低频文本按帧节流降载）
        self._ui_timer = QTimer(self)
        self._ui_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._ui_timer.setInterval(16)
        self._ui_timer.timeout.connect(self._refresh_ui)
        self._ui_timer.start()
        self._ui_tick = 0

        self._ptr_filter = _WindowPointerFilter(self)
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._ptr_filter)

        self.manager.set_safety_scale(0.4)

    def _make_pill(
        self,
        text: str,
        icon=None,
        tone: str = "neutral",
        height: int = 34,
        pill: bool = True,
        checkable: bool = False,
        parent: QWidget | None = None,
    ) -> PrismPillButton:
        btn = PrismPillButton(text, icon=icon, tone=tone, height=height, pill=pill, checkable=checkable, parent=parent)
        self._pill_buttons.append(btn)
        return btn

    # ------------------------------------------------------------------
    # 布局骨架：Fluent 左侧导航 + 中央黑曜工作台 + 可平滑折叠右侧停靠栏
    # ------------------------------------------------------------------

    def _init_shell_layout(self) -> None:
        # 挂载深空柔光 + 流动等宽字符矩阵背景于窗口最底层
        self.backdrop = AmbientMatrixBackdrop(self)
        self.backdrop.setGeometry(self.rect())
        self.backdrop.lower()

        self.widgetLayout.removeWidget(self.stackedWidget)
        self.widgetLayout.setContentsMargins(12, 48, 14, 12)
        self.widgetLayout.setSpacing(12)

        shell_col = QVBoxLayout()
        shell_col.setContentsMargins(0, 0, 0, 0)
        shell_col.setSpacing(12)

        self.top_bar = self._build_top_bar()
        self.top_bar.installEventFilter(self)
        shell_col.addWidget(self.top_bar)

        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(12)
        body_row.addWidget(self.stackedWidget, 1)

        self.right_panel = self._build_right_sidebar()
        self.right_panel.setFixedWidth(312)
        body_row.addWidget(self.right_panel)

        shell_col.addLayout(body_row, 1)
        shell_col.addWidget(self._build_bottom_bar())

        self.widgetLayout.addLayout(shell_col, 1)

        self._sidebar_sp = SpringValue(312.0, stiffness=340.0, damping=30.0, eps=0.5)
        ANIM_CLOCK.subscribe(self._on_sidebar_clock)
        self.destroyed.connect(lambda: ANIM_CLOCK.unsubscribe(self._on_sidebar_clock))

    def _init_pages(self) -> None:
        self.page_debug = self._build_debug_page()
        self.page_debug.setObjectName("page_debug")
        self.page_fleet = self._build_fleet_page()
        self.page_fleet.setObjectName("page_fleet")
        self.page_params = self._build_params_page()
        self.page_params.setObjectName("page_params")
        self.page_can = self._build_can_page()
        self.page_can.setObjectName("page_can")
        self.page_guide = self._build_guide_page()
        self.page_guide.setObjectName("page_guide")

        self.addSubInterface(self.page_debug, FluentIcon.SPEED_HIGH, "单机调试")
        self.addSubInterface(self.page_fleet, FluentIcon.APPLICATION, "多机总控")
        self.addSubInterface(self.page_params, FluentIcon.SETTING, "参数配置")
        self.addSubInterface(self.page_can, FluentIcon.COMMAND_PROMPT, "CAN 分析")
        self.addSubInterface(self.page_guide, FluentIcon.HELP, "新手指南", NavigationItemPosition.BOTTOM)

        self.navigationInterface.addItem(
            routeKey="toggle_theme",
            icon=FluentIcon.CONSTRACT,
            text="深空 / 冷晶",
            onClick=self._toggle_theme,
            selectable=False,
            position=NavigationItemPosition.BOTTOM,
        )
        self.stackedWidget.currentChanged.connect(self._on_page_changed)

    def _build_top_bar(self) -> PrismCard:
        card = PrismCard(radius=15, accent_top=None, enable_rim=True, parent=self)
        card.setFixedHeight(58)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(12, 8, 10, 8)
        lay.setSpacing(8)

        self.logo = PrismLogoWidget(30, card)
        self.logo.setToolTip("Just A Frame 实时转子微标（连接电机后同步跟随电机旋转）")
        self.brand_lbl = QLabel("Just A Frame", card)
        self.brand_lbl.setStyleSheet("font-size: 14px; font-weight: 800; letter-spacing: 0.3px;")
        self.ver_pill = QLabel("Motor Studio", card)
        self.ver_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)

        lay.addWidget(self.logo)
        lay.addWidget(self.brand_lbl)
        lay.addWidget(self.ver_pill)

        self.conn_dot = PulseDot(8, card)
        self.conn_badge = QLabel("未连接", card)
        lay.addWidget(self.conn_dot)
        lay.addWidget(self.conn_badge)

        self.unit_segment = PrismSegmentBar(height=32, parent=card)
        self.unit_segment.addItem("deg", "度 ° / RPM")
        self.unit_segment.addItem("rad", "rad / rad·s⁻¹")
        self.unit_segment.setCurrentItem("deg", animate=False)
        self.unit_segment.currentItemChanged.connect(self._on_unit_changed)
        lay.addWidget(self.unit_segment)

        self.fx_segment = PrismSegmentBar(height=32, parent=card)
        self.fx_segment.addItem("full", "完整光效")
        self.fx_segment.addItem("eco", "静默")
        self.fx_segment.setCurrentItem("full", animate=False)
        self.fx_segment.currentItemChanged.connect(self._on_fx_changed)
        lay.addWidget(self.fx_segment)

        lay.addStretch()

        self.safe_caption = QLabel("安全出力", card)
        lay.addWidget(self.safe_caption)
        self.safety_slider = Slider(Qt.Orientation.Horizontal, card)
        self.safety_slider.setRange(10, 100)
        self.safety_slider.setValue(40)
        self.safety_slider.setFixedWidth(84)
        self.safety_slider.setToolTip("全局安全出力上限（按比例缩放力矩/电流指令）")
        self.safety_slider.valueChanged.connect(self._on_safety_changed)
        lay.addWidget(self.safety_slider)

        self.safety_badge = QLabel("40% 保护", card)
        self.safety_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.safety_badge.setFixedWidth(86)
        lay.addWidget(self.safety_badge)

        self.btn_estop = self._make_pill(
            "急停 (Space)",
            icon=FluentIcon.POWER_BUTTON,
            tone="danger",
            height=34,
            pill=True,
            parent=card,
        )
        self.btn_estop.setToolTip("全局急停：立即停止全部定时下发并失能所有电机（快捷键：空格键）")
        self.btn_estop.clicked.connect(self._on_emergency_stop)
        lay.addWidget(self.btn_estop)

        self.btn_toggle_side = TransparentToolButton(FluentIcon.ALIGNMENT, card)
        self.btn_toggle_side.setToolTip("平滑折叠 / 展开右侧设备与电机栏")
        self.btn_toggle_side.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_side.clicked.connect(self._toggle_right_sidebar)
        lay.addWidget(self.btn_toggle_side)
        return card

    def _update_top_bar_compact(self) -> None:
        """窄窗口或展开左侧导航时按优先级折叠装饰性文案，避免顶栏控件互相遮挡。"""
        avail = self.top_bar.width()
        if avail <= 0:
            return
        lay = self.top_bar.layout()
        if lay is None:
            return
        margins = lay.contentsMargins()
        spacing = lay.spacing()
        collapsible = (self.ver_pill, self.safe_caption, self.brand_lbl)
        items: list[QWidget] = []
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if w is not None:
                items.append(w)

        def _req_width(hidden: set[QWidget]) -> int:
            vis = [w for w in items if w not in hidden]
            total = margins.left() + margins.right() + spacing * max(0, len(vis) - 1)
            for w in vis:
                total += max(w.minimumWidth(), w.sizeHint().width())
            return total

        hidden: set[QWidget] = set()
        for w in collapsible:
            if _req_width(hidden) <= avail:
                break
            hidden.add(w)

        for w in collapsible:
            want_vis = w not in hidden
            if w.isVisibleTo(self.top_bar) != want_vis:
                w.setVisible(want_vis)

    def _build_bottom_bar(self) -> PrismCard:
        bar = PrismCard(radius=10, enable_rim=False, parent=self)
        bar.setFixedHeight(32)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 0, 14, 0)
        self.status_lbl = QLabel(
            "插入达妙 USB2CAN 后点击右侧【刷新】选择串口并【连接设备】（无硬件可切内置仿真演示）", bar
        )
        self.stats_lbl = QLabel("TX 0  ·  RX 0", bar)
        lay.addWidget(self.status_lbl, 1)
        lay.addWidget(self.stats_lbl)
        return bar

    def _build_right_sidebar(self) -> QWidget:
        panel = QWidget(self)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        # 1. USB-CAN 设备连接卡
        conn_card = PrismCard(radius=14, enable_rim=True, parent=panel)
        cl = QVBoxLayout(conn_card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)

        head_c = QHBoxLayout()
        head_c.addWidget(StrongBodyLabel("USB-CAN 设备", conn_card))
        head_c.addStretch()
        self.theme_tag_lbl = CaptionLabel("Obsidian 深空", conn_card)
        head_c.addWidget(self.theme_tag_lbl)
        cl.addLayout(head_c)

        cl.addWidget(CaptionLabel("适配器类型", conn_card))
        self.adapter_combo = ComboBox(conn_card)
        self.adapter_combo.addItem("达妙 USB2CAN（串口 921600）", userData=AdapterKind.DAMIAO_USB2CAN)
        self.adapter_combo.addItem("通用 SLCAN / CANable（串口）", userData=AdapterKind.SLCAN)
        self.adapter_combo.addItem("GS_USB / CandleLight（免串口）", userData=AdapterKind.GS_USB)
        self.adapter_combo.addItem("内置仿真演示（免硬件）", userData=AdapterKind.SIMULATOR)
        self.adapter_combo.currentIndexChanged.connect(self._on_adapter_changed)
        cl.addWidget(self.adapter_combo)

        cl.addWidget(CaptionLabel("串口 / 通道", conn_card))
        port_row = QHBoxLayout()
        port_row.setSpacing(6)
        self.port_combo = ComboBox(conn_card)
        self.btn_refresh = TransparentToolButton(FluentIcon.SYNC, conn_card)
        self.btn_refresh.setToolTip("刷新串口列表")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self._refresh_serial_ports)
        port_row.addWidget(self.port_combo, 1)
        port_row.addWidget(self.btn_refresh)
        cl.addLayout(port_row)

        baud_row = QHBoxLayout()
        baud_row.setSpacing(8)
        baud_row.addWidget(CaptionLabel("CAN 波特率", conn_card))
        self.baud_combo = ComboBox(conn_card)
        for b in CAN_BAUDRATES:
            label = "1 Mbps (推荐)" if b == 1000000 else f"{b // 1000} kbps"
            self.baud_combo.addItem(label, userData=b)
        baud_row.addWidget(self.baud_combo, 1)
        cl.addLayout(baud_row)

        self.btn_connect = self._make_pill(
            "连接设备", icon=FluentIcon.PLAY, tone="primary", height=38, pill=True, parent=conn_card
        )
        self.btn_connect.clicked.connect(self._toggle_connect)
        cl.addWidget(self.btn_connect)
        lay.addWidget(conn_card)

        # 2. 在线电机卡片列表
        list_card = PrismCard(radius=14, enable_rim=True, parent=panel)
        ll = QVBoxLayout(list_card)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel("电机列表", list_card))
        head.addStretch()
        self.motor_count_lbl = CaptionLabel("0 台", list_card)
        head.addWidget(self.motor_count_lbl)
        ll.addLayout(head)

        act = QHBoxLayout()
        act.setSpacing(6)
        self.btn_scan = self._make_pill("一键扫描", icon=FluentIcon.SEARCH, tone="neutral", height=32, parent=list_card)
        self.btn_scan.setToolTip("安全探测总线在线电机（不触发转动）")
        self.btn_scan.clicked.connect(self._on_scan_bus)

        self.btn_add = self._make_pill("添加", icon=FluentIcon.ADD, tone="primary", height=32, parent=list_card)
        self.btn_add.clicked.connect(self._on_add_motor)
        act.addWidget(self.btn_scan, 1)
        act.addWidget(self.btn_add, 1)
        ll.addLayout(act)

        self.motor_scroll = SmoothScrollArea(list_card)
        self.motor_scroll.setWidgetResizable(True)
        self.motor_scroll.setStyleSheet("background: transparent; border: none;")
        self.motor_container = QWidget()
        self.motor_container.setStyleSheet("background: transparent;")
        self.motor_cards_layout = QVBoxLayout(self.motor_container)
        self.motor_cards_layout.setContentsMargins(0, 2, 2, 2)
        self.motor_cards_layout.setSpacing(8)
        self.empty_motor_lbl = CaptionLabel("暂无电机\n连接后点击【一键扫描】或【添加】", self.motor_container)
        self.empty_motor_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.motor_cards_layout.addWidget(self.empty_motor_lbl)
        self.motor_cards_layout.addStretch()
        self.motor_scroll.setWidget(self.motor_container)
        ll.addWidget(self.motor_scroll, 1)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        self.btn_remove = self._make_pill("移除选中", icon=FluentIcon.DELETE, tone="muted", height=30, parent=list_card)
        self.btn_remove.clicked.connect(self._on_remove_motor)
        self.btn_all_off = self._make_pill("全部失能", icon=FluentIcon.CANCEL, tone="muted", height=30, parent=list_card)
        self.btn_all_off.clicked.connect(self._on_emergency_stop)
        foot.addWidget(self.btn_remove, 1)
        foot.addWidget(self.btn_all_off, 1)
        ll.addLayout(foot)

        lay.addWidget(list_card, 1)
        self._on_adapter_changed()
        return panel

    # ------------------------------------------------------------------
    # Page 0: 单机调试页
    # ------------------------------------------------------------------

    def _build_debug_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.card_pos = TelemetryCard("当前位置", FluentIcon.SYNC, "#58C4F6", "°", page)
        self.card_vel = TelemetryCard("当前转速", FluentIcon.SPEED_HIGH, "#4CC39A", "RPM", page)
        self.card_tau = TelemetryCard("输出力矩 / 电流", FluentIcon.DEVELOPER_TOOLS, "#F2B84B", "N·m", page)
        self.card_temp = TelemetryCard("驱动 / 线圈温度", FluentIcon.BRIGHTNESS, "#9B72CB", "℃", page)
        self.card_state = TelemetryCard("状态与诊断", FluentIcon.INFO, "#669DF6", "", page)
        self._telemetry_cards = (self.card_pos, self.card_vel, self.card_tau, self.card_temp, self.card_state)
        for c in self._telemetry_cards:
            cards.addWidget(c, 1)
        lay.addLayout(cards)

        self.scope = MotorScopeWidget(page)
        self.scope.btn_clear.clicked.connect(lambda: self.manager.clear_history(self._selected_uid))
        lay.addWidget(self.scope, 1)

        # 快捷操作胶囊卡
        quick = PrismCard(radius=14, enable_rim=True, parent=page)
        ql = QHBoxLayout(quick)
        ql.setContentsMargins(14, 10, 14, 10)
        ql.setSpacing(8)

        self.btn_enable = self._make_pill("使能", icon=FluentIcon.PLAY, tone="success", height=36, parent=quick)
        self.btn_enable.clicked.connect(self._on_enable_selected)

        self.btn_disable = self._make_pill("失能", icon=FluentIcon.PAUSE, tone="muted", height=36, parent=quick)
        self.btn_disable.clicked.connect(self._on_disable_selected)

        self.btn_zero = self._make_pill("标定零点", icon=FluentIcon.UPDATE, tone="warning", height=36, parent=quick)
        self.btn_zero.clicked.connect(self._on_zero_selected)

        self.btn_clear_err = self._make_pill("清错", icon=FluentIcon.ERASE_TOOL, tone="neutral", height=36, parent=quick)
        self.btn_clear_err.clicked.connect(self._on_clear_err_selected)

        self.btn_go_home = self._make_pill("回 0°", icon=FluentIcon.HOME, tone="neutral", height=36, parent=quick)
        self.btn_go_home.clicked.connect(lambda: self._quick_move_to_deg(0.0))

        self.jog_step_spin = CompactDoubleSpinBox(quick)
        self.jog_step_spin.setRange(1.0, 90.0)
        self.jog_step_spin.setDecimals(1)
        self.jog_step_spin.setValue(15.0)
        self.jog_step_spin.setSuffix("°")
        self.jog_step_spin.setMinimumWidth(104)
        self.jog_step_spin.setFixedHeight(34)

        self.btn_jog_neg = self._make_pill("反转", icon=FluentIcon.LEFT_ARROW, tone="neutral", height=36, parent=quick)
        self.btn_jog_neg.clicked.connect(lambda: self._on_jog(-1.0))

        self.btn_jog_pos = self._make_pill("正转", icon=FluentIcon.RIGHT_ARROW, tone="neutral", height=36, parent=quick)
        self.btn_jog_pos.clicked.connect(lambda: self._on_jog(1.0))

        ql.addWidget(self.btn_enable)
        ql.addWidget(self.btn_disable)
        ql.addWidget(self.btn_zero)
        ql.addWidget(self.btn_clear_err)
        ql.addStretch()
        ql.addWidget(self.btn_go_home)
        ql.addWidget(CaptionLabel("点动", quick))
        ql.addWidget(self.jog_step_spin)
        ql.addWidget(self.btn_jog_neg)
        ql.addWidget(self.btn_jog_pos)
        lay.addWidget(quick)

        # 模式控制大卡片（带弹簧滑动药丸切换）
        ctrl = PrismCard(radius=14, enable_rim=True, parent=page)
        cl = QVBoxLayout(ctrl)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)

        seg_row = QHBoxLayout()
        self.mode_segment = PrismSegmentBar(height=34, parent=ctrl)
        self.mode_segment.addItem("pos", "位置控制")
        self.mode_segment.addItem("vel", "速度控制")
        self.mode_segment.addItem("torque", "力矩 / 电流")
        self.mode_segment.addItem("mit", "MIT / PVT 高级")
        self.mode_segment.setCurrentItem("pos", animate=False)
        self.mode_segment.currentItemChanged.connect(self._on_mode_segment_changed)
        seg_row.addWidget(self.mode_segment)
        seg_row.addStretch()
        cl.addLayout(seg_row)

        self.mode_stack = SmoothStackWidget(ctrl)
        self.mode_stack.addWidget(self._build_pos_tab())
        self.mode_stack.addWidget(self._build_vel_tab())
        self.mode_stack.addWidget(self._build_torque_tab())
        self.mode_stack.addWidget(self._build_mit_tab())
        cl.addWidget(self.mode_stack)

        sep = QFrame(ctrl)
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: rgba(218, 228, 255, 0.08);")
        cl.addWidget(sep)

        sbar = QHBoxLayout()
        sbar.setSpacing(10)
        self.stream_switch = SwitchButton(ctrl)
        self.stream_switch.setOnText("持续定时发送：开")
        self.stream_switch.setOffText("持续定时发送：关")
        self.stream_switch.setChecked(True)
        sbar.addWidget(self.stream_switch)

        sbar.addWidget(CaptionLabel("频率", ctrl))
        self.rate_spin = CompactSpinBox(ctrl)
        self.rate_spin.setRange(5, 200)
        self.rate_spin.setValue(50)
        self.rate_spin.setSuffix(" Hz")
        self.rate_spin.setMinimumWidth(108)
        self.rate_spin.setFixedHeight(34)
        self.rate_spin.valueChanged.connect(lambda v: self.manager.set_tx_rate_hz(float(v)))
        sbar.addWidget(self.rate_spin)

        sbar.addStretch()
        self.btn_stop_stream = self._make_pill("停止发送", icon=FluentIcon.PAUSE, tone="muted", height=36, parent=ctrl)
        self.btn_stop_stream.clicked.connect(self._stop_streaming_selected)

        self.btn_send_cmd = self._make_pill(
            "执行 / 更新目标", icon=FluentIcon.SEND, tone="primary", height=36, parent=ctrl
        )
        self.btn_send_cmd.clicked.connect(self._apply_current_tab_command)

        sbar.addWidget(self.btn_stop_stream)
        sbar.addWidget(self.btn_send_cmd)
        cl.addLayout(sbar)

        lay.addWidget(ctrl)
        return page

    def _build_pos_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 2)
        lay.setSpacing(10)

        r1 = QHBoxLayout()
        r1.setSpacing(10)
        self.pos_target_lbl = BodyLabel("目标角度 (°)", w)
        self.pos_spin = CompactDoubleSpinBox(w)
        self.pos_spin.setRange(-720.0, 720.0)
        self.pos_spin.setDecimals(2)
        self.pos_spin.setSingleStep(5.0)
        self.pos_spin.setMinimumWidth(118)
        self.pos_spin.setFixedHeight(34)

        self.pos_slider = Slider(Qt.Orientation.Horizontal, w)
        self.pos_slider.setRange(-1800, 1800)
        self.pos_slider.valueChanged.connect(self._on_pos_slider_changed)
        self.pos_spin.valueChanged.connect(self._on_pos_spin_changed)

        self.pos_vlim_lbl = BodyLabel("限速 (RPM)", w)
        self.pos_vlim_spin = CompactDoubleSpinBox(w)
        self.pos_vlim_spin.setRange(1.0, 300.0)
        self.pos_vlim_spin.setDecimals(1)
        self.pos_vlim_spin.setValue(30.0)
        self.pos_vlim_spin.setMinimumWidth(106)
        self.pos_vlim_spin.setFixedHeight(34)

        r1.addWidget(self.pos_target_lbl)
        r1.addWidget(self.pos_spin)
        r1.addWidget(self.pos_slider, 1)
        r1.addWidget(self.pos_vlim_lbl)
        r1.addWidget(self.pos_vlim_spin)
        lay.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setSpacing(6)
        r2.addWidget(CaptionLabel("快捷目标", w))
        for deg in (-180, -90, -45, 0, 45, 90, 180):
            b = self._make_pill(f"{deg:+d}°" if deg != 0 else "0°", tone="neutral", height=28, parent=w)
            b.clicked.connect(lambda _=False, d=deg: self._quick_move_to_deg(float(d)))
            r2.addWidget(b)
        r2.addStretch()
        lay.addLayout(r2)
        return w

    def _build_vel_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 2)
        lay.setSpacing(10)

        r1 = QHBoxLayout()
        r1.setSpacing(10)
        self.vel_target_lbl = BodyLabel("目标转速 (RPM)", w)
        self.vel_spin = CompactDoubleSpinBox(w)
        self.vel_spin.setRange(-300.0, 300.0)
        self.vel_spin.setDecimals(2)
        self.vel_spin.setSingleStep(5.0)
        self.vel_spin.setMinimumWidth(118)
        self.vel_spin.setFixedHeight(34)

        self.vel_slider = Slider(Qt.Orientation.Horizontal, w)
        self.vel_slider.setRange(-1000, 1000)
        self.vel_slider.valueChanged.connect(self._on_vel_slider_changed)
        self.vel_spin.valueChanged.connect(self._on_vel_spin_changed)

        r1.addWidget(self.vel_target_lbl)
        r1.addWidget(self.vel_spin)
        r1.addWidget(self.vel_slider, 1)
        lay.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setSpacing(6)
        r2.addWidget(CaptionLabel("快捷转速", w))
        for rpm in (-60, -30, -10, 0, 10, 30, 60):
            b = self._make_pill("停车 0" if rpm == 0 else f"{rpm:+d} RPM", tone="neutral", height=28, parent=w)
            b.clicked.connect(lambda _=False, r=rpm: self._quick_set_rpm(float(r)))
            r2.addWidget(b)
        r2.addStretch()
        lay.addLayout(r2)
        return w

    def _build_torque_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 2)
        lay.setSpacing(10)

        self.torque_warn_lbl = QLabel(
            "安全提示：力矩/电流模式下空载电机会持续加速，请保持顶部【安全出力】在较低比例。", w
        )
        self.torque_warn_lbl.setWordWrap(True)
        lay.addWidget(self.torque_warn_lbl)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(BodyLabel("目标力矩 / 电流 (N·m 或 A):", w))
        self.tau_spin = CompactDoubleSpinBox(w)
        self.tau_spin.setRange(-50.0, 50.0)
        self.tau_spin.setDecimals(2)
        self.tau_spin.setSingleStep(0.2)
        self.tau_spin.setMinimumWidth(120)
        self.tau_spin.setFixedHeight(34)

        btn_zero = self._make_pill("归零 0", tone="neutral", height=30, parent=w)
        btn_zero.clicked.connect(lambda: (self.tau_spin.setValue(0.0), self._apply_current_tab_command()))
        row.addWidget(self.tau_spin)
        row.addWidget(btn_zero)
        row.addStretch()
        lay.addLayout(row)
        return w

    def _build_mit_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 2)
        lay.setSpacing(8)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.mit_p = CompactDoubleSpinBox(w)
        self.mit_p.setRange(-100.0, 100.0)
        self.mit_p.setDecimals(3)
        self.mit_p.setSuffix(" rad")
        self.mit_p.setMinimumWidth(132)

        self.mit_v = CompactDoubleSpinBox(w)
        self.mit_v.setRange(-50.0, 50.0)
        self.mit_v.setDecimals(3)
        self.mit_v.setSuffix(" rad/s")
        self.mit_v.setMinimumWidth(142)

        self.mit_kp = CompactDoubleSpinBox(w)
        self.mit_kp.setRange(0.0, 5000.0)
        self.mit_kp.setValue(12.0)
        self.mit_kp.setMinimumWidth(108)

        self.mit_kd = CompactDoubleSpinBox(w)
        self.mit_kd.setRange(0.0, 100.0)
        self.mit_kd.setValue(1.0)
        self.mit_kd.setSingleStep(0.1)
        self.mit_kd.setMinimumWidth(104)

        self.mit_tff = CompactDoubleSpinBox(w)
        self.mit_tff.setRange(-120.0, 120.0)
        self.mit_tff.setDecimals(2)
        self.mit_tff.setSuffix(" N·m")
        self.mit_tff.setMinimumWidth(124)

        self.pvt_switch = SwitchButton(w)
        self.pvt_switch.setOnText("达妙 PVT 0x300")
        self.pvt_switch.setOffText("标准 MIT")

        grid.addWidget(CaptionLabel("位置 P", w), 0, 0)
        grid.addWidget(self.mit_p, 0, 1)
        grid.addWidget(CaptionLabel("速度 V", w), 0, 2)
        grid.addWidget(self.mit_v, 0, 3)
        grid.addWidget(CaptionLabel("刚度 Kp", w), 0, 4)
        grid.addWidget(self.mit_kp, 0, 5)
        grid.addWidget(CaptionLabel("阻尼 Kd", w), 1, 0)
        grid.addWidget(self.mit_kd, 1, 1)
        grid.addWidget(CaptionLabel("前馈 T_ff", w), 1, 2)
        grid.addWidget(self.mit_tff, 1, 3)
        grid.addWidget(self.pvt_switch, 1, 4, 1, 2)
        lay.addLayout(grid)

        prow = QHBoxLayout()
        prow.setSpacing(6)
        prow.addWidget(CaptionLabel("刚度预设", w))
        for label, kp, kd in (
            ("柔顺防撞 6/0.8", 6.0, 0.8),
            ("常规调试 20/1.5", 20.0, 1.5),
            ("高刚度 60/2.5", 60.0, 2.5),
            ("纯阻尼 0/1.5", 0.0, 1.5),
        ):
            b = self._make_pill(label, tone="neutral", height=28, parent=w)
            b.clicked.connect(lambda _=False, p=kp, d=kd: (self.mit_kp.setValue(p), self.mit_kd.setValue(d)))
            prow.addWidget(b)
        prow.addStretch()
        lay.addLayout(prow)
        return w

    # ------------------------------------------------------------------
    # Page 1: 多机总控台
    # ------------------------------------------------------------------

    def _build_fleet_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)

        card = PrismCard(radius=14, enable_rim=True, parent=page)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(10)

        top = QHBoxLayout()
        top.addWidget(SubtitleLabel("多电机总控台", card))
        top.addStretch()

        b_en = self._make_pill("全部使能", icon=FluentIcon.PLAY, tone="success", height=34, parent=card)
        b_en.clicked.connect(self._on_enable_all)
        b_dis = self._make_pill("全部失能", icon=FluentIcon.PAUSE, tone="muted", height=34, parent=card)
        b_dis.clicked.connect(self._on_emergency_stop)
        b_zero = self._make_pill("批量软件归零", icon=FluentIcon.UPDATE, tone="neutral", height=34, parent=card)
        b_zero.clicked.connect(self._on_soft_zero_all)

        top.addWidget(b_en)
        top.addWidget(b_dis)
        top.addWidget(b_zero)
        cl.addLayout(top)

        self.fleet_table = TableWidget(card)
        self.fleet_table.setColumnCount(9)
        self.fleet_table.setHorizontalHeaderLabels(
            ["名称", "品牌/型号", "发送/反馈 ID", "在线", "运行状态", "当前位置", "当前转速", "力矩/电流", "温度 / 故障诊断"]
        )
        self.fleet_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.fleet_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.fleet_table.cellDoubleClicked.connect(self._on_fleet_double_clicked)
        cl.addWidget(self.fleet_table, 1)

        cl.addWidget(CaptionLabel("双击任意电机行即可切回【单机调试】页进行精细控制与实时波形观测。", card))
        lay.addWidget(card, 1)
        return page

    # ------------------------------------------------------------------
    # Page 2: 参数配置页
    # ------------------------------------------------------------------

    def _build_params_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)

        card = PrismCard(radius=14, enable_rim=True, parent=page)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(10)

        top = QHBoxLayout()
        self.param_title_lbl = SubtitleLabel("电机内部参数设置", card)
        top.addWidget(self.param_title_lbl)
        top.addStretch()

        b_read = self._make_pill("读取全部参数", icon=FluentIcon.SYNC, tone="primary", height=34, parent=card)
        b_read.clicked.connect(self._on_read_params)
        b_write = self._make_pill("写入修改项", icon=FluentIcon.SEND, tone="neutral", height=34, parent=card)
        b_write.clicked.connect(self._on_write_params)
        b_save = self._make_pill("存入 Flash", icon=FluentIcon.SAVE, tone="warning", height=34, parent=card)
        b_save.clicked.connect(self._on_save_params_flash)

        top.addWidget(b_read)
        top.addWidget(b_write)
        top.addWidget(b_save)
        cl.addLayout(top)

        self.param_warn_lbl = QLabel(
            "提示：支持达妙 0x7FF 与灵足私有协议参数读写。修改后需先失能再点击【存入 Flash】方可掉电保存；切勿随意改动波特率。",
            card,
        )
        self.param_warn_lbl.setWordWrap(True)
        cl.addWidget(self.param_warn_lbl)

        self.param_table = TableWidget(card)
        self.param_table.setColumnCount(6)
        self.param_table.setHorizontalHeaderLabels(["寄存器地址", "参数名", "中文说明", "当前值（双击可改）", "单位", "填写说明"])
        self.param_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.param_table.horizontalHeader().setStretchLastSection(True)
        self.param_table.setColumnWidth(0, 92)
        self.param_table.setColumnWidth(1, 112)
        self.param_table.setColumnWidth(2, 165)
        self.param_table.setColumnWidth(3, 140)
        self.param_table.setColumnWidth(4, 70)
        cl.addWidget(self.param_table, 1)

        lay.addWidget(card, 1)
        return page

    # ------------------------------------------------------------------
    # Page 3: CAN 分析仪页
    # ------------------------------------------------------------------

    def _build_can_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        log_card = PrismCard(radius=14, enable_rim=True, parent=page)
        ll = QVBoxLayout(log_card)
        ll.setContentsMargins(16, 14, 16, 14)
        ll.setSpacing(8)

        bar = QHBoxLayout()
        bar.addWidget(SubtitleLabel("CAN 实时报文分析仪", log_card))
        bar.addStretch()
        self.can_filter_edit = LineEdit(log_card)
        self.can_filter_edit.setPlaceholderText("按 ID 过滤，如 0x201")
        self.can_filter_edit.setFixedWidth(180)

        self.btn_can_pause = self._make_pill(
            "暂停滚动", icon=FluentIcon.PAUSE, tone="neutral", height=32, checkable=True, parent=log_card
        )
        self.btn_can_pause.toggled.connect(self._on_can_pause_toggled)

        btn_clear = self._make_pill("清空", icon=FluentIcon.BROOM, tone="muted", height=32, parent=log_card)
        btn_clear.clicked.connect(self.manager.clear_frame_log)

        bar.addWidget(self.can_filter_edit)
        bar.addWidget(self.btn_can_pause)
        bar.addWidget(btn_clear)
        ll.addLayout(bar)

        self.can_table = TableWidget(log_card)
        self.can_table.setColumnCount(6)
        self.can_table.setHorizontalHeaderLabels(["时间", "方向", "CAN ID", "类型", "数据 (HEX)", "自动解码说明"])
        self.can_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.can_table.horizontalHeader().setStretchLastSection(True)
        self.can_table.setColumnWidth(0, 96)
        self.can_table.setColumnWidth(1, 56)
        self.can_table.setColumnWidth(2, 106)
        self.can_table.setColumnWidth(3, 62)
        self.can_table.setColumnWidth(4, 224)
        self.can_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        ll.addWidget(self.can_table, 1)
        lay.addWidget(log_card, 1)

        tx_card = PrismCard(radius=14, enable_rim=True, parent=page)
        tl = QHBoxLayout(tx_card)
        tl.setContentsMargins(16, 10, 16, 10)
        tl.setSpacing(10)
        tl.addWidget(StrongBodyLabel("手动发帧", tx_card))
        tl.addWidget(CaptionLabel("ID", tx_card))
        self.tx_id_edit = LineEdit(tx_card)
        self.tx_id_edit.setText("0x01")
        self.tx_id_edit.setFixedWidth(100)
        self.tx_ext_switch = SwitchButton(tx_card)
        self.tx_ext_switch.setOnText("扩展帧")
        self.tx_ext_switch.setOffText("标准帧")
        self.tx_data_edit = LineEdit(tx_card)
        self.tx_data_edit.setText("FF FF FF FF FF FF FF FD")
        btn_send = self._make_pill("发送", icon=FluentIcon.SEND, tone="primary", height=34, parent=tx_card)
        btn_send.clicked.connect(self._on_send_raw_can)
        tl.addWidget(self.tx_id_edit)
        tl.addWidget(self.tx_ext_switch)
        tl.addWidget(CaptionLabel("数据", tx_card))
        tl.addWidget(self.tx_data_edit, 1)
        tl.addWidget(btn_send)
        lay.addWidget(tx_card)
        return page

    # ------------------------------------------------------------------
    # Page 4: 新手指南页
    # ------------------------------------------------------------------

    def _build_guide_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        card = PrismCard(radius=14, enable_rim=True, parent=page)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        self.guide_browser = QTextBrowser(card)
        self.guide_browser.setFrameShape(QFrame.Shape.NoFrame)
        cl.addWidget(self.guide_browser)
        lay.addWidget(card, 1)
        return page

    def _render_guide_html(self) -> None:
        p = palette()
        self.guide_browser.setStyleSheet(f"background: transparent; color: {p['text']}; border: none;")
        self.guide_browser.setHtml(
            f"""
            <style>
              body {{ font-family: {ui_font_css()}; color: {p['text']}; line-height: 1.75; }}
              h2 {{ color: {p['primary_glow']}; margin-top: 0; }}
              h3 {{ color: {p['text']}; margin-top: 16px; }}
              table {{ border-collapse: collapse; width: 100%; margin-top: 8px; }}
              th, td {{ border: 1px solid {p['border_hex']}; padding: 8px 10px; text-align: left; }}
              th {{ background: {p['well']}; color: {p['text_secondary']}; }}
              .tip {{ background: {p['warning_bg']}; border: 1px solid {p['warning_border']}; color: {p['warning']}; padding: 10px 14px; border-radius: 10px; }}
            </style>
            <h2>Just A Frame · RM Motor Studio 新手 1 分钟上手指南</h2>
            <div class="tip"><b>安全第一：</b>任何时候电机异常转动，立刻按键盘 <b>空格键 (Space)</b> 或点击右上角红色 <b>【急停 · 全部失能】</b>。</div>
            <h3>一、接线与连接（3 步）</h3>
            <ol>
              <li>确认电源正负极并给电机供电（常用 24V，切勿反接）。</li>
              <li>连接达妙 USB2CAN：<b>CAN_H 接 CAN_H，CAN_L 接 CAN_L</b>（总线两端建议接 120Ω 终端电阻）。</li>
              <li>右侧默认已选中 <b>达妙 USB2CAN</b> 与 <b>1 Mbps</b>，点刷新选好 COM 口 → <b>连接设备</b> → <b>一键扫描</b>。</li>
            </ol>
            <h3>二、安全标定零点</h3>
            <ol>
              <li>点击橙色 <b>标定零点</b> 按钮，软件将自动先失能电机。</li>
              <li>用手将机构摆到机械零位并保持静止。</li>
              <li>确认写入零点：达妙 / 灵足 / 小米 / 海泰支持掉电保存硬件零点；大疆 / 瓴控支持软件零点偏置。</li>
            </ol>
            <h3>三、常用电机默认 CAN ID 对照</h3>
            <table>
              <tr><th>品牌 / 型号</th><th>默认发送 ID</th><th>默认反馈 ID</th><th>核心功能</th></tr>
              <tr><td>达妙 DM-J4310 / J8009 / J6248P / H6215</td><td>0x01</td><td>0x11</td><td>MIT / 位置速度 / 速度 / PVT / 硬件标零 / CAN 改参</td></tr>
              <tr><td>大疆 M3508(C620) / M2006(C610)</td><td>#1 ~ #8（0x200 / 0x1FF）</td><td>0x201 ~ 0x208</td><td>内置上位机软闭环，可直接给定角度或转速</td></tr>
              <tr><td>大疆 GM6020</td><td>#1 ~ #7（0x1FE / 0x2FE）</td><td>0x205 ~ 0x20B</td><td>电流模式 / 电压模式</td></tr>
              <tr><td>灵足 RS00~RS06 / 小米 CyberGear</td><td>0x7F (127)</td><td>29 位扩展帧</td><td>MIT 运控 / 硬件标零 / 参数读写与保存</td></tr>
              <tr><td>瓴控 MF9025 / 本末 M1502D / 海泰 HT04</td><td>#1~#8 或 0x01</td><td>0x141+ / 0x97+ / 0x00</td><td>使能 / 失能 / 速度位置与力矩测试</td></tr>
            </table>
            """
        )

    # ------------------------------------------------------------------
    # 双主题（Obsidian 深空 / Crystal 白昼冷晶）与光效档位联动
    # ------------------------------------------------------------------

    def _toggle_theme(self) -> None:
        old_overlay = getattr(self, "_theme_overlay", None)
        if old_overlay is not None:
            try:
                old_overlay.hide()
                old_overlay.deleteLater()
            except RuntimeError:
                pass
            self._theme_overlay = None

        to_dark = not isDarkTheme()

        # 1. 先抓取当前旧画面并立即顶层锁定显示（确保底层换肤重绘瞬间 100% 不露底、0 闪烁）
        old_snap = self.grab()
        overlay = ThemeTransitionOverlay(self, old_snap, to_dark=to_dark, duration_s=0.56)
        overlay.finished.connect(self._on_theme_transition_done)
        self._theme_overlay = overlay

        # 2. 在旧画面严密遮盖下静默切换底层主题与样式、预热背景缓存
        if to_dark:
            setTheme(Theme.DARK)
            setThemeColor("#669DF6")
        else:
            setTheme(Theme.LIGHT)
            setThemeColor("#2563EB")
        self._apply_theme_styles()
        self.backdrop._ensure_caches()
        overlay.raise_()

        # 3. 下一事件循环确认底层新主题落稳后，再启动 120Hz 柔滑明暗慢变淡出
        QTimer.singleShot(12, overlay.start_fade)

    def _on_theme_transition_done(self) -> None:
        self._theme_overlay = None
        mode_name = "Obsidian 深空黑曜" if isDarkTheme() else "Soft Slate 柔雾冷灰"
        self._notify_info("主题已切换", f"当前外观：{mode_name}")

    def _on_fx_changed(self, key: str) -> None:
        full = key == "full"
        set_full_fx(full)
        self.backdrop.update()
        self.update()
        self._notify_info("光效档位", "已开启 120Hz 棱镜流光与 60fps 羽化字符波纹" if full else "已切换静默省电模式")

    def _apply_theme_styles(self) -> None:
        p = palette()
        dark = isDarkTheme()
        self.setStyleSheet(build_global_qss())
        self.backdrop.invalidate_cache()
        self.navigationInterface.update()

        self.theme_tag_lbl.setText("Obsidian 深空" if dark else "Soft Slate 冷灰")
        self.ver_pill.setStyleSheet(
            f"background: {p['pill_bg']}; color: {p['text_muted']}; border: 1px solid {p['border_hex']};"
            f"font-family: {mono_font_css()}; font-size: 11px; padding: 2px 8px; border-radius: 10px;"
        )
        self.brand_lbl.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {p['text']}; background: transparent;")
        self.conn_badge.setStyleSheet(f"color: {p['text_secondary']}; font-size: 12px; font-weight: 600; background: transparent;")
        self.safe_caption.setStyleSheet(f"color: {p['text_muted']}; font-size: 12px; background: transparent;")
        self.status_lbl.setStyleSheet(f"color: {p['text_muted']}; font-size: 11.5px; background: transparent;")
        self.stats_lbl.setStyleSheet(f"font-family: {mono_font_css()}; font-size: 11px; color: {p['text_muted']}; background: transparent;")

        warn_css = (
            f"background: {p['warning_bg']}; color: {p['warning']}; border: 1px solid {p['warning_border']};"
            "border-radius: 10px; padding: 8px 12px; font-size: 12px;"
        )
        self.torque_warn_lbl.setStyleSheet(warn_css)
        self.param_warn_lbl.setStyleSheet(warn_css)

        for btn in self._pill_buttons:
            btn.apply_theme()
        for c in self._telemetry_cards:
            c.apply_theme()
        self.scope.apply_theme()
        for mc in self._motor_cards.values():
            mc.apply_theme()
        self.unit_segment.update()
        self.fx_segment.update()
        self.mode_segment.update()
        self._render_guide_html()
        self._on_safety_changed(self.safety_slider.value())
        self._update_top_bar_compact()

    def _on_sidebar_clock(self, dt: float) -> None:
        if self._sidebar_sp.step(dt):
            w = max(0, int(round(self._sidebar_sp.value)))
            self.right_panel.setFixedWidth(w)
            self.right_panel.setVisible(w > 4)

    def _toggle_right_sidebar(self) -> None:
        self._sidebar_expanded = not self._sidebar_expanded
        if self._sidebar_expanded:
            self.right_panel.setVisible(True)
        self._sidebar_sp.set_target(312.0 if self._sidebar_expanded else 0.0)

    def _notify_success(self, title: str, content: str) -> None:
        InfoBar.success(title, content, duration=2300, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def _notify_info(self, title: str, content: str) -> None:
        InfoBar.info(title, content, duration=2100, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def _notify_warning(self, title: str, content: str) -> None:
        InfoBar.warning(title, content, duration=2800, position=InfoBarPosition.TOP_RIGHT, parent=self)

    def _notify_error(self, title: str, content: str) -> None:
        InfoBar.error(title, content, duration=3800, position=InfoBarPosition.TOP_RIGHT, parent=self)

    # ------------------------------------------------------------------
    # 交互与业务逻辑
    # ------------------------------------------------------------------

    def _bind_shortcuts(self) -> None:
        sc = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        sc.activated.connect(self._on_emergency_stop)

    def _on_page_changed(self, _index: int) -> None:
        if self.stackedWidget.currentWidget() is self.page_params:
            self._rebuild_param_table_if_needed()

    def _on_mode_segment_changed(self, key: str) -> None:
        idx_map = {"pos": 0, "vel": 1, "torque": 2, "mit": 3}
        self.mode_stack.setCurrentIndexSmooth(idx_map.get(key, 0))

    def _on_can_pause_toggled(self, checked: bool) -> None:
        self._can_log_paused = checked
        self.btn_can_pause.setText("继续滚动" if checked else "暂停滚动")
        self.btn_can_pause.set_tone("primary" if checked else "neutral", FluentIcon.PLAY if checked else FluentIcon.PAUSE)

    def _on_adapter_changed(self) -> None:
        kind: AdapterKind = self.adapter_combo.currentData()
        is_sim = kind == AdapterKind.SIMULATOR
        self.port_combo.setEnabled(not is_sim)
        self.baud_combo.setEnabled(not is_sim)
        self.btn_refresh.setEnabled(not is_sim)
        if kind == AdapterKind.GS_USB:
            self.port_combo.clear()
            self.port_combo.addItem("GS_USB 通道 0", userData="0")
        elif not is_sim:
            self._refresh_serial_ports()

    def _refresh_serial_ports(self) -> None:
        if self.adapter_combo.currentData() == AdapterKind.GS_USB:
            return
        self.port_combo.clear()
        ports = list_serial_ports()
        if not ports:
            self.port_combo.addItem("未检测到串口", userData="")
            return
        for p in ports:
            desc = p.description.replace(f"({p.device})", "").strip()
            if len(desc) > 16:
                desc = desc[:15] + "…"
            prefix = "★ " if p.likely_can else ""
            self.port_combo.addItem(f"{prefix}{p.device} · {desc}", userData=p.device)

    def _toggle_connect(self) -> None:
        if self.manager.connected:
            self.manager.disconnect()
            self.btn_connect.setText("连接设备")
            self.btn_connect.set_tone("primary", FluentIcon.PLAY)
            self.conn_badge.setText("未连接")
            self._update_top_bar_compact()
            self.conn_dot.set_status("#64748B", pulsing=False)
            self.status_lbl.setText("已断开连接，所有电机已安全失能。")
            self._notify_info("已断开连接", "全部电机已安全失能")
            return

        kind: AdapterKind = self.adapter_combo.currentData()
        port = str(self.port_combo.currentData() or "")
        baud = int(self.baud_combo.currentData() or 1000000)
        serial_baud = 921600 if kind == AdapterKind.DAMIAO_USB2CAN else 115200

        if kind in (AdapterKind.DAMIAO_USB2CAN, AdapterKind.SLCAN) and not port:
            self._notify_warning("未检测到串口", "请先插入达妙 USB2CAN 模块并点击刷新按钮")
            return

        try:
            self.manager.connect(kind=kind, port=port, can_baudrate=baud, serial_baudrate=serial_baud)
        except Exception as exc:
            self._notify_error("连接失败", f"无法打开 {port}：{exc}")
            return

        self.btn_connect.setText("断开连接")
        self.btn_connect.set_tone("muted", FluentIcon.CLOSE)
        label = "仿真演示" if kind == AdapterKind.SIMULATOR else f"{port} · {baud // 1000}k"
        self.conn_badge.setText(label)
        self._update_top_bar_compact()
        self.conn_dot.set_status("#4CC39A", pulsing=True, fast=False)
        self.status_lbl.setText(f"已连接 {label} — 按键盘空格键随时触发全局急停。")
        self._notify_success("连接成功", f"当前后端：{label}")
        self._sync_motor_cards()

    def _on_safety_changed(self, value: int) -> None:
        self.manager.set_safety_scale(value / 100.0)
        p = palette()
        if value <= 40:
            tag, bg, bd, fg = "保护", p["success_bg"], p["success_border"], p["success"]
        elif value <= 75:
            tag, bg, bd, fg = "常规", p["warning_bg"], p["warning_border"], p["warning"]
        else:
            tag, bg, bd, fg = "高出力", p["danger_bg"], p["danger_border"], p["danger"]
        self.safety_badge.setText(f"{value}% {tag}")
        self.safety_badge.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid {bd};"
            "font-weight: 700; font-size: 11.5px; padding: 3px 8px; border-radius: 12px;"
        )

    def _on_unit_changed(self, key: str) -> None:
        self._use_deg_rpm = key == "deg"
        self.scope.set_unit_mode(self._use_deg_rpm)
        if self._use_deg_rpm:
            self.pos_target_lbl.setText("目标角度 (°)")
            self.pos_vlim_lbl.setText("限速 (RPM)")
            self.vel_target_lbl.setText("目标转速 (RPM)")
        else:
            self.pos_target_lbl.setText("目标位置 (rad)")
            self.pos_vlim_lbl.setText("限速 (rad/s)")
            self.vel_target_lbl.setText("目标速度 (rad/s)")

    def _on_emergency_stop(self) -> None:
        self.manager.emergency_stop_all()
        self.status_lbl.setText("急停已触发：已停止全部定时下发并向所有电机发送失能指令。")
        self._notify_warning("急停已触发", "已停止所有下发并向全部电机发送失能指令")

    def _on_enable_all(self) -> None:
        if not self.manager.connected:
            self._notify_warning("未连接设备", "请先在右侧连接设备")
            return
        self.manager.enable_all()
        self._notify_success("全部使能", "已向列表中所有电机发送使能指令")

    def _on_scan_bus(self) -> None:
        if not self.manager.connected:
            self._notify_warning("未连接设备", "请先点击右侧【连接设备】后再扫描总线")
            return
        added = self.manager.scan_bus()
        self._sync_motor_cards()
        if added:
            self._notify_success("总线扫描完成", f"新发现 {len(added)} 台电机：{'、'.join(c.name for c in added)}")
        else:
            self._notify_info("总线扫描完成", "未发现新的未注册电机")

    def _on_add_motor(self) -> None:
        dlg = AddMotorDialog(len(self.manager.list_motors()), self)
        if dlg.exec():
            cfg = dlg.build_config()
            self.manager.add_motor(cfg)
            self._selected_uid = cfg.uid
            self._sync_motor_cards()
            if self.manager.connected and cfg.brand in (MotorBrand.DM, MotorBrand.ROBSTRIDE, MotorBrand.CYBERGEAR):
                self.manager.disable_motor(cfg.uid)
            self._notify_success("已添加电机", f"{cfg.name} (发送 0x{cfg.tx_id:X} / 反馈 0x{cfg.rx_id:X})")

    def _on_remove_motor(self) -> None:
        if not self._selected_uid:
            return
        rec = self.manager.get_motor(self._selected_uid)
        name = rec.config.name if rec else self._selected_uid
        self.manager.disable_motor(self._selected_uid)
        self.manager.remove_motor(self._selected_uid)
        self._selected_uid = None
        self._sync_motor_cards()
        self._notify_info("已移除电机", name)

    def _on_card_selected(self, uid: str) -> None:
        self._selected_uid = uid
        self._last_param_uid = None
        for k, card in self._motor_cards.items():
            card.set_selected(k == uid)
        if self.stackedWidget.currentWidget() is self.page_params:
            self._rebuild_param_table_if_needed()

    def _on_fleet_double_clicked(self, row: int, _col: int) -> None:
        recs = self.manager.list_motors()
        if 0 <= row < len(recs):
            self._on_card_selected(recs[row].config.uid)
            self.switchTo(self.page_debug)

    def _sync_motor_cards(self) -> None:
        recs = self.manager.list_motors()
        self.motor_count_lbl.setText(f"{len(recs)} 台")
        self.empty_motor_lbl.setVisible(len(recs) == 0)

        current_uids = {r.config.uid for r in recs}
        for old_uid in list(self._motor_cards.keys()):
            if old_uid not in current_uids:
                card = self._motor_cards.pop(old_uid)
                self.motor_cards_layout.removeWidget(card)
                card.deleteLater()

        if (self._selected_uid not in current_uids) and recs:
            self._selected_uid = recs[0].config.uid

        for rec in recs:
            uid = rec.config.uid
            card = self._motor_cards.get(uid)
            if card is None:
                card = MotorItemCard(uid, self.motor_container)
                card.selected_signal.connect(self._on_card_selected)
                self.motor_cards_layout.insertWidget(self.motor_cards_layout.count() - 1, card)
                self._motor_cards[uid] = card
            card.set_selected(uid == self._selected_uid)
            card.update_record(rec, self._use_deg_rpm)

    # ---------------- 单机控制 ----------------

    def _require_selected(self) -> MotorRecord | None:
        if not self.manager.connected:
            self._notify_warning("未连接设备", "请先点击右侧【连接设备】")
            return None
        rec = self.manager.get_motor(self._selected_uid or "")
        if rec is None:
            self._notify_warning("未选择电机", "请先扫描或添加至少一台电机")
            return None
        return rec

    def _on_enable_selected(self) -> None:
        rec = self._require_selected()
        if rec is None:
            return
        self.manager.enable_motor(rec.config.uid)
        self._notify_success("已使能", f"{rec.config.name} 进入使能运行态")

    def _on_disable_selected(self) -> None:
        rec = self._require_selected()
        if rec is None:
            return
        self.manager.disable_motor(rec.config.uid)
        self._notify_info("已失能", f"{rec.config.name} 已进入放松状态")

    def _on_clear_err_selected(self) -> None:
        rec = self._require_selected()
        if rec is None:
            return
        self.manager.clear_error(rec.config.uid)
        self._notify_info("清除故障", f"已向 {rec.config.name} 发送清错指令")

    def _on_zero_selected(self) -> None:
        rec = self._require_selected()
        if rec is None:
            return
        supports_hw = rec.config.brand in (MotorBrand.DM, MotorBrand.ROBSTRIDE, MotorBrand.CYBERGEAR, MotorBrand.HT04)
        dlg = ZeroCalibrationDialog(rec.config.name, supports_hw, rec.state.pos_rad * RAD_TO_DEG, self)
        if dlg.exec():
            ok, msg = self.manager.zero_motor(rec.config.uid, hardware_zero=dlg.use_hardware_zero)
            if ok:
                self._notify_success("标零完成", f"{rec.config.name}：{msg}")
            else:
                self._notify_error("标零失败", msg)

    def _on_soft_zero_all(self) -> None:
        for rec in self.manager.list_motors():
            self.manager.zero_motor(rec.config.uid, hardware_zero=False)
        self._notify_success("批量软件归零", "列表中全部电机位置已软件归零")

    def _quick_move_to_deg(self, deg: float) -> None:
        self.mode_segment.setCurrentItem("pos")
        self.mode_stack.setCurrentIndexSmooth(0)
        self.pos_spin.setValue(deg if self._use_deg_rpm else deg * DEG_TO_RAD)
        self._apply_current_tab_command()

    def _quick_set_rpm(self, rpm: float) -> None:
        self.mode_segment.setCurrentItem("vel")
        self.mode_stack.setCurrentIndexSmooth(1)
        self.vel_spin.setValue(rpm if self._use_deg_rpm else rpm * RPM_TO_RAD_S)
        self._apply_current_tab_command()

    def _on_jog(self, direction: float) -> None:
        rec = self._require_selected()
        if rec is None:
            return
        step_deg = self.jog_step_spin.value() * direction
        target_rad = rec.state.pos_rad + step_deg * DEG_TO_RAD
        self.mode_segment.setCurrentItem("pos")
        self.mode_stack.setCurrentIndexSmooth(0)
        self.pos_spin.setValue(target_rad * RAD_TO_DEG if self._use_deg_rpm else target_rad)
        self._apply_current_tab_command(silent=True)

    def _on_pos_slider_changed(self, raw: int) -> None:
        if self._syncing_slider:
            return
        self._syncing_slider = True
        deg = raw / 10.0
        self.pos_spin.setValue(deg if self._use_deg_rpm else deg * DEG_TO_RAD)
        self._syncing_slider = False
        if self.stream_switch.isChecked() and self.manager.connected and self._selected_uid:
            self._apply_current_tab_command(silent=True)

    def _on_pos_spin_changed(self, val: float) -> None:
        if self._syncing_slider:
            return
        self._syncing_slider = True
        deg = val if self._use_deg_rpm else val * RAD_TO_DEG
        self.pos_slider.setValue(int(max(-1800, min(1800, round(deg * 10.0)))))
        self._syncing_slider = False

    def _on_vel_slider_changed(self, raw: int) -> None:
        if self._syncing_slider:
            return
        self._syncing_slider = True
        rpm = raw / 10.0
        self.vel_spin.setValue(rpm if self._use_deg_rpm else rpm * RPM_TO_RAD_S)
        self._syncing_slider = False
        if self.stream_switch.isChecked() and self.manager.connected and self._selected_uid:
            self._apply_current_tab_command(silent=True)

    def _on_vel_spin_changed(self, val: float) -> None:
        if self._syncing_slider:
            return
        self._syncing_slider = True
        rpm = val if self._use_deg_rpm else val * RAD_S_TO_RPM
        self.vel_slider.setValue(int(max(-1000, min(1000, round(rpm * 10.0)))))
        self._syncing_slider = False

    def _apply_current_tab_command(self, silent: bool = False) -> None:
        rec = self.manager.get_motor(self._selected_uid or "") if silent else self._require_selected()
        if rec is None or not self.manager.connected:
            return
        idx = self.mode_stack.currentIndex()
        cmd = ControlCommand()
        if idx == 0:
            cmd.mode = ControlMode.POSITION
            cmd.target_pos_rad = self.pos_spin.value() * DEG_TO_RAD if self._use_deg_rpm else self.pos_spin.value()
            cmd.vel_limit_rad_s = (
                self.pos_vlim_spin.value() * RPM_TO_RAD_S if self._use_deg_rpm else self.pos_vlim_spin.value()
            )
            cmd.kp = 20.0
            cmd.kd = 1.5
        elif idx == 1:
            cmd.mode = ControlMode.VELOCITY
            cmd.target_vel_rad_s = (
                self.vel_spin.value() * RPM_TO_RAD_S if self._use_deg_rpm else self.vel_spin.value()
            )
            cmd.kd = 1.8
        elif idx == 2:
            cmd.mode = ControlMode.TORQUE
            cmd.target_torque_nm = self.tau_spin.value()
        else:
            cmd.mode = ControlMode.PVT if self.pvt_switch.isChecked() else ControlMode.MIT
            cmd.target_pos_rad = self.mit_p.value()
            cmd.target_vel_rad_s = self.mit_v.value()
            cmd.kp = self.mit_kp.value()
            cmd.kd = self.mit_kd.value()
            cmd.target_torque_nm = self.mit_tff.value()
            cmd.vel_limit_rad_s = max(0.5, abs(self.mit_v.value()) or 3.0)

        self.manager.set_command(rec.config.uid, cmd, streaming=self.stream_switch.isChecked(), send_once=True)
        self.status_lbl.setText(f"已向 {rec.config.name} 下发 {cmd.mode.value} 目标。")

    def _stop_streaming_selected(self) -> None:
        rec = self.manager.get_motor(self._selected_uid or "")
        if rec is None:
            return
        rec.streaming = False
        self._notify_info("已停止定时发送", rec.config.name)

    # ---------------- 参数读写 ----------------

    def _current_param_specs(self, rec: MotorRecord) -> tuple[ParamSpec, ...]:
        if rec.config.brand == MotorBrand.DM:
            return DM_PARAM_SPECS
        if rec.config.brand == MotorBrand.ROBSTRIDE and rec.config.proto_variant == "private":
            return ROBSTRIDE_PARAM_SPECS
        return ()

    def _rebuild_param_table_if_needed(self) -> None:
        rec = self.manager.get_motor(self._selected_uid or "")
        if rec is None:
            self.param_table.setRowCount(0)
            self.param_title_lbl.setText("电机内部参数设置（请先选择达妙或灵足电机）")
            return
        if self._last_param_uid == rec.config.uid:
            return
        self._last_param_uid = rec.config.uid
        specs = self._current_param_specs(rec)
        self.param_title_lbl.setText(f"参数配置 · {rec.config.name} ({rec.config.brand.value})")
        self.param_table.setRowCount(len(specs))
        for row, spec in enumerate(specs):
            items = [
                QTableWidgetItem(f"0x{spec.address:04X}" if spec.address > 0xFF else f"0x{spec.address:02X}"),
                QTableWidgetItem(spec.code),
                QTableWidgetItem(spec.label),
                QTableWidgetItem("--"),
                QTableWidgetItem(spec.unit),
                QTableWidgetItem(spec.hint),
            ]
            for col, it in enumerate(items):
                if col != 3 or not spec.writable:
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.param_table.setItem(row, col, it)

    def _on_read_params(self) -> None:
        rec = self._require_selected()
        if rec is None:
            return
        self._rebuild_param_table_if_needed()
        if not self.manager.read_all_params(rec.config.uid):
            self._notify_warning("不支持", "当前电机型号不支持 CAN 寄存器读写")
            return
        self._notify_info("正在读取参数", f"已向 {rec.config.name} 发送寄存器查询")

    def _on_write_params(self) -> None:
        rec = self._require_selected()
        if rec is None:
            return
        specs = self._current_param_specs(rec)
        written = 0
        for row, spec in enumerate(specs):
            if not spec.writable:
                continue
            item = self.param_table.item(row, 3)
            if item is None:
                continue
            text = item.text().strip()
            if not text or text == "--":
                continue
            try:
                val: float | int = float(text) if spec.value_type == "float" else int(text, 0)
            except ValueError:
                self._notify_error("数值格式错误", f"{spec.label} 的值 `{text}` 无效")
                return
            old = rec.params.get(spec.address)
            if old is None or abs(float(old) - float(val)) > 1e-5:
                self.manager.write_param(rec.config.uid, spec.address, val, spec.value_type)
                written += 1
                time.sleep(0.01)
        self._notify_success("参数已写入", f"共更新 {written} 项（掉电保存请点击【存入 Flash】）")

    def _on_save_params_flash(self) -> None:
        rec = self._require_selected()
        if rec is None:
            return
        box = MessageBox(
            "确认存入 Flash",
            f"将先自动失能【{rec.config.name}】，再把全部参数永久写入电机内部 Flash，是否继续？",
            self,
        )
        box.yesButton.setText("确认写入")
        box.cancelButton.setText("取消")
        if not box.exec():
            return
        ok, msg = self.manager.save_params_to_flash(rec.config.uid)
        if ok:
            self._notify_success("Flash 写入已发送", msg)
        else:
            self._notify_error("保存失败", msg)

    def _on_send_raw_can(self) -> None:
        if not self.manager.connected:
            self._notify_warning("未连接设备", "请先连接 USB-CAN 适配器")
            return
        try:
            can_id = int(self.tx_id_edit.text().strip(), 0)
            raw = bytes.fromhex(self.tx_data_edit.text().strip())
        except ValueError:
            self._notify_error("报文格式错误", "请检查 CAN ID 与 HEX 数据格式")
            return
        if len(raw) > 8:
            self._notify_warning("数据过长", "经典 CAN 数据帧最多 8 字节")
            return
        self.manager.send_raw(CANFrame(can_id=can_id, data=raw, is_ext=self.tx_ext_switch.isChecked(), direction="TX"))

    # ------------------------------------------------------------------
    # 高刷定时刷新：示波器 60Hz 丝滑推进，表格/读数/帧率计数按节流分频零卡顿
    # ------------------------------------------------------------------

    def _refresh_ui(self) -> None:
        self._ui_tick += 1
        rec = self.manager.get_motor(self._selected_uid or "")

        # 示波器与左上角 Just A Frame 转子微标每拍 60Hz 实时推进
        if rec is not None:
            self.logo.set_motor_motion(rec.state.pos_rad * RAD_TO_DEG, rec.state.enabled)
            if self.stackedWidget.currentWidget() is self.page_debug:
                self.scope.update_data(
                    list(rec.history_t),
                    list(rec.history_pos),
                    list(rec.history_vel),
                    list(rec.history_torque),
                )
        else:
            self.logo.set_motor_motion(None, False)

        # 读数卡片与列表 30Hz 更新（视觉清晰稳定，数字不闪烁）
        if self._ui_tick % 2 != 0:
            return

        tx, rx = self.manager.stats()
        fps = int(round(ANIM_CLOCK.measured_fps))
        self.stats_lbl.setText(f"{fps} FPS · {ANIM_CLOCK.screen_hz:.0f}Hz  |  TX {tx} · RX {rx}")

        recs = self.manager.list_motors()
        if len(recs) != len(self._motor_cards):
            self._sync_motor_cards()
        else:
            for mrec in recs:
                card = self._motor_cards.get(mrec.config.uid)
                if card is not None:
                    card.update_record(mrec, self._use_deg_rpm)

        if rec is not None:
            st = rec.state
            if self._use_deg_rpm:
                self.card_pos.set_value(f"{st.pos_rad * RAD_TO_DEG:+.2f}", "°", f"{st.pos_rad:+.3f} rad")
                self.card_vel.set_value(f"{st.vel_rad_s * RAD_S_TO_RPM:+.1f}", "RPM", f"{st.vel_rad_s:+.2f} rad/s")
            else:
                self.card_pos.set_value(f"{st.pos_rad:+.3f}", "rad", f"{st.pos_rad * RAD_TO_DEG:+.1f}°")
                self.card_vel.set_value(f"{st.vel_rad_s:+.2f}", "rad/s", f"{st.vel_rad_s * RAD_S_TO_RPM:+.1f} RPM")

            tau_sub = (
                f"电流 {st.current_a:+.2f} A"
                if rec.config.brand in (MotorBrand.DJI, MotorBrand.LK, MotorBrand.BM)
                else f"已收 {st.rx_count} 帧"
            )
            self.card_tau.set_value(f"{st.torque_nm:+.2f}", "N·m", tau_sub)
            self.card_temp.set_value(
                f"{st.mos_temp_c:.0f} / {st.rotor_temp_c:.0f}",
                "℃",
                f"母线 {st.vbus_v:.1f} V" if st.vbus_v > 0 else "MOS / 线圈",
                accent="#E5534B" if max(st.mos_temp_c, st.rotor_temp_c) >= 70 else None,
            )
            st_accent = "#E5534B" if st.has_fault else ("#4CC39A" if st.enabled else None)
            self.card_state.set_value(st.state_text, "在线" if st.online else "离线", st.fault_text, accent=st_accent)

            if self.stackedWidget.currentWidget() is self.page_params:
                self._rebuild_param_table_if_needed()
                for row, spec in enumerate(self._current_param_specs(rec)):
                    if spec.address in rec.params:
                        cell = self.param_table.item(row, 3)
                        if cell is not None and self.param_table.state() != QTableWidget.State.EditingState:
                            v = rec.params[spec.address]
                            cell.setText(f"{v:.4g}" if isinstance(v, float) else str(v))

        # 表格页 15Hz 更新，节省大量 TableWidget 重排开销
        if self._ui_tick % 4 != 0:
            return

        if self.stackedWidget.currentWidget() is self.page_fleet:
            self.fleet_table.setRowCount(len(recs))
            for r, m in enumerate(recs):
                st = m.state
                pos_txt = f"{st.pos_rad * RAD_TO_DEG:+.1f}°" if self._use_deg_rpm else f"{st.pos_rad:+.2f} rad"
                vel_txt = f"{st.vel_rad_s * RAD_S_TO_RPM:+.1f} RPM" if self._use_deg_rpm else f"{st.vel_rad_s:+.2f} rad/s"
                vals = [
                    m.config.name,
                    f"{m.config.brand.value} / {m.config.model}",
                    f"0x{m.config.tx_id:X} / 0x{m.config.rx_id:X}",
                    "在线" if st.online else "离线",
                    st.state_text,
                    pos_txt,
                    vel_txt,
                    f"{st.torque_nm:+.2f} N·m",
                    f"{st.mos_temp_c:.0f}℃ · {st.fault_text}",
                ]
                for c, txt in enumerate(vals):
                    it = QTableWidgetItem(txt)
                    if c == 3:
                        it.setForeground(QColor("#4CC39A" if st.online else "#64748B"))
                    if c == 8 and st.has_fault:
                        it.setForeground(QColor("#E5534B"))
                    self.fleet_table.setItem(r, c, it)

        if self.stackedWidget.currentWidget() is self.page_can and not self._can_log_paused:
            flt = self.can_filter_edit.text().strip().lower().removeprefix("0x")
            frames = self.manager.recent_frames(120)
            if flt:
                frames = [f for f in frames if flt in f"{f.can_id:x}"]
            frames = frames[-80:]
            self.can_table.setRowCount(len(frames))
            for r, f in enumerate(reversed(frames)):
                t_str = time.strftime("%H:%M:%S", time.localtime(f.timestamp)) + f".{int((f.timestamp % 1) * 1000):03d}"
                id_str = f"0x{f.can_id:08X}" if f.is_ext else f"0x{f.can_id:03X}"
                vals = [
                    t_str,
                    f.direction,
                    id_str,
                    "扩展" if f.is_ext else "标准",
                    " ".join(f"{b:02X}" for b in f.data),
                    f.note,
                ]
                for c, txt in enumerate(vals):
                    it = QTableWidgetItem(txt)
                    if c == 1:
                        it.setForeground(QColor("#58C4F6" if f.direction == "TX" else "#4CC39A"))
                    self.can_table.setItem(r, c, it)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # type: ignore[override]
        if watched is getattr(self, "top_bar", None) and event.type() == QEvent.Type.Resize:
            self._update_top_bar_compact()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if hasattr(self, "backdrop"):
            self.backdrop.setGeometry(self.rect())
            self.backdrop.lower()
        if hasattr(self, "top_bar"):
            self._update_top_bar_compact()

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if hasattr(self, "backdrop"):
            self.backdrop.clear_pointer()
        super().leaveEvent(event)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None and hasattr(self, "_ptr_filter"):
            app.removeEventFilter(self._ptr_filter)
        self._ui_timer.stop()
        self.manager.disconnect()
        super().closeEvent(event)
