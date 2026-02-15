import sqlite3
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from storage.models import Recording, Segment, Analysis, ChatMessage, Word
from platform_utils import get_data_dir

DB_DIR = get_data_dir()
DB_PATH = DB_DIR / "meetscribe.db"


class Database:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._create_tables()

    def _create_tables(self):
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS recordings (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                title       TEXT NOT NULL DEFAULT '',
                created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                duration    REAL NOT NULL DEFAULT 0.0,
                audio_path  TEXT NOT NULL DEFAULT '',
                status      TEXT NOT NULL DEFAULT 'recording'
            );

            CREATE TABLE IF NOT EXISTS segments (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                recording_id INTEGER NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
                speaker      TEXT NOT NULL DEFAULT '',
                start_time   REAL NOT NULL DEFAULT 0.0,
                end_time     REAL NOT NULL DEFAULT 0.0,
                text         TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS analysis (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                recording_id INTEGER NOT NULL UNIQUE REFERENCES recordings(id) ON DELETE CASCADE,
                summary      TEXT NOT NULL DEFAULT '',
                topics       TEXT NOT NULL DEFAULT '[]',
                decisions    TEXT NOT NULL DEFAULT '[]',
                action_items TEXT NOT NULL DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS chat_history (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                recording_id INTEGER NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
                role         TEXT NOT NULL DEFAULT '',
                message      TEXT NOT NULL DEFAULT '',
                created_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS words (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                segment_id INTEGER NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
                word       TEXT NOT NULL DEFAULT '',
                start_time REAL NOT NULL DEFAULT 0.0,
                end_time   REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT ''
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS segments_fts USING fts5(
                text,
                content='segments',
                content_rowid='id'
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS analysis_fts USING fts5(
                summary,
                topics,
                decisions,
                action_items,
                content='analysis',
                content_rowid='id'
            );
        """)

        # FTS triggers
        for trigger_sql in [
            """CREATE TRIGGER IF NOT EXISTS segments_ai AFTER INSERT ON segments BEGIN
                INSERT INTO segments_fts(rowid, text) VALUES (new.id, new.text);
            END""",
            """CREATE TRIGGER IF NOT EXISTS segments_ad AFTER DELETE ON segments BEGIN
                INSERT INTO segments_fts(segments_fts, rowid, text) VALUES('delete', old.id, old.text);
            END""",
            """CREATE TRIGGER IF NOT EXISTS segments_au AFTER UPDATE ON segments BEGIN
                INSERT INTO segments_fts(segments_fts, rowid, text) VALUES('delete', old.id, old.text);
                INSERT INTO segments_fts(rowid, text) VALUES (new.id, new.text);
            END""",
            """CREATE TRIGGER IF NOT EXISTS analysis_ai AFTER INSERT ON analysis BEGIN
                INSERT INTO analysis_fts(rowid, summary, topics, decisions, action_items)
                VALUES (new.id, new.summary, new.topics, new.decisions, new.action_items);
            END""",
            """CREATE TRIGGER IF NOT EXISTS analysis_ad AFTER DELETE ON analysis BEGIN
                INSERT INTO analysis_fts(analysis_fts, rowid, summary, topics, decisions, action_items)
                VALUES('delete', old.id, old.summary, old.topics, old.decisions, old.action_items);
            END""",
            """CREATE TRIGGER IF NOT EXISTS analysis_au AFTER UPDATE ON analysis BEGIN
                INSERT INTO analysis_fts(analysis_fts, rowid, summary, topics, decisions, action_items)
                VALUES('delete', old.id, old.summary, old.topics, old.decisions, old.action_items);
                INSERT INTO analysis_fts(rowid, summary, topics, decisions, action_items)
                VALUES (new.id, new.summary, new.topics, new.decisions, new.action_items);
            END""",
        ]:
            self.conn.execute(trigger_sql)

        self.conn.commit()

    # ── Recordings ──

    def create_recording(self, rec: Recording) -> int:
        cur = self.conn.execute(
            "INSERT INTO recordings (title, created_at, duration, audio_path, status) VALUES (?, ?, ?, ?, ?)",
            (rec.title, rec.created_at.isoformat(), rec.duration, rec.audio_path, rec.status),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_recording(self, rec_id: int) -> Optional[Recording]:
        row = self.conn.execute("SELECT * FROM recordings WHERE id = ?", (rec_id,)).fetchone()
        if not row:
            return None
        return Recording(
            id=row["id"], title=row["title"],
            created_at=datetime.fromisoformat(row["created_at"]),
            duration=row["duration"], audio_path=row["audio_path"], status=row["status"],
        )

    def get_all_recordings(self) -> list[Recording]:
        rows = self.conn.execute("SELECT * FROM recordings ORDER BY created_at DESC").fetchall()
        return [
            Recording(
                id=r["id"], title=r["title"],
                created_at=datetime.fromisoformat(r["created_at"]),
                duration=r["duration"], audio_path=r["audio_path"], status=r["status"],
            )
            for r in rows
        ]

    def update_recording(self, rec: Recording):
        self.conn.execute(
            "UPDATE recordings SET title=?, duration=?, audio_path=?, status=? WHERE id=?",
            (rec.title, rec.duration, rec.audio_path, rec.status, rec.id),
        )
        self.conn.commit()

    def delete_recording(self, rec_id: int):
        self.conn.execute("DELETE FROM recordings WHERE id = ?", (rec_id,))
        self.conn.commit()

    # ── Segments ──

    def insert_segments(self, segments: list[Segment]):
        self.conn.executemany(
            "INSERT INTO segments (recording_id, speaker, start_time, end_time, text) VALUES (?, ?, ?, ?, ?)",
            [(s.recording_id, s.speaker, s.start_time, s.end_time, s.text) for s in segments],
        )
        self.conn.commit()

    def get_segments(self, recording_id: int) -> list[Segment]:
        rows = self.conn.execute(
            "SELECT * FROM segments WHERE recording_id = ? ORDER BY start_time", (recording_id,)
        ).fetchall()
        return [
            Segment(id=r["id"], recording_id=r["recording_id"], speaker=r["speaker"],
                    start_time=r["start_time"], end_time=r["end_time"], text=r["text"])
            for r in rows
        ]

    def insert_segments_with_words(self, recording_id: int, diarized_segments):
        """Insert segments and their words in a single transaction."""
        cur = self.conn.cursor()
        try:
            for seg in diarized_segments:
                cur.execute(
                    "INSERT INTO segments (recording_id, speaker, start_time, end_time, text) VALUES (?, ?, ?, ?, ?)",
                    (recording_id, seg.speaker, seg.start, seg.end, seg.text),
                )
                segment_id = cur.lastrowid

                if hasattr(seg, 'words') and seg.words:
                    cur.executemany(
                        "INSERT INTO words (segment_id, word, start_time, end_time) VALUES (?, ?, ?, ?)",
                        [(segment_id, w.word, w.start, w.end) for w in seg.words],
                    )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def get_words_by_recording(self, recording_id: int) -> dict[int, list[Word]]:
        """Get all words grouped by segment_id for a recording (single query, no N+1)."""
        rows = self.conn.execute(
            """SELECT w.id, w.segment_id, w.word, w.start_time, w.end_time
               FROM words w
               JOIN segments s ON s.id = w.segment_id
               WHERE s.recording_id = ?
               ORDER BY w.segment_id, w.start_time""",
            (recording_id,),
        ).fetchall()

        result: dict[int, list[Word]] = {}
        for r in rows:
            word = Word(
                id=r["id"], segment_id=r["segment_id"],
                word=r["word"], start_time=r["start_time"], end_time=r["end_time"],
            )
            result.setdefault(r["segment_id"], []).append(word)
        return result

    def rename_speaker(self, recording_id: int, old_name: str, new_name: str):
        self.conn.execute(
            "UPDATE segments SET speaker = ? WHERE recording_id = ? AND speaker = ?",
            (new_name, recording_id, old_name),
        )
        self.conn.commit()

    def delete_segments(self, recording_id: int):
        """Delete all segments and their words for a recording."""
        self.conn.execute("DELETE FROM segments WHERE recording_id = ?", (recording_id,))
        self.conn.commit()

    def delete_analysis(self, recording_id: int):
        """Delete analysis for a recording."""
        self.conn.execute("DELETE FROM analysis WHERE recording_id = ?", (recording_id,))
        self.conn.commit()

    # ── Analysis ──

    def save_analysis(self, analysis: Analysis):
        self.conn.execute(
            """INSERT INTO analysis (recording_id, summary, topics, decisions, action_items)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(recording_id) DO UPDATE SET
               summary=excluded.summary, topics=excluded.topics,
               decisions=excluded.decisions, action_items=excluded.action_items""",
            (analysis.recording_id, analysis.summary, analysis.topics,
             analysis.decisions, analysis.action_items),
        )
        self.conn.commit()

    def get_analysis(self, recording_id: int) -> Optional[Analysis]:
        row = self.conn.execute(
            "SELECT * FROM analysis WHERE recording_id = ?", (recording_id,)
        ).fetchone()
        if not row:
            return None
        return Analysis(
            id=row["id"], recording_id=row["recording_id"], summary=row["summary"],
            topics=row["topics"], decisions=row["decisions"], action_items=row["action_items"],
        )

    # ── Chat History ──

    def add_chat_message(self, msg: ChatMessage):
        self.conn.execute(
            "INSERT INTO chat_history (recording_id, role, message, created_at) VALUES (?, ?, ?, ?)",
            (msg.recording_id, msg.role, msg.message, msg.created_at.isoformat()),
        )
        self.conn.commit()

    def get_chat_history(self, recording_id: int) -> list[ChatMessage]:
        rows = self.conn.execute(
            "SELECT * FROM chat_history WHERE recording_id = ? ORDER BY created_at",
            (recording_id,),
        ).fetchall()
        return [
            ChatMessage(id=r["id"], recording_id=r["recording_id"], role=r["role"],
                        message=r["message"], created_at=datetime.fromisoformat(r["created_at"]))
            for r in rows
        ]

    def clear_chat_history(self, recording_id: int):
        self.conn.execute("DELETE FROM chat_history WHERE recording_id = ?", (recording_id,))
        self.conn.commit()

    # ── Search ──

    def search(self, query: str) -> list[int]:
        """Search across segments and analysis, return unique recording IDs."""
        recording_ids = set()

        # Search in segments
        rows = self.conn.execute(
            """SELECT DISTINCT s.recording_id FROM segments s
               JOIN segments_fts ON segments_fts.rowid = s.id
               WHERE segments_fts MATCH ?""",
            (query,),
        ).fetchall()
        for r in rows:
            recording_ids.add(r["recording_id"])

        # Search in analysis
        rows = self.conn.execute(
            """SELECT DISTINCT a.recording_id FROM analysis a
               JOIN analysis_fts ON analysis_fts.rowid = a.id
               WHERE analysis_fts MATCH ?""",
            (query,),
        ).fetchall()
        for r in rows:
            recording_ids.add(r["recording_id"])

        return list(recording_ids)

    # ── Settings ──

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str):
        self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    def close(self):
        self.conn.close()
