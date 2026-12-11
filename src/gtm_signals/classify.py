"""Ordered keyword rules for independent classification of supplied types."""
from .models import Signal

RULES: dict[str, tuple[str, ...]] = {
    "hiring_cloud_alliances": (
        "hiring cloud alliance", "cloud alliances leader", "cloud alliances",
        "alliances manager", "alliance manager", "strategic alliances",
        "partner development",
    ),
    "hiring_marketplace_ops": (
        "hiring marketplace", "marketplace operations role", "marketplace operations",
        "marketplace manager",
    ),
    "hiring_partnerships": (
        "hiring partnership", "partner operations role", "head of partnerships",
        "director of partnerships", "partnerships manager", "partnerships lead",
        "partner operations", "partner manager", "partnerships associate",
    ),
    "marketplace_launch": (
        "marketplace launch", "listed on aws marketplace", "aws marketplace",
        "azure marketplace", "google cloud marketplace",
    ),
    "cloud_partnership_announcement": (
        "cloud partnership", "aws partner", "azure partner", "google cloud partner",
        "partnership with aws", "partnership with azure", "partnership with google cloud",
    ),
    "cosell_activity": ("co-sell", "cosell", "co-selling"),
    "funding_round": (
        "funding round", "series a", "series b", "series c", "series d",
        "raises $", "raised $", "secures $", "lands $",
    ),
    "partner_program_launch": (
        "partner program", "reseller program", "launches partner",
        "channel program", "partner network",
    ),
    "channel_expansion": (
        "channel expansion", "expanding reseller", "channel sales",
        "channel account manager", "reseller network", "channel manager",
    ),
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
