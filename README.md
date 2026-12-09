# GTM Signals Intelligence Engine

[![pytest](https://github.com/RealEthanSequeira/gtm-signals-intelligence-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/RealEthanSequeira/gtm-signals-intelligence-engine/actions/workflows/ci.yml)

A Technical GTM portfolio project that identifies and prioritizes companies showing buying or intent signals relevant to cloud Marketplace and PRM / partnerships motions.

## Business Problem

GTM teams often miss high-potential accounts because useful commercial signals are scattered across hiring pages, funding announcements, news, cloud ecosystems, company websites, and partnership activity.

Reps may manually research dozens of companies to determine which ones are actively investing in cloud alliances, marketplaces, partner programs, or ecosystem growth.

The GTM Signals Intelligence Engine is designed to collect, normalize, classify, score, and explain these signals so GTM teams can prioritize the companies showing the strongest evidence of relevant buying intent.

## Core Workflow

Company  
↓  
Signals  
↓  
Normalize  
↓  
Classify  
↓  
Score  
↓  
Explain  
↓  
Rank

## Scoring Modes

### Marketplace Mode

Evaluates whether a company appears likely to invest in or benefit from cloud Marketplace and co-sell motions.

Example signals may include:

- Hiring cloud alliance leaders
- Hiring Marketplace roles
- AWS, Azure, or Google Cloud partnership announcements
- Marketplace launches
- Co-sell activity
- Cloud ecosystem investment
- Recent funding or expansion

### PRM Mode

Evaluates whether a company appears likely to invest in partner relationship management or broader partnership infrastructure.

Example signals may include:

- Hiring partnership leaders
- Hiring Partner Operations roles
- Building channel or reseller programs
- Expanding partner teams
- Launching partner programs
- Strategic partnership announcements
- Ecosystem investment

## V1 Scope

The first version will intentionally use sample data instead of live external sources.

V1 will include:

- 10 sample companies
- 20–30 sample GTM signals
- A normalized signal structure
- Marketplace scoring
- PRM scoring
- Ranked company output
- Human-readable explanations for each score

V1 will NOT yet include:

- Live web monitoring
- LinkedIn scraping
- Salesforce production access
- Slack alerts
- n8n automation
- Clay
- Continuous scheduling
- Autonomous CRM updates

These capabilities may be introduced incrementally after the core data model and scoring logic are proven.

## Development Philosophy

This project follows:

**UNDERSTAND → DESIGN → BUILD → TEST → DEBUG → UNDERSTAND → DOCUMENT → DEMO**

AI coding tools may assist with implementation, but important architecture, business rules, data flow, and technical decisions must be understood and explainable.

## Technical Goals

This project will progressively develop practical skills in:

- Python
- SQL and relational databases
- APIs and HTTP
- Postman
- JSON
- Webhooks
- n8n
- Enrichment workflows
- Git and GitHub
- System architecture
- Error handling
- Automation
- Technical communication

## Project Status

Milestone 1 is shipped: sample ingestion, classification, Marketplace and PRM scoring, SQL ranking, explanations, tests, and captured demo output. See [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Quickstart

Use Python 3.12 from the repository root:

```bash
python -m pip install -e '.[dev]'
python -m pytest
python -m gtm_signals demo --as-of 2026-06-01
```

The CLI has no third-party runtime dependencies; pytest is dev-only. Without an editable installation, prefix CLI commands with `PYTHONPATH=src` (on POSIX shells). `python -m pytest` discovers `src` through pyproject.toml.

For a persistent database:

```bash
python -m gtm_signals ingest --db gtm_signals.db
python -m gtm_signals score --db gtm_signals.db --mode marketplace --as-of 2026-06-01
python -m gtm_signals rank --db gtm_signals.db --mode marketplace
python -m gtm_signals explain --db gtm_signals.db --mode marketplace --company NimbusLedger
python -m gtm_signals score --db gtm_signals.db --mode prm --as-of 2026-06-01
python -m gtm_signals rank --db gtm_signals.db --mode prm
python -m gtm_signals explain --db gtm_signals.db --mode prm --company PartnerPilot
```

`ingest` replaces the dataset and clears existing scores. `score` persists the latest run for the chosen mode. `rank` orders results in SQLite; `explain` supports any company name, case-insensitively. `demo` uses a temporary database and prints both full rankings and their leaders' explanations. Omit `--as-of` to use today's date; pass it explicitly for reproducible results.

## Architecture

```text
Company (data/companies.json)
   |
Signals (data/signals.json)
   |
Normalize (ingest.py: validate and trim/lowercase)
   |
Classify (classify.py: keywords and mismatch warnings)
   |
Score (scoring.py + config/weights.json)
   |
Explain (explain.py: top 3 evidence contributions)
   |
Rank (db.py: SQLite ORDER BY -> cli.py table)
```

SQLite persists normalized companies, signals, and scores. Explanations use the same contribution calculation as scoring; ranked results come from SQL.

## Scoring and data conventions

Ingestion trims all strings, preserves display-name/title/summary/source case, and lowercases identifiers, signal types, domains, industries, size bands, regions, and cloud focus values. It validates exact fields, unique IDs, company references, ISO dates, known types, and integer strengths from 1 to 5. Keyword classification checks supplied types and prints disagreements in a warning table; supplied types remain the scoring input. Sample data has zero mismatches.

For each mode, raw score is the sum of `weight[type] * strength * 0.5 ** (days_since / half_life_days)`. The configuration uses a 45-day half-life. Evidence dated after `--as-of` contributes zero. Each company's normalized score is `100 * raw / maximum_raw` within the current dataset and mode; all-zero datasets remain zero. Scores are relative priorities, not purchase probabilities. SQL sorts by full precision score descending, then case-insensitive company name and ID. Display values are rounded to two decimals.

Explanations show the top three positive contributions in normalized score points (the same scaling as the company total), with dates and titles; omitted evidence can also contribute to the total. Independently rounded points may differ from the displayed total by a hundredth. Changing weights requires scoring again before explaining stored scores.

## Demo excerpt

```text
MARKETPLACE ranking (as of 2026-06-01)
Rank | Company | Score
   1 | NimbusLedger | 100.00
   2 | RelayForge | 70.15
   3 | CloudHarbor | 55.92

PRM ranking (as of 2026-06-01)
Rank | Company | Score
   1 | PartnerPilot | 100.00
   2 | ChannelNest | 80.35
   3 | AllianceWorks | 59.83
```

The different leaders reflect Marketplace execution signals versus partner program and channel investment. See [the captured demo](demo/output.md) for all 10 companies in both modes and top-company explanations.
