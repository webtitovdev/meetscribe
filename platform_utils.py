import sys
from pathlib import Path

IS_MACOS = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32"


def get_data_dir() -> Path:
    if IS_MACOS:
        return Path.home() / "Library" / "Application Support" / "MeetScribe"
    return Path.home() / "MeetScribe"


def get_log_dir() -> Path:
    return get_data_dir() / "logs"


def get_recordings_dir() -> Path:
    return get_data_dir() / "recordings"


def get_gpu_device() -> tuple[str, str]:
    """Return (device, compute_type) for faster-whisper."""
    try:
        import torch
        if torch.cuda.is_available():
            return ("cuda", "float16")
    except ImportError:
        pass
    return ("cpu", "int8")


def clear_gpu_cache():
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass
