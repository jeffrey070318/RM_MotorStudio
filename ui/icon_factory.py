"""Just A Frame 原创矢量图标引擎：黑曜取景框 + 棱镜无刷电机转子（支持静态导出与实时旋转绘制）。"""

from __future__ import annotations

import math
from pathlib import Path
import struct
import sys

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
ICON_ICO_PATH = ASSETS_DIR / "just_a_frame.ico"
ICON_PNG_PATH = ASSETS_DIR / "just_a_frame.png"


def paint_just_a_frame_icon(
    painter: QPainter,
    rect: QRectF,
    rotor_deg: float = 24.0,
    prism_deg: float = 0.0,
    active_glow: float = 1.0,
) -> None:
    """绘制 Just A Frame 标志：黑曜石圆角底座 + 四角帧取景框 + 棱镜光环无刷转子。"""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    s = min(rect.width(), rect.height())
    cx = rect.center().x()
    cy = rect.center().y()
    box = QRectF(cx - s * 0.48, cy - s * 0.48, s * 0.96, s * 0.96)
    r = s * 0.22

    # 1. 黑曜深空玻璃底座（上冷下深 + 四色棱镜微描边）
    base_path = QPainterPath()
    base_path.addRoundedRect(box, r, r)
    bg = QLinearGradient(box.topLeft(), box.bottomRight())
    bg.setColorAt(0.0, QColor("#181E2E"))
    bg.setColorAt(0.55, QColor("#0E121C"))
    bg.setColorAt(1.0, QColor("#090B12"))
    painter.fillPath(base_path, bg)

    # 内部中心微光晕
    core_halo = QRadialGradient(QPointF(cx, cy), s * 0.44)
    core_halo.setColorAt(0.0, QColor(88, 196, 246, int(72 * active_glow)))
    core_halo.setColorAt(0.55, QColor(155, 114, 203, int(34 * active_glow)))
    core_halo.setColorAt(1.0, QColor(10, 12, 20, 0))
    painter.save()
    painter.setClipPath(base_path)
    painter.fillRect(box, core_halo)
    painter.restore()

    # 外框四色棱镜光谱细边
    rim = QConicalGradient(QPointF(cx, cy), prism_deg + 40.0)
    rim.setColorAt(0.00, QColor("#58C4F6"))
    rim.setColorAt(0.28, QColor("#4F8BFF"))
    rim.setColorAt(0.54, QColor("#9B72CB"))
    rim.setColorAt(0.76, QColor("#EA5858"))
    rim.setColorAt(0.90, QColor("#F5B952"))
    rim.setColorAt(1.00, QColor("#58C4F6"))
    painter.setPen(QPen(rim, max(1.1, s * 0.032)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(base_path)

    # 2. 四角“Just A Frame”极简取景框/CAN 帧角标（冰白亮角）
    m = s * 0.145
    arm = s * 0.115
    cr = s * 0.045
    corner_pen = QPen(QColor(238, 245, 255, 225), max(1.1, s * 0.036), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(corner_pen)
    x0, y0 = box.left() + m, box.top() + m
    x1, y1 = box.right() - m, box.bottom() - m
    corners = (
        ((x0, y0 + arm), (x0, y0 + cr), (x0 + cr, y0), (x0 + arm, y0)),
        ((x1 - arm, y0), (x1 - cr, y0), (x1, y0 + cr), (x1, y0 + arm)),
        ((x0, y1 - arm), (x0, y1 - cr), (x0 + cr, y1), (x0 + arm, y1)),
        ((x1 - arm, y1), (x1 - cr, y1), (x1, y1 - cr), (x1, y1 - arm)),
    )
    for p0, p1, p2, p3 in corners:
        cp = QPainterPath()
        cp.moveTo(*p0)
        cp.lineTo(*p1)
        cp.quadTo(p1[0] if p1[0] == p0[0] else p2[0], p1[1] if p1[1] == p0[1] else p2[1], *p2)
        cp.lineTo(*p3)
        painter.drawPath(cp)

    # 3. 中心无刷电机转子 & 6 极定子磁钢环（会随电机真实转动！）
    outer_r = s * 0.255
    stator_pen = QPen(QColor(148, 179, 232, 85), max(1.0, s * 0.024))
    painter.setPen(stator_pen)
    painter.setBrush(QColor(14, 18, 28, 210))
    painter.drawEllipse(QPointF(cx, cy), outer_r, outer_r)

    painter.save()
    painter.translate(cx, cy)
    painter.rotate(rotor_deg)

    # 6 段彩色磁钢弧块（模拟无刷外转子极靴）
    arc_r = outer_r * 0.84
    arc_rect = QRectF(-arc_r, -arc_r, arc_r * 2, arc_r * 2)
    pole_colors = ("#58C4F6", "#669DF6", "#9B72CB", "#EA5858", "#F5B952", "#4CC39A")
    for idx, col in enumerate(pole_colors):
        pen_arc = QPen(QColor(col), max(1.2, s * 0.044), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen_arc)
        painter.drawArc(arc_rect, int((idx * 60 + 10) * 16), int(38 * 16))

    # 3 辐镂空转子骨架
    spoke_pen = QPen(QColor("#E6EEFF"), max(1.2, s * 0.048), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(spoke_pen)
    for k in range(3):
        ang = math.radians(k * 120.0 - 90.0)
        painter.drawLine(
            QPointF(math.cos(ang) * s * 0.06, math.sin(ang) * s * 0.06),
            QPointF(math.cos(ang) * outer_r * 0.74, math.sin(ang) * outer_r * 0.74),
        )

    # 轴心高亮晶核
    hub_r = s * 0.072
    painter.setPen(QPen(QColor("#58C4F6"), max(1.0, s * 0.022)))
    painter.setBrush(QColor("#F8FAFF"))
    painter.drawEllipse(QPointF(0, 0), hub_r, hub_r)

    painter.restore()
    painter.restore()


def render_icon_image(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    paint_just_a_frame_icon(p, QRectF(0, 0, float(size), float(size)))
    p.end()
    return img


def _encode_png_bytes(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def ensure_app_icon_files() -> Path:
    """在 assets/ 目录生成高清 PNG 与多尺寸 Windows .ico 图标文件。"""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    if not ICON_PNG_PATH.exists():
        render_icon_image(512).save(str(ICON_PNG_PATH), "PNG")

    if not ICON_ICO_PATH.exists():
        sizes = (16, 24, 32, 48, 64, 128, 256)
        pngs = [_encode_png_bytes(render_icon_image(sz)) for sz in sizes]
        header = struct.pack("<HHH", 0, 1, len(sizes))
        offset = 6 + 16 * len(sizes)
        entries = bytearray()
        for sz, data in zip(sizes, pngs):
            dim = 0 if sz >= 256 else sz
            entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
            offset += len(data)
        ICON_ICO_PATH.write_bytes(header + bytes(entries) + b"".join(pngs))

    return ICON_ICO_PATH


def build_app_qicon() -> QIcon:
    """构建覆盖任务栏/标题栏/Alt+Tab 全尺寸的高清 QIcon。"""
    if not getattr(sys, "frozen", False):
        ensure_app_icon_files()
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(render_icon_image(sz)))
    return icon
