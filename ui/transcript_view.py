from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QScrollArea, QLabel, QFrame, QHBoxLayout,
)
from PySide6.QtCore import Qt, Signal

from storage.database import Database
from storage.models import Segment, Word


# Speaker colors (Catppuccin Mocha palette)
SPEAKER_COLORS = [
    "#89b4fa",  # blue
    "#f38ba8",  # red
    "#a6e3a1",  # green
    "#f9e2af",  # yellow
    "#cba6f7",  # mauve
    "#89dceb",  # sky
    "#fab387",  # peach
    "#f5c2e7",  # pink
]


class SegmentWidget(QFrame):
    word_clicked = Signal(float)

    def __init__(self, segment: Segment, color: str, db: Database, words: list[Word] | None = None):
        super().__init__()
        self.segment = segment
        self.db = db
        self._words = words or []
        self._build_ui(color)

    def _build_ui(self, color: str):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(2)

        # Header: speaker + timestamp
        header = QHBoxLayout()

        self.speaker_label = QLabel(self.segment.speaker)
        self.speaker_label.setObjectName("speaker_label")
        self.speaker_label.setStyleSheet(f"color: {color}; font-weight: bold;")
        self.speaker_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speaker_label.mousePressEvent = lambda e: self._rename_speaker()
        header.addWidget(self.speaker_label)

        time_str = self._format_time(self.segment.start_time)
        time_label = QLabel(time_str)
        time_label.setObjectName("timestamp_label")
        header.addWidget(time_label)

        header.addStretch()
        layout.addLayout(header)

        # Text: QLabel with clickable word links, or plain QLabel
        if self._words:
            html_parts = []
            for w in self._words:
                html_parts.append(
                    f'<a href="seek:{w.start_time:.3f}" '
                    f'style="color:#cdd6f4; text-decoration:none;">{w.word}</a>'
                )
            html = f'<span style="font-size:13px; line-height:1.5;">{" ".join(html_parts)}</span>'

            text_label = QLabel(html)
            text_label.setObjectName("segment_text")
            text_label.setWordWrap(True)
            text_label.setTextFormat(Qt.TextFormat.RichText)
            text_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextBrowserInteraction
            )
            text_label.setOpenExternalLinks(False)
            text_label.linkActivated.connect(self._on_link_activated)
            layout.addWidget(text_label)
        else:
            text_label = QLabel(self.segment.text)
            text_label.setObjectName("segment_text")
            text_label.setWordWrap(True)
            text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(text_label)

    def _on_link_activated(self, url_str: str):
        if url_str.startswith("seek:"):
            try:
                timestamp = float(url_str[5:])
                self.word_clicked.emit(timestamp)
            except ValueError:
                pass

    def _format_time(self, seconds: float) -> str:
        m = int(seconds) // 60
        s = int(seconds) % 60
        return f"{m:02d}:{s:02d}"

    def _rename_speaker(self):
        from PySide6.QtWidgets import QInputDialog
        new_name, ok = QInputDialog.getText(
            self, "Переименовать спикера",
            "Новое имя:", text=self.segment.speaker,
        )
        if ok and new_name.strip():
            self.db.rename_speaker(
                self.segment.recording_id,
                self.segment.speaker,
                new_name.strip(),
            )
            # Refresh parent
            parent = self.parent()
            while parent and not isinstance(parent, TranscriptView):
                parent = parent.parent()
            if parent:
                parent.load_recording(self.segment.recording_id)


class TranscriptView(QWidget):
    word_clicked = Signal(float)

    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.setObjectName("transcript_area")
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(8, 8, 8, 8)
        self.content_layout.setSpacing(2)
        self.content_layout.addStretch()

        self.scroll_area.setWidget(self.content)
        layout.addWidget(self.scroll_area)

    def load_recording(self, recording_id: int):
        # Clear
        while self.content_layout.count():
            item = self.content_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        segments = self.db.get_segments(recording_id)

        if not segments:
            rec = self.db.get_recording(recording_id)
            if rec and rec.status == "processing":
                label = QLabel("Обработка записи...")
            else:
                label = QLabel("Транскрипт пуст")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet("color: #6c7086; font-size: 14px; padding: 40px;")
            self.content_layout.addWidget(label)
            self.content_layout.addStretch()
            return

        # Load words for this recording
        words_by_segment = self.db.get_words_by_recording(recording_id)

        # Assign colors to speakers
        speakers = list(dict.fromkeys(s.speaker for s in segments))
        speaker_colors = {}
        for i, sp in enumerate(speakers):
            speaker_colors[sp] = SPEAKER_COLORS[i % len(SPEAKER_COLORS)]

        for seg in segments:
            color = speaker_colors.get(seg.speaker, "#cdd6f4")
            seg_words = words_by_segment.get(seg.id, [])
            widget = SegmentWidget(seg, color, self.db, words=seg_words)
            widget.word_clicked.connect(self.word_clicked)
            self.content_layout.addWidget(widget)

        self.content_layout.addStretch()
