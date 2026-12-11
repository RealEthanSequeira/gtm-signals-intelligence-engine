# Live collection demo (captured 2026-12-11)

Live output changes as the sources change; the sample-data demo in `demo/output.md` is the reproducible one. This capture shows Milestone 2 collecting real evidence for 9 public B2B SaaS companies from Google News RSS and their public Greenhouse/Lever job boards, then scoring it with the unchanged engine.

Hiring signals ("Company is hiring: Role") are first-party evidence from the company's own job board. "News: " signals are third-party leads to verify, not evidence. Multiple outlets covering one event cluster into a single "Corroborated across N headlines" signal, so corroboration never adds points on its own. Funding is deliberately a weak, indirect signal (weight 3 of 10) in both modes.

```text
$ python -m gtm_signals collect --days 90
Company | New signals
Ramp | 1
Workato | 0
Webflow | 0
Airtable | 0
Asana | 1
Fivetran | 0
Klaviyo | 1
Brex | 3
Outreach | 0
(Recollection right after the first run adds 0 - the merge is idempotent.)
Collected 0 new live signals from 9 companies (6 total in data/live_signals.json); 0 sources skipped.

$ python -m gtm_signals ingest --db live.db --companies data/companies.live.example.json --signals data/live_signals.json
Ingested 9 companies and 6 signals; 0 classification mismatches.

$ python -m gtm_signals score --db live.db --mode marketplace && python -m gtm_signals rank --db live.db --mode marketplace
Scored 9 companies for marketplace as of 2026-12-11.

MARKETPLACE ranking (as of 2026-12-11)
Rank | Company | Score
   1 | Brex | 100.00
   2 | Klaviyo | 28.14
   3 | Asana | 23.75
   4 | Ramp | 22.10
   5 | Airtable | 0.00
   6 | Fivetran | 0.00
   7 | Outreach | 0.00
   8 | Webflow | 0.00
   9 | Workato | 0.00

$ python -m gtm_signals score --db live.db --mode prm && python -m gtm_signals rank --db live.db --mode prm
Scored 9 companies for prm as of 2026-12-11.

PRM ranking (as of 2026-12-11)
Rank | Company | Score
   1 | Brex | 100.00
   2 | Klaviyo | 28.14
   3 | Asana | 23.75
   4 | Ramp | 4.42
   5 | Airtable | 0.00
   6 | Fivetran | 0.00
   7 | Outreach | 0.00
   8 | Webflow | 0.00
   9 | Workato | 0.00

$ python -m gtm_signals explain --db live.db --mode prm --company Brex
Brex — prm: 100.00/100 (as of 2026-12-11)
Recent evidence led by 'Brex is hiring: Startup & VC Partnerships Manager' indicates potential demand for partner program and channel investment.
  - hiring_partnerships | Brex is hiring: Startup & VC Partnerships Manager | 2026-12-01 | 33.33 points
  - hiring_partnerships | Brex is hiring: Venture Partnerships Associate | 2026-12-01 | 33.33 points
  - hiring_partnerships | Brex is hiring: Partnerships Manager, Accounting Channel | 2026-12-01 | 33.33 points

$ python -m gtm_signals explain --db live.db --mode marketplace --company Ramp
Ramp — marketplace: 22.10/100 (as of 2026-12-11)
Recent evidence led by 'News: Ramp Hits $60 Billion Valuation in $1.85 Billion Funding Round' indicates potential demand for cloud Marketplace and co-sell investment.
  - funding_round | News: Ramp Hits $60 Billion Valuation in $1.85 Billion Funding Round | 2026-10-09 | 22.10 points
```
