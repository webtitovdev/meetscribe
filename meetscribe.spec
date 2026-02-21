# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_data_files

# CUDA DLLs from torch and ctranslate2
torch_binaries = collect_dynamic_libs('torch')
ctranslate2_binaries = collect_dynamic_libs('ctranslate2')
llama_cpp_binaries = collect_dynamic_libs('llama_cpp')

# Data files from packages that need them at runtime
speechbrain_data = collect_data_files('speechbrain')
lightning_data = collect_data_files('lightning_utilities', include_py_files=True)

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=torch_binaries + ctranslate2_binaries + llama_cpp_binaries,
    datas=[
        ('resources/styles.qss', 'resources'),
    ] + speechbrain_data + lightning_data,
    hiddenimports=[
        # PySide6
        'PySide6.QtWidgets',
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtMultimedia',
        # torch + CUDA
        'torch',
        'torch.cuda',
        'torch.backends',
        'torch.backends.cudnn',
        'torchaudio',
        'torchaudio.lib',
        # faster-whisper / ctranslate2
        'faster_whisper',
        'ctranslate2',
        # speechbrain
        'speechbrain',
        'speechbrain.processing',
        'speechbrain.inference',
        'speechbrain.inference.interfaces',
        # simple_diarizer
        'simple_diarizer',
        'simple_diarizer.diarizer',
        'simple_diarizer.cluster',
        # sklearn
        'sklearn',
        'sklearn.cluster',
        'sklearn.metrics',
        'sklearn.metrics.pairwise',
        'sklearn.utils._cython_blas',
        'sklearn.neighbors._quad_tree',
        'sklearn.tree._utils',
        # audio
        'sounddevice',
        'pyaudiowpatch',
        'soundfile',
        # scipy
        'scipy.signal',
        'scipy.ndimage',
        # misc
        'llama_cpp',
        'numpy',
        'huggingface_hub',
        # internal modules (lazy imports)
        'processing.llm_manager',
        'storage.database',
        'storage.models',
        'ui.main_window',
        'ui.setup_wizard',
        'ui.recording_panel',
        'ui.recordings_list',
        'ui.transcript_view',
        'ui.analysis_view',
        'ui.chat_widget',
        'ui.audio_player',
        'processing.model_manager',
        'processing.transcriber',
        'processing.diarizer',
        'processing.analyzer',
        'processing.chat',
        'processing.pipeline',
        'audio.recorder',
        'audio.mixer',
        'platform_utils',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MeetScribe',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='MeetScribe',
)
