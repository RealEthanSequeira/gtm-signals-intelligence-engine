"""Live collection of GTM evidence from free public sources (no API keys).

Sources:
- Google News RSS: funding, partnership, marketplace, and channel coverage.
  The feed's terms restrict it to personal, non-commercial use; this project
  is a personal portfolio demonstration, not a commercial product.
- Greenhouse and Lever public job boards: direct hiring evidence.

Network access uses only the standard library so the CLI keeps zero
third-party runtime dependencies. Every collector degrades gracefully: a
failed source is reported and collection continues with the rest.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import difflib
from dataclasses import dataclass
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from .classify import classify
from .models import Company

USER_AGENT = "gtm-signals/0.2 (+https://github.com/RealEthanSequeira/gtm-signals-intelligence-engine)"
REQUEST_TIMEOUT_SECONDS = 15
POLITE_DELAY_SECONDS = 2.0
NEWS_QUERY = '"{name}" (funding OR raises OR partnership OR marketplace OR alliances OR channel OR reseller OR co-sell)'
SENIOR_TITLES = ("chief", "vp", "vice president", "head", "director", "lead", "senior manager")
JOB_BASE_STRENGTH = 4
NEWS_STRENGTH = {"funding_round": 4}
DEFAULT_NEWS_STRENGTH = 3
SUMMARY_LIMIT = 240
NEWS_CAP_PER_TYPE = 3


class LiveSourceError(RuntimeError):
    """A live source could not be fetched or parsed."""


@dataclass(frozen=True)
class LiveSignal:
    """A validated live evidence record, ready to merge into a signals file."""

    id: str
    company_id: str
    type: str
    source: str
    date: str
    title: str
    summary: str
    strength: int
    origin: str  # google_news | greenhouse | lever
    body: str = ""  # cleaned posting text, when the board provides it


def fetch(url: str) -> bytes:
    """GET a URL with a descriptive user agent and a hard timeout."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return response.read()


def strip_markup(fragment: str) -> str:
    """Reduce an RSS HTML snippet to plain trimmed text."""
    return html.unescape(re.sub(r"<[^>]+>", " ", fragment)).strip()


def headline(title: str) -> str:
    """Drop Google News' trailing ' - Source' suffix from a title."""
    return title.rsplit(" - ", 1)[0].strip() if " - " in title else title.strip()


FUNCTION_WORDS = {"and", "or", "for", "of", "to", "in", "on", "with", "at", "the", "&"}


def weak_mention(title: str, name: str, match: re.Match) -> bool:
    """A match is weak when the name only trails a list as the final word.

    '...Donations for Opera Orlando Education and Outreach' is about an
    opera company; 'Salesforce and Outreach Announce Merger' has the same
    'and Outreach' phrase but keeps the company as a subject of the story.
    """
    if match.end() < len(title.rstrip('.!?')):
        return False
    before = title[:match.start()].rstrip()
    preceding = before.split()[-1].lower() if before.split() else ""
    return preceding in FUNCTION_WORDS


def mentions_company(title: str, name: str) -> bool:
    """Require the company name as a standalone, correctly cased subject.

    Google News matches on article bodies, so a query for Ramp also returns
    stories about a Senate campaign 'ramp-up' or a competitor's round. A
    case-sensitive whole-word check on the headline removes most of that
    noise, and matches where the name only trails a list as the final word
    are rejected as non-subjects. Residual noise remains possible for very
    generic names, so news signals are treated as leads, not evidence.
    """
    pattern = re.compile(r"\b" + re.escape(name) + r"\b")
    return any(not weak_mention(title, name, match) for match in pattern.finditer(title))


def signal_id(company_id: str, title: str, day: date) -> str:
    """Deterministic identifier so recollection dedupes the same evidence."""
    key = f"{company_id}|{' '.join(title.lower().split())}|{day.isoformat()}"
    return "live-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def news_signals(company: Company, today: date, days: int,
                 fetcher=None) -> list[LiveSignal]:
    """Classify recent Google News coverage of one company into signals."""
    fetcher = fetcher or fetch
    query = urllib.parse.urlencode({
        "q": NEWS_QUERY.format(name=company.name),
        "hl": "en-US", "gl": "US", "ceid": "US:en",
    })
    try:
        payload = fetcher(f"https://news.google.com/rss/search?{query}")
    except Exception as error:
        raise LiveSourceError(f"google news for {company.name}: {error}") from error
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as error:
        raise LiveSourceError(f"google news for {company.name}: invalid XML") from error
    found: list[LiveSignal] = []
    for item in root.iter("item"):
        title_node = item.find("title")
        if title_node is None or not (title_node.text or "").strip():
            continue
        title = headline(title_node.text.strip())
        if not mentions_company(title, company.name):
            continue
        link_node = item.find("link")
        url = (link_node.text or "").strip() if link_node is not None else ""
        summary = ""
        description = item.find("description")
        if description is not None and description.text:
            summary = strip_markup(description.text)[:SUMMARY_LIMIT]
        day: date | None = None
        published = item.find("pubDate")
        if published is not None and published.text:
            try:
                day = parsedate_to_datetime(published.text).date()
            except (TypeError, ValueError):
                day = None
        if day is None or not 0 <= (today - day).days <= days:
            continue
        signal_type = classify(title, summary)
        if signal_type == "unknown":
            continue
        found.append(LiveSignal(
            id=signal_id(company.id, title, day),
            company_id=company.id,
            type=signal_type,
            source=url or f"google news search: {company.name}",
            date=day.isoformat(),
            title=f"News: {title}",
            summary=summary or title,
            strength=NEWS_STRENGTH.get(signal_type, DEFAULT_NEWS_STRENGTH),
            origin="google_news",
        ))
    return found


def job_strength(title: str) -> int:
    """Senior hiring is stronger evidence of a funded, committed motion."""
    lowered = title.lower()
    return 5 if any(marker in lowered for marker in SENIOR_TITLES) else JOB_BASE_STRENGTH


def job_signals(company: Company, platform: str, slug: str, today: date, days: int,
                fetcher=None) -> list[LiveSignal]:
    """Classify open public job postings for one company into hiring signals."""
    fetcher = fetcher or fetch
    if platform == "greenhouse":
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
    elif platform == "lever":
        url = f"https://api.lever.co/v0/postings/{urllib.parse.quote(slug)}?mode=json"
    else:
        raise LiveSourceError(f"unknown job board platform: {platform}")
    try:
        payload = fetcher(url)
        data = json.loads(payload)
    except Exception as error:
        raise LiveSourceError(f"{platform} board {slug}: {error}") from error
    postings = data.get("jobs", []) if platform == "greenhouse" else data
    if not isinstance(postings, list):
        raise LiveSourceError(f"{platform} board {slug}: unexpected response")
    found: list[LiveSignal] = []
    for posting in postings:
        if not isinstance(posting, dict):
            continue
        if platform == "greenhouse":
            title = str(posting.get("title") or "").strip()
            link = str(posting.get("absolute_url") or "").strip()
            location = str((posting.get("location") or {}).get("name") or "").strip()
            stamp = str(posting.get("updated_at") or "")
            body = strip_markup(str(posting.get("content") or ""))
        else:
            title = str(posting.get("text") or "").strip()
            link = str(posting.get("hostedUrl") or "").strip()
            location = str((posting.get("categories") or {}).get("location") or "").strip()
            created = posting.get("createdAt")
            stamp = (datetime.fromtimestamp(created / 1000, tz=timezone.utc).isoformat()
                     if isinstance(created, (int, float)) else "")
            sections = [str(posting.get("description") or "")]
            for group in posting.get("lists") or []:
                if isinstance(group, dict):
                    sections.append(str(group.get("text") or ""))
                    sections.append(str(group.get("content") or ""))
            body = strip_markup(" ".join(sections))
        if not title:
            continue
        signal_type = classify(title, "")
        if signal_type == "unknown":
            continue
        day = today
        if stamp:
            try:
                day = date.fromisoformat(stamp[:10])
            except ValueError:
                day = today
        if not 0 <= (today - day).days <= days:
            continue
        heading = f"{company.name} is hiring: {title}"
        found.append(LiveSignal(
            id=signal_id(company.id, heading, day),
            company_id=company.id,
            type=signal_type,
            source=link or f"{platform} board: {slug}",
            date=day.isoformat(),
            title=heading,
            summary=(f"Open role: {title}" + (f" ({location})." if location else ".")),
            strength=job_strength(title),
            origin=platform,
            body=body,
        ))
    return found


NEWS_CLUSTER_WINDOW_DAYS = 45
NEWS_CLUSTER_SIMILARITY = 0.35
NEWS_STOPWORDS = frozenset({
    "the", "a", "an", "in", "on", "at", "to", "of", "for", "and", "or", "as",
    "with", "by", "from", "after", "amid", "following",
})


def news_tokens(title: str) -> set[str]:
    """Significant alphabetic tokens of a headline, minus the News: prefix."""
    title = title.lower().removeprefix("news: ")
    return {word for word in re.findall(r"[a-z]+", title)
            if len(word) > 1 and word not in NEWS_STOPWORDS}


AMOUNT_PATTERN = re.compile(r"\$\s?(\d+(?:\.\d+)?)\s?(billion|bn|b|million|m)\b")


def news_amounts(title: str) -> set[tuple[str, str]]:
    """Dollar figures in a headline, normalized to (value, b|m).

    Coverage of one funding round cites the same numbers across outlets even
    when the wording diverges, so a shared amount is strong same-event
    evidence. Two distinct rounds in one window rarely share a figure.
    """
    return {(value, "b" if unit.startswith("b") else "m")
            for value, unit in AMOUNT_PATTERN.findall(title.lower())}


def same_event(first: LiveSignal, second: LiveSignal) -> bool:
    """Two headlines describe one event when close in time and overlapping
    in wording, or when they cite the same dollar amounts.

    Conservative by design: different partner names, different rounds, or
    coverage weeks apart produce different token sets, amounts, or gaps and
    stay separate. Chains are bounded by the 45-day window.
    """
    gap = abs((date.fromisoformat(first.date) - date.fromisoformat(second.date)).days)
    if gap > NEWS_CLUSTER_WINDOW_DAYS:
        return False
    if news_amounts(first.title) & news_amounts(second.title):
        return True
    first_tokens, second_tokens = news_tokens(first.title), news_tokens(second.title)
    if not first_tokens or not second_tokens:
        return False
    overlap = len(first_tokens & second_tokens) / len(first_tokens | second_tokens)
    return overlap >= NEWS_CLUSTER_SIMILARITY


def event_clusters(group: list[LiveSignal]) -> list[list[LiveSignal]]:
    """Group one company's same-type news into distinct events (union-find)."""
    ordered = sorted(group, key=lambda s: (s.date, s.id))
    parent = list(range(len(ordered)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for i in range(len(ordered)):
        for j in range(i + 1, len(ordered)):
            if same_event(ordered[i], ordered[j]):
                root_i, root_j = find(i), find(j)
                if root_i != root_j:
                    parent[root_j] = root_i
    clusters: dict[int, list[LiveSignal]] = {}
    for index, signal in enumerate(ordered):
        clusters.setdefault(find(index), []).append(signal)
    return list(clusters.values())


def news_representative(cluster: list[LiveSignal]) -> LiveSignal:
    """One signal per event: earliest date, strongest evidence, corroboration noted.

    Corroboration by other outlets confirms the event but must not add points
    on its own, so only the representative reaches the scoring dataset.
    """
    ordered = sorted(cluster, key=lambda s: (s.date, s.id))
    representative = ordered[0]
    summary = representative.summary
    if len(ordered) > 1:
        summary += f" Corroborated across {len(ordered)} headlines."
    return LiveSignal(**{**representative.__dict__, "summary": summary,
                         "strength": max(s.strength for s in ordered)})


JOB_BODY_SIMILARITY = 0.95


def same_requisition(first: LiveSignal, second: LiveSignal) -> bool:
    """Two postings are one requisition when their bodies nearly match.

    Boards repost one role per location (bodies differ only in the office
    sentence) and sometimes relist it under a second title with the body
    unchanged. With no body available, only the exact same title merges.
    """
    if first.body and second.body:
        first_text = " ".join(first.body.lower().split())
        second_text = " ".join(second.body.lower().split())
        if first_text == second_text:
            return True
        matcher = difflib.SequenceMatcher(None, first_text, second_text)
        return matcher.real_quick_ratio() >= JOB_BODY_SIMILARITY \
            and matcher.quick_ratio() >= JOB_BODY_SIMILARITY \
            and matcher.ratio() >= JOB_BODY_SIMILARITY
    if first.body or second.body:
        return False
    role_first = first.title.split("is hiring: ", 1)[-1]
    role_second = second.title.split("is hiring: ", 1)[-1]
    return " ".join(role_first.lower().split()) == " ".join(role_second.lower().split())


def job_clusters(group: list[LiveSignal]) -> list[list[LiveSignal]]:
    """Group one company's same-type postings into distinct requisitions."""
    ordered = sorted(group, key=lambda s: (s.date, s.id))
    parent = list(range(len(ordered)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for i in range(len(ordered)):
        for j in range(i + 1, len(ordered)):
            if same_requisition(ordered[i], ordered[j]):
                root_i, root_j = find(i), find(j)
                if root_i != root_j:
                    parent[root_j] = root_i
    clusters: dict[int, list[LiveSignal]] = {}
    for index, signal in enumerate(ordered):
        clusters.setdefault(find(index), []).append(signal)
    return list(clusters.values())


def job_key(signal: LiveSignal) -> tuple[str, str]:
    return (signal.company_id, signal.type)


def merge_job_group(group: list[LiveSignal]) -> LiveSignal:
    """Collapse reposts of one requisition, preserving locations and alt titles."""
    ordered = sorted(group, key=lambda s: (s.date, s.id))
    representative = ordered[0]
    roles: list[str] = []
    locations: list[str] = []
    for signal in ordered:
        role = signal.title.split("is hiring: ", 1)[-1]
        if role not in roles:
            roles.append(role)
        match = re.search(r"\(([^()]*)\)\.$", signal.summary)
        if match:
            for part in match.group(1).split(", "):
                if part and part not in locations:
                    locations.append(part)
    summary = f"Open role: {roles[0]}"
    if locations:
        summary += f" ({', '.join(locations)})."
    else:
        summary += "."
    for alternate in roles[1:]:
        summary += f" Also listed as '{alternate}'."
    return LiveSignal(**{**representative.__dict__, "summary": summary,
                         "strength": max(s.strength for s in ordered)})


def dedupe(signals: list[LiveSignal]) -> list[LiveSignal]:
    """Collapse duplicate coverage before it reaches the scoring dataset.

    Jobs: one signal per requisition (shared body, or shared title when the
    body was not fetched), earliest date, locations and alt titles merged.
    News: headlines cluster into distinct events; each event contributes one
    signal regardless of how many outlets covered it, and distinct events
    stay separate. At most NEWS_CAP_PER_TYPE events per company and type.
    """
    jobs: dict[tuple[str, str], list[LiveSignal]] = {}
    news: dict[tuple[str, str], list[LiveSignal]] = {}
    for signal in signals:
        if signal.origin == "google_news":
            news.setdefault((signal.company_id, signal.type), []).append(signal)
        else:
            jobs.setdefault(job_key(signal), []).append(signal)
    kept = [merge_job_group(cluster) for group in jobs.values()
            for cluster in job_clusters(group)]
    for group in news.values():
        representatives = [news_representative(cluster) for cluster in event_clusters(group)]
        representatives.sort(key=lambda s: (-s.strength, s.date, s.id))
        kept.extend(representatives[:NEWS_CAP_PER_TYPE])
    return sorted(kept, key=lambda s: (s.company_id, s.date, s.id))


def merge(existing: list[dict], new: list[LiveSignal]) -> tuple[list[dict], int]:
    """Merge by identifier, newest record winning; return records and added count."""
    combined = {str(row.get("id")): row for row in existing if isinstance(row, dict) and row.get("id")}
    added = 0
    for signal in new:
        record = {
            "id": signal.id,
            "company_id": signal.company_id,
            "type": signal.type,
            "source": signal.source,
            "date": signal.date,
            "title": signal.title,
            "summary": signal.summary,
            "strength": signal.strength,
        }
        if signal.id not in combined:
            added += 1
        combined[signal.id] = record
    ordered = sorted(combined.values(), key=lambda row: (row["company_id"], row["date"], row["id"]))
    return ordered, added


def collect(companies: list[Company], boards: dict[str, dict], today: date, days: int,
            fetcher=None, sleeper=time.sleep) -> tuple[list[LiveSignal], list[str]]:
    """Collect news and hiring evidence for every company; never abort on one source."""
    fetcher = fetcher or fetch
    plan: list[tuple[str, ...]] = []
    for company in companies:
        plan.append((company.id, "news"))
        if company.id in boards:
            plan.append((company.id, "jobs"))
    found: list[LiveSignal] = []
    warnings: list[str] = []
    by_id = {company.id: company for company in companies}
    for position, (company_id, kind) in enumerate(plan):
        company = by_id[company_id]
        try:
            if kind == "news":
                found.extend(news_signals(company, today, days, fetcher))
            else:
                board = boards[company_id]
                found.extend(job_signals(company, board["platform"], board["slug"], today, days, fetcher))
        except (LiveSourceError, KeyError) as warning:
            warnings.append(str(warning))
        if position < len(plan) - 1:
            sleeper(POLITE_DELAY_SECONDS)
    return dedupe(found), warnings


def load_company_rows(path: Path) -> list[Company]:
    """Read companies for collection without requiring a signals file."""
    rows = json.loads(path.read_text())
    if not isinstance(rows, list):
        raise ValueError(f"{path}: expected a JSON array")
    companies = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id") or not row.get("name"):
            raise ValueError(f"{path}: each company needs an id and a name")
        companies.append(Company(
            id=str(row["id"]).strip().lower(),
            name=str(row["name"]).strip(),
            domain=str(row.get("domain", "")).strip().lower(),
            industry=str(row.get("industry", "")).strip().lower(),
            size_band=str(row.get("size_band", "")).strip().lower(),
            region=str(row.get("region", "")).strip().lower(),
            cloud_focus=[str(v).strip().lower() for v in row.get("cloud_focus", [])],
        ))
    return companies


def load_boards(path: Path) -> dict[str, dict]:
    """Read company_id -> {platform, slug} job board configuration."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    boards = {}
    for company_id, entry in data.items():
        if not isinstance(entry, dict) or entry.get("platform") not in ("greenhouse", "lever") \
                or not str(entry.get("slug") or "").strip():
            raise ValueError(f"{path}: {company_id} needs platform (greenhouse|lever) and slug")
        boards[str(company_id).strip().lower()] = {
            "platform": entry["platform"], "slug": str(entry["slug"]).strip(),
        }
    return boards
