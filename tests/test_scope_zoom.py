"""实时波形示波器时间轴与纵轴滚轮缩放测试。"""

from __future__ import annotations

import os
import sys

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from ui.widgets import (
    MotorScopeWidget,
    SCOPE_MAX_X_SPAN,
    SCOPE_MIN_X_SPAN,
    SCOPE_MIN_Y_SPAN,
)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    return app


def _make_scope(app: QApplication) -> MotorScopeWidget:
    scope = MotorScopeWidget()
    scope.resize(840, 320)
    scope.show()
    app.processEvents()
    return scope


def _send_wheel(
    app: QApplication,
    scope: MotorScopeWidget,
    scene_pos: QPointF,
    delta_y: int = 120,
    delta_x: int = 0,
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> None:
    vp_pt = scope.plot.mapFromScene(scene_pos)
    global_pt = scope.plot.viewport().mapToGlobal(vp_pt)
    ev = QWheelEvent(
        QPointF(vp_pt),
        QPointF(global_pt),
        QPoint(0, 0),
        QPoint(delta_x, delta_y),
        Qt.MouseButton.NoButton,
        modifiers,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(scope.plot.viewport(), ev)
    app.processEvents()


def _send_double_click(app: QApplication, scope: MotorScopeWidget, scene_pos: QPointF) -> None:
    vp_pt = scope.plot.mapFromScene(scene_pos)
    global_pt = scope.plot.viewport().mapToGlobal(vp_pt)
    ev = QMouseEvent(
        QEvent.Type.MouseButtonDblClick,
        QPointF(vp_pt),
        QPointF(global_pt),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(scope.plot.viewport(), ev)
    app.processEvents()


def test_bottom_axis_wheel_zooms_only_time_axis(qt_app: QApplication) -> None:
    """时间轴区域滚轮只缩放 X 轴，不改变 Y 轴范围与自动缩放状态。"""
    scope = _make_scope(qt_app)
    vb = scope.plot.getViewBox()
    vb_rect = vb.sceneBoundingRect()
    x0, y0 = vb.viewRange()

    bottom_pt = QPointF(vb_rect.left() + vb_rect.width() * 0.75, vb_rect.bottom() + 14.0)
    snapped_pt = scope.plot.mapToScene(scope.plot.mapFromScene(bottom_pt))
    anchor_before = vb.mapSceneToView(snapped_pt).x()

    _send_wheel(qt_app, scope, bottom_pt, delta_y=120)
    x1, y1 = vb.viewRange()
    anchor_after = vb.mapSceneToView(snapped_pt).x()

    assert (x1[1] - x1[0]) < (x0[1] - x0[0])
    assert y1 == pytest.approx(y0)
    assert vb.autoRangeEnabled()[1] is True
    assert anchor_after == pytest.approx(anchor_before, abs=1e-6)

    _send_wheel(qt_app, scope, bottom_pt, delta_y=-240)
    x2, y2 = vb.viewRange()
    assert (x2[1] - x2[0]) > (x0[1] - x0[0])
    assert y2 == pytest.approx(y0)
    scope.close()


def test_left_axis_wheel_zooms_only_y_axis(qt_app: QApplication) -> None:
    """纵轴区域滚轮只缩放 Y 轴，不改变 X 轴范围与自动缩放状态。"""
    scope = _make_scope(qt_app)
    vb = scope.plot.getViewBox()
    vb_rect = vb.sceneBoundingRect()
    x0, y0 = vb.viewRange()

    left_pt = QPointF(vb_rect.left() - 20.0, vb_rect.top() + vb_rect.height() * 0.3)
    snapped_pt = scope.plot.mapToScene(scope.plot.mapFromScene(left_pt))
    anchor_before = vb.mapSceneToView(snapped_pt).y()

    _send_wheel(qt_app, scope, left_pt, delta_y=120)
    x1, y1 = vb.viewRange()
    anchor_after = vb.mapSceneToView(snapped_pt).y()

    assert (y1[1] - y1[0]) < (y0[1] - y0[0])
    assert x1 == pytest.approx(x0)
    assert vb.autoRangeEnabled()[0] is True
    assert anchor_after == pytest.approx(anchor_before, abs=1e-6)
    scope.close()


def test_plot_area_and_modifier_wheel_zoom(qt_app: QApplication) -> None:
    """画布内默认双轴缩放，Ctrl 仅缩时间轴，Shift 仅缩纵轴（含水平滚轮增量）。"""
    scope = _make_scope(qt_app)
    vb = scope.plot.getViewBox()
    center = vb.sceneBoundingRect().center()

    x0, y0 = vb.viewRange()
    _send_wheel(qt_app, scope, center, delta_y=120)
    x1, y1 = vb.viewRange()
    assert (x1[1] - x1[0]) < (x0[1] - x0[0])
    assert (y1[1] - y1[0]) < (y0[1] - y0[0])

    _send_wheel(qt_app, scope, center, delta_y=120, modifiers=Qt.KeyboardModifier.ControlModifier)
    x2, y2 = vb.viewRange()
    assert (x2[1] - x2[0]) < (x1[1] - x1[0])
    assert y2 == pytest.approx(y1)

    _send_wheel(
        qt_app,
        scope,
        center,
        delta_y=0,
        delta_x=120,
        modifiers=Qt.KeyboardModifier.ShiftModifier,
    )
    x3, y3 = vb.viewRange()
    assert x3 == pytest.approx(x2)
    assert (y3[1] - y3[0]) < (y2[1] - y2[0])
    scope.close()


def test_live_time_zoom_follows_latest_data_and_resets(qt_app: QApplication) -> None:
    """实时波形缩放时间轴后保持所选时间窗跟随最新数据，双击或点击自动缩放可复位。"""
    scope = _make_scope(qt_app)
    ts = [i * 0.1 for i in range(51)]
    zeros = [0.0] * len(ts)
    scope.update_data(ts, [float(i) for i in range(len(ts))], zeros, zeros)
    qt_app.processEvents()

    vb = scope.plot.getViewBox()
    vb_rect = vb.sceneBoundingRect()
    bottom_pt = QPointF(vb_rect.center().x(), vb_rect.bottom() + 14.0)
    x_before = vb.viewRange()[0]

    _send_wheel(qt_app, scope, bottom_pt, delta_y=240)
    x_zoomed = vb.viewRange()[0]
    zoomed_span = x_zoomed[1] - x_zoomed[0]
    assert zoomed_span < (x_before[1] - x_before[0])

    # 新数据推进到 12.0s 时，窗口保持缩放后的跨度并紧跟最新时间戳
    ts_next = [5.0 + i * 0.1 for i in range(71)]
    zeros_next = [0.0] * len(ts_next)
    scope.update_data(ts_next, [1.0] * len(ts_next), zeros_next, zeros_next)
    qt_app.processEvents()
    x_live = vb.viewRange()[0]
    assert (x_live[1] - x_live[0]) == pytest.approx(zoomed_span, rel=1e-3)
    assert x_live[0] < ts_next[-1] <= x_live[1]

    # 双击纵轴仅复位纵轴，双击时间轴复位时间轴
    left_pt = QPointF(vb_rect.left() - 20.0, vb_rect.center().y())
    _send_wheel(qt_app, scope, left_pt, delta_y=120)
    assert vb.autoRangeEnabled() == [False, False]

    _send_double_click(qt_app, scope, left_pt)
    assert vb.autoRangeEnabled() == [False, True]

    _send_double_click(qt_app, scope, bottom_pt)
    assert vb.autoRangeEnabled() == [True, True]
    scope.close()


def test_wheel_zoom_span_clamped(qt_app: QApplication) -> None:
    """连续极端滚轮缩放不会突破上下限或反转坐标轴。"""
    scope = _make_scope(qt_app)
    vb = scope.plot.getViewBox()
    center = vb.sceneBoundingRect().center()

    for _ in range(80):
        _send_wheel(qt_app, scope, center, delta_y=600)
    x_in, y_in = vb.viewRange()
    assert (x_in[1] - x_in[0]) >= SCOPE_MIN_X_SPAN * 0.99
    assert (y_in[1] - y_in[0]) >= SCOPE_MIN_Y_SPAN * 0.99

    for _ in range(120):
        _send_wheel(qt_app, scope, center, delta_y=-600)
    x_out, _ = vb.viewRange()
    assert (x_out[1] - x_out[0]) <= SCOPE_MAX_X_SPAN * 1.01
    scope.close()
