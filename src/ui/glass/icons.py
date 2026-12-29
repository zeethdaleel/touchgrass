"""Small line icons drawn with QPainter (no image files), in the style of the export's 24x24 icons."""
from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def draw(p: QPainter, name: str, size: float) -> None:
    k = size / 24.0
    P = lambda x, y: QPointF(x * k, y * k)
    p.setBrush(Qt.NoBrush)
    if name == "overview":
        for x, y in ((4, 4), (14, 4), (4, 14), (14, 14)):
            p.drawRoundedRect(QRectF(x * k, y * k, 6 * k, 6 * k), 1.5 * k, 1.5 * k)
    elif name == "wellness":
        pts = [(2, 12), (7, 12), (10, 5), (14, 19), (17, 12), (22, 12)]
        path = QPainterPath(P(*pts[0]))
        for pt in pts[1:]:
            path.lineTo(P(*pt))
        p.drawPath(path)
    elif name == "posture":
        p.drawEllipse(P(14, 5), 2 * k, 2 * k)
        p.drawLine(P(9, 21), P(9, 16)); p.drawLine(P(9, 16), P(11, 13)); p.drawLine(P(11, 13), P(12, 9))
        p.drawLine(P(12, 9), P(16, 12)); p.drawLine(P(16, 12), P(20, 12)); p.drawLine(P(11, 13), P(15, 16)); p.drawLine(P(15, 16), P(15, 21))
    elif name == "breaks":
        path = QPainterPath(P(4, 8)); path.lineTo(P(17, 8)); path.lineTo(P(17, 13)); path.quadTo(P(17, 18), P(12, 18)); path.lineTo(P(9, 18)); path.quadTo(P(4, 18), P(4, 13)); path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(15 * k, 9 * k, 5 * k, 4 * k), -90 * 16, 180 * 16)
        p.drawLine(P(3, 21), P(20, 21)); p.drawLine(P(8, 3), P(8, 5)); p.drawLine(P(13, 3), P(13, 5))
    elif name == "settings":
        for y, x in ((6, 8), (12, 15), (18, 10)):
            p.drawLine(P(4, y), P(20, y))
            p.setBrush(p.pen().color()); p.drawEllipse(P(x, y), 2 * k, 2 * k); p.setBrush(Qt.NoBrush)
    elif name == "sidebar":
        p.drawRoundedRect(QRectF(3 * k, 5 * k, 18 * k, 14 * k), 2 * k, 2 * k); p.drawLine(P(9, 5), P(9, 19))
    elif name == "arrow":
        p.drawLine(P(4, 12), P(19, 12)); p.drawLine(P(13, 6), P(19, 12)); p.drawLine(P(13, 18), P(19, 12))
    elif name == "pause":
        p.drawLine(P(9, 5), P(9, 19)); p.drawLine(P(15, 5), P(15, 19))
    elif name == "play":
        path = QPainterPath(P(8, 5)); path.lineTo(P(20, 12)); path.lineTo(P(8, 19)); path.closeSubpath(); p.drawPath(path)
    elif name == "info":
        p.drawEllipse(P(12, 12), 9 * k, 9 * k); p.drawLine(P(12, 11), P(12, 16)); p.drawPoint(P(12, 8))
    elif name == "grass":
        for d in ((12, 21, 8, 5), (12, 21, 20, 3), (12, 17, 9, 4)):
            path = QPainterPath(P(d[0], d[1])); path.quadTo(P((d[0] + d[2]) / 2 + (-2 if d[2] < 12 else 2), 11), P(d[2], d[3])); p.drawPath(path)


def icon(name: str, color: str, size: int = 18) -> QIcon:
    ratio = 2
    pm = QPixmap(size * ratio, size * ratio)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color), 1.65 * size / 24.0 + .2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    draw(p, name, size)
    p.end()
    return QIcon(pm)
