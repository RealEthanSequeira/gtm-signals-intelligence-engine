"""SQLite storage with deterministic ranking performed by SQL."""
import json
import sqlite3
from datetime import date
from pathlib import Path
from .models import Company, Signal, Score


def connect(path: Path) -> sqlite3.Connection:
    """Open a database and enable reference integrity."""
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def ingest(connection: sqlite3.Connection, companies: list[Company], signals: list[Signal]) -> None:
    """Replace the dataset and discard scores from the previous ingestion."""
    with connection:
        connection.execute("CREATE TABLE IF NOT EXISTS companies (id TEXT PRIMARY KEY, name TEXT NOT NULL, payload TEXT NOT NULL)")
        connection.execute("CREATE TABLE IF NOT EXISTS signals (id TEXT PRIMARY KEY, company_id TEXT REFERENCES companies(id), payload TEXT NOT NULL)")
        connection.execute("CREATE TABLE IF NOT EXISTS scores (company_id TEXT REFERENCES companies(id), mode TEXT, as_of TEXT, raw REAL, points REAL, PRIMARY KEY(company_id, mode))")
        connection.execute("DELETE FROM scores")
        connection.execute("DELETE FROM signals")
        connection.execute("DELETE FROM companies")
        connection.executemany("INSERT INTO companies VALUES (?, ?, ?)",
                               [(c.id, c.name, json.dumps(c.__dict__)) for c in companies])
        connection.executemany("INSERT INTO signals VALUES (?, ?, ?)",
                               [(s.id, s.company_id, json.dumps({**s.__dict__, "date": s.date.isoformat()})) for s in signals])


def dataset(connection: sqlite3.Connection) -> tuple[list[Company], list[Signal]]:
    """Reconstruct normalized records from SQLite."""
    companies = [Company(**json.loads(row[0])) for row in connection.execute("SELECT payload FROM companies ORDER BY id")]
    signals = []
    for row in connection.execute("SELECT payload FROM signals ORDER BY id"):
        values = json.loads(row[0])
        values["date"] = date.fromisoformat(values["date"])
        signals.append(Signal(**values))
    return companies, signals


def persist(connection: sqlite3.Connection, scores: list[Score]) -> None:
    """Persist one current scoring run per mode."""
    with connection:
        connection.executemany("INSERT OR REPLACE INTO scores VALUES (?, ?, ?, ?, ?)",
                               [(s.company_id, s.mode, s.as_of.isoformat(), s.raw, s.points) for s in scores])


def ranking(connection: sqlite3.Connection, mode: str) -> list[tuple[str, Score]]:
    """Order by full precision score, then company name and identifier in SQL."""
    rows = connection.execute("""SELECT c.name, s.company_id, s.mode, s.as_of, s.raw, s.points
        FROM scores s JOIN companies c ON c.id = s.company_id WHERE s.mode = ?
        ORDER BY s.points DESC, c.name COLLATE NOCASE, c.id""", (mode,))
    return [(r[0], Score(r[1], r[2], date.fromisoformat(r[3]), r[4], r[5])) for r in rows]
