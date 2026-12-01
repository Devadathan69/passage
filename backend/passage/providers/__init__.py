"""Structured extraction provider boundary for M4."""

from typing import Protocol

from pydantic import BaseModel


class StructuredExtractionProvider(Protocol):
    """Implementations propose schema-validated data from untrusted source text."""

    def extract(self, content: str, schema: type[BaseModel]) -> BaseModel: ...
