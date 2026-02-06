# MeetScribe — Design Document

## Overview

Desktop-приложение для записи созвонов с локальной AI-обработкой: транскрибация с диаризацией, суммаризация, извлечение решений и action items, чат по транскрипту.

Полностью локальная обработка, без отправки данных в облако.

## Tech Stack

| Компонент | Технология |
|-----------|-----------|
| UI | PySide6 (Python) |
| Транскрибация | faster-whisper large-v3-turbo (CUDA) |
| Диаризация | pyannote.audio 3.1 |
| LLM | Qwen2.5 7B Instruct Q6_K через Ollama |
| Хранение | SQLite + FTS5 |
| Аудиозахват | WASAPI Loopback (PyAudioWPatch) + sounddevice |
| GPU | NVIDIA 4060 Ti 8GB, последовательная загрузка моделей |

## Architecture

### Структура проекта

```
meetscribe/
├── main.py                     # Точка входа
├── audio/
│   ├── recorder.py             # Захват аудио (WASAPI + mic)
│   └── mixer.py                # Сведение каналов
├── processing/
│   ├── transcriber.py          # faster-whisper
│   ├── diarizer.py             # pyannote.audio
│   ├── analyzer.py             # Ollama/Qwen2.5 — саммари, решения, action items
│   ├── chat.py                 # Чат по транскрипту
│   └── model_manager.py        # Загрузка/выгрузка моделей GPU
├── storage/
│   ├── database.py             # SQLite операции
│   └── models.py               # Dataclass-модели
├── ui/
│   ├── main_window.py          # Главное окно
│   ├── recording_panel.py      # Панель управления записью
│   ├── recordings_list.py      # Список записей + поиск
│   ├── transcript_view.py      # Просмотр транскрипта
│   ├── analysis_view.py        # Саммари, темы, решения, actions
│   ├── chat_widget.py          # Чат по транскрипту
│   └── setup_wizard.py         # Мастер первого запуска
└── resources/
    └── styles.qss              # Стили приложения
```

### Pipeline обработки

```
Запись → [WAV на диск: mic.wav + system.wav]
       → Сведение в mono mix
       → faster-whisper → сегменты с таймкодами
       → pyannote.audio → разметка спикеров
       → Объединение: каждому сегменту присваивается спикер
       → Выгрузка whisper + pyannote из VRAM
       → Ollama Qwen2.5 → структурированный анализ (JSON)
       → Сохранение в SQLite
       → LLM остаётся в памяти для чата
```

### Управление GPU (8GB VRAM)

| Состояние | Модели в VRAM |
|-----------|--------------|
| Idle / Запись | ничего |
| Транскрибация | whisper (~1.5GB) + pyannote (~1GB) |
| AI-анализ | Qwen2.5 (~5.5GB) |
| Просмотр / Чат | Qwen2.5 (~5.5GB) |

ModelManager — singleton, управляет загрузкой/выгрузкой. Перед загрузкой новой модели: `del model` + `torch.cuda.empty_cache()`.

## UI Layout

```
┌─────────────────────────────────────────────────┐
│  MeetScribe            [● REC 00:14:32] [Stop]  │
├──────────┬──────────────────────────────────────┤
│          │                                      │
│ Список   │   ┌─ Транскрипт ─┬─ Анализ ──┐     │
│ записей  │   │              │           │     │
│          │   │ [Спикер 1]   │ Саммари    │     │
│ Поиск    │   │ Текст...     │ Темы       │     │
│          │   │              │ Решения    │     │
│ Карточки │   │ [Спикер 2]   │ Action     │     │
│ записей  │   │ Текст...     │ Items      │     │
│          │   └──────────────┴───────────┘     │
│          │                                      │
│          │   ┌─ Чат ────────────────────┐      │
│          │   │ Вопрос → Ответ AI        │      │
│          │   │ [Введите вопрос...]  [→] │      │
│          │   └──────────────────────────┘      │
└──────────┴──────────────────────────────────────┘
```

## Data Model (SQLite)

```sql
recordings (
    id          INTEGER PRIMARY KEY,
    title       TEXT,
    created_at  TIMESTAMP,
    duration    REAL,
    audio_path  TEXT,
    status      TEXT  -- recording / processing / ready / error
)

segments (
    id           INTEGER PRIMARY KEY,
    recording_id INTEGER REFERENCES recordings,
    speaker      TEXT,
    start_time   REAL,
    end_time     REAL,
    text         TEXT
)

analysis (
    id           INTEGER PRIMARY KEY,
    recording_id INTEGER REFERENCES recordings,
    summary      TEXT,
    topics       TEXT,       -- JSON array
    decisions    TEXT,       -- JSON array
    action_items TEXT        -- JSON array [{who, what, deadline}]
)

chat_history (
    id           INTEGER PRIMARY KEY,
    recording_id INTEGER REFERENCES recordings,
    role         TEXT,       -- user / assistant
    message      TEXT,
    created_at   TIMESTAMP
)

-- FTS5 indexes
segments_fts USING fts5 (text, content=segments)
analysis_fts USING fts5 (summary, topics, decisions, action_items, content=analysis)
```

## Chat System

- Контекст = полный транскрипт + результаты анализа + история чата
- Qwen2.5 контекст 32K токенов — хватает для встреч до ~2 часов
- Для длинных записей: саммари + релевантные сегменты (FTS5 по ключевым словам вопроса)
- Стриминг ответов через Ollama API
- История чата сохраняется в `chat_history` по каждой записи

## Audio Capture

- Микрофон: sounddevice, 16kHz mono WAV
- Системный звук: PyAudioWPatch WASAPI Loopback, 16kHz mono WAV
- Два параллельных потока записи
- Сведение в моно-микс для whisper перед транскрибацией
- Оригиналы сохраняются в `~/MeetScribe/recordings/`

## First Run Wizard

1. Проверка CUDA
2. Проверка Ollama (установлена/запущена)
3. Скачивание Qwen2.5 7B Q6_K (`ollama pull`)
4. Скачивание whisper large-v3-turbo (автоматически при первом использовании)
5. Ввод HuggingFace токена для pyannote
6. Выбор устройств аудио (микрофон, системный звук)

## Error Handling

- Устройство отключилось → уведомление, запись останавливается, записанное сохраняется
- Ollama не отвечает → retry 3 раза, затем ошибка с кнопкой "Повторить"
- CUDA OOM → `empty_cache()` + retry, fallback на CPU с предупреждением
- Whisper не распознал речь → статус "Нет речи"
- Логи в `~/MeetScribe/logs/`

## Dependencies

### pip
- PySide6
- faster-whisper
- pyannote.audio
- sounddevice
- PyAudioWPatch
- soundfile
- requests
- torch + torchaudio (CUDA)

### External
- Ollama (отдельная установка)
- CUDA Toolkit (уже установлен)
- HuggingFace токен (бесплатный, для pyannote)
