from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Recording:
    id: Optional[int] = None
    title: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    duration: float = 0.0
    audio_path: str = ""
    status: str = "recording"  # recording / processing / ready / error


@dataclass
class Segment:
    id: Optional[int] = None
    recording_id: int = 0
    speaker: str = ""
    start_time: float = 0.0
    end_time: float = 0.0
    text: str = ""


@dataclass
class Analysis:
    id: Optional[int] = None
    recording_id: int = 0
    summary: str = ""
    topics: str = "[]"       # JSON array
    decisions: str = "[]"    # JSON array
    action_items: str = "[]" # JSON array [{who, what, deadline}]


@dataclass
class Word:
    id: Optional[int] = None
    segment_id: int = 0
    word: str = ""
    start_time: float = 0.0
    end_time: float = 0.0


@dataclass
class ChatMessage:
    id: Optional[int] = None
    recording_id: int = 0
    role: str = ""           # user / assistant
    message: str = ""
    created_at: datetime = field(default_factory=datetime.now)
