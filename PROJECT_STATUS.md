# Project Status — GTM Signals Intelligence Engine

Milestone 2 complete — 2026-12-11.

Milestone 2 adds live evidence collection from free public sources with no API keys: per-company Google News RSS queries for funding, partnership, marketplace, and channel coverage, plus public Greenhouse and Lever job boards for direct hiring evidence (`live.py`, `gtm_signals collect`). Collection reuses the Milestone 1 classifier, validation, scoring, and explanations; quality controls include exact-name subject attribution on headlines, cross-outlet event clustering (corroboration never adds points on its own), posting-body job dedupe across locations and relisted titles, a cap on distinct news events per company and type, per-source failure isolation, polite request pacing, and idempotent merges by deterministic signal ID. Job postings are first-party evidence and read "Company is hiring: Role"; news hits are third-party leads and carry a "News: " prefix pending human verification. Google News RSS terms restrict that source to personal, non-commercial use; anything beyond this portfolio should move to a licensed news data source. The classifier vocabulary now also covers real job-title and news phrasings without changing sample-data behavior. An example run against 9 public B2B SaaS companies is captured in [demo/live-output.md](demo/live-output.md) with its collected dataset in `data/live_signals.json`.

Also fixed: scoring an empty database now fails with guidance instead of silently reporting zero companies.

The classifier remains keyword-based by design; generic company names can still produce false-positive news attribution, which is why news signals are labeled leads rather than evidence (see the README).

Milestone 1 complete — 2026-12-09.

Milestone 1 is shipped with 10 fictional B2B SaaS companies, 27 validated and normalized signals, independent keyword classification with mismatch warnings, configurable Marketplace and PRM scoring with recency decay, SQLite persistence and SQL ranking, per-company explanations, a CLI, pytest coverage, Python 3.12 CI, and captured demo output.

The reproducible demo uses `--as-of 2026-06-01`. See [demo/output.md](demo/output.md) and the README for commands, scoring conventions, and the architecture.

## Milestone 3 candidates

- API enrichment of company and signal records.
- Scheduled collection and scoring runs (e.g. a weekly GitHub Actions cron).
- Story clustering across outlets for news, beyond the current cap.
- More job board platforms (Ashby, Workday) as needed.
