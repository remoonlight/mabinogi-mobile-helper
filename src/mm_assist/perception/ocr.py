from __future__ import annotations

from dataclasses import dataclass


@dataclass
class OcrLine:
    text: str
    confidence: float
    box: list[list[float]] | None = None
