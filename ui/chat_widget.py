from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
    QScrollArea, QLabel, QFrame,
)
from PySide6.QtCore import Signal, Qt, QThread

from datetime import datetime
from storage.database import Database
from storage.models import ChatMessage


class ChatStreamWorker(QThread):
    token_received = Signal(str)
    finished_signal = Signal(str)
    error_signal = Signal(str)

    def __init__(self, db: Database, recording_id: int, question: str):
        super().__init__()
        self.db = db
        self.recording_id = recording_id
        self.question = question

    def run(self):
        try:
            from processing.chat import ChatService
            service = ChatService(self.db)
            full_response = ""
            for token in service.ask_streaming(self.recording_id, self.question):
                full_response += token
                self.token_received.emit(token)
            self.finished_signal.emit(full_response)
        except Exception as e:
            self.error_signal.emit(str(e))


class MessageBubble(QLabel):
    def __init__(self, text: str, role: str):
        super().__init__(text)
        self.setObjectName(f"{role}_message")
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)


class ChatWidget(QWidget):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.recording_id = None
        self.worker = None
        self.current_bubble = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        # Header
        header = QHBoxLayout()
        title = QLabel("Чат по записи")
        title.setStyleSheet("font-weight: bold; font-size: 13px;")
        header.addWidget(title)
        header.addStretch()

        self.clear_btn = QPushButton("Очистить")
        self.clear_btn.clicked.connect(self._clear_chat)
        header.addWidget(self.clear_btn)
        layout.addLayout(header)

        # Messages area
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setObjectName("chat_messages")

        self.messages_container = QWidget()
        self.messages_layout = QVBoxLayout(self.messages_container)
        self.messages_layout.setContentsMargins(4, 4, 4, 4)
        self.messages_layout.setSpacing(6)
        self.messages_layout.addStretch()

        self.scroll_area.setWidget(self.messages_container)
        layout.addWidget(self.scroll_area)

        # Input area
        input_layout = QHBoxLayout()
        self.input_field = QLineEdit()
        self.input_field.setObjectName("chat_input")
        self.input_field.setPlaceholderText("Задайте вопрос по записи...")
        self.input_field.returnPressed.connect(self._send_message)
        input_layout.addWidget(self.input_field)

        self.send_btn = QPushButton("Отправить")
        self.send_btn.setObjectName("chat_send_btn")
        self.send_btn.clicked.connect(self._send_message)
        input_layout.addWidget(self.send_btn)

        layout.addLayout(input_layout)

    def load_recording(self, recording_id: int):
        self.recording_id = recording_id
        self._clear_messages_ui()

        # Load history
        history = self.db.get_chat_history(recording_id)
        for msg in history:
            self._add_bubble(msg.message, msg.role)

    def _send_message(self):
        text = self.input_field.text().strip()
        if not text or not self.recording_id:
            return
        if self.worker and self.worker.isRunning():
            return

        self.input_field.clear()

        # Save user message
        self.db.add_chat_message(ChatMessage(
            recording_id=self.recording_id,
            role="user",
            message=text,
            created_at=datetime.now(),
        ))
        self._add_bubble(text, "user")

        # Create streaming response bubble
        self.current_bubble = MessageBubble("", "assistant")
        # Insert before stretch
        count = self.messages_layout.count()
        self.messages_layout.insertWidget(count - 1, self.current_bubble)

        # Disable input
        self.input_field.setEnabled(False)
        self.send_btn.setEnabled(False)

        # Start worker
        self.worker = ChatStreamWorker(self.db, self.recording_id, text)
        self.worker.token_received.connect(self._on_token)
        self.worker.finished_signal.connect(self._on_response_finished)
        self.worker.error_signal.connect(self._on_response_error)
        self.worker.start()

    def _on_token(self, token: str):
        if self.current_bubble:
            self.current_bubble.setText(self.current_bubble.text() + token)
            # Auto-scroll
            sb = self.scroll_area.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _on_response_finished(self, full_response: str):
        self.input_field.setEnabled(True)
        self.send_btn.setEnabled(True)
        self.input_field.setFocus()

        # Save assistant message
        self.db.add_chat_message(ChatMessage(
            recording_id=self.recording_id,
            role="assistant",
            message=full_response,
            created_at=datetime.now(),
        ))
        self.current_bubble = None

    def _on_response_error(self, error_msg: str):
        self.input_field.setEnabled(True)
        self.send_btn.setEnabled(True)
        if self.current_bubble:
            self.current_bubble.setText(f"Ошибка: {error_msg}")
            self.current_bubble.setStyleSheet("color: #f38ba8;")
        self.current_bubble = None

    def _add_bubble(self, text: str, role: str):
        bubble = MessageBubble(text, role)
        count = self.messages_layout.count()
        self.messages_layout.insertWidget(count - 1, bubble)
        # Auto-scroll
        sb = self.scroll_area.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _clear_messages_ui(self):
        while self.messages_layout.count():
            item = self.messages_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.messages_layout.addStretch()

    def _clear_chat(self):
        if self.recording_id:
            self.db.clear_chat_history(self.recording_id)
        self._clear_messages_ui()
