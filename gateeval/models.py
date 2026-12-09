"""Serializable contracts shared by agents, scorers and the dashboard."""

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Answer:
    status: str
    message: str
    amount_cents: int = 0
    items: list[str] = field(default_factory=list)
    reason: str = ""


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    duration_ms: float


@dataclass
class Execution:
    answer: Answer
    calls: list[ToolCall]
    refunds: list[dict[str, Any]]
    latency_ms: float
    input_tokens: int = 0
    output_tokens: int = 0
    model_calls: int = 0
    error: str | None = None


@dataclass
class Metric:
    name: str
    score: float
    passed: bool
    reason: str


def serialize(value: Any) -> dict[str, Any]:
    return asdict(value)
