from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class FactoryProposal:
    category: str
    name: str
    objective: str
    schedule: str | None
