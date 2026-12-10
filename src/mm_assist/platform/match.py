from __future__ import annotations

from dataclasses import dataclass


@dataclass
class MatchHit:
    score: float
    cx: int
    cy: int
    x: int
    y: int
    w: int
    h: int
    margin: float = 0.0


def match_template(*args,**kwargs):
    return None
