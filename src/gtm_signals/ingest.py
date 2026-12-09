"""Strict JSON validation and whitespace/case normalization."""
import json
from datetime import date
from pathlib import Path
from .classify import RULES
from .models import Company, Signal


def text(value: object) -> str:
    """Require a nonempty string and trim surrounding whitespace."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonempty string")
    return value.strip()


def records(path: Path, fields: set[str]) -> list[dict]:
    """Load an array with exact record fields and unique identifiers."""
    data = json.loads(path.read_text())
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON array")
    seen: set[str] = set()
    for record in data:
        if not isinstance(record, dict) or set(record) != fields:
            raise ValueError(f"{path}: invalid record fields")
        identifier = text(record["id"]).lower()
        if identifier in seen:
            raise ValueError(f"{path}: duplicate id {identifier}")
        seen.add(identifier)
    return data


def load(companies_path: Path, signals_path: Path) -> tuple[list[Company], list[Signal]]:
    """Validate references/types/dates; lowercase identifiers and categorical fields."""
    companies = []
    for row in records(companies_path, set(Company.__dataclass_fields__)):
        if not isinstance(row["cloud_focus"], list):
            raise ValueError("cloud_focus must be a list")
        values = {k: text(v) for k, v in row.items() if k != "cloud_focus"}
        for key in ("id", "domain", "industry", "size_band", "region"):
            values[key] = values[key].lower()
        companies.append(Company(**values, cloud_focus=[text(v).lower() for v in row["cloud_focus"]]))
    ids = {c.id for c in companies}
    signals = []
    for row in records(signals_path, set(Signal.__dataclass_fields__)):
        strength = row["strength"]
        if type(strength) is not int or not 1 <= strength <= 5:
            raise ValueError("strength must be an integer from 1 to 5")
        values = {k: text(v) for k, v in row.items() if k != "strength"}
        for key in ("id", "company_id", "type"):
            values[key] = values[key].lower()
        if values["company_id"] not in ids or values["type"] not in RULES:
            raise ValueError("Unknown company_id or signal type")
        parsed = date.fromisoformat(values.pop("date"))
        if parsed.isoformat() != row["date"].strip():
            raise ValueError("date must use YYYY-MM-DD")
        signals.append(Signal(**values, date=parsed, strength=strength))
    return companies, signals
