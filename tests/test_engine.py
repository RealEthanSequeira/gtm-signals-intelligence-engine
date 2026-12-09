"""Behavioral coverage for the complete deterministic scoring workflow."""
import json
import os
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
import subprocess
import sys

import pytest

from gtm_signals import db
from gtm_signals.classify import RULES, classify, mismatches
from gtm_signals.cli import ROOT, main
from gtm_signals.explain import explain
from gtm_signals.ingest import load
from gtm_signals.models import Company, Signal
from gtm_signals.scoring import contribution, load_weights, score

AS_OF = date(2026, 6, 1)


@pytest.fixture
def config() -> dict:
    """Load the checked-in production weights."""
    return load_weights(ROOT / 'config/weights.json')


@pytest.fixture
def tiny() -> tuple[list[Company], list[Signal]]:
    """Provide equal-strength evidence for opposing buying motions."""
    companies = [Company(key, name, f'{key}.example', 'saas', '51-200', 'europe', ['aws'])
                 for key, name in [('a', 'Alpha'), ('b', 'Beta'), ('c', 'Empty')]]
    signals = [Signal('s1', 'a', 'marketplace_launch', 'news', AS_OF,
                      'Marketplace launch announced', 'Available now', 4),
               Signal('s2', 'b', 'partner_program_launch', 'news', AS_OF,
                      'Partner program launch announced', 'Available now', 4)]
    return companies, signals


def write_fixture(tmp_path: Path, companies: list[dict], signals: list[dict]) -> tuple[Path, Path]:
    """Write an input pair for validation tests."""
    paths = tmp_path / 'companies.json', tmp_path / 'signals.json'
    for path, records in zip(paths, (companies, signals)):
        path.write_text(json.dumps(records))
    return paths


def test_sample_data_and_classification() -> None:
    """The dataset meets size, date, reference, and classifier requirements."""
    companies, signals = load(ROOT / 'data/companies.json', ROOT / 'data/signals.json')
    assert len(companies) == 10
    assert 25 <= len(signals) <= 30
    assert len({s.type for s in signals}) >= 6
    assert all(0 < (AS_OF - s.date).days <= 120 for s in signals)
    assert mismatches(signals) == []


def test_malformed_record_rejected(tmp_path: Path) -> None:
    """Missing company fields fail before ingestion."""
    with pytest.raises(ValueError, match='fields'):
        load(*write_fixture(tmp_path, [{'id': 'bad'}], []))


def test_normalization(tmp_path: Path, tiny: tuple) -> None:
    """Display text is trimmed and categorical fields and IDs lowercased."""
    companies, signals = tiny
    company = {**companies[0].__dict__, 'id': ' A ', 'name': ' Alpha ',
               'domain': ' A.EXAMPLE ', 'industry': ' SaaS ', 'region': ' EUROPE ',
               'cloud_focus': [' AWS ']}
    signal = {**signals[0].__dict__, 'id': ' S1 ', 'company_id': ' A ',
              'type': ' MARKETPLACE_LAUNCH ', 'title': ' Marketplace launch announced ',
              'date': AS_OF.isoformat()}
    normalized, evidence = load(*write_fixture(tmp_path, [company], [signal]))
    assert normalized[0] == companies[0]
    assert evidence[0].company_id == 'a'
    assert evidence[0].type == 'marketplace_launch'
    assert evidence[0].title == signals[0].title


@pytest.mark.parametrize('phrase,expected', [
    ('Hiring cloud alliances leader', 'hiring_cloud_alliances'),
    ('Hiring marketplace manager', 'hiring_marketplace_ops'),
    ('Hiring partnerships director', 'hiring_partnerships'),
    ('Listed on AWS Marketplace', 'marketplace_launch'),
    ('Azure partner announcement', 'cloud_partnership_announcement'),
    ('Co-sell launch', 'cosell_activity'),
    ('Series B raised', 'funding_round'),
    ('Reseller program begins', 'partner_program_launch'),
    ('Expanding reseller coverage', 'channel_expansion'),
    ('Unrelated announcement', 'unknown'),
])
def test_classifier(phrase: str, expected: str) -> None:
    """Known keywords map independently of a supplied type."""
    assert classify(phrase.upper(), '') == expected


def test_classifier_mismatch(tiny: tuple) -> None:
    """An intentionally wrong label is reported with its inferred replacement."""
    wrong = replace(tiny[1][0], type='funding_round')
    assert mismatches([wrong]) == [('s1', 'funding_round', 'marketplace_launch')]


def test_hand_computed_scoring(tiny: tuple, config: dict) -> None:
    """40 and 8 raw points scale to 100 and 20 with configured weights."""
    results = score(*tiny, 'marketplace', AS_OF, config)
    assert [s.raw for s in results] == [40, 8, 0]
    assert [s.points for s in results] == [100, 20, 0]


def test_half_life(tiny: tuple, config: dict) -> None:
    """An age of exactly 45 days halves raw contribution."""
    signal = tiny[1][0]
    old = replace(signal, date=AS_OF - timedelta(days=45))
    assert contribution(old, 'marketplace', AS_OF, config) == 20


def test_zero_signal_and_zero_dataset(tiny: tuple, config: dict) -> None:
    """No evidence produces zero without division errors."""
    assert score(*tiny, 'marketplace', AS_OF, config)[2].points == 0
    assert all(s.points == 0 for s in score(tiny[0], [], 'prm', AS_OF, config))


def test_future_evidence_excluded(tiny: tuple, config: dict) -> None:
    """Future evidence cannot influence a historical scoring run."""
    assert contribution(replace(tiny[1][0], date=AS_OF + timedelta(days=1)), 'prm', AS_OF, config) == 0


def test_modes_reverse_ranking(tiny: tuple, config: dict) -> None:
    """Motion-specific weights select different fixture leaders."""
    leaders = [max(score(*tiny, mode, AS_OF, config), key=lambda s: s.points).company_id
               for mode in ('marketplace', 'prm')]
    assert leaders == ['a', 'b']


def test_sql_ranking_and_reset(tmp_path: Path, tiny: tuple, config: dict) -> None:
    """SQL and Python agree, ties resolve by name, and reingestion clears scores."""
    connection = db.connect(tmp_path / 'test.db')
    try:
        db.ingest(connection, *tiny)
        companies, signals = db.dataset(connection)
        assert (companies, signals) == tiny
        scores = score(companies, signals, 'marketplace', AS_OF, config)
        db.persist(connection, scores)
        names = {c.id: c.name for c in companies}
        assert [s for _, s in db.ranking(connection, 'marketplace')] == sorted(
            scores, key=lambda s: (-s.points, names[s.company_id].lower(), s.company_id))
        tied = score(companies, [], 'prm', AS_OF, config)
        db.persist(connection, tied)
        assert [name for name, _ in db.ranking(connection, 'prm')] == ['Alpha', 'Beta', 'Empty']
        db.ingest(connection, *tiny)
        assert db.ranking(connection, 'marketplace') == []
    finally:
        connection.close()


def test_explanation_names_top_signal(tiny: tuple, config: dict) -> None:
    """Explanation identifies evidence and normalized contribution points."""
    results = score(*tiny, 'marketplace', AS_OF, config)
    output = explain(tiny[0][0], results[0], tiny[1], config)
    assert tiny[1][0].title in output
    assert '100.00 points' in output


def test_weights_reject_unknown_type(tmp_path: Path, config: dict) -> None:
    """Unknown weights cannot silently change the scoring vocabulary."""
    assert set(config['prm']) == set(RULES)
    config['prm']['unknown'] = 1
    path = tmp_path / 'weights.json'
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError, match='known signal types'):
        load_weights(path)


@pytest.mark.parametrize('value', [0, -1, True, '45'])
def test_invalid_half_life(tmp_path: Path, config: dict, value: object) -> None:
    """Reject invalid decay configuration."""
    config['half_life_days'] = value
    path = tmp_path / 'weights.json'
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError, match='half_life'):
        load_weights(path)


def test_demo_subprocess_and_capture() -> None:
    """The module CLI exits cleanly and reproduces the committed demo verbatim."""
    result = subprocess.run([sys.executable, '-m', 'gtm_signals', 'demo', '--as-of', AS_OF.isoformat()],
                            env={**os.environ, 'PYTHONPATH': str(ROOT / 'src')},
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert 'MARKETPLACE ranking' in result.stdout
    assert 'PRM ranking' in result.stdout
    assert '0 classification mismatches' in result.stdout
    captured = (ROOT / 'demo/output.md').read_text().split('```text\n', 1)[1].split('```', 1)[0]
    assert result.stdout == captured


def test_cli_persistent_workflow(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    """All persistent commands work together, including explanations for every account."""
    path = str(tmp_path / 'cli.db')
    assert main(['ingest', '--db', path]) == 0
    companies, _ = load(ROOT / 'data/companies.json', ROOT / 'data/signals.json')
    for mode in ('marketplace', 'prm'):
        assert main(['score', '--db', path, '--mode', mode, '--as-of', AS_OF.isoformat()]) == 0
        assert main(['rank', '--db', path, '--mode', mode]) == 0
        for company in companies:
            assert main(['explain', '--db', path, '--mode', mode, '--company', company.name]) == 0
    output = capsys.readouterr().out
    assert all(c.name in output for c in companies)
    assert 'Recent evidence' in output


def test_cli_warning_table(tmp_path: Path, tiny: tuple, capsys: pytest.CaptureFixture) -> None:
    """Ingestion displays mismatches while retaining the supplied labels."""
    company = tiny[0][0].__dict__
    signal = {**tiny[1][0].__dict__, 'type': 'funding_round', 'date': AS_OF.isoformat()}
    paths = write_fixture(tmp_path, [company], [signal])
    assert main(['ingest', '--db', str(tmp_path / 'warnings.db'),
                 '--companies', str(paths[0]), '--signals', str(paths[1])]) == 0
    output = capsys.readouterr().out
    assert 'WARNING: classification mismatches' in output
    assert 's1 | funding_round | marketplace_launch' in output
