"""Offline coverage for live collection: fixtures replace the network entirely."""
import json
from datetime import date
from pathlib import Path

import pytest

from gtm_signals import live
from gtm_signals.classify import classify
from gtm_signals.cli import main
from gtm_signals.ingest import load
from gtm_signals.models import Company

TODAY = date(2026, 12, 11)

COMPANY = Company('acme', 'Acme', 'acme.example', 'saas', '51-200', 'north america', ['aws'])

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google News</title>
<item><title>Acme raises $80M in Series C funding round - TechSite</title>
<link>https://news.example/acme-series-c</link>
<pubDate>Wed, 09 Dec 2026 16:30:00 GMT</pubDate>
<description>&lt;a href="https://news.example/acme-series-c"&gt;Acme raises $80M&lt;/a&gt; to grow its platform.</description></item>
<item><title>Acme listed on AWS Marketplace - CloudBlog</title>
<link>https://news.example/acme-marketplace</link>
<pubDate>Mon, 07 Dec 2026 09:00:00 GMT</pubDate></item>
<item><title>Acme office opens in Dublin - LocalPaper</title>
<link>https://news.example/acme-office</link>
<pubDate>Wed, 09 Dec 2026 12:00:00 GMT</pubDate></item>
<item><title>Acme raises $10M in Series A - OldNews</title>
<link>https://news.example/acme-old</link>
<pubDate>Mon, 01 Sep 2025 09:00:00 GMT</pubDate></item>
<item><title>Acme partnership announced - NoDate</title>
<link>https://news.example/acme-nodate</link></item>
</channel></rss>
"""

GREENHOUSE = json.dumps({"jobs": [
    {"title": "Director, Cloud Alliances",
     "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/1",
     "location": {"name": "San Francisco"},
     "updated_at": "2026-12-01T10:00:00.000Z"},
    {"title": "Partner Operations Manager",
     "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/2",
     "location": {"name": "New York"},
     "updated_at": "2026-11-20T10:00:00.000Z"},
    {"title": "Backend Engineer, Payments",
     "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/3",
     "location": {"name": "Remote"},
     "updated_at": "2026-12-05T10:00:00.000Z"},
]}).encode()

LEVER = json.dumps([
    {"text": "Head of Partnerships",
     "hostedUrl": "https://jobs.lever.co/acme/1",
     "categories": {"location": "San Francisco"},
     "createdAt": 1796083200000},
    {"text": "Product Designer",
     "hostedUrl": "https://jobs.lever.co/acme/2",
     "categories": {"location": "Remote"},
     "createdAt": 1796083200000},
]).encode()


def fake_fetch(url: str) -> bytes:
    """Serve fixtures keyed by URL shape."""
    if 'news.google.com' in url:
        return RSS.encode()
    if 'greenhouse' in url:
        return GREENHOUSE
    if 'lever' in url:
        return LEVER
    raise AssertionError(f'unexpected url {url}')


def test_news_signals_classify_filter_and_strength() -> None:
    """News items are classified, dated, windowed, and strength-scored."""
    found = live.news_signals(COMPANY, TODAY, 90, fetcher=fake_fetch)
    assert [(s.type, s.strength) for s in found] == [('funding_round', 4), ('marketplace_launch', 3)]
    assert found[0].date == '2026-12-09'
    assert found[0].source == 'https://news.example/acme-series-c'
    assert '<' not in found[0].summary


def test_news_source_failure_raises_live_error() -> None:
    """A failed feed surfaces as a LiveSourceError, not a traceback."""
    with pytest.raises(live.LiveSourceError, match='google news'):
        live.news_signals(COMPANY, TODAY, 90, fetcher=lambda url: (_ for _ in ()).throw(OSError('down')))


def test_news_invalid_xml_raises_live_error() -> None:
    with pytest.raises(live.LiveSourceError, match='invalid XML'):
        live.news_signals(COMPANY, TODAY, 90, fetcher=lambda url: b'not xml')


def test_greenhouse_jobs_classify_and_seniority() -> None:
    """Relevant postings classify; senior titles earn the top strength."""
    found = live.job_signals(COMPANY, 'greenhouse', 'acme', TODAY, 90, fetcher=fake_fetch)
    assert [(s.type, s.strength) for s in found] == [
        ('hiring_cloud_alliances', 5), ('hiring_partnerships', 4)]
    assert found[0].title == 'Acme is hiring: Director, Cloud Alliances'
    assert found[0].date == '2026-12-01'
    assert 'San Francisco' in found[0].summary


def test_lever_jobs_epoch_dates() -> None:
    """Lever millisecond epochs convert to ISO dates."""
    found = live.job_signals(COMPANY, 'lever', 'acme', TODAY, 90, fetcher=fake_fetch)
    assert len(found) == 1
    assert found[0].type == 'hiring_partnerships'
    assert found[0].strength == 5
    assert found[0].date == '2026-12-01'


def test_job_board_failure_raises_live_error() -> None:
    with pytest.raises(live.LiveSourceError, match='greenhouse'):
        live.job_signals(COMPANY, 'greenhouse', 'missing', TODAY, 90,
                         fetcher=lambda url: (_ for _ in ()).throw(OSError('404')))


def test_signal_id_stable() -> None:
    """Recollecting the same evidence reproduces the same identifier."""
    assert live.signal_id('acme', 'Acme  raises $80M', date(2026, 12, 9)) == \
        live.signal_id('acme', 'acme raises $80m', date(2026, 12, 9))


def test_merge_dedupes_by_id() -> None:
    """A second collection of the same evidence adds nothing."""
    found = live.news_signals(COMPANY, TODAY, 90, fetcher=fake_fetch)
    merged, added = live.merge([], found)
    assert added == 2 and len(merged) == 2
    merged_again, added_again = live.merge(merged, found)
    assert added_again == 0 and merged_again == merged


def test_collect_continues_past_failed_source() -> None:
    """One company's failing source does not stop the rest of the run."""
    other = Company('beta', 'Beta', 'beta.example', 'saas', '1-10', 'europe', ['gcp'])
    calls = []

    def flaky(url: str) -> bytes:
        calls.append(url)
        if calls.index(url) == 0:
            raise OSError('timeout')
        return RSS.encode()

    found, warnings = live.collect([COMPANY, other], {}, TODAY, 90,
                                   fetcher=flaky, sleeper=lambda seconds: None)
    assert len(warnings) == 1 and 'Acme' in warnings[0]
    assert all(s.company_id == 'beta' for s in found)


def test_collected_records_pass_ingest_validation(tmp_path: Path) -> None:
    """Collector output is valid input for the strict ingestion path."""
    companies_path = tmp_path / 'companies.json'
    companies_path.write_text(json.dumps([{**COMPANY.__dict__, 'cloud_focus': ['aws']}]))
    found = live.news_signals(COMPANY, TODAY, 90, fetcher=fake_fetch)
    merged, _ = live.merge([], found)
    signals_path = tmp_path / 'signals.json'
    signals_path.write_text(json.dumps(merged))
    companies, signals = load(companies_path, signals_path)
    assert len(companies) == 1 and len(signals) == 2


def test_load_boards_validation(tmp_path: Path) -> None:
    """Board config requires a known platform and a slug."""
    path = tmp_path / 'boards.json'
    path.write_text(json.dumps({'acme': {'platform': 'unknown', 'slug': 'acme'}}))
    with pytest.raises(ValueError, match='platform'):
        live.load_boards(path)
    assert live.load_boards(tmp_path / 'absent.json') == {}


@pytest.mark.parametrize('title,expected', [
    ('Director, Cloud Alliances', 'hiring_cloud_alliances'),
    ('Strategic Alliances Manager', 'hiring_cloud_alliances'),
    ('Marketplace Operations Lead', 'hiring_marketplace_ops'),
    ('Head of Partnerships', 'hiring_partnerships'),
    ('Channel Account Manager, West', 'channel_expansion'),
    ('Acme raises $40M to expand', 'funding_round'),
    ('Acme launches partner network', 'partner_program_launch'),
    ('Acme now available on Google Cloud Marketplace', 'marketplace_launch'),
    ('Acme named Google Cloud Partner of the Year', 'cloud_partnership_announcement'),
    ('Senior Backend Engineer', 'unknown'),
])
def test_classifier_live_phrases(title: str, expected: str) -> None:
    """Live job and news phrasings classify into the existing vocabulary."""
    assert classify(title, '') == expected


def test_collect_cli_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                capsys: pytest.CaptureFixture) -> None:
    """The collect command writes a merged signals file without the network."""
    monkeypatch.setattr(live, 'fetch', fake_fetch)
    companies_path = tmp_path / 'companies.json'
    companies_path.write_text(json.dumps([{**COMPANY.__dict__, 'cloud_focus': ['aws']}]))
    boards_path = tmp_path / 'boards.json'
    boards_path.write_text(json.dumps({'acme': {'platform': 'greenhouse', 'slug': 'acme'}}))
    out_path = tmp_path / 'live_signals.json'
    argv = ['collect', '--companies', str(companies_path), '--boards', str(boards_path),
            '--out', str(out_path), '--days', '90']
    assert main(argv) == 0
    assert main(argv) == 0  # recollection is idempotent
    records = json.loads(out_path.read_text())
    assert len(records) == 4
    output = capsys.readouterr().out
    assert 'Acme | 4' in output
    assert 'Collected 0 new live signals' in output


def test_score_requires_ingested_data(tmp_path: Path) -> None:
    """Scoring an empty database fails with guidance instead of a silent success."""
    with pytest.raises(SystemExit):
        main(['score', '--db', str(tmp_path / 'empty.db'), '--mode', 'marketplace'])


def test_mentions_company_requires_exact_cased_word() -> None:
    """Body-text matches and lowercase substrings do not attribute a story."""
    assert live.mentions_company('Ramp Raises $1.85B at $60B Valuation', 'Ramp')
    assert not live.mentions_company('Melius Raises $25M in new round', 'Ramp')
    assert not live.mentions_company('Senate campaign ramp-up continues', 'Ramp')
    assert not live.mentions_company('AI to automate patient outreach', 'Outreach')


def test_mentions_company_rejects_trailing_list_item() -> None:
    """Regression: the name as a trailing list item is not the story's subject.

    The first live run attributed 'Operazzi Bash Raises $120,000 for Opera
    Orlando Education and Outreach' to Outreach.
    """
    opera = 'Operazzi Bash Raises $120,000 for Opera Orlando Education and Outreach'
    assert not live.mentions_company(opera, 'Outreach')
    assert live.mentions_company('Salesforce and Outreach Announce Merger', 'Outreach')
    assert live.mentions_company('Vertex Minerals taps Outreach for sales buildout', 'Outreach')


def test_news_titles_are_marked_as_leads() -> None:
    """News signals read as leads, distinct from direct hiring evidence."""
    found = live.news_signals(COMPANY, TODAY, 90, fetcher=fake_fetch)
    assert all(s.title.startswith('News: ') for s in found)
    jobs = live.job_signals(COMPANY, 'greenhouse', 'acme', TODAY, 90, fetcher=fake_fetch)
    assert all(' is hiring: ' in s.title for s in jobs)


def test_headline_strips_source_suffix() -> None:
    assert live.headline('Acme raises $80M - TechSite') == 'Acme raises $80M'
    assert live.headline('No suffix here') == 'No suffix here'


def make_news(title: str, day: str, strength: int = 3) -> live.LiveSignal:
    return live.LiveSignal(live.signal_id('acme', title, date.fromisoformat(day)),
                           'acme', 'funding_round', 'https://news.example/x', day,
                           title, title, strength, 'google_news')


def test_dedupe_clusters_repeated_coverage_to_one_event() -> None:
    """Many outlets covering one story become one signal with a corroboration note."""
    stories = [make_news(f'Acme raises $80M, report {n}', f'2026-12-0{n}') for n in range(1, 6)]
    kept = live.dedupe(stories)
    assert len(kept) == 1
    assert kept[0].date == '2026-12-01'
    assert 'Corroborated across 5 headlines' in kept[0].summary


def test_one_funding_round_is_one_signal() -> None:
    """Regression: the Ramp demo showed one $1.85B round scoring three times.

    Corroboration across outlets confirms an event; it must not add points.
    """
    titles = [
        ('News: Ramp Hits $60 Billion Valuation in $1.85 Billion Funding Round', '2026-10-09'),
        ('News: Ramp Valued at $60 Billion Following New Funding Round', '2026-10-11'),
        ('News: Ramp reportedly hits $60bn valuation in $1.85bn funding round', '2026-10-12'),
    ]
    kept = live.dedupe([make_news(title, day, 4) for title, day in titles])
    assert len(kept) == 1
    assert kept[0].date == '2026-10-09'
    assert kept[0].strength == 4
    assert 'Corroborated across 3 headlines' in kept[0].summary


def test_distinct_events_stay_separate() -> None:
    """Differently worded events close in time must not collapse."""
    stories = [
        make_news('News: Acme raises $80M in Series C funding', '2026-12-01', 4),
        make_news('News: Acme closes strategic investment from Globex Ventures', '2026-12-03', 4),
    ]
    assert len(live.dedupe(stories)) == 2


def test_news_cap_applies_to_distinct_events() -> None:
    """The per-type cap limits distinct events, not coverage of one event."""
    titles = [
        'News: Acme raises $10M seed extension',
        'News: Acme secures strategic investment from Globex',
        'News: Acme closes Series D financing round',
        'News: Acme lands growth equity funding package',
    ]
    stories = [make_news(title, f'2026-12-0{n}', 4) for n, title in enumerate(titles, 1)]
    assert len(live.dedupe(stories)) == live.NEWS_CAP_PER_TYPE


def test_relisted_role_with_identical_body_dedupes() -> None:
    """Regression: Brex listed one accounting partnerships requisition under two titles.

    Byte-identical posting bodies mean one role; locations and alt titles merge.
    """
    body = '<p>Build our accounting partnerships motion with accounting firms.</p>'
    payload = json.dumps({'jobs': [
        {'title': 'Accounting Partnerships Manager',
         'absolute_url': 'https://boards.example/1', 'location': {'name': 'New York'},
         'updated_at': '2026-12-01T10:00:00.000Z', 'content': body},
        {'title': 'Partnerships Manager, Accounting Channel',
         'absolute_url': 'https://boards.example/2', 'location': {'name': 'Seattle'},
         'updated_at': '2026-12-10T10:00:00.000Z', 'content': body},
    ]}).encode()
    found = live.job_signals(COMPANY, 'greenhouse', 'acme', TODAY, 90,
                             fetcher=lambda url: payload)
    assert len(found) == 2
    kept = live.dedupe(found)
    assert len(kept) == 1
    assert kept[0].date == '2026-12-01'
    assert 'New York' in kept[0].summary and 'Seattle' in kept[0].summary
    assert "Also listed as 'Partnerships Manager, Accounting Channel'" in kept[0].summary


def test_same_req_different_office_sentence_dedupes() -> None:
    """Bodies differing only in the office-location sentence are one requisition."""
    template = ('<p>Join us to build the partnerships motion from the ground up with '
                'our alliances team across cloud ecosystems.</p>'
                '<p>This role will be based in our {} office. We are a hybrid environment '
                'that combines remote work with time in our hubs.</p>')
    payload = json.dumps({'jobs': [
        {'title': 'Partnerships Manager',
         'absolute_url': 'https://boards.example/1', 'location': {'name': 'San Francisco'},
         'updated_at': '2026-12-01T10:00:00.000Z', 'content': template.format('San Francisco')},
        {'title': 'Partnerships Manager',
         'absolute_url': 'https://boards.example/2', 'location': {'name': 'Seattle'},
         'updated_at': '2026-12-10T10:00:00.000Z', 'content': template.format('Seattle')},
    ]}).encode()
    found = live.job_signals(COMPANY, 'greenhouse', 'acme', TODAY, 90,
                             fetcher=lambda url: payload)
    kept = live.dedupe(found)
    assert len(kept) == 1
    assert 'San Francisco' in kept[0].summary and 'Seattle' in kept[0].summary


def test_distinct_roles_with_different_bodies_stay_separate() -> None:
    """Genuinely different requisitions must not collapse."""
    payload = json.dumps({'jobs': [
        {'title': 'Partnerships Manager',
         'absolute_url': 'https://boards.example/1', 'location': {'name': 'New York'},
         'updated_at': '2026-12-01T10:00:00.000Z',
         'content': '<p>Own our reseller channel and distributor relationships end to end.</p>'},
        {'title': 'Partnerships Manager',
         'absolute_url': 'https://boards.example/2', 'location': {'name': 'Boston'},
         'updated_at': '2026-12-02T10:00:00.000Z',
         'content': '<p>Lead technology alliances with cloud hyperscalers and ISV partners.</p>'},
    ]}).encode()
    found = live.job_signals(COMPANY, 'greenhouse', 'acme', TODAY, 90,
                             fetcher=lambda url: payload)
    assert len(live.dedupe(found)) == 2


def test_shared_amount_clusters_differently_worded_coverage() -> None:
    """One round cited by the same figure across outlets is one signal."""
    stories = [
        make_news('News: Acme hits $2B valuation in $150M funding round', '2026-12-01', 4),
        make_news('News: Acme secures $150M to transform spend management', '2026-12-05', 4),
    ]
    kept = live.dedupe(stories)
    assert len(kept) == 1
    assert 'Corroborated across 2 headlines' in kept[0].summary


def test_different_amounts_stay_separate() -> None:
    """Distinct rounds in one window must not collapse."""
    stories = [
        make_news('News: Acme raises $80M in Series C funding', '2026-12-01', 4),
        make_news('News: Acme secures $40M venture debt facility', '2026-12-03', 4),
    ]
    assert len(live.dedupe(stories)) == 2


def test_dedupe_jobs_by_role_across_locations() -> None:
    """The same role reposted for two locations becomes one earlier signal."""
    first = live.job_signals(COMPANY, 'greenhouse', 'acme', TODAY, 90, fetcher=fake_fetch)
    second = [live.LiveSignal(**{**s.__dict__, 'id': s.id + '-b', 'date': '2026-12-10',
                                 'summary': 'Open role elsewhere.'}) for s in first]
    kept = live.dedupe(first + second)
    assert len(kept) == 2
    assert all(s.date < '2026-12-10' for s in kept)
