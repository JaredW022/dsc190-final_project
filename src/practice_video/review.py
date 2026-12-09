import sqlite3

from PySide6.QtCore import QPoint, QSignalBlocker, Qt, QUrl, Signal
from PySide6.QtGui import QPainter, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSlider,
    QSplitter,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

from .annotation import AnnotationDialog, edit_annotation, encode_image
from .frame_recovery import capture_image
from .library import find_bookmarks, get_annotation, save_annotation, save_bookmark
from .media import format_timestamp


ANNOTATION_ID_ROLE = Qt.ItemDataRole.UserRole + 1


class Timeline(QSlider):
    bookmark_clicked = Signal(int)

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setAccessibleName("Playback position")
        self.setMinimumHeight(44)
        self.setRange(0, 0)
        self.setSingleStep(1000)
        self.setPageStep(5000)
        self.bookmarks = ()

    def set_bookmarks(self, timestamps):
        self.bookmarks = tuple(timestamps)
        self.update()

    def _track(self):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        slider = QStyle.ComplexControl.CC_Slider
        style = self.style()
        groove = style.subControlRect(slider, option, QStyle.SubControl.SC_SliderGroove, self)
        handle = style.subControlRect(slider, option, QStyle.SubControl.SC_SliderHandle, self)
        return groove.left() + handle.width() // 2, max(0, groove.width() - handle.width()), option.upsideDown

    def _markers(self):
        left, span, upside_down = self._track()
        for timestamp in self.bookmarks:
            if timestamp <= self.maximum():
                x = left + QStyle.sliderPositionFromValue(0, self.maximum(), timestamp, span, upside_down)
                yield timestamp, x

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.maximum() == 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.palette().highlight())
        for _, x in self._markers():
            painter.drawEllipse(QPoint(x, 8), 4, 4)

    def _seek_at(self, event):
        left, span, upside_down = self._track()
        offset = round(event.position().x()) - left
        self.setValue(QStyle.sliderValueFromPosition(0, self.maximum(), offset, span, upside_down))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        if event.position().y() <= 15:
            x = event.position().x()
            marker = min(self._markers(), key=lambda pair: abs(pair[1] - x), default=None)
            if marker and abs(marker[1] - x) <= 7:
                self.bookmark_clicked.emit(marker[0])
                event.accept()
                return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.setSliderDown(True)
        self._seek_at(event)
        event.accept()

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._seek_at(event)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.isSliderDown() and event.button() == Qt.MouseButton.LeftButton:
            self._seek_at(event)
            self.setSliderDown(False)
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class ReviewWindow(QWidget):
    def __init__(self, connection, video_id, path, *, play_from=None):
        super().__init__()
        self.connection = connection
        self.video_id = video_id
        self.play_from = play_from
        self.resume_after_scrub = False
        self.setWindowTitle(f"{path.name} · Practice video")
        self.resize(1050, 640)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)

        video = QVideoWidget()
        video.setMinimumSize(320, 180)
        video.setStyleSheet("background-color: #171717")
        self.player.setVideoOutput(video)
        self.video_sink = video.videoSink()

        self.timeline = Timeline()
        self.timeline.setEnabled(False)
        self.elapsed = QLabel()
        self.bookmarks = QListWidget()
        self.bookmarks.setAccessibleName("Bookmarks")
        self.bookmarks.setWordWrap(True)
        self.bookmarks.setAlternatingRowColors(True)
        self.play_button = QPushButton("Play")
        self.bookmark_button = QPushButton("Add bookmark")
        self.bookmark_button.setEnabled(False)
        self.bookmark_button.setToolTip("Ctrl+B")
        self.annotate_button = QPushButton("Annotate frame")
        self.annotate_button.setEnabled(False)
        self.edit_annotation_button = QPushButton("Edit annotation")
        self.edit_annotation_button.setEnabled(False)

        controls = QHBoxLayout()
        controls.addWidget(self.play_button)
        controls.addWidget(self.elapsed)
        controls.addStretch()
        controls.addWidget(self.bookmark_button)
        controls.addWidget(self.annotate_button)

        player_panel = QWidget()
        player_layout = QVBoxLayout(player_panel)
        player_layout.setContentsMargins(0, 0, 0, 0)
        player_layout.addWidget(video, 1)
        player_layout.addWidget(self.timeline)
        player_layout.addLayout(controls)

        bookmark_panel = QWidget()
        bookmark_panel.setMinimumWidth(210)
        bookmark_layout = QVBoxLayout(bookmark_panel)
        bookmark_layout.setContentsMargins(8, 0, 0, 0)
        bookmark_layout.addWidget(QLabel("Bookmarks"))
        bookmark_layout.addWidget(self.bookmarks)
        bookmark_layout.addWidget(self.edit_annotation_button)

        panes = QSplitter(Qt.Orientation.Horizontal)
        panes.addWidget(player_panel)
        panes.addWidget(bookmark_panel)
        panes.setCollapsible(0, False)
        panes.setCollapsible(1, False)
        panes.setStretchFactor(0, 1)
        panes.setSizes([745, 285])
        layout = QVBoxLayout(self)
        layout.addWidget(panes)

        self.play_button.clicked.connect(self.toggle_play)
        self.bookmark_button.clicked.connect(self.add_bookmark)
        self.annotate_button.clicked.connect(self.annotate_frame)
        self.edit_annotation_button.clicked.connect(self.edit_selected_annotation)
        QShortcut("Space", self, self.toggle_play)
        QShortcut("Ctrl+B", self, self.add_bookmark)
        self.timeline.valueChanged.connect(self.seek)
        self.timeline.bookmark_clicked.connect(self.seek)
        self.timeline.sliderPressed.connect(self.begin_scrub)
        self.timeline.sliderReleased.connect(self.end_scrub)
        self.bookmarks.itemClicked.connect(self.jump_to_bookmark)
        self.bookmarks.itemActivated.connect(self.activate_bookmark)
        self.bookmarks.currentItemChanged.connect(self.update_annotation_button)
        self.video_sink.videoFrameChanged.connect(
            lambda frame: self.annotate_button.setEnabled(frame.isValid())
        )
        self.player.positionChanged.connect(self.update_position)
        self.player.durationChanged.connect(self.update_duration)
        self.player.seekableChanged.connect(self.timeline.setEnabled)
        self.player.seekableChanged.connect(self.bookmark_button.setEnabled)
        self.player.playingChanged.connect(self.update_play_button)
        self.player.mediaStatusChanged.connect(self.play_when_loaded)
        self.player.errorOccurred.connect(self.show_media_error)

        self.update_position(0)
        self.load_bookmarks()
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        # Enter the paused state so a seek can display video before the first Play.
        if play_from is None:
            self.player.pause()

    def play_when_loaded(self, status):
        if self.play_from is None or status != QMediaPlayer.MediaStatus.LoadedMedia:
            return
        timestamp = self.play_from
        self.play_from = None
        self.seek(timestamp)
        self.player.play()

    def update_play_button(self, playing):
        self.play_button.setText("Pause" if playing else "Play")

    def toggle_play(self):
        if not self.play_button.isEnabled():
            return
        if self.player.isPlaying():
            self.player.pause()
        else:
            self.player.play()

    def show_media_error(self, _error, message):
        self.play_button.setEnabled(False)
        QMessageBox.warning(self, "Could not open recording", message)

    def update_duration(self, duration):
        with QSignalBlocker(self.timeline):
            self.timeline.setMaximum(min(duration, 2**31 - 1))
        self.update_position(self.player.position())

    def update_position(self, position):
        if not self.timeline.isSliderDown():
            with QSignalBlocker(self.timeline):
                self.timeline.setValue(min(position, self.timeline.maximum()))
        duration = self.player.duration()
        self.elapsed.setText(f"{format_timestamp(position)} / {format_timestamp(duration)}")

    def seek(self, timestamp):
        if self.player.isSeekable():
            self.player.setPosition(min(timestamp, self.player.duration()))

    def begin_scrub(self):
        self.resume_after_scrub = self.player.isPlaying()
        if self.resume_after_scrub:
            self.player.pause()

    def end_scrub(self):
        if self.resume_after_scrub:
            self.resume_after_scrub = False
            self.player.play()

    def load_bookmarks(self, selected_id=None):
        self.bookmarks.clear()
        timestamps = []
        for row in find_bookmarks(self.connection, video_id=self.video_id):
            timestamp = row["timestamp_ms"]
            label = format_timestamp(timestamp)
            if row["has_flattened"]:
                label += " · Flattened annotation"
            elif row["has_annotation"]:
                label += " · Annotation"
            if row["note"]:
                label += f"\n{row['note']}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, timestamp)
            if row["has_annotation"]:
                item.setData(ANNOTATION_ID_ROLE, row["id"])
            item.setToolTip(row["note"])
            self.bookmarks.addItem(item)
            if row["id"] == selected_id:
                self.bookmarks.setCurrentItem(item)
            timestamps.append(timestamp)
        self.timeline.set_bookmarks(timestamps)

    def jump_to_bookmark(self, item):
        self.seek(item.data(Qt.ItemDataRole.UserRole))

    def update_annotation_button(self, item, _previous):
        self.edit_annotation_button.setEnabled(
            item is not None and item.data(ANNOTATION_ID_ROLE) is not None
        )

    def edit_selected_annotation(self):
        item = self.bookmarks.currentItem()
        if item is not None and item.data(ANNOTATION_ID_ROLE) is not None:
            self.activate_bookmark(item)

    def activate_bookmark(self, item):
        bookmark_id = item.data(ANNOTATION_ID_ROLE)
        if bookmark_id is None:
            self.jump_to_bookmark(item)
            return
        self.player.pause()
        try:
            row = get_annotation(self.connection, bookmark_id)
            if row is None:
                raise ValueError("The saved annotation is unavailable.")
            if edit_annotation(self.connection, row, self):
                self.load_bookmarks(bookmark_id)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Could not open annotation", str(error))

    def annotate_frame(self):
        self.player.pause()
        timestamp = self.player.position()
        try:
            image = capture_image(self.video_sink.videoFrame())
            dialog = AnnotationDialog(image, timestamp, self)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return
                annotated_image = dialog.canvas.jpeg()
                base_image = encode_image(image, "PNG")
                drawing = dialog.canvas.drawing()
                note = dialog.note.text().strip()
            finally:
                dialog.deleteLater()
            with self.connection:
                bookmark_id = save_annotation(
                    self.connection, self.video_id, timestamp, note, annotated_image,
                    base_image=base_image, drawing=drawing,
                )
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Could not save annotation", str(error))
            return
        self.load_bookmarks(bookmark_id)

    def add_bookmark(self):
        if not self.bookmark_button.isEnabled():
            return
        self.player.pause()
        timestamp = self.player.position()
        note, accepted = QInputDialog.getMultiLineText(
            self, "Add bookmark", f"Note at {format_timestamp(timestamp)}"
        )
        note = note.strip()
        if not accepted or not note:
            return
        try:
            with self.connection:
                save_bookmark(self.connection, self.video_id, timestamp, note)
        except sqlite3.Error as error:
            QMessageBox.warning(self, "Could not save bookmark", str(error))
            return
        self.load_bookmarks()


def run_review(connection, video_id, path, *, play_from=None):
    app = QApplication([])
    window = ReviewWindow(connection, video_id, path, play_from=play_from)
    window.show()
    app.exec()


def run_annotation(connection, row):
    app = QApplication([])
    edit_annotation(connection, row)
