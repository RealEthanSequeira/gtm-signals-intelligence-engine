"""Command-line collection, ingestion, scoring, SQL ranking, explanations, and demo."""
import argparse
import json
from datetime import date
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from . import db, live
from .classify import mismatches
from .explain import explain
from .ingest import load
from .scoring import load_weights, score

ROOT = Path(__file__).resolve().parents[2]


def ingest_data(connection: sqlite3.Connection, companies: Path, signals: Path) -> None:
    """Load data and print a warning table when supplied types disagree."""
    accounts, evidence = load(companies, signals)
    warnings = mismatches(evidence)
    if warnings:
        print("WARNING: classification mismatches\nSignal | Supplied type | Inferred type")
        for row in warnings:
            print(" | ".join(row))
    db.ingest(connection, accounts, evidence)
    print(f"Ingested {len(accounts)} companies and {len(evidence)} signals; {len(warnings)} classification mismatches.")


def collect_live(companies_path: Path, boards_path: Path, out_path: Path, days: int) -> None:
    """Collect live evidence, merge it into the signals file, and report per company."""
    companies = live.load_company_rows(companies_path)
    boards = live.load_boards(boards_path)
    today = date.today()
    found, warnings = live.collect(companies, boards, today, days)
    existing = []
    if out_path.exists():
        payload = json.loads(out_path.read_text())
        if not isinstance(payload, list):
            raise ValueError(f"{out_path}: expected a JSON array")
        existing = payload
    merged, added = live.merge(existing, found)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(merged, indent=2) + "\n")
    for warning in warnings:
        print(f"WARNING: source skipped: {warning}")
    per_company: dict[str, int] = {}
    for signal in found:
        per_company[signal.company_id] = per_company.get(signal.company_id, 0) + 1
    names = {c.id: c.name for c in companies}
    print("Company | New signals")
    for company in companies:
        print(f"{names[company.id]} | {per_company.get(company.id, 0)}")
    print(f"Collected {added} new live signals from {len(companies)} companies "
          f"({len(merged)} total in {out_path}); {len(warnings)} sources skipped.")


def print_ranking(connection: sqlite3.Connection, mode: str) -> None:
    """Print the SQL-ranked table without rounding before ordering."""
    rows = db.ranking(connection, mode)
    if not rows:
        raise ValueError(f"No {mode} scores; run score first")
    print(f"\n{mode.upper()} ranking (as of {rows[0][1].as_of})")
    print("Rank | Company | Score")
    for position, (name, result) in enumerate(rows, 1):
        print(f"{position:>4} | {name} | {result.points:.2f}")


def run_demo(as_of: date, config: dict) -> None:
    """Run both motions in a temporary database and explain their leaders."""
    with TemporaryDirectory() as directory:
        connection = db.connect(Path(directory) / "demo.db")
        try:
            ingest_data(connection, ROOT / "data/companies.json", ROOT / "data/signals.json")
            companies, signals = db.dataset(connection)
            for mode in ("marketplace", "prm"):
                db.persist(connection, score(companies, signals, mode, as_of, config))
                print_ranking(connection, mode)
                result = db.ranking(connection, mode)[0][1]
                company = next(c for c in companies if c.id == result.company_id)
                print("\n" + explain(company, result, signals, config))
        finally:
            connection.close()


def main(argv: list[str] | None = None) -> int:
    """Parse CLI options and return a process exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("ingest", "score", "rank", "explain", "demo", "collect"):
        sub = commands.add_parser(command)
        sub.add_argument("--db", type=Path, default=Path("gtm_signals.db"))
        if command in ("score", "rank", "explain"):
            sub.add_argument("--mode", choices=("marketplace", "prm"), required=True)
        if command in ("score", "demo"):
            sub.add_argument("--as-of", type=date.fromisoformat, default=date.today())
        if command in ("score", "explain", "demo"):
            sub.add_argument("--weights", type=Path, default=ROOT / "config/weights.json")
        if command == "ingest":
            sub.add_argument("--companies", type=Path, default=ROOT / "data/companies.json")
            sub.add_argument("--signals", type=Path, default=ROOT / "data/signals.json")
        if command == "explain":
            sub.add_argument("--company", required=True)
        if command == "collect":
            sub.add_argument("--companies", type=Path, default=ROOT / "data/companies.live.example.json")
            sub.add_argument("--boards", type=Path, default=ROOT / "config/boards.example.json")
            sub.add_argument("--out", type=Path, default=ROOT / "data/live_signals.json")
            sub.add_argument("--days", type=int, default=90)
    args = parser.parse_args(argv)
    try:
        config = load_weights(args.weights) if hasattr(args, "weights") else None
        if args.command == "demo":
            run_demo(args.as_of, config)
            return 0
        if args.command == "collect":
            if args.days <= 0:
                raise ValueError("--days must be positive")
            collect_live(args.companies, args.boards, args.out, args.days)
            return 0
        connection = db.connect(args.db)
        try:
            if args.command == "ingest":
                ingest_data(connection, args.companies, args.signals)
            elif args.command == "rank":
                print_ranking(connection, args.mode)
            else:
                companies, signals = db.dataset(connection)
                if args.command == "score":
                    if not companies:
                        raise ValueError("No companies in the database; run ingest first")
                    db.persist(connection, score(companies, signals, args.mode, args.as_of, config))
                    print(f"Scored {len(companies)} companies for {args.mode} as of {args.as_of}.")
                else:
                    company = next((c for c in companies if c.name.casefold() == args.company.strip().casefold()), None)
                    if company is None:
                        raise ValueError(f"Unknown company: {args.company}")
                    result = next((s for _, s in db.ranking(connection, args.mode) if s.company_id == company.id), None)
                    if result is None:
                        raise ValueError("No score for this company; run score first")
                    expected = next(s for s in score(companies, signals, args.mode, result.as_of, config) if s.company_id == company.id)
                    if expected != result:
                        raise ValueError("Weights differ from persisted scores; rerun score with these weights")
                    print(explain(company, result, signals, config))
        finally:
            connection.close()
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(2, f"error: {error}\n")
    return 0
