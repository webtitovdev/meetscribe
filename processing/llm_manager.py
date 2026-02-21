import gc
import threading
from pathlib import Path
from typing import Generator

from platform_utils import get_data_dir, clear_gpu_cache

HF_REPO_ID = "Qwen/Qwen3-14B-GGUF"
HF_FILENAME = "Qwen3-14B-Q4_K_M.gguf"
MODELS_DIR = get_data_dir() / "models"


def get_n_gpu_layers() -> int:
    """Return -1 (offload all) for CUDA/Metal, 0 for CPU-only."""
    import sys
    if sys.platform == "darwin":
        return -1
    try:
        import torch
        if torch.cuda.is_available():
            return -1
    except ImportError:
        pass
    return 0


def get_model_path() -> Path:
    return MODELS_DIR / HF_FILENAME


def is_model_downloaded() -> bool:
    p = get_model_path()
    return p.exists() and p.stat().st_size > 1_000_000_000


def download_model() -> Path:
    """Download GGUF from HuggingFace Hub. Returns path to the file."""
    from huggingface_hub import hf_hub_download
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    path = hf_hub_download(
        repo_id=HF_REPO_ID,
        filename=HF_FILENAME,
        local_dir=str(MODELS_DIR),
    )
    return Path(path)


class LlmManager:
    """Singleton managing the llama-cpp-python model."""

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
        self._model = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self):
        """Load the GGUF model into memory."""
        if self._model is not None:
            return self._model

        from llama_cpp import Llama
        self._model = Llama(
            model_path=str(get_model_path()),
            n_ctx=8192,
            n_gpu_layers=get_n_gpu_layers(),
            verbose=False,
        )
        return self._model

    def unload(self):
        """Release model and free GPU memory."""
        if self._model is not None:
            del self._model
            self._model = None
            gc.collect()
            clear_gpu_cache()

    def generate(self, prompt: str, system: str = "",
                 temperature: float = 0.3, max_tokens: int = 2048) -> str:
        """Single-turn generation. Returns the full response text."""
        model = self.load()
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        result = model.create_chat_completion(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return result["choices"][0]["message"]["content"]

    def chat_streaming(self, messages: list[dict],
                       temperature: float = 0.4,
                       max_tokens: int = 1024) -> Generator[str, None, None]:
        """Multi-turn streaming chat. Yields tokens as they are generated."""
        model = self.load()
        stream = model.create_chat_completion(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        for chunk in stream:
            delta = chunk["choices"][0].get("delta", {})
            token = delta.get("content", "")
            if token:
                yield token
