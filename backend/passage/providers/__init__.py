"""Structured candidate extraction for sources that need human review."""

from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class ProviderUsage:
    provider: str
    model_id: str
    duration_ms: float
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


@dataclass(frozen=True)
class StructuredExtraction(Generic[T]):
    candidate: T | None
    usage: ProviderUsage


class StructuredExtractionProvider(Protocol):
    """Implementations propose schema-validated candidates from untrusted text."""

    def extract(self, content: str, schema: type[T]) -> StructuredExtraction[T]: ...
