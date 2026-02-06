from PySide6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QLabel, QSlider
from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput


class AudioPlayerWidget(QWidget):
    position_changed = Signal(float)  # current position in seconds

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("audio_player")
        self.setFixedHeight(40)

        self._player = QMediaPlayer()
        self._audio_output = QAudioOutput()
        self._player.setAudioOutput(self._audio_output)
        self._audio_output.setVolume(1.0)

        self._duration_ms = 0
        self._slider_pressed = False

        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(8)

        # Play/Pause button
        self.play_btn = QPushButton("\u25B6")
        self.play_btn.setObjectName("play_btn")
        self.play_btn.setFixedSize(32, 32)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.play_btn)

        # Current time
        self.time_label = QLabel("00:00")
        self.time_label.setObjectName("player_time")
        self.time_label.setFixedWidth(40)
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.time_label)

        # Seek slider
        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setObjectName("seek_slider")
        self.seek_slider.setRange(0, 0)
        layout.addWidget(self.seek_slider, 1)

        # Duration
        self.duration_label = QLabel("00:00")
        self.duration_label.setObjectName("player_duration")
        self.duration_label.setFixedWidth(40)
        self.duration_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.duration_label)

    def _connect_signals(self):
        self.play_btn.clicked.connect(self._toggle_play)
        self._player.positionChanged.connect(self._on_position_changed)
        self._player.durationChanged.connect(self._on_duration_changed)
        self._player.playbackStateChanged.connect(self._on_state_changed)
        self.seek_slider.sliderPressed.connect(self._on_slider_pressed)
        self.seek_slider.sliderReleased.connect(self._on_slider_released)
        self.seek_slider.sliderMoved.connect(self._on_slider_moved)

    def load_audio(self, file_path: str):
        self._player.stop()
        self._player.setSource(QUrl.fromLocalFile(file_path))
        self.play_btn.setText("\u25B6")

    def seek_to(self, seconds: float):
        pos_ms = int(seconds * 1000)
        self._player.setPosition(pos_ms)
        if self._player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            self._player.play()

    def _toggle_play(self):
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self._player.play()

    def _on_position_changed(self, position_ms: int):
        if not self._slider_pressed:
            self.seek_slider.setValue(position_ms)
        self.time_label.setText(self._format_time(position_ms))
        self.position_changed.emit(position_ms / 1000.0)

    def _on_duration_changed(self, duration_ms: int):
        self._duration_ms = duration_ms
        self.seek_slider.setRange(0, duration_ms)
        self.duration_label.setText(self._format_time(duration_ms))

    def _on_state_changed(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.play_btn.setText("\u23F8")
        else:
            self.play_btn.setText("\u25B6")

    def _on_slider_pressed(self):
        self._slider_pressed = True

    def _on_slider_released(self):
        self._slider_pressed = False
        self._player.setPosition(self.seek_slider.value())

    def _on_slider_moved(self, position_ms: int):
        self.time_label.setText(self._format_time(position_ms))

    @staticmethod
    def _format_time(ms: int) -> str:
        total_s = ms // 1000
        m = total_s // 60
        s = total_s % 60
        return f"{m:02d}:{s:02d}"
