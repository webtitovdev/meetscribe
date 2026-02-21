import threading
import gc
from platform_utils import get_gpu_device, clear_gpu_cache


class ModelManager:
    """Singleton managing GPU model lifecycle to fit within 8GB VRAM."""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._whisper_model = None
        self._diarization_pipeline = None

    @property
    def whisper_model(self):
        return self._whisper_model

    @property
    def diarization_pipeline(self):
        return self._diarization_pipeline

    def load_whisper(self):
        """Load faster-whisper model onto GPU."""
        if self._whisper_model is not None:
            return self._whisper_model

        # Unload LLM first to free GPU memory
        from processing.llm_manager import LlmManager
        LlmManager().unload()

        from faster_whisper import WhisperModel
        device, compute_type = get_gpu_device()
        self._whisper_model = WhisperModel(
            "large-v3-turbo",
            device=device,
            compute_type=compute_type,
        )
        return self._whisper_model

    def unload_whisper(self):
        if self._whisper_model is not None:
            del self._whisper_model
            self._whisper_model = None
            self._clear_gpu()

    def load_diarization(self):
        """Load simple-diarizer pipeline (no auth token needed)."""
        if self._diarization_pipeline is not None:
            return self._diarization_pipeline

        import torchaudio

        # Patch for torchaudio >=2.10 which removed list_audio_backends()
        if not hasattr(torchaudio, "list_audio_backends"):
            torchaudio.list_audio_backends = lambda: ["soundfile"]

        # Patch torchaudio.load for torchaudio >=2.10 which requires torchcodec
        if not hasattr(torchaudio, "_original_load"):
            torchaudio._original_load = torchaudio.load
            import soundfile as sf
            import torch
            def _torchaudio_load_via_soundfile(filepath, **kwargs):
                data, samplerate = sf.read(str(filepath), dtype="float32")
                tensor = torch.from_numpy(data)
                if tensor.ndim == 1:
                    tensor = tensor.unsqueeze(0)
                else:
                    tensor = tensor.T
                return tensor, samplerate
            torchaudio.load = _torchaudio_load_via_soundfile

        # Patch for huggingface_hub which renamed use_auth_token → token
        import huggingface_hub
        if not hasattr(huggingface_hub, "_original_hf_hub_download"):
            huggingface_hub._original_hf_hub_download = huggingface_hub.hf_hub_download
            def _patched_download(*args, **kwargs):
                if "use_auth_token" in kwargs:
                    kwargs["token"] = kwargs.pop("use_auth_token")
                return huggingface_hub._original_hf_hub_download(*args, **kwargs)
            huggingface_hub.hf_hub_download = _patched_download

        # Patch speechbrain fetch to convert HF 404 → ValueError
        # (from_hparams expects ValueError for missing optional custom.py)
        import speechbrain.inference.interfaces as sb_interfaces
        _orig_fetch = sb_interfaces.fetch
        def _safe_fetch(*args, **kwargs):
            try:
                return _orig_fetch(*args, **kwargs)
            except Exception as e:
                if "404" in str(e) or "Entry Not Found" in str(e):
                    raise ValueError(str(e)) from e
                raise
        sb_interfaces.fetch = _safe_fetch

        # Patch simple_diarizer.cluster.cluster_AHC for sklearn >=1.4
        # where AgglomerativeClustering renamed `affinity` -> `metric`.
        import simple_diarizer.cluster as _sd_cluster
        import simple_diarizer.diarizer as _sd_diarizer
        from sklearn.cluster import AgglomerativeClustering as _AHC
        import inspect as _inspect

        _ahc_params = _inspect.signature(_AHC.__init__).parameters
        _use_metric = "metric" in _ahc_params and "affinity" not in _ahc_params

        if _use_metric:
            import numpy as _np
            from sklearn.metrics import pairwise_distances as _pairwise_distances

            def _patched_cluster_AHC(embeds, n_clusters=None, threshold=None,
                                     metric="cosine", **kwargs):
                """Patched AHC clustering: uses 'metric' instead of removed 'affinity'."""
                if n_clusters is None:
                    assert threshold, (
                        "If num_clusters is not defined, threshold must be defined"
                    )

                S = _pairwise_distances(embeds, metric=metric)

                if n_clusters is None:
                    cluster_model = _AHC(
                        n_clusters=None,
                        metric="precomputed",
                        linkage="average",
                        compute_full_tree=True,
                        distance_threshold=threshold,
                    )
                    return cluster_model.fit_predict(S)
                else:
                    cluster_model = _AHC(
                        n_clusters=n_clusters,
                        metric="precomputed",
                        linkage="average",
                    )
                    return cluster_model.fit_predict(S)

            _sd_cluster.cluster_AHC = _patched_cluster_AHC
            # Also patch the reference inside the diarizer module
            _sd_diarizer.cluster_AHC = _patched_cluster_AHC
            print("[ModelManager] Patched cluster_AHC: affinity -> metric "
                  "(sklearn >=1.4 compatibility)")

        from simple_diarizer.diarizer import Diarizer
        self._diarization_pipeline = Diarizer(
            embed_model='ecapa',
            cluster_method='ahc',
        )

        # If sklearn was patched, also update the cluster method on the instance
        # because Diarizer.__init__ captured the original cluster_AHC reference.
        if _use_metric:
            self._diarization_pipeline.cluster = _patched_cluster_AHC

        return self._diarization_pipeline

    def unload_diarization(self):
        if self._diarization_pipeline is not None:
            del self._diarization_pipeline
            self._diarization_pipeline = None
            self._clear_gpu()

    def unload_all(self):
        self.unload_whisper()
        self.unload_diarization()

    def _clear_gpu(self):
        gc.collect()
        clear_gpu_cache()
