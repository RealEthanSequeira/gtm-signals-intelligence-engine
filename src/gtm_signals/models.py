"""Typed records shared by ingestion, scoring, and persistence."""
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Company:
    """A normalized B2B SaaS account."""

    id: str
    name: str
    domain: str
    industry: str
    size_band: str
    region: str
    cloud_focus: list[str]


@dataclass(frozen=True)
class Signal:
    """A dated piece of evidence associated with an account."""

    id: str
    company_id: str
    type: str
    source: str
    date: date
    title: str
    summary: str
    strength: int


@dataclass(frozen=True)
class Score:
    """A company score and its unnormalized evidence total."""

    company_id: str
    mode: str
    as_of: date
    raw: float
    points: float
