import sys

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QPushButton, QLabel, QComboBox, QProgressBar,
)
from PySide6.QtCore import Signal, QTimer, Qt
from PySide6.QtGui import QShortcut, QKeySequence

from datetime import datetime
from storage.database import Database
from storage.models import Recording
from platform_utils import get_recordings_dir


class RecordingPanel(QWidget):
    recording_finished = Signal(int)  # recording_id
    status_changed = Signal(str)

    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.is_recording = False
        self.recorder = None
        self.current_recording_id = None
        self.elapsed_seconds = 0
        self._build_ui()

        # Timer for elapsed time
        self.timer = QTimer()
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)

        # Hotkey Ctrl+R (Cmd+R on macOS)
        modifier = "Meta" if sys.platform == "darwin" else "Ctrl"
        shortcut = QShortcut(QKeySequence(f"{modifier}+R"), self)
        shortcut.activated.connect(self._toggle_recording)

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)

        self.rec_button = QPushButton("Начать запись")
        self.rec_button.setObjectName("rec_button")
        self.rec_button.setFixedWidth(140)
        self.rec_button.setFixedHeight(28)
        self.rec_button.clicked.connect(self._toggle_recording)
        layout.addWidget(self.rec_button)

        self.timer_label = QLabel("00:00:00")
        self.timer_label.setObjectName("rec_timer")
        layout.addWidget(self.timer_label)

        layout.addStretch()

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(200)
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(False)
        layout.addWidget(self.progress_bar)

        self.progress_label = QLabel("")
        self.progress_label.setVisible(False)
        layout.addWidget(self.progress_label)

    def _toggle_recording(self):
        if self.is_recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self):
        from audio.recorder import AudioRecorder

        rec_dir = get_recordings_dir()
        rec_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.audio_dir = rec_dir / timestamp
        self.audio_dir.mkdir(parents=True, exist_ok=True)

        # Create DB record
        rec = Recording(
            title=f"Запись {datetime.now().strftime('%d.%m.%Y %H:%M')}",
            created_at=datetime.now(),
            audio_path=str(self.audio_dir),
            status="recording",
        )
        self.current_recording_id = self.db.create_recording(rec)

        # Start audio recorder (with saved devices if configured)
        mic_device = None
        mic_setting = self.db.get_setting("mic_device", "")
        if mic_setting:
            try:
                mic_device = int(mic_setting)
            except ValueError:
                pass

        system_device = None
        sys_setting = self.db.get_setting("system_device", "")
        if sys_setting:
            try:
                system_device = int(sys_setting)
            except ValueError:
                pass

        self.recorder = AudioRecorder(str(self.audio_dir), mic_device=mic_device, system_device=system_device)
        self.recorder.start()

        self.is_recording = True
        self.elapsed_seconds = 0
        self.rec_button.setText("Остановить")
        self.rec_button.setProperty("recording", "true")
        self.rec_button.style().unpolish(self.rec_button)
        self.rec_button.style().polish(self.rec_button)
        self.timer_label.setProperty("recording", "true")
        self.timer_label.style().unpolish(self.timer_label)
        self.timer_label.style().polish(self.timer_label)
        self.timer.start()
        self.status_changed.emit("Запись...")

    def _stop_recording(self):
        self.timer.stop()
        self.is_recording = False

        self.rec_button.setText("Начать запись")
        self.rec_button.setProperty("recording", "false")
        self.rec_button.style().unpolish(self.rec_button)
        self.rec_button.style().polish(self.rec_button)
        self.timer_label.setProperty("recording", "false")
        self.timer_label.style().unpolish(self.timer_label)
        self.timer_label.style().polish(self.timer_label)

        if self.recorder:
            self.recorder.stop()
            self.recorder = None

        # Update DB
        rec = self.db.get_recording(self.current_recording_id)
        if rec:
            rec.duration = self.elapsed_seconds
            rec.status = "processing"
            self.db.update_recording(rec)

        self.status_changed.emit("Обработка записи...")
        self._start_processing(self.current_recording_id)

    def _start_processing(self, recording_id: int):
        from processing.pipeline import ProcessingPipeline

        # Guard against double pipeline launch
        if hasattr(self, 'pipeline') and self.pipeline and self.pipeline.isRunning():
            return

        self.progress_bar.setVisible(True)
        self.progress_label.setVisible(True)
        self.progress_bar.setRange(0, 0)  # indeterminate

        self.pipeline = ProcessingPipeline(self.db, recording_id)
        self.pipeline.progress.connect(self._on_progress)
        self.pipeline.finished.connect(self._on_processing_finished)
        self.pipeline.error.connect(self._on_processing_error)
        self.pipeline.start()

    def _on_progress(self, stage: str, percent: int):
        self.progress_label.setText(stage)
        if percent >= 0:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(percent)
        else:
            self.progress_bar.setRange(0, 0)
        self.status_changed.emit(stage)

    def _on_processing_finished(self, recording_id: int):
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self.status_changed.emit("Готов")
        self.recording_finished.emit(recording_id)

    def _on_processing_error(self, error_msg: str):
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        self.status_changed.emit(f"Ошибка: {error_msg}")

    def _tick(self):
        self.elapsed_seconds += 1
        h = self.elapsed_seconds // 3600
        m = (self.elapsed_seconds % 3600) // 60
        s = self.elapsed_seconds % 60
        self.timer_label.setText(f"{h:02d}:{m:02d}:{s:02d}")
