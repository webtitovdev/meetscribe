import json
import os
import subprocess
import tempfile
import time

import requests
import sounddevice as sd
from PySide6.QtWidgets import (
    QWizard, QWizardPage, QVBoxLayout, QLabel,
    QComboBox, QPushButton, QProgressBar, QHBoxLayout,
)
from PySide6.QtCore import QThread, Signal

from storage.database import Database


class OllamaInstallWorker(QThread):
    """Скачивает и устанавливает Ollama, ждёт запуска сервера."""
    progress = Signal(str)
    progress_pct = Signal(int)
    finished = Signal(bool, str)  # success, message

    DOWNLOAD_URL = "https://ollama.com/download/OllamaSetup.exe"
    POLL_INTERVAL = 3
    POLL_TIMEOUT = 120

    def run(self):
        try:
            # --- Скачивание installer ---
            self.progress.emit("Скачивание Ollama installer...")
            self.progress_pct.emit(0)

            resp = requests.get(self.DOWNLOAD_URL, stream=True, timeout=60)
            resp.raise_for_status()

            total = int(resp.headers.get("content-length", 0))
            installer_path = os.path.join(tempfile.gettempdir(), "OllamaSetup.exe")
            downloaded = 0

            with open(installer_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        pct = int(downloaded / total * 100)
                        self.progress_pct.emit(pct)
                        self.progress.emit(f"Скачивание Ollama: {pct}%")

            # --- Запуск installer ---
            self.progress.emit("Запуск установщика Ollama...")
            self.progress_pct.emit(0)
            subprocess.Popen([installer_path], shell=False)

            # --- Ожидание запуска сервера ---
            self.progress.emit("Ожидание запуска Ollama...")
            elapsed = 0
            while elapsed < self.POLL_TIMEOUT:
                time.sleep(self.POLL_INTERVAL)
                elapsed += self.POLL_INTERVAL
                pct = min(int(elapsed / self.POLL_TIMEOUT * 100), 99)
                self.progress_pct.emit(pct)
                try:
                    r = requests.get("http://localhost:11434/api/tags", timeout=3)
                    if r.status_code == 200:
                        self.progress_pct.emit(100)
                        self.finished.emit(True, "Ollama установлена и запущена")
                        return
                except Exception:
                    pass

            self.finished.emit(False, "Таймаут ожидания запуска Ollama (120 сек)")
        except Exception as e:
            self.finished.emit(False, str(e))


class ModelDownloadWorker(QThread):
    progress = Signal(str)
    progress_pct = Signal(int)
    finished = Signal(bool, str)  # success, message

    def __init__(self, model_name: str):
        super().__init__()
        self.model_name = model_name

    def run(self):
        try:
            self.progress.emit(f"Скачивание {self.model_name}...")
            self.progress_pct.emit(0)
            resp = requests.post(
                "http://localhost:11434/api/pull",
                json={"name": self.model_name, "stream": True},
                stream=True,
                timeout=600,
            )
            resp.raise_for_status()

            for line in resp.iter_lines():
                if line:
                    data = json.loads(line)
                    status = data.get("status", "")
                    if "pulling" in status:
                        total = data.get("total", 0)
                        completed = data.get("completed", 0)
                        if total > 0:
                            pct = int(completed / total * 100)
                            self.progress_pct.emit(pct)
                            self.progress.emit(f"Скачивание модели: {pct}%")
                    elif status == "success":
                        self.progress_pct.emit(100)
                        self.progress.emit("Модель загружена!")

            self.finished.emit(True, "Модель успешно загружена")
        except Exception as e:
            self.finished.emit(False, str(e))


class CudaCheckPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Проверка системы")
        self.setSubTitle("Проверяем наличие GPU и CUDA")
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        self.cuda_label = QLabel("Проверка CUDA...")
        self.cuda_label.setStyleSheet("font-size: 14px; padding: 8px;")
        layout.addWidget(self.cuda_label)

        self.gpu_label = QLabel("")
        self.gpu_label.setStyleSheet("font-size: 13px; color: #6c7086; padding: 4px 8px;")
        layout.addWidget(self.gpu_label)

        layout.addStretch()

    def initializePage(self):
        try:
            import torch
            if torch.cuda.is_available():
                gpu_name = torch.cuda.get_device_name(0)
                vram = torch.cuda.get_device_properties(0).total_memory / (1024**3)
                self.cuda_label.setText("CUDA доступна")
                self.cuda_label.setStyleSheet("font-size: 14px; padding: 8px; color: #a6e3a1;")
                self.gpu_label.setText(f"{gpu_name} ({vram:.1f} GB VRAM)")
            else:
                self.cuda_label.setText("CUDA недоступна — обработка будет медленной (CPU)")
                self.cuda_label.setStyleSheet("font-size: 14px; padding: 8px; color: #f9e2af;")
        except ImportError:
            self.cuda_label.setText("PyTorch не установлен")
            self.cuda_label.setStyleSheet("font-size: 14px; padding: 8px; color: #f38ba8;")


class OllamaPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Ollama и LLM")
        self.setSubTitle("Проверка Ollama и загрузка модели Qwen2.5")
        self.model_ready = False
        self._install_worker = None
        self._model_worker = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        self.ollama_status = QLabel("Проверка Ollama...")
        self.ollama_status.setStyleSheet("font-size: 14px; padding: 8px;")
        layout.addWidget(self.ollama_status)

        self.model_status = QLabel("")
        self.model_status.setStyleSheet("font-size: 13px; padding: 4px 8px;")
        layout.addWidget(self.model_status)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        layout.addStretch()

    def initializePage(self):
        self._check_ollama()

    def _check_ollama(self):
        try:
            resp = requests.get("http://localhost:11434/api/tags", timeout=5)
            if resp.status_code == 200:
                self.ollama_status.setText("Ollama запущена")
                self.ollama_status.setStyleSheet("font-size: 14px; padding: 8px; color: #a6e3a1;")
                self._check_model(resp.json())
            else:
                self._start_ollama_install()
        except Exception:
            self._start_ollama_install()

    def _start_ollama_install(self):
        self.ollama_status.setText("Ollama не найдена — устанавливаем...")
        self.ollama_status.setStyleSheet("font-size: 14px; padding: 8px; color: #f9e2af;")
        self.model_status.setText("Скачивание установщика...")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)

        self._install_worker = OllamaInstallWorker()
        self._install_worker.progress.connect(lambda msg: self.model_status.setText(msg))
        self._install_worker.progress_pct.connect(self.progress_bar.setValue)
        self._install_worker.finished.connect(self._on_install_finished)
        self._install_worker.start()

    def _on_install_finished(self, success, message):
        if success:
            self.ollama_status.setText("Ollama установлена и запущена")
            self.ollama_status.setStyleSheet("font-size: 14px; padding: 8px; color: #a6e3a1;")
            self.progress_bar.setValue(0)
            # Проверяем модель после успешной установки
            try:
                resp = requests.get("http://localhost:11434/api/tags", timeout=5)
                self._check_model(resp.json())
            except Exception:
                self._start_model_download()
        else:
            self.ollama_status.setText("Ошибка установки Ollama")
            self.ollama_status.setStyleSheet("font-size: 14px; padding: 8px; color: #f38ba8;")
            self.model_status.setText(f"Ошибка: {message}")
            self.model_status.setStyleSheet("font-size: 13px; padding: 4px 8px; color: #f38ba8;")
            self.progress_bar.setVisible(False)

    def _check_model(self, tags_data):
        models = tags_data.get("models", [])
        model_names = [m.get("name", "") for m in models]

        has_qwen = any("qwen2.5" in name for name in model_names)
        if has_qwen:
            self.model_status.setText("Модель Qwen2.5 доступна")
            self.model_status.setStyleSheet("font-size: 13px; padding: 4px 8px; color: #a6e3a1;")
            self.progress_bar.setVisible(False)
            self.model_ready = True
        else:
            self._start_model_download()

    def _start_model_download(self):
        self.model_status.setText("Скачивание модели Qwen2.5...")
        self.model_status.setStyleSheet("font-size: 13px; padding: 4px 8px; color: #f9e2af;")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)

        self._model_worker = ModelDownloadWorker("qwen2.5:7b-instruct-q6_K")
        self._model_worker.progress.connect(lambda msg: self.model_status.setText(msg))
        self._model_worker.progress_pct.connect(self.progress_bar.setValue)
        self._model_worker.finished.connect(self._on_download_finished)
        self._model_worker.start()

    def _on_download_finished(self, success, message):
        self.progress_bar.setVisible(False)
        if success:
            self.model_status.setText("Модель Qwen2.5 загружена")
            self.model_status.setStyleSheet("font-size: 13px; padding: 4px 8px; color: #a6e3a1;")
            self.model_ready = True
        else:
            self.model_status.setText(f"Ошибка загрузки модели: {message}")
            self.model_status.setStyleSheet("font-size: 13px; padding: 4px 8px; color: #f38ba8;")

    def isComplete(self):
        return True  # Allow proceeding even without model


class AudioDevicesPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Аудиоустройства")
        self.setSubTitle("Выберите устройства для записи")
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Микрофон:"))
        self.mic_combo = QComboBox()
        layout.addWidget(self.mic_combo)

        layout.addSpacing(16)

        info = QLabel("Системный звук записывается автоматически\nчерез WASAPI Loopback (звук из динамиков/наушников)")
        info.setStyleSheet("font-size: 12px; color: #a6adc8; padding: 8px;")
        layout.addWidget(info)

        layout.addStretch()

    def initializePage(self):
        self.mic_combo.clear()
        try:
            devices = sd.query_devices()
            for i, dev in enumerate(devices):
                if dev["max_input_channels"] > 0:
                    host_api = sd.query_hostapis(dev["hostapi"])["name"]
                    self.mic_combo.addItem(f"{dev['name']} ({host_api})", i)
        except Exception as e:
            self.mic_combo.addItem(f"Ошибка: {e}")


class SetupWizard(QWizard):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.setWindowTitle("MeetScribe — Настройка")
        self.setMinimumSize(600, 450)
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)

        self.addPage(CudaCheckPage())
        self.addPage(OllamaPage())
        self.addPage(AudioDevicesPage())

    def accept(self):
        # Save settings
        # Save mic device
        audio_page = self.page(2)
        if isinstance(audio_page, AudioDevicesPage):
            mic_idx = audio_page.mic_combo.currentData()
            if mic_idx is not None:
                self.db.set_setting("mic_device", str(mic_idx))

        self.db.set_setting("setup_complete", "true")
        super().accept()
