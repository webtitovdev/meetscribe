from dataclasses import dataclass, field
from processing.model_manager import ModelManager


@dataclass
class WordTimestamp:
    start: float
    end: float
    word: str


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str
    words: list[WordTimestamp] = field(default_factory=list)


class TranscriptionService:
    def __init__(self):
        self.manager = ModelManager()

    def transcribe(self, audio_path: str, language: str = "ru") -> list[TranscriptSegment]:
        """Transcribe audio file and return list of timed segments."""
        model = self.manager.load_whisper()

        segments_iter, info = model.transcribe(
            audio_path,
            language=language,
            beam_size=5,
            vad_filter=True,
            vad_parameters=dict(
                min_silence_duration_ms=500,
                speech_pad_ms=200,
            ),
            word_timestamps=True,
        )

        segments = []
        for seg in segments_iter:
            words = []
            if seg.words:
                for w in seg.words:
                    words.append(WordTimestamp(
                        start=w.start,
                        end=w.end,
                        word=w.word.strip(),
                    ))

            segments.append(TranscriptSegment(
                start=seg.start,
                end=seg.end,
                text=seg.text.strip(),
                words=words,
            ))
            print(f"[Transcriber] Segment {len(segments)}: "
                  f"[{seg.start:.1f}s-{seg.end:.1f}s] {seg.text.strip()[:80]}")

        print(f"[Transcriber] Total: {len(segments)} segments, "
              f"language={info.language}, prob={info.language_probability:.2f}, "
              f"duration={info.duration:.1f}s")
        return segments
