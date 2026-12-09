"""Weighted evidence with exponential decay and proportional normalization."""
import json
import math
from datetime import date
from pathlib import Path
from .classify import RULES
from .models import Company, Signal, Score


def load_weights(path: Path) -> dict:
    """Require both modes, every known type, and finite nonnegative weights."""
    config = json.loads(path.read_text())
    if set(config) != {"half_life_days", "marketplace", "prm"}:
        raise ValueError("Expected half_life_days and both scoring modes")
    half_life = config["half_life_days"]
    if type(half_life) not in (int, float) or not math.isfinite(half_life) or half_life <= 0:
        raise ValueError("half_life_days must be positive and finite")
    for mode in ("marketplace", "prm"):
        weights = config[mode]
        if not isinstance(weights, dict) or set(weights) != set(RULES):
            raise ValueError("Weights must contain exactly the known signal types")
        if any(type(w) not in (int, float) or not math.isfinite(w) or w < 0 for w in weights.values()):
            raise ValueError("Weights must be finite and nonnegative")
    return config


def contribution(signal: Signal, mode: str, as_of: date, config: dict) -> float:
    """Return raw contribution; evidence after the scoring date contributes zero."""
    days = (as_of - signal.date).days
    return 0.0 if days < 0 else config[mode][signal.type] * signal.strength * 0.5 ** (days / config["half_life_days"])


def score(companies: list[Company], signals: list[Signal], mode: str,
          as_of: date, config: dict) -> list[Score]:
    """Scale raw totals by the largest total, preserving zero as zero."""
    if mode not in ("marketplace", "prm"):
        raise ValueError("Unknown scoring mode")
    totals = {c.id: 0.0 for c in companies}
    for signal in signals:
        totals[signal.company_id] += contribution(signal, mode, as_of, config)
    maximum = max(totals.values(), default=0.0)
    return [Score(c.id, mode, as_of, totals[c.id], 100 * totals[c.id] / maximum if maximum else 0.0)
            for c in companies]
