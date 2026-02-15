import sys
import threading
import numpy as np
import soundfile as sf
import sounddevice as sd
from pathlib import Path


class AudioRecorder:
    """Records microphone and system audio (WASAPI loopback) simultaneously."""

    SAMPLE_RATE = 16000
    CHANNELS = 1

    def __init__(self, output_dir: str, mic_device: int | None = None, system_device: int | None = None):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.mic_path = self.output_dir / "mic.wav"
        self.system_path = self.output_dir / "system.wav"
        self.mix_path = self.output_dir / "mix.wav"
        self.mic_device = mic_device
        self.system_device = system_device

        self._recording = False
        self._mic_data: list[np.ndarray] = []
        self._system_data: list[np.ndarray] = []
        self._mic_stream = None
        self._system_stream = None
        self._mic_thread = None
        self._system_thread = None

    def start(self):
        self._recording = True
        self._mic_data.clear()
        self._system_data.clear()
        self._mic_thread = threading.Thread(target=self._record_mic, daemon=True)
        self._system_thread = threading.Thread(target=self._record_system, daemon=True)
        self._mic_thread.start()
        self._system_thread.start()

    def stop(self):
        self._recording = False
        if self._mic_thread:
            self._mic_thread.join(timeout=5)
        if self._system_thread:
            self._system_thread.join(timeout=5)
        self._save_files()

    def _record_mic(self):
        """Record from microphone using sounddevice."""
        try:
            def callback(indata, frames, time, status):
                if self._recording:
                    self._mic_data.append(indata.copy())

            kwargs = dict(
                samplerate=self.SAMPLE_RATE,
                channels=self.CHANNELS,
                dtype="float32",
                callback=callback,
            )
            if self.mic_device is not None:
                kwargs["device"] = self.mic_device

            with sd.InputStream(**kwargs):
                while self._recording:
                    sd.sleep(100)
        except Exception as e:
            print(f"Mic recording error: {e}")

    def _record_system(self):
        """Record system audio — dispatches to platform-specific implementation."""
        if sys.platform == "darwin":
            self._record_system_macos()
        else:
            self._record_system_windows()

    def _record_system_windows(self):
        """Record system audio via WASAPI loopback (Windows)."""
        try:
            import pyaudiowpatch as pyaudio

            p = pyaudio.PyAudio()

            # Find WASAPI host API
            try:
                wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            except OSError:
                print("WASAPI host API not available")
                p.terminate()
                return

            # Get default output device for WASAPI
            default_output_idx = wasapi_info["defaultOutputDevice"]
            if default_output_idx < 0:
                print("No default WASAPI output device")
                p.terminate()
                return

            default_speakers = p.get_device_info_by_index(default_output_idx)
            print(f"Default output device: {default_speakers['name']}")

            # Find matching loopback device
            loopback_device = None
            try:
                for loopback in p.get_loopback_device_info_generator():
                    if default_speakers["name"] in loopback["name"]:
                        loopback_device = loopback
                        break
            except AttributeError:
                # Fallback for older pyaudiowpatch without generator
                for i in range(p.get_device_count()):
                    dev = p.get_device_info_by_index(i)
                    if dev.get("isLoopbackDevice", False):
                        if default_speakers["name"] in dev["name"]:
                            loopback_device = dev
                            break

            # Second fallback: any loopback device
            if loopback_device is None:
                try:
                    for loopback in p.get_loopback_device_info_generator():
                        loopback_device = loopback
                        break
                except AttributeError:
                    for i in range(p.get_device_count()):
                        dev = p.get_device_info_by_index(i)
                        if dev.get("isLoopbackDevice", False):
                            loopback_device = dev
                            break

            if loopback_device is None:
                print("No WASAPI loopback device found")
                p.terminate()
                return

            print(f"Loopback device: {loopback_device['name']} "
                  f"(channels={loopback_device['maxInputChannels']}, "
                  f"rate={loopback_device['defaultSampleRate']})")

            device_channels = int(loopback_device["maxInputChannels"])
            device_rate = int(loopback_device["defaultSampleRate"])

            if device_channels < 1:
                print(f"Loopback device has no input channels")
                p.terminate()
                return

            def callback(in_data, frame_count, time_info, status):
                if self._recording:
                    audio = np.frombuffer(in_data, dtype=np.float32).copy()
                    # Convert to mono if stereo
                    if device_channels > 1:
                        audio = audio.reshape(-1, device_channels).mean(axis=1)
                    # Resample if needed
                    if device_rate != self.SAMPLE_RATE:
                        ratio = self.SAMPLE_RATE / device_rate
                        new_len = int(len(audio) * ratio)
                        if new_len > 0:
                            indices = np.linspace(0, len(audio) - 1, new_len)
                            audio = np.interp(indices, np.arange(len(audio)), audio)
                    self._system_data.append(audio.astype(np.float32))
                return (None, pyaudio.paContinue)

            stream = p.open(
                format=pyaudio.paFloat32,
                channels=device_channels,
                rate=device_rate,
                input=True,
                input_device_index=loopback_device["index"],
                frames_per_buffer=512,
                stream_callback=callback,
            )
            stream.start_stream()

            while self._recording and stream.is_active():
                import time
                time.sleep(0.1)

            stream.stop_stream()
            stream.close()
            p.terminate()

        except ImportError:
            print("PyAudioWPatch not installed — system audio recording disabled. "
                  "Install with: pip install pyaudiowpatch")
        except Exception as e:
            print(f"System audio recording error: {e}")
            import traceback
            traceback.print_exc()

    def _record_system_macos(self):
        """Record system audio via BlackHole virtual device (macOS)."""
        try:
            # Determine which device to use
            device_id = self.system_device
            if device_id is None:
                # Auto-detect BlackHole
                devices = sd.query_devices()
                for i, dev in enumerate(devices):
                    if "blackhole" in dev["name"].lower() and dev["max_input_channels"] > 0:
                        device_id = i
                        break

            if device_id is None:
                print("BlackHole not found — system audio recording disabled. "
                      "Install BlackHole: https://existential.audio/blackhole/")
                return

            dev_info = sd.query_devices(device_id)
            device_channels = dev_info["max_input_channels"]
            device_rate = int(dev_info["default_samplerate"])
            print(f"System audio device: {dev_info['name']} "
                  f"(channels={device_channels}, rate={device_rate})")

            def callback(indata, frames, time, status):
                if self._recording:
                    audio = indata.copy()
                    # Convert to mono if stereo
                    if audio.ndim > 1 and audio.shape[1] > 1:
                        audio = audio.mean(axis=1)
                    elif audio.ndim > 1:
                        audio = audio[:, 0]
                    # Resample if needed
                    if device_rate != self.SAMPLE_RATE:
                        ratio = self.SAMPLE_RATE / device_rate
                        new_len = int(len(audio) * ratio)
                        if new_len > 0:
                            indices = np.linspace(0, len(audio) - 1, new_len)
                            audio = np.interp(indices, np.arange(len(audio)), audio)
                    self._system_data.append(audio.astype(np.float32))

            with sd.InputStream(
                device=device_id,
                samplerate=device_rate,
                channels=device_channels,
                dtype="float32",
                callback=callback,
            ):
                while self._recording:
                    sd.sleep(100)

        except Exception as e:
            print(f"System audio recording error (macOS): {e}")
            import traceback
            traceback.print_exc()

    def _save_files(self):
        """Save recorded audio to WAV files and create a mono mix."""
        # Save mic
        if self._mic_data:
            mic_audio = np.concatenate(self._mic_data, axis=0)
            if mic_audio.ndim > 1:
                mic_audio = mic_audio[:, 0]
            sf.write(str(self.mic_path), mic_audio, self.SAMPLE_RATE)
        else:
            # Write silence
            sf.write(str(self.mic_path), np.zeros(self.SAMPLE_RATE, dtype=np.float32), self.SAMPLE_RATE)

        # Save system
        if self._system_data:
            system_audio = np.concatenate(self._system_data, axis=0)
            sf.write(str(self.system_path), system_audio, self.SAMPLE_RATE)
            print(f"System audio saved: {len(system_audio)} samples, "
                  f"max={np.abs(system_audio).max():.4f}")
        else:
            sf.write(str(self.system_path), np.zeros(self.SAMPLE_RATE, dtype=np.float32), self.SAMPLE_RATE)
            print("WARNING: No system audio captured — system.wav is silence")

        # Create mono mix
        from audio.mixer import create_mix
        create_mix(str(self.mic_path), str(self.system_path), str(self.mix_path))
