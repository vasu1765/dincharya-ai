"""Validated explain.v1 and quiz.v1 responses from local fixtures only."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import unicodedata


class InvalidContent(ValueError):
    """A learning input or generated response is outside its contract."""


@dataclass(frozen=True)
class Explanation:
    text: str
    generated: bool = True
    sources: tuple = ()


@dataclass(frozen=True)
class QuizItem:
    question: str
    choices: tuple[str, ...]
    answer: int
    rationale: str


@dataclass(frozen=True)
class Quiz:
    items: tuple[QuizItem, ...]
    generated: bool = True


@dataclass(frozen=True)
class Usage:
    provider: str
    contract: str
    input_digest: str
    cost_micros: int = 0


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidContent("Duplicate key.")
    return result


def _load(raw):
    if not isinstance(raw, str) or len(raw) > 32768:
        raise InvalidContent("Expected bounded JSON text.")
    try:
        if len(raw.encode()) > 32768:
            raise InvalidContent("Response too large.")
        data = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise InvalidContent("Invalid JSON.") from None
    if not isinstance(data, dict) or data.get("generated") is not True:
        raise InvalidContent("Expected generated content.")
    return data


def _text(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or not value.replace("\n", " ").isprintable()):
        raise InvalidContent("Invalid or oversized text.")
    return value.strip()


def parse_explanation(raw):
    data = _load(raw)
    if set(data) != {"text", "generated", "sources"} or data["sources"] != []:
        raise InvalidContent("Expected an explanation without sources.")
    return Explanation(_text(data["text"], 2000))


def _item(item):
    if not isinstance(item, dict) or set(item) != {"question", "choices", "answer", "rationale"}:
        raise InvalidContent("Invalid quiz item.")
    choices = item["choices"]
    if not isinstance(choices, list) or not 2 <= len(choices) <= 5:
        raise InvalidContent("Expected 2–5 choices.")
    choices = tuple(_text(choice, 200) for choice in choices)
    if len({_normalize(choice) for choice in choices}) != len(choices):
        raise InvalidContent("Duplicate choice.")
    answer = item["answer"]
    if type(answer) is not int or not 0 <= answer < len(choices):
        raise InvalidContent("Invalid answer index.")
    return QuizItem(_text(item["question"], 500), choices, answer, _text(item["rationale"], 500))


def _count(count):
    if type(count) is not int or not 1 <= count <= 10:
        raise InvalidContent("Expected 1–10 items.")


def parse_quiz(raw, count):
    _count(count)
    data = _load(raw)
    if set(data) != {"items", "generated"} or not isinstance(data["items"], list) or len(data["items"]) != count:
        raise InvalidContent("Unexpected quiz fields or item count.")
    return Quiz(tuple(_item(item) for item in data["items"]))


def _normalize(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def fixture_key(contract, **inputs):
    """Hash the normalized contract and its complete, minimal input."""
    if contract == "explain.v1" and set(inputs) == {"topic", "level", "question"}:
        if inputs["question"] is not None:
            inputs["question"] = _normalize(_text(inputs["question"], 300))
    elif contract == "quiz.v1" and set(inputs) == {"topic", "level", "count"}:
        _count(inputs["count"])
    else:
        raise InvalidContent("Unexpected learning contract or input fields.")
    inputs["topic"] = _normalize(_text(inputs["topic"], 80))
    if inputs["level"] is not None:
        inputs["level"] = _normalize(_text(inputs["level"], 20))
        if inputs["level"] == "unspecified":
            inputs["level"] = None
        elif inputs["level"] not in ("beginner", "intermediate", "advanced"):
            raise InvalidContent("Unknown skill level.")
    canonical = json.dumps(dict(contract=contract, **inputs), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(canonical.encode()).hexdigest()


class MockLearningProvider:
    def __init__(self, record_usage):
        self.record_usage = record_usage
        self.fixtures = json.loads(Path(__file__).with_name("fixtures.json").read_text(encoding="utf-8"),
                                   object_pairs_hook=_unique)

    def _resolve(self, contract, **inputs):
        digest = fixture_key(contract, **inputs)
        if digest not in self.fixtures:
            return None
        raw = json.dumps(self.fixtures[digest], ensure_ascii=False)
        if contract == "explain.v1":
            content = parse_explanation(raw)
        else:
            content = parse_quiz(raw, inputs["count"])
        self.record_usage(Usage("mock", contract, digest))
        return content

    def explain(self, topic, level=None, question=None):
        return self._resolve("explain.v1", topic=topic, level=level, question=question)

    def quiz(self, topic, level, count):
        return self._resolve("quiz.v1", topic=topic, level=level, count=count)
