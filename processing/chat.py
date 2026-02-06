import json
import requests
from typing import Generator

from storage.database import Database

OLLAMA_URL = "http://localhost:11434"

SYSTEM_PROMPT = """Ты — ассистент для анализа записей встреч. Отвечай на русском языке.

Ниже приведён транскрипт встречи с указанием спикеров и результаты анализа.
Отвечай на вопросы пользователя ТОЛЬКО на основе информации из транскрипта.
Если в транскрипте нет информации для ответа на вопрос — скажи об этом.
Будь точен, цитируй спикеров когда уместно."""


class ChatService:
    def __init__(self, db: Database, model: str = "qwen2.5:7b-instruct-q6_K"):
        self.db = db
        self.model = model

    def ask_streaming(self, recording_id: int, question: str) -> Generator[str, None, None]:
        """Ask a question about a recording, streaming the response token by token."""
        context = self._build_context(recording_id)
        history = self._build_history(recording_id)

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT + "\n\n" + context},
        ]
        messages.extend(history)
        messages.append({"role": "user", "content": question})

        try:
            resp = requests.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "stream": True,
                    "options": {
                        "temperature": 0.4,
                        "num_predict": 1024,
                    },
                },
                stream=True,
                timeout=120,
            )
            resp.raise_for_status()

            for line in resp.iter_lines():
                if line:
                    data = json.loads(line)
                    token = data.get("message", {}).get("content", "")
                    if token:
                        yield token
                    if data.get("done", False):
                        break

        except Exception as e:
            yield f"\n\n[Ошибка: {e}]"

    def _build_context(self, recording_id: int) -> str:
        """Build context from transcript segments and analysis."""
        parts = []

        # Transcript
        segments = self.db.get_segments(recording_id)
        if segments:
            parts.append("=== ТРАНСКРИПТ ВСТРЕЧИ ===")
            for seg in segments:
                m = int(seg.start_time) // 60
                s = int(seg.start_time) % 60
                parts.append(f"[{m:02d}:{s:02d}] {seg.speaker}: {seg.text}")

        # Analysis
        analysis = self.db.get_analysis(recording_id)
        if analysis:
            parts.append("\n=== АНАЛИЗ ===")
            if analysis.summary:
                parts.append(f"Саммари: {analysis.summary}")

            try:
                topics = json.loads(analysis.topics)
                if topics:
                    parts.append(f"Темы: {', '.join(topics)}")
            except (json.JSONDecodeError, TypeError):
                pass

            try:
                decisions = json.loads(analysis.decisions)
                if decisions:
                    parts.append("Решения:")
                    for d in decisions:
                        parts.append(f"  - {d}")
            except (json.JSONDecodeError, TypeError):
                pass

            try:
                items = json.loads(analysis.action_items)
                if items:
                    parts.append("Action items:")
                    for item in items:
                        if isinstance(item, dict):
                            parts.append(f"  - {item.get('who', '?')}: {item.get('what', '?')}")
                        else:
                            parts.append(f"  - {item}")
            except (json.JSONDecodeError, TypeError):
                pass

        # Check total length — if too long, truncate transcript
        full_text = "\n".join(parts)
        # Rough estimate: 1 token ~ 4 chars for Russian, limit to ~20K tokens
        if len(full_text) > 80000:
            # Keep analysis + first/last segments
            truncated = parts[:1]  # header
            seg_parts = [p for p in parts if p.startswith("[")]
            if len(seg_parts) > 200:
                truncated.extend(seg_parts[:100])
                truncated.append("... [транскрипт сокращён] ...")
                truncated.extend(seg_parts[-100:])
            else:
                truncated.extend(seg_parts)
            # Add analysis parts
            analysis_start = next((i for i, p in enumerate(parts) if "=== АНАЛИЗ ===" in p), None)
            if analysis_start:
                truncated.extend(parts[analysis_start:])
            full_text = "\n".join(truncated)

        return full_text

    def _build_history(self, recording_id: int) -> list[dict]:
        """Build chat history for Ollama messages format."""
        history = self.db.get_chat_history(recording_id)
        # Keep last 10 messages to avoid context overflow
        recent = history[-10:] if len(history) > 10 else history
        return [{"role": msg.role, "content": msg.message} for msg in recent]
