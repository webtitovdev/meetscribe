import json
import traceback
from pathlib import Path
from PySide6.QtCore import QThread, Signal

from storage.database import Database
from storage.models import Analysis
from processing.model_manager import ModelManager
from processing.transcriber import TranscriptionService
from processing.diarizer import DiarizationService
from processing.analyzer import AnalysisService


class ReanalyzePipeline(QThread):
    """Re-run only the AI analysis on existing transcript segments."""
    progress = Signal(str, int)
    finished = Signal(int)
    error = Signal(str)

    def __init__(self, db: Database, recording_id: int):
        super().__init__()
        self.db = db
        self.recording_id = recording_id

    def run(self):
        try:
            segments = self.db.get_segments(self.recording_id)
            if not segments:
                self.error.emit("Нет сегментов для анализа")
                return

            self.progress.emit("Генерация саммари...", -1)

            from processing.diarizer import DiarizedSegment
            diarized = [
                DiarizedSegment(start=s.start_time, end=s.end_time, speaker=s.speaker, text=s.text, words=[])
                for s in segments
            ]

            analyzer = AnalysisService()
            result = analyzer.analyze(diarized)

            analysis = Analysis(
                recording_id=self.recording_id,
                summary=result.summary,
                topics=json.dumps(result.topics, ensure_ascii=False),
                decisions=json.dumps(result.decisions, ensure_ascii=False),
                action_items=json.dumps(result.action_items, ensure_ascii=False),
            )
            self.db.save_analysis(analysis)

            self.progress.emit("Анализ обновлён", 100)
            self.finished.emit(self.recording_id)

        except Exception as e:
            traceback.print_exc()
            self.error.emit(str(e))


class ProcessingPipeline(QThread):
    """Background pipeline: transcribe -> diarize -> analyze."""
    progress = Signal(str, int)    # (stage_name, percent) — percent=-1 for indeterminate
    finished = Signal(int)          # recording_id
    error = Signal(str)             # error message

    def __init__(self, db: Database, recording_id: int):
        super().__init__()
        self.db = db
        self.recording_id = recording_id

    def run(self):
        try:
            rec = self.db.get_recording(self.recording_id)
            if not rec:
                self.error.emit("Запись не найдена")
                return

            audio_dir = Path(rec.audio_path)
            mix_path = str(audio_dir / "mix.wav")

            if not Path(mix_path).exists():
                self.error.emit("Аудиофайл не найден")
                return

            manager = ModelManager()

            # Unload LLM before loading Whisper to free GPU memory
            from processing.llm_manager import LlmManager
            LlmManager().unload()

            # Stage 1: Transcription
            self.progress.emit("Транскрибация...", -1)
            transcriber = TranscriptionService()
            transcript_segments = transcriber.transcribe(mix_path)
            print(f"[Pipeline] Transcription produced {len(transcript_segments)} segments")

            if not transcript_segments:
                rec.status = "ready"
                self.db.update_recording(rec)
                self.progress.emit("Нет речи в записи", 100)
                self.finished.emit(self.recording_id)
                return

            # Stage 2: Diarization
            self.progress.emit("Анализ спикеров...", -1)
            try:
                diarizer = DiarizationService()
                diarized = diarizer.diarize_and_merge(mix_path, transcript_segments)
            except Exception as e:
                import traceback as _tb
                print(f"Diarization failed, falling back to single speaker: {e}")
                _tb.print_exc()
                from processing.diarizer import DiarizedSegment
                diarized = [
                    DiarizedSegment(start=s.start, end=s.end, speaker="Speaker 1", text=s.text, words=s.words)
                    for s in transcript_segments
                ]

            # Unload whisper and diarization models
            manager.unload_all()

            # Save segments and words to DB
            self.progress.emit("Сохранение транскрипта...", 50)
            self.db.insert_segments_with_words(self.recording_id, diarized)

            # Generate descriptive title (LLM loads after Whisper is unloaded)
            try:
                transcript_text = "\n".join(s.text for s in transcript_segments)
                title = AnalysisService().generate_title(transcript_text)
                rec.title = title
                self.db.update_recording(rec)
            except Exception as e:
                print(f"Title generation failed, keeping default: {e}")

            # Stage 3: AI Analysis
            self.progress.emit("Генерация саммари...", -1)
            try:
                analyzer = AnalysisService()
                result = analyzer.analyze(diarized)

                analysis = Analysis(
                    recording_id=self.recording_id,
                    summary=result.summary,
                    topics=json.dumps(result.topics, ensure_ascii=False),
                    decisions=json.dumps(result.decisions, ensure_ascii=False),
                    action_items=json.dumps(result.action_items, ensure_ascii=False),
                )
                self.db.save_analysis(analysis)
            except Exception as e:
                print(f"Analysis failed: {e}")
                # Save empty analysis — user can retry later
                analysis = Analysis(
                    recording_id=self.recording_id,
                    summary=f"Ошибка анализа: {e}",
                    topics="[]",
                    decisions="[]",
                    action_items="[]",
                )
                self.db.save_analysis(analysis)

            # Done
            rec.status = "ready"
            self.db.update_recording(rec)
            self.progress.emit("Готово", 100)
            self.finished.emit(self.recording_id)

        except Exception as e:
            traceback.print_exc()
            rec = self.db.get_recording(self.recording_id)
            if rec:
                rec.status = "error"
                self.db.update_recording(rec)
            self.error.emit(str(e))
