from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QSplitter,
    QStatusBar, QLabel,
)
from PySide6.QtCore import Qt

from storage.database import Database
from ui.recording_panel import RecordingPanel
from ui.recordings_list import RecordingsList
from ui.transcript_view import TranscriptView
from ui.analysis_view import AnalysisView
from ui.chat_widget import ChatWidget
from ui.audio_player import AudioPlayerWidget


class MainWindow(QMainWindow):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.current_recording_id = None
        self.setWindowTitle("MeetScribe")
        self.setMinimumSize(1100, 700)
        self.resize(1400, 850)
        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Recording panel (top, compact)
        self.recording_panel = RecordingPanel(self.db)
        self.recording_panel.setObjectName("recording_panel")
        self.recording_panel.setFixedHeight(36)
        root_layout.addWidget(self.recording_panel)

        # Main splitter: sidebar | content
        main_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left sidebar — recordings list
        self.recordings_list = RecordingsList(self.db)
        self.recordings_list.setObjectName("sidebar")
        self.recordings_list.setMinimumWidth(240)
        self.recordings_list.setMaximumWidth(400)
        main_splitter.addWidget(self.recordings_list)

        # Center area: tabs + player (vertical split)
        center_splitter = QSplitter(Qt.Orientation.Vertical)

        # Content area with tabs
        from PySide6.QtWidgets import QTabWidget
        self.tabs = QTabWidget()
        self.transcript_view = TranscriptView(self.db)
        self.analysis_view = AnalysisView(self.db)
        self.tabs.addTab(self.transcript_view, "Транскрипт")
        self.tabs.addTab(self.analysis_view, "Анализ")
        center_splitter.addWidget(self.tabs)

        # Audio player (below tabs)
        self.audio_player = AudioPlayerWidget()
        center_splitter.addWidget(self.audio_player)

        center_splitter.setStretchFactor(0, 1)
        center_splitter.setStretchFactor(1, 0)

        main_splitter.addWidget(center_splitter)

        # Chat widget (right column)
        self.chat_widget = ChatWidget(self.db)
        self.chat_widget.setObjectName("chat_container")
        self.chat_widget.setMinimumWidth(280)
        self.chat_widget.setMaximumWidth(450)
        main_splitter.addWidget(self.chat_widget)

        main_splitter.setStretchFactor(0, 0)
        main_splitter.setStretchFactor(1, 3)
        main_splitter.setStretchFactor(2, 1)

        root_layout.addWidget(main_splitter)

        # Status bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_label = QLabel("Готов")
        self.status_bar.addWidget(self.status_label)

    def _connect_signals(self):
        self.recordings_list.recording_selected.connect(self._on_recording_selected)
        self.recording_panel.recording_finished.connect(self._on_recording_finished)
        self.recording_panel.status_changed.connect(self._on_status_changed)
        self.transcript_view.word_clicked.connect(self.audio_player.seek_to)
        self.recordings_list.retranscribe_requested.connect(self._on_retranscribe)
        self.recordings_list.reanalyze_requested.connect(self._on_reanalyze)

    def _on_recording_selected(self, recording_id: int):
        self.current_recording_id = recording_id
        self.transcript_view.load_recording(recording_id)
        self.analysis_view.load_recording(recording_id)
        self.chat_widget.load_recording(recording_id)

        # Load audio into player
        rec = self.db.get_recording(recording_id)
        if rec and rec.audio_path:
            from pathlib import Path
            mix_path = Path(rec.audio_path) / "mix.wav"
            if mix_path.exists():
                self.audio_player.load_audio(str(mix_path))

    def _on_recording_finished(self, recording_id: int):
        self.recordings_list.refresh()
        self._on_recording_selected(recording_id)

    def _on_status_changed(self, status: str):
        self.status_label.setText(status)

    def _on_retranscribe(self, recording_id: int):
        """Re-run full pipeline (transcription + diarization + analysis)."""
        rec = self.db.get_recording(recording_id)
        if not rec:
            return
        # Clear old data
        self.db.delete_segments(recording_id)
        self.db.delete_analysis(recording_id)
        rec.status = "processing"
        self.db.update_recording(rec)
        self.recordings_list.refresh()

        from processing.pipeline import ProcessingPipeline
        self._pipeline = ProcessingPipeline(self.db, recording_id)
        self._pipeline.progress.connect(lambda msg, _: self.status_label.setText(msg))
        self._pipeline.finished.connect(self._on_pipeline_done)
        self._pipeline.error.connect(lambda err: self.status_label.setText(f"Ошибка: {err}"))
        self._pipeline.start()
        self.status_label.setText("Перетранскрибация...")

    def _on_reanalyze(self, recording_id: int):
        """Re-run only the AI analysis on existing segments."""
        from processing.pipeline import ReanalyzePipeline
        self._pipeline = ReanalyzePipeline(self.db, recording_id)
        self._pipeline.progress.connect(lambda msg, _: self.status_label.setText(msg))
        self._pipeline.finished.connect(self._on_pipeline_done)
        self._pipeline.error.connect(lambda err: self.status_label.setText(f"Ошибка: {err}"))
        self._pipeline.start()
        self.status_label.setText("Перегенерация анализа...")

    def _on_pipeline_done(self, recording_id: int):
        self.recordings_list.refresh()
        self._on_recording_selected(recording_id)
        self.status_label.setText("Готово")
