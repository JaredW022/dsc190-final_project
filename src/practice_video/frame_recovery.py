from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QTransform
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink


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


def frame_signature(image):
    # A small, smoothed preview tolerates the JPEG compression of a saved annotation.
    thumbnail = image.scaled(
        96, 96, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
    ).convertToFormat(QImage.Format.Format_RGB888)
    return bytes(thumbnail.constBits())


class FrameRecovery(QObject):
    finished = Signal(QImage)

    def __init__(self, flattened, timestamp, parent):
        super().__init__(parent)
        self.reference_size = flattened.size()
        self.reference = frame_signature(flattened)
        self.timestamp = timestamp
        self.stop_position = None
        self.best_match = QImage()
        self.best_score = None
        self.running = False
        self.player = QMediaPlayer(self)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.player.mediaStatusChanged.connect(self.media_status_changed)
        self.player.positionChanged.connect(self.position_changed)
        self.player.errorOccurred.connect(self.finish)
        self.sink.videoFrameChanged.connect(self.consider_frame)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.finish)

    def start(self, path):
        self.running = True
        self.timeout.start(5000)
        self.player.setSource(QUrl.fromLocalFile(str(path)))

    def media_status_changed(self, status):
        if not self.running:
            return
        if status == QMediaPlayer.MediaStatus.LoadedMedia and self.stop_position is None:
            center = min(self.timestamp, self.player.duration())
            # Review may have captured the last displayed frame during playback.
            self.stop_position = center + 220
            self.player.setPosition(max(0, center - 220))
            self.player.play()
        elif status in (QMediaPlayer.MediaStatus.EndOfMedia, QMediaPlayer.MediaStatus.InvalidMedia):
            self.finish()

    def position_changed(self, position):
        if self.running and self.stop_position is not None and position >= self.stop_position:
            self.finish()

    def consider_frame(self, frame):
        if not self.running or self.stop_position is None or not frame.isValid():
            return
        try:
            image = capture_image(frame)
        except ValueError:
            return
        if image.size() != self.reference_size:
            return
        # Most of the underlying frame must agree, even with ink covering parts of it.
        sample = frame_signature(image)
        close = sum(abs(original - recovered) <= 8 for original, recovered in zip(self.reference, sample))
        if close < len(self.reference) * 0.85:
            return
        error = sum(min(abs(original - recovered), 24) for original, recovered in zip(self.reference, sample))
        score = (close, -error, -abs(self.player.position() - self.timestamp))
        if self.best_score is None or score > self.best_score:
            self.best_score = score
            self.best_match = image

    def cancel(self):
        if not self.running:
            return
        self.running = False
        self.timeout.stop()
        self.player.stop()
        self.player.setSource(QUrl())

    def finish(self):
        if self.running:
            self.cancel()
            self.finished.emit(self.best_match)
