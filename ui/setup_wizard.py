import sounddevice as sd
from PySide6.QtWidgets import (
    QWizard, QWizardPage, QVBoxLayout, QLabel,
    QComboBox, QProgressBar,
)
from PySide6.QtCore import QThread, Signal

from storage.database import Database
from platform_utils import IS_MACOS


class GgufDownloadWorker(QThread):
    """Downloads the GGUF model from HuggingFace Hub."""
    progress = Signal(str)
    progress_pct = Signal(int)
    finished = Signal(bool, str)  # success, message

    def run(self):
        try:
            from processing.llm_manager import is_model_downloaded, download_model, HF_FILENAME

            if is_model_downloaded():
                self.progress.emit("Модель уже загружена")
                self.progress_pct.emit(100)
                self.finished.emit(True, "Модель уже загружена")
                return

            self.progress.emit(f"Скачивание {HF_FILENAME}...")
            self.progress_pct.emit(0)

            # Patch tqdm to capture download progress
            import tqdm
            _original_init = tqdm.tqdm.__init__
            _original_update = tqdm.tqdm.update
            worker = self

            def _patched_init(self_tqdm, *args, **kwargs):
                _original_init(self_tqdm, *args, **kwargs)
                self_tqdm._worker_ref = worker

            def _patched_update(self_tqdm, n=1):
                _original_update(self_tqdm, n)
                if self_tqdm.total and self_tqdm.total > 0:
                    pct = int(self_tqdm.n / self_tqdm.total * 100)
                    self_tqdm._worker_ref.progress_pct.emit(pct)
                    size_gb = self_tqdm.total / (1024**3)
                    done_gb = self_tqdm.n / (1024**3)
                    self_tqdm._worker_ref.progress.emit(
                        f"Скачивание модели: {done_gb:.1f} / {size_gb:.1f} ГБ ({pct}%)"
                    )

            tqdm.tqdm.__init__ = _patched_init
            tqdm.tqdm.update = _patched_update

            try:
                download_model()
            finally:
                tqdm.tqdm.__init__ = _original_init
                tqdm.tqdm.update = _original_update

            self.progress_pct.emit(100)
            self.progress.emit("Модель загружена!")
            self.finished.emit(True, "Модель успешно загружена")

        except Exception as e:
            self.finished.emit(False, str(e))


class GpuCheckPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Проверка системы")
        self.setSubTitle("Проверка GPU")
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        self.gpu_status_label = QLabel("Проверка GPU...")
        self.gpu_status_label.setStyleSheet("font-size: 14px; padding: 8px;")
        layout.addWidget(self.gpu_status_label)

        self.gpu_detail_label = QLabel("")
        self.gpu_detail_label.setStyleSheet("font-size: 13px; color: #6c7086; padding: 4px 8px;")
        layout.addWidget(self.gpu_detail_label)

        layout.addStretch()

    def initializePage(self):
        try:
            import torch
            if torch.cuda.is_available():
                gpu_name = torch.cuda.get_device_name(0)
                vram = torch.cuda.get_device_properties(0).total_memory / (1024**3)
                self.gpu_status_label.setText("CUDA доступна")
                self.gpu_status_label.setStyleSheet("font-size: 14px; padding: 8px; color: #a6e3a1;")
                self.gpu_detail_label.setText(f"{gpu_name} ({vram:.1f} GB VRAM)")
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                self.gpu_status_label.setText("Apple Silicon (MPS) обнаружен")
                self.gpu_status_label.setStyleSheet("font-size: 14px; padding: 8px; color: #a6e3a1;")
                self.gpu_detail_label.setText("Whisper будет работать на CPU с int8 оптимизацией")
            else:
                self.gpu_status_label.setText("GPU недоступен — обработка будет на CPU")
                self.gpu_status_label.setStyleSheet("font-size: 14px; padding: 8px; color: #f9e2af;")
        except ImportError:
            self.gpu_status_label.setText("PyTorch не установлен")
            self.gpu_status_label.setStyleSheet("font-size: 14px; padding: 8px; color: #f38ba8;")


class ModelPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Языковая модель (LLM)")
        self.setSubTitle("Загрузка модели для анализа встреч")
        self._download_worker = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        self.model_status = QLabel("Проверка модели...")
        self.model_status.setStyleSheet("font-size: 14px; padding: 8px;")
        layout.addWidget(self.model_status)

        self.detail_label = QLabel("")
        self.detail_label.setStyleSheet("font-size: 13px; padding: 4px 8px;")
        layout.addWidget(self.detail_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        layout.addStretch()

    def initializePage(self):
        from processing.llm_manager import is_model_downloaded

        if is_model_downloaded():
            self.model_status.setText("Модель Qwen3 загружена")
            self.model_status.setStyleSheet("font-size: 14px; padding: 8px; color: #a6e3a1;")
            self.detail_label.setText("")
            self.progress_bar.setVisible(False)
        else:
            self._start_download()

    def _start_download(self):
        self.model_status.setText("Скачивание модели Qwen3...")
        self.model_status.setStyleSheet("font-size: 14px; padding: 8px; color: #f9e2af;")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)

        self._download_worker = GgufDownloadWorker()
        self._download_worker.progress.connect(lambda msg: self.detail_label.setText(msg))
        self._download_worker.progress_pct.connect(self.progress_bar.setValue)
        self._download_worker.finished.connect(self._on_download_finished)
        self._download_worker.start()

    def _on_download_finished(self, success, message):
        self.progress_bar.setVisible(False)
        if success:
            self.model_status.setText("Модель Qwen3 загружена")
            self.model_status.setStyleSheet("font-size: 14px; padding: 8px; color: #a6e3a1;")
            self.detail_label.setText("")
        else:
            self.model_status.setText("Ошибка загрузки модели")
            self.model_status.setStyleSheet("font-size: 14px; padding: 8px; color: #f38ba8;")
            self.detail_label.setText(f"Ошибка: {message}")
            self.detail_label.setStyleSheet("font-size: 13px; padding: 4px 8px; color: #f38ba8;")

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

        if IS_MACOS:
            info = QLabel(
                "Системный звук записывается через BlackHole.\n"
                "Установите BlackHole: https://existential.audio/blackhole/\n"
                "Затем выберите устройство BlackHole ниже."
            )
            info.setStyleSheet("font-size: 12px; color: #a6adc8; padding: 8px;")
            layout.addWidget(info)

            layout.addSpacing(8)
            layout.addWidget(QLabel("Системное аудиоустройство (BlackHole):"))
            self.system_combo = QComboBox()
            layout.addWidget(self.system_combo)
        else:
            info = QLabel("Системный звук записывается автоматически\nчерез WASAPI Loopback (звук из динамиков/наушников)")
            info.setStyleSheet("font-size: 12px; color: #a6adc8; padding: 8px;")
            layout.addWidget(info)
            self.system_combo = None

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

        if IS_MACOS and self.system_combo is not None:
            self.system_combo.clear()
            self.system_combo.addItem("Автоопределение", None)
            try:
                devices = sd.query_devices()
                for i, dev in enumerate(devices):
                    if dev["max_input_channels"] > 0 and "blackhole" in dev["name"].lower():
                        host_api = sd.query_hostapis(dev["hostapi"])["name"]
                        self.system_combo.addItem(f"{dev['name']} ({host_api})", i)
            except Exception:
                pass


class SetupWizard(QWizard):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.setWindowTitle("MeetScribe — Настройка")
        self.setMinimumSize(600, 450)
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)

        self.addPage(GpuCheckPage())
        self.addPage(ModelPage())
        self.addPage(AudioDevicesPage())

    def accept(self):
        # Save settings
        # Save mic device
        audio_page = self.page(2)
        if isinstance(audio_page, AudioDevicesPage):
            mic_idx = audio_page.mic_combo.currentData()
            if mic_idx is not None:
                self.db.set_setting("mic_device", str(mic_idx))

            # Save system device on macOS (BlackHole)
            if IS_MACOS and audio_page.system_combo is not None:
                sys_idx = audio_page.system_combo.currentData()
                if sys_idx is not None:
                    self.db.set_setting("system_device", str(sys_idx))

        self.db.set_setting("setup_complete", "true")
        super().accept()
