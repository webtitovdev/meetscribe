from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLineEdit, QScrollArea, QLabel,
    QFrame, QHBoxLayout, QMenu,
)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QAction

from storage.database import Database
from storage.models import Recording


class RecordingCard(QFrame):
    clicked = Signal(int)
    delete_requested = Signal(int)
    rename_requested = Signal(int)
    retranscribe_requested = Signal(int)
    reanalyze_requested = Signal(int)

    def __init__(self, recording: Recording):
        super().__init__()
        self.recording = recording
        self.setObjectName("recording_card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        title = QLabel(self.recording.title or "Без названия")
        title.setObjectName("card_title")
        title.setWordWrap(True)
        layout.addWidget(title)

        # Meta line
        duration = self._format_duration(self.recording.duration)
        date_str = self.recording.created_at.strftime("%d.%m.%Y %H:%M")
        status_map = {
            "recording": "Запись...",
            "processing": "Обработка...",
            "ready": "Готово",
            "error": "Ошибка",
        }
        status = status_map.get(self.recording.status, self.recording.status)

        meta = QLabel(f"{date_str}  |  {duration}  |  {status}")
        meta.setObjectName("card_meta")
        layout.addWidget(meta)

    def _format_duration(self, seconds: float) -> str:
        s = int(seconds)
        if s < 60:
            return f"{s} сек"
        elif s < 3600:
            return f"{s // 60} мин {s % 60} сек"
        else:
            return f"{s // 3600}ч {(s % 3600) // 60}м"

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.recording.id)
        super().mousePressEvent(event)

    def set_selected(self, selected: bool):
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def _show_context_menu(self, pos):
        menu = QMenu(self)
        rename_action = QAction("Переименовать", self)
        rename_action.triggered.connect(lambda: self.rename_requested.emit(self.recording.id))
        menu.addAction(rename_action)

        retranscribe_action = QAction("Перетранскрибировать", self)
        retranscribe_action.triggered.connect(lambda: self.retranscribe_requested.emit(self.recording.id))
        menu.addAction(retranscribe_action)

        reanalyze_action = QAction("Перегенерировать анализ", self)
        reanalyze_action.triggered.connect(lambda: self.reanalyze_requested.emit(self.recording.id))
        menu.addAction(reanalyze_action)

        menu.addSeparator()

        delete_action = QAction("Удалить", self)
        delete_action.triggered.connect(lambda: self.delete_requested.emit(self.recording.id))
        menu.addAction(delete_action)

        menu.exec(self.mapToGlobal(pos))


class RecordingsList(QWidget):
    recording_selected = Signal(int)
    retranscribe_requested = Signal(int)
    reanalyze_requested = Signal(int)

    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.cards: list[RecordingCard] = []
        self.selected_id = None
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("search_input")
        self.search_input.setPlaceholderText("Поиск по записям...")
        self.search_input.textChanged.connect(self._on_search)
        layout.addWidget(self.search_input)

        # Scroll area for cards
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self.cards_container = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(4)
        self.cards_layout.addStretch()

        self.scroll_area.setWidget(self.cards_container)
        layout.addWidget(self.scroll_area)

    def refresh(self):
        # Clear existing cards
        for card in self.cards:
            card.deleteLater()
        self.cards.clear()

        # Remove stretch
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        recordings = self.db.get_all_recordings()
        for rec in recordings:
            card = RecordingCard(rec)
            card.clicked.connect(self._on_card_clicked)
            card.delete_requested.connect(self._on_delete)
            card.rename_requested.connect(self._on_rename)
            card.retranscribe_requested.connect(self.retranscribe_requested)
            card.reanalyze_requested.connect(self.reanalyze_requested)
            self.cards.append(card)
            self.cards_layout.addWidget(card)

        self.cards_layout.addStretch()

        if not recordings:
            empty_label = QLabel("Нет записей\n\nНажмите «Начать запись»\nдля создания первой записи")
            empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_label.setStyleSheet("color: #6c7086; font-size: 14px; padding: 40px;")
            self.cards_layout.insertWidget(0, empty_label)

    def _on_card_clicked(self, recording_id: int):
        self.selected_id = recording_id
        for card in self.cards:
            card.set_selected(card.recording.id == recording_id)
        self.recording_selected.emit(recording_id)

    def _on_search(self, text: str):
        if not text.strip():
            for card in self.cards:
                card.setVisible(True)
            return

        try:
            matching_ids = set(self.db.search(text.strip()))
            for card in self.cards:
                card.setVisible(card.recording.id in matching_ids)
        except Exception:
            # FTS query may fail on special chars, show all
            for card in self.cards:
                card.setVisible(True)

    def _on_delete(self, recording_id: int):
        from PySide6.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self, "Удалить запись",
            "Вы уверены, что хотите удалить эту запись?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            rec = self.db.get_recording(recording_id)
            if rec and rec.audio_path:
                import shutil
                from pathlib import Path
                path = Path(rec.audio_path)
                if path.exists():
                    shutil.rmtree(path, ignore_errors=True)
            self.db.delete_recording(recording_id)
            self.refresh()

    def _on_rename(self, recording_id: int):
        from PySide6.QtWidgets import QInputDialog
        rec = self.db.get_recording(recording_id)
        if not rec:
            return
        new_title, ok = QInputDialog.getText(
            self, "Переименовать", "Новое название:", text=rec.title,
        )
        if ok and new_title.strip():
            rec.title = new_title.strip()
            self.db.update_recording(rec)
            self.refresh()
