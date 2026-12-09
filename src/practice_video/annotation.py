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

from .media import format_timestamp


class FrameCanvas(QWidget):
    drawing_changed = Signal(bool)

    def __init__(self, image, *, editable=True):
        super().__init__()
        self.image = image
        self.pen_color = QColor("#ff585d") if editable else None
        self.stroke_width = max(2.0, max(image.width(), image.height()) / 175)
        self.strokes = []
        self.straight_line = False
        self.active_path = None
        self.active_straight_line = False
        self.setMinimumSize(280, 180)
        self.setAccessibleName("Annotation canvas" if editable else "Annotated frame")
        if editable:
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
        if (
            self.pen_color is None
            or event.button() != Qt.MouseButton.LeftButton
            or not self.image_rect().contains(event.position())
        ):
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

    def jpeg(self):
        image = self.image.convertToFormat(QImage.Format.Format_RGB32)
        painter = QPainter(image)
        self.paint_strokes(painter)
        painter.end()
        buffer = QBuffer()
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, "JPEG", 95):
            raise ValueError("Could not encode the annotated frame.")
        return bytes(buffer.data())


class AnnotationDialog(QDialog):
    def __init__(self, image, timestamp, parent):
        super().__init__(parent)
        self.setWindowTitle(f"Annotate frame at {format_timestamp(timestamp)}")
        self.resize(900, 640)
        self.canvas = FrameCanvas(image)
        self.note = QLineEdit()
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
        undo.setEnabled(False)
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
        save.setEnabled(False)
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


def show_annotation(row, parent=None):
    image = QImage.fromData(row["frame"])
    if image.isNull():
        raise ValueError("Could not open the saved annotation.")
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"Annotation at {format_timestamp(row['timestamp_ms'])}")
    dialog.resize(900, 640)
    layout = QVBoxLayout(dialog)
    layout.addWidget(FrameCanvas(image, editable=False), 1)
    if row["note"]:
        note = QLabel(row["note"])
        note.setTextFormat(Qt.TextFormat.PlainText)
        note.setWordWrap(True)
        layout.addWidget(note)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
