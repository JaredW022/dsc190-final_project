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
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .library import delete_annotation, update_annotation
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
            self.strokes.append((QColor(color) if color is not None else None, path))
        self.tool = "freehand"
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

    def render_strokes(self, size):
        layer = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        layer.fill(Qt.GlobalColor.transparent)
        painter = QPainter(layer)
        painter.scale(size.width() / self.image.width(), size.height() / self.image.height())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for color, path in self.strokes:
            if color is None:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
                pen = QPen(QColor("black"))
                pen.setWidthF(self.stroke_width * 4)
            else:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                pen = QPen(color)
                pen.setWidthF(self.stroke_width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            if path.elementCount() == 1:
                painter.drawPoint(path.currentPosition())
            else:
                painter.drawPath(path)
        painter.end()
        return layer

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#151515"))
        target = self.image_rect()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(target, self.image)
        if self.strokes:
            painter.drawImage(target, self.render_strokes(target.size().toSize()))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.image_rect().contains(event.position()):
            super().mousePressEvent(event)
            return
        erasing = self.tool == "eraser"
        if erasing and not any(color is not None for color, _ in self.strokes):
            return
        self.active_path = QPainterPath(self.image_point(event.position()))
        self.active_straight_line = self.tool == "line"
        self.strokes.append((None if erasing else self.pen_color, self.active_path))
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
            strokes.append([
                color.name() if color is not None else None,
                [[point.x, point.y] for point in points],
            ])
        return json.dumps(strokes, separators=(",", ":"))

    def jpeg(self):
        image = self.image.convertToFormat(QImage.Format.Format_RGB32)
        if self.strokes:
            painter = QPainter(image)
            painter.drawImage(0, 0, self.render_strokes(image.size()))
            painter.end()
        return encode_image(image, "JPEG", 95)


def encode_image(image, image_format, quality=-1):
    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, image_format, quality):
        raise ValueError("Could not encode the annotated frame.")
    return bytes(buffer.data())


class AnnotationDialog(QDialog):
    DELETE_REQUESTED = 2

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
        mode.addItem("Freehand", "freehand")
        mode.addItem("Straight line", "line")
        mode.addItem("Eraser", "eraser")
        mode_label = QLabel("Drawing mode")
        mode_label.setBuddy(mode)
        colors = QComboBox()
        for label, color in (("Red", "#ff585d"), ("Yellow", "#ffda52"), ("White", "#ffffff"), ("Black", "#000000")):
            colors.addItem(label, QColor(color))
        colors.currentIndexChanged.connect(lambda _: setattr(self.canvas, "pen_color", colors.currentData()))

        def update_tool():
            self.canvas.tool = mode.currentData()
            colors.setEnabled(self.canvas.tool != "eraser")

        mode.currentIndexChanged.connect(update_tool)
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
        if editing:
            delete = buttons.addButton("Delete annotation", QDialogButtonBox.ButtonRole.DestructiveRole)
            delete.clicked.connect(self.confirm_delete)
        else:
            self.canvas.drawing_changed.connect(save.setEnabled)
        self.canvas.drawing_changed.connect(undo.setEnabled)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.canvas, 1)
        layout.addLayout(tools)
        layout.addWidget(self.note)
        layout.addWidget(buttons)

    def confirm_delete(self):
        buttons = QMessageBox.StandardButton
        choice = QMessageBox.question(
            self, "Delete annotation?", "Remove this bookmark and its saved drawing?",
            buttons.Yes | buttons.No, buttons.No,
        )
        if choice == buttons.Yes:
            self.done(self.DELETE_REQUESTED)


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
        result = dialog.exec()
        if result == AnnotationDialog.DELETE_REQUESTED:
            with connection:
                delete_annotation(connection, row["bookmark_id"], row["revision"])
            return True
        if result != QDialog.DialogCode.Accepted:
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
