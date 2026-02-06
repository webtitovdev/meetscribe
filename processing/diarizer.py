import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from processing.model_manager import ModelManager
from processing.transcriber import TranscriptSegment


@dataclass
class DiarizedSegment:
    start: float
    end: float
    speaker: str
    text: str
    words: list = field(default_factory=list)


def _prepare_wav_16khz_mono(audio_path: str) -> str:
    """Convert audio to 16kHz mono WAV if needed. Returns path to use."""
    import soundfile as sf
    import numpy as np

    data, samplerate = sf.read(audio_path, dtype="float32")

    # Convert stereo to mono
    if data.ndim == 2:
        data = data.mean(axis=1)

    # Resample to 16kHz if needed
    if samplerate != 16000:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(16000, samplerate)
        up = 16000 // g
        down = samplerate // g
        data = resample_poly(data, up, down).astype(np.float32)
        samplerate = 16000

    # Write to temp file
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    sf.write(tmp.name, data, samplerate)
    tmp.close()
    return tmp.name


class DiarizationService:
    def __init__(self):
        self.manager = ModelManager()

    def diarize_and_merge(
        self, audio_path: str, transcript_segments: list[TranscriptSegment]
    ) -> list[DiarizedSegment]:
        """Run speaker diarization and assign speakers to transcript segments."""
        diarizer = self.manager.load_diarization()

        # Convert to 16kHz mono WAV (simple_diarizer requires this)
        converted_path = _prepare_wav_16khz_mono(audio_path)
        try:
            # num_speakers=2 is the reliable default for meetings.
            # Auto-detection (num_speakers=None) requires threshold and
            # can hang on small audio with spectral clustering.
            segments = diarizer.diarize(
                converted_path,
                num_speakers=2,
            )
        finally:
            Path(converted_path).unlink(missing_ok=True)

        # Build speaker timeline: list of (start, end, speaker_label)
        speaker_timeline = []
        for seg in segments:
            speaker_timeline.append((seg["start"], seg["end"], seg["label"]))

        unique_labels = sorted(set(s[2] for s in speaker_timeline))
        print(f"[Diarization] Raw diarizer returned {len(segments)} segments")
        print(f"[Diarization] Speaker timeline: {len(speaker_timeline)} entries, "
              f"unique labels: {unique_labels}")
        for i, (sp_start, sp_end, label) in enumerate(speaker_timeline):
            print(f"  [Diarization]   seg#{i}: "
                  f"label={label} [{sp_start:.2f}s - {sp_end:.2f}s] "
                  f"dur={sp_end - sp_start:.2f}s")

        # Assign speaker to each transcript segment by maximum overlap
        result = []
        for idx, seg in enumerate(transcript_segments):
            best_speaker = 0
            best_overlap = 0.0

            for sp_start, sp_end, label in speaker_timeline:
                overlap_start = max(seg.start, sp_start)
                overlap_end = min(seg.end, sp_end)
                overlap = max(0.0, overlap_end - overlap_start)

                if overlap > best_overlap:
                    best_overlap = overlap
                    best_speaker = label

            speaker_name = f"Speaker {int(best_speaker) + 1}"

            print(f"  [Diarization] transcript#{idx}: "
                  f"[{seg.start:.2f}s-{seg.end:.2f}s] "
                  f"-> {speaker_name} (overlap={best_overlap:.3f}s) "
                  f"text={seg.text[:60]!r}{'...' if len(seg.text) > 60 else ''}")

            result.append(DiarizedSegment(
                start=seg.start,
                end=seg.end,
                speaker=speaker_name,
                text=seg.text,
                words=seg.words,
            ))

        speaker_counts = {}
        for r in result:
            speaker_counts[r.speaker] = speaker_counts.get(r.speaker, 0) + 1
        print(f"[Diarization] Final assignment summary: {speaker_counts}")

        return result
