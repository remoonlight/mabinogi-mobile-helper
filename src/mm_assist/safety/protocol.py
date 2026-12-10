from __future__ import annotations

from dataclasses import dataclass
import math
from numbers import Real

SUPPORTED_VERSION = 'LIVE_TEST_PROTOCOL_V2'
MAX_LEASE_S = 60.0
REQUIRED_ACTIONS = frozenset({'click', 'drag', 'key'})


@dataclass(frozen=True)
class ProtocolContract:
    version: str
    lease_s: Real
    actions: frozenset[str]

    def __post_init__(self) -> None:
        if not isinstance(self.version, str) or self.version != SUPPORTED_VERSION:
            raise ValueError('unsupported protocol version')
        if (isinstance(self.lease_s, bool) or not isinstance(self.lease_s, Real)
                or not math.isfinite(self.lease_s) or not 0 < self.lease_s <= MAX_LEASE_S):
            raise ValueError('lease ceiling must be finite and within (0, 60] seconds')
        if not isinstance(self.actions, frozenset) or self.actions != REQUIRED_ACTIONS:
            raise ValueError('protocol actions must be exactly click, drag and key')
