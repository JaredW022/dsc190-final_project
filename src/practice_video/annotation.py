import json
from pathlib import Path

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .frame_recovery import FrameRecovery
from .library import delete_annotation, update_annotation
from .media import format_timestamp


RESTORE_STROKE = "restore"


class FrameCanvas(QWidget):
    drawing_changed = Signal(bool)

    def __init__(self, image, drawing):
        super().__init__()
        self.image = image
        self.clean_image = None
        self.pen_color = QColor("#ff585d")
        self.stroke_width = max(2.0, max(image.width(), image.height()) / 175)
        self.strokes = []
        for color, points in json.loads(drawing):
            path = QPainterPath(QPointF(*points[0]))
            for x, y in points[1:]:
                path.lineTo(x, y)
            self.strokes.append((color, path))
        self.tool = "freehand"
        self.active_path = None
        self.active_straight_line = False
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

    def render_strokes(self, target, visible, *, flattened=False):
        size = visible.size().toSize().expandedTo(QSize(1, 1))
        layer = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        layer.fill(Qt.GlobalColor.transparent)
        painter = QPainter(layer)
        painter.translate(target.topLeft() - visible.topLeft())
        if flattened:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(QRectF(QPointF(), target.size()), self.image)
        painter.scale(target.width() / self.image.width(), target.height() / self.image.height())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for color, path in self.strokes:
            if flattened and color != RESTORE_STROKE:
                continue
            if color is None or color == RESTORE_STROKE:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
                pen = QPen(QColor("black"))
                pen.setWidthF(self.stroke_width * 4)
            else:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                pen = QPen(QColor(color))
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

    def has_restorations(self):
        return any(color == RESTORE_STROKE for color, _ in self.strokes)

    def paint_frame(self, painter, target, clip=None):
        visible = target if clip is None else target.intersected(clip)
        if visible.isEmpty():
            return
        if self.clean_image is not None and self.has_restorations():
            painter.drawImage(target, self.clean_image)
            painter.drawImage(visible, self.render_strokes(target, visible, flattened=True))
        else:
            painter.drawImage(target, self.image)
        if self.strokes:
            painter.drawImage(visible, self.render_strokes(target, visible))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(event.rect(), QColor("#151515"))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = event.rect().intersected(self.visibleRegion().boundingRect())
        self.paint_frame(painter, self.image_rect(), QRectF(clip))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.image_rect().contains(event.position()):
            super().mousePressEvent(event)
            return
        erasing = self.tool == "eraser"
        if erasing and self.clean_image is None and not self.strokes:
            return
        color = self.pen_color.name()
        if erasing:
            color = RESTORE_STROKE if self.clean_image is not None else None
        self.active_path = QPainterPath(self.image_point(event.position()))
        self.active_straight_line = self.tool == "line"
        self.strokes.append((color, self.active_path))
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
                color,
                [[point.x, point.y] for point in points],
            ])
        return json.dumps(strokes, separators=(",", ":"))

    def jpeg(self):
        image = QImage(self.image.size(), QImage.Format.Format_RGB32)
        painter = QPainter(image)
        self.paint_frame(painter, QRectF(image.rect()))
        painter.end()
        return encode_image(image, "JPEG", 95)


def encode_image(image, image_format, quality=-1):
    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, image_format, quality):
        raise ValueError("Could not encode the annotated frame.")
    return bytes(buffer.data())


class FrameViewport(QScrollArea):
    zoom_changed = Signal(float)

    def __init__(self, canvas):
        super().__init__()
        self.canvas = canvas
        self.zoom = 1.0
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(280, 180)
        self.viewport().setStyleSheet("background-color: #151515")
        self.setWidget(canvas)
        self.canvas.installEventFilter(self)
        self.canvas.setToolTip("Scroll to zoom. Use the scrollbars to pan.")
        self.resize_canvas()

    def resize_canvas(self):
        fitted = self.canvas.image.size().scaled(
            self.maximumViewportSize(), Qt.AspectRatioMode.KeepAspectRatio
        )
        self.canvas.resize((fitted * self.zoom).expandedTo(QSize(1, 1)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_canvas()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel and watched is self.canvas and self.zoom_from_wheel(event):
            return True
        return super().eventFilter(watched, event)

    def wheelEvent(self, event):
        if not self.zoom_from_wheel(event):
            super().wheelEvent(event)

    def zoom_from_wheel(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if not delta:
            return False
        steps = max(-8, min(8, delta / 120))
        self.set_zoom(self.zoom * 1.2 ** steps, self.viewport().mapFromGlobal(event.globalPosition()))
        event.accept()
        return True

    def set_zoom(self, zoom, anchor=None):
        zoom = max(1.0, min(4.0, zoom))
        if zoom == self.zoom:
            return
        viewport = self.viewport()
        anchor = QPointF(viewport.rect().center()) if anchor is None else anchor
        point = self.canvas.mapFrom(viewport, anchor)
        image = self.canvas.image_rect()
        if not image.contains(point):
            anchor = QPointF(viewport.rect().center())
            point = self.canvas.mapFrom(viewport, anchor)
        relative_x = (point.x() - image.x()) / image.width()
        relative_y = (point.y() - image.y()) / image.height()
        self.zoom = zoom
        self.resize_canvas()
        image = self.canvas.image_rect()
        # Keep the same point on the still under the pointer as the zoom changes.
        self.horizontalScrollBar().setValue(
            round(image.x() + relative_x * image.width() - anchor.x())
        )
        self.verticalScrollBar().setValue(
            round(image.y() + relative_y * image.height() - anchor.y())
        )
        self.zoom_changed.emit(zoom)


class AnnotationDialog(QDialog):
    DELETE_REQUESTED = 2

    def __init__(self, image, timestamp, parent, *, note="", drawing="[]", editing=False):
        super().__init__(parent)
        title = "Edit annotation" if editing else "Annotate frame"
        self.setWindowTitle(f"{title} at {format_timestamp(timestamp)}")
        self.resize(900, 640)
        self.canvas = FrameCanvas(image, drawing)
        viewport = FrameViewport(self.canvas)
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
        zoom_label = QLabel("Zoom 100%")
        viewport.zoom_changed.connect(lambda zoom: zoom_label.setText(f"Zoom {zoom:.0%}"))
        fit = QPushButton("Fit")
        fit.clicked.connect(lambda: viewport.set_zoom(1.0))
        tools = QHBoxLayout()
        tools.addWidget(mode_label)
        tools.addWidget(mode)
        tools.addWidget(pen_label)
        tools.addWidget(colors)
        tools.addWidget(undo)
        tools.addStretch()
        tools.addWidget(zoom_label)
        tools.addWidget(fit)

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
        layout.addWidget(viewport, 1)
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

    def prepare_flattened_eraser(self, row):
        status = QLabel("Flattened marks · Finding the matching frame in the original recording…")
        status.setWordWrap(True)
        self.layout().insertWidget(1, status)

        def use_original(image):
            if not image.isNull() and image.size() == self.canvas.image.size():
                self.canvas.clean_image = image
                self.canvas.update()
                status.setText("Flattened marks · The eraser restores the original frame underneath.")
            else:
                status.setText("Flattened marks · Matching source frame unavailable. The eraser works on editable ink.")

        stored = QImage.fromData(row["clean_image"]) if row["clean_image"] is not None else QImage()
        if not stored.isNull() and stored.size() == self.canvas.image.size():
            use_original(stored)
            return
        source = Path(row["path"])
        if not source.is_file():
            use_original(QImage())
            return
        recovery = FrameRecovery(self.canvas.image, row["timestamp_ms"], self)
        recovery.finished.connect(use_original)
        self.finished.connect(recovery.cancel)
        recovery.start(source)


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
        if row["has_flattened"]:
            dialog.prepare_flattened_eraser(row)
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
        clean_image = None
        if (
            row["clean_image"] is None
            and dialog.canvas.clean_image is not None
            and dialog.canvas.has_restorations()
        ):
            clean_image = encode_image(dialog.canvas.clean_image, "PNG")
    finally:
        dialog.deleteLater()
    with connection:
        update_annotation(
            connection, row["bookmark_id"], note, image, base_image=base_image,
            drawing=drawing, revision=row["revision"], clean_image=clean_image,
        )
    return True
