import json

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .library import update_annotation
from .media import format_timestamp


class FrameCanvas(QWidget):
    drawing_changed = Signal(bool)

    def __init__(self, image, drawing):
        super().__init__()
        self.image = image
        self.pen_color = QColor("#ff585d")
        self.stroke_width = max(2.0, max(image.width(), image.height()) / 175)
        self.strokes = []
        for color, points in json.loads(drawing):
            path = QPainterPath(QPointF(*points[0]))
            for x, y in points[1:]:
                path.lineTo(x, y)
            self.strokes.append((QColor(color), path))
        self.straight_line = False
        self.active_path = None
        self.active_straight_line = False
        self.setMinimumSize(280, 180)
        self.setAccessibleName("Annotation canvas")
        self.setCursor(Qt.CursorShape.CrossCursor)

    def image_rect(self):
        size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF(
            (self.width() - size.width()) / 2,
            (self.height() - size.height()) / 2,
            size.width(),
            size.height(),
        )

    def image_point(self, position):
        target = self.image_rect()
        x = (position.x() - target.x()) * self.image.width() / target.width()
        y = (position.y() - target.y()) * self.image.height() / target.height()
        return QPointF(
            min(max(x, 0), self.image.width() - 1),
            min(max(y, 0), self.image.height() - 1),
        )

    def paint_strokes(self, painter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for color, path in self.strokes:
            pen = QPen(color)
            pen.setWidthF(self.stroke_width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            if path.elementCount() == 1:
                painter.drawPoint(path.currentPosition())
            else:
                painter.drawPath(path)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#151515"))
        target = self.image_rect()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(target, self.image)
        painter.setClipRect(target)
        painter.translate(target.topLeft())
        painter.scale(target.width() / self.image.width(), target.height() / self.image.height())
        self.paint_strokes(painter)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.image_rect().contains(event.position()):
            super().mousePressEvent(event)
            return
        self.active_path = QPainterPath(self.image_point(event.position()))
        self.active_straight_line = self.straight_line
        self.strokes.append((self.pen_color, self.active_path))
        self.update()
        self.drawing_changed.emit(True)

    def mouseMoveEvent(self, event):
        if self.active_path is not None:
            self.extend_stroke(event.position())

    def mouseReleaseEvent(self, event):
        if self.active_path is not None and event.button() == Qt.MouseButton.LeftButton:
            self.extend_stroke(event.position())
            self.active_path = None

    def extend_stroke(self, position):
        if self.active_straight_line:
            start = self.active_path.elementAt(0)
            self.active_path.clear()
            self.active_path.moveTo(start.x, start.y)
        self.active_path.lineTo(self.image_point(position))
        self.update()

    def undo(self):
        if self.strokes:
            self.strokes.pop()
            self.update()
            self.drawing_changed.emit(bool(self.strokes))

    def drawing(self):
        strokes = []
        for color, path in self.strokes:
            points = [path.elementAt(index) for index in range(path.elementCount())]
            strokes.append([color.name(), [[point.x, point.y] for point in points]])
        return json.dumps(strokes, separators=(",", ":"))

    def jpeg(self):
        image = self.image.convertToFormat(QImage.Format.Format_RGB32)
        painter = QPainter(image)
        self.paint_strokes(painter)
        painter.end()
        return encode_image(image, "JPEG", 95)


def encode_image(image, image_format, quality=-1):
    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, image_format, quality):
        raise ValueError("Could not encode the annotated frame.")
    return bytes(buffer.data())


class AnnotationDialog(QDialog):
    def __init__(self, image, timestamp, parent, *, note="", drawing="[]", editing=False):
        super().__init__(parent)
        title = "Edit annotation" if editing else "Annotate frame"
        self.setWindowTitle(f"{title} at {format_timestamp(timestamp)}")
        self.resize(900, 640)
        self.canvas = FrameCanvas(image, drawing)
        self.note = QLineEdit(note)
        self.note.setPlaceholderText("Optional note")
        self.note.setAccessibleName("Optional note")

        mode = QComboBox()
        mode.addItem("Freehand", False)
        mode.addItem("Straight line", True)
        mode.currentIndexChanged.connect(
            lambda _: setattr(self.canvas, "straight_line", mode.currentData())
        )
        mode_label = QLabel("Drawing mode")
        mode_label.setBuddy(mode)
        colors = QComboBox()
        for label, color in (("Red", "#ff585d"), ("Yellow", "#ffda52"), ("White", "#ffffff"), ("Black", "#000000")):
            colors.addItem(label, QColor(color))
        colors.currentIndexChanged.connect(lambda _: setattr(self.canvas, "pen_color", colors.currentData()))
        undo = QPushButton("Undo stroke")
        undo.setEnabled(bool(self.canvas.strokes))
        undo.clicked.connect(self.canvas.undo)
        pen_label = QLabel("Pen color")
        pen_label.setBuddy(colors)
        tools = QHBoxLayout()
        tools.addWidget(mode_label)
        tools.addWidget(mode)
        tools.addWidget(pen_label)
        tools.addWidget(colors)
        tools.addWidget(undo)
        tools.addStretch()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        save = buttons.button(QDialogButtonBox.StandardButton.Save)
        save.setEnabled(editing)
        if not editing:
            self.canvas.drawing_changed.connect(save.setEnabled)
        self.canvas.drawing_changed.connect(undo.setEnabled)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.canvas, 1)
        layout.addLayout(tools)
        layout.addWidget(self.note)
        layout.addWidget(buttons)


def capture_image(frame):
    image = frame.toImage()
    if image.isNull():
        raise ValueError("No video frame is available to annotate.")
    rotation = frame.rotation().value
    if rotation:
        image = image.transformed(QTransform().rotate(rotation))
    if frame.mirrored():
        image = image.mirrored(True, False)
    return image


def edit_annotation(connection, row, parent=None):
    base_image = row["base_image"] or row["frame"]
    image = QImage.fromData(base_image)
    if image.isNull():
        raise ValueError("Could not open the saved annotation.")
    original_drawing = row["drawing"] or "[]"
    dialog = AnnotationDialog(
        image, row["timestamp_ms"], parent, note=row["note"], drawing=original_drawing, editing=True
    )
    try:
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        note = dialog.note.text().strip()
        drawing = dialog.canvas.drawing()
        if note == row["note"] and drawing == original_drawing:
            return False
        image = dialog.canvas.jpeg() if drawing != original_drawing else row["frame"]
    finally:
        dialog.deleteLater()
    with connection:
        update_annotation(
            connection, row["bookmark_id"], note, image, base_image=base_image,
            drawing=drawing, revision=row["revision"],
        )
    return True
