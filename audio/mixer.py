import numpy as np
import soundfile as sf

# Minimum peak to consider audio as having real content (not just noise).
# Set very low to handle wireless headsets with hardware amplification —
# WASAPI loopback captures signal before the headset's own amp.
NOISE_THRESHOLD = 0.001
# Target peak level for normalization
TARGET_PEAK = 0.7


def _normalize(audio: np.ndarray) -> np.ndarray:
    """Normalize audio to TARGET_PEAK if it has meaningful content."""
    peak = np.abs(audio).max()
    if peak < NOISE_THRESHOLD:
        return audio
    return audio * (TARGET_PEAK / peak)


def create_mix(mic_path: str, system_path: str, output_path: str):
    """Mix microphone and system audio into a single mono WAV file."""
    mic_audio, mic_sr = sf.read(mic_path, dtype="float32")
    system_audio, sys_sr = sf.read(system_path, dtype="float32")

    # Ensure same sample rate (should already be 16kHz)
    if mic_sr != sys_sr:
        raise ValueError(f"Sample rate mismatch: {mic_sr} vs {sys_sr}")

    # Ensure mono
    if mic_audio.ndim > 1:
        mic_audio = mic_audio[:, 0]
    if system_audio.ndim > 1:
        system_audio = system_audio[:, 0]

    # Pad shorter to match longer
    max_len = max(len(mic_audio), len(system_audio))
    if len(mic_audio) < max_len:
        mic_audio = np.pad(mic_audio, (0, max_len - len(mic_audio)))
    if len(system_audio) < max_len:
        system_audio = np.pad(system_audio, (0, max_len - len(system_audio)))

    # Normalize each stream independently so quiet system audio gets boosted
    mic_audio = _normalize(mic_audio)
    system_audio = _normalize(system_audio)

    # Mix by summing and normalizing to prevent clipping
    mix = mic_audio + system_audio
    peak = np.abs(mix).max()
    if peak > 1e-6:
        mix = mix * (0.9 / peak)

    sf.write(output_path, mix, mic_sr)
