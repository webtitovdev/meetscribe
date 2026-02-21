# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

# Data files from packages that need them at runtime
speechbrain_data = collect_data_files('speechbrain')
lightning_data = collect_data_files('lightning_utilities', include_py_files=True)
llama_cpp_binaries = collect_dynamic_libs('llama_cpp')

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=llama_cpp_binaries,
    datas=[
        ('resources/styles.qss', 'resources'),
    ] + speechbrain_data + lightning_data,
    hiddenimports=[
        # PySide6
        'PySide6.QtWidgets',
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtMultimedia',
        # torch (CPU only on macOS)
        'torch',
        'torch.backends',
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
        'platform_utils',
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

app = BUNDLE(
    coll,
    name='MeetScribe.app',
    bundle_identifier='com.meetscribe.app',
    info_plist={
        'NSMicrophoneUsageDescription': 'MeetScribe needs microphone access to record meetings.',
    },
)
