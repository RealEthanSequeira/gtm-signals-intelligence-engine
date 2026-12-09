"""Ordered keyword rules for independent classification of supplied types."""
from .models import Signal

RULES: dict[str, tuple[str, ...]] = {
    "hiring_cloud_alliances": ("hiring cloud alliance", "cloud alliances leader"),
    "hiring_marketplace_ops": ("hiring marketplace", "marketplace operations role"),
    "hiring_partnerships": ("hiring partnership", "partner operations role"),
    "marketplace_launch": ("marketplace launch", "listed on aws marketplace"),
    "cloud_partnership_announcement": ("cloud partnership", "aws partner", "azure partner"),
    "cosell_activity": ("co-sell", "cosell"),
    "funding_round": ("funding round", "series a", "series b"),
    "partner_program_launch": ("partner program", "reseller program"),
    "channel_expansion": ("channel expansion", "expanding reseller"),
}


def classify(title: str, summary: str) -> str:
    """Return the first matching type, or unknown if no rule matches."""
    text = f"{title} {summary}".lower()
    for signal_type, phrases in RULES.items():
        if any(phrase in text for phrase in phrases):
            return signal_type
    return "unknown"


def mismatches(signals: list[Signal]) -> list[tuple[str, str, str]]:
    """Return signal id, supplied type, and inferred type for disagreements."""
    return [(s.id, s.type, classify(s.title, s.summary)) for s in signals
            if s.type != classify(s.title, s.summary)]
