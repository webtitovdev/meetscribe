import json
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QScrollArea, QLabel, QFrame, QHBoxLayout,
)
from PySide6.QtCore import Qt

from storage.database import Database


class AnalysisView(QWidget):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(16, 16, 16, 16)
        self.content_layout.setSpacing(12)
        self.content_layout.addStretch()

        self.scroll_area.setWidget(self.content)
        layout.addWidget(self.scroll_area)

    def load_recording(self, recording_id: int):
        # Clear
        while self.content_layout.count():
            item = self.content_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        analysis = self.db.get_analysis(recording_id)

        if not analysis:
            rec = self.db.get_recording(recording_id)
            if rec and rec.status == "processing":
                label = QLabel("Анализ выполняется...")
            else:
                label = QLabel("Анализ недоступен")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet("color: #6c7086; font-size: 14px; padding: 40px;")
            self.content_layout.addWidget(label)
            self.content_layout.addStretch()
            return

        # Summary
        self._add_section("Краткое саммари", analysis.summary)

        # Topics
        try:
            topics = json.loads(analysis.topics)
        except (json.JSONDecodeError, TypeError):
            topics = []

        if topics:
            title = QLabel("Ключевые темы")
            title.setObjectName("analysis_section_title")
            self.content_layout.addWidget(title)

            tags_layout = QHBoxLayout()
            tags_layout.setSpacing(6)
            for topic in topics:
                tag = QLabel(str(topic))
                tag.setObjectName("topic_tag")
                tags_layout.addWidget(tag)
            tags_layout.addStretch()
            tags_container = QWidget()
            tags_container.setLayout(tags_layout)
            self.content_layout.addWidget(tags_container)

        # Decisions
        try:
            decisions = json.loads(analysis.decisions)
        except (json.JSONDecodeError, TypeError):
            decisions = []

        if decisions:
            title = QLabel("Принятые решения")
            title.setObjectName("analysis_section_title")
            self.content_layout.addWidget(title)

            for decision in decisions:
                item = QLabel(f"  {decision}")
                item.setObjectName("decision_item")
                item.setWordWrap(True)
                self.content_layout.addWidget(item)

        # Action items
        try:
            action_items = json.loads(analysis.action_items)
        except (json.JSONDecodeError, TypeError):
            action_items = []

        if action_items:
            title = QLabel("Action Items")
            title.setObjectName("analysis_section_title")
            self.content_layout.addWidget(title)

            for ai_item in action_items:
                if isinstance(ai_item, dict):
                    who = ai_item.get("who", "")
                    what = ai_item.get("what", "")
                    deadline = ai_item.get("deadline", "")
                    text = f"{who}: {what}"
                    if deadline:
                        text += f" (до {deadline})"
                else:
                    text = str(ai_item)

                item = QLabel(text)
                item.setObjectName("action_item")
                item.setWordWrap(True)
                self.content_layout.addWidget(item)

        self.content_layout.addStretch()

    def _add_section(self, title_text: str, content_text: str):
        if not content_text:
            return
        title = QLabel(title_text)
        title.setObjectName("analysis_section_title")
        self.content_layout.addWidget(title)

        content = QLabel(content_text)
        content.setObjectName("analysis_text")
        content.setWordWrap(True)
        content.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.content_layout.addWidget(content)
