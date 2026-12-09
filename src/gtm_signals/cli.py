"""Command-line ingestion, scoring, SQL ranking, explanations, and demo."""
import argparse
from datetime import date
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from . import db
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
    for command in ("ingest", "score", "rank", "explain", "demo"):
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
    args = parser.parse_args(argv)
    try:
        config = load_weights(args.weights) if hasattr(args, "weights") else None
        if args.command == "demo":
            run_demo(args.as_of, config)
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
