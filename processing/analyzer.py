import json
from dataclasses import dataclass
from processing.diarizer import DiarizedSegment
from processing.llm_manager import LlmManager

SYSTEM_PROMPT = """Ты — ассистент для анализа записей деловых встреч. Отвечай строго на русском языке.

На основе предоставленного транскрипта встречи сгенерируй структурированный анализ в формате JSON.

Формат ответа (ТОЛЬКО JSON, без markdown-разметки):
{
    "summary": "Краткое саммари встречи в 3-5 предложениях",
    "topics": ["Тема 1", "Тема 2", "Тема 3"],
    "decisions": ["Решение 1", "Решение 2"],
    "action_items": [
        {"who": "Имя/Speaker", "what": "Что нужно сделать", "deadline": "Когда (если упоминается)"}
    ]
}

Правила:
- summary: 3-5 предложений, суть встречи и основные итоги
- topics: основные темы обсуждения (3-7 тем)
- decisions: конкретные решения, принятые на встрече
- action_items: задачи с указанием ответственного, если можно определить
- Если информация отсутствует, используй пустой массив []
- Отвечай ТОЛЬКО валидным JSON без дополнительного текста"""


@dataclass
class AnalysisResult:
    summary: str
    topics: list[str]
    decisions: list[str]
    action_items: list[dict]


class AnalysisService:
    def __init__(self):
        self._llm = LlmManager()

    def analyze(self, segments: list[DiarizedSegment]) -> AnalysisResult:
        """Analyze transcript segments and produce structured summary."""
        transcript_text = self._format_transcript(segments)

        prompt = f"Вот транскрипт встречи:\n\n{transcript_text}\n\nСгенерируй структурированный анализ."

        response = self._query_llm(prompt)
        return self._parse_response(response)

    def generate_title(self, transcript_text: str) -> str:
        """Generate a short descriptive title (3-5 words) from transcript."""
        snippet = transcript_text[:500] + ("..." if len(transcript_text) > 500 else "")
        prompt = (
            f"Транскрипт:\n{snippet}\n\n"
            "Придумай очень короткое название (3-5 слов) для этой записи. "
            "Ответь ТОЛЬКО названием, без кавычек и пояснений."
        )
        resp = self._query_llm(prompt)
        title = resp.strip().strip('"\'').split('\n')[0]
        return title[:60] if title else "Без названия"

    def _format_transcript(self, segments: list[DiarizedSegment]) -> str:
        lines = []
        for seg in segments:
            time_str = self._format_time(seg.start)
            lines.append(f"[{time_str}] {seg.speaker}: {seg.text}")
        return "\n".join(lines)

    def _format_time(self, seconds: float) -> str:
        m = int(seconds) // 60
        s = int(seconds) % 60
        return f"{m:02d}:{s:02d}"

    def _query_llm(self, prompt: str) -> str:
        return self._llm.generate(prompt, system=SYSTEM_PROMPT, temperature=0.3, max_tokens=2048)

    def _parse_response(self, response: str) -> AnalysisResult:
        """Parse LLM response into structured result."""
        # Try to extract JSON from response
        text = response.strip()

        # Remove markdown code blocks if present
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:])
            if text.endswith("```"):
                text = text[:-3]
            text = text.strip()

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # Try to find JSON in the response
            start = text.find("{")
            end = text.rfind("}") + 1
            if start >= 0 and end > start:
                try:
                    data = json.loads(text[start:end])
                except json.JSONDecodeError:
                    return AnalysisResult(
                        summary=response[:500],
                        topics=[],
                        decisions=[],
                        action_items=[],
                    )
            else:
                return AnalysisResult(
                    summary=response[:500],
                    topics=[],
                    decisions=[],
                    action_items=[],
                )

        return AnalysisResult(
            summary=data.get("summary", ""),
            topics=data.get("topics", []),
            decisions=data.get("decisions", []),
            action_items=data.get("action_items", []),
        )
