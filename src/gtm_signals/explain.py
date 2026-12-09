"""Business explanations grounded in individual signal contributions."""
from .models import Company, Signal, Score
from .scoring import contribution


def explain(company: Company, result: Score, signals: list[Signal], config: dict) -> str:
    """Describe the top three signals in normalized company-score points."""
    evidence = [(s, contribution(s, result.mode, result.as_of, config))
                for s in signals if s.company_id == company.id]
    evidence = sorted((item for item in evidence if item[1] > 0), key=lambda item: (-item[1], item[0].id))[:3]
    motion = "cloud Marketplace and co-sell investment" if result.mode == "marketplace" else "partner program and channel investment"
    lines = [f"{company.name} — {result.mode}: {result.points:.2f}/100 (as of {result.as_of})"]
    if evidence:
        lines.append(f"Recent evidence led by '{evidence[0][0].title}' indicates potential demand for {motion}.")
    else:
        lines.append("No contributing evidence is available as of this date.")
    for signal, raw in evidence:
        points = raw * result.points / result.raw if result.raw else 0.0
        lines.append(f"  - {signal.type} | {signal.title} | {signal.date} | {points:.2f} points")
    return "\n".join(lines)
