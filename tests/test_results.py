"""The committed results, and the numbers in the README, are what the code produces now."""

import json
from pathlib import Path

import pytest

from sxbench import __version__
from sxbench.adapters.mock import MockModel
from sxbench.generator import generate
from sxbench.report import build_report
from sxbench.runner import dataset_fingerprint, read_run, run, write_run
from sxbench.strategies import STRATEGY_NAMES
from sxbench.tokens import load_prices

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def report():
    docs = generate(200, 7)
    meta = {"documents": 200, "seed": 7, "dataset_sha256": dataset_fingerprint(docs)}
    meta.update({"model": "mock", "mock_seed": 0, "max_retries": 2, "strategies": list(STRATEGY_NAMES)})
    outcomes = run(docs, STRATEGY_NAMES, MockModel.for_documents(docs))
    return build_report(meta, outcomes, load_prices())


def test_committed_report_is_current(report):
    """Refresh with the three commands at the top of results/report.md."""
    assert (ROOT / "results" / "report.md").read_text(encoding="utf-8") == report.markdown()
    assert (ROOT / "results" / "results.json").read_text(encoding="utf-8") == report.json()


@pytest.mark.parametrize("table", ["headline", "cost", "first_reply", "field_errors", "repair", "by_style"])
def test_readme_tables_are_current(report, table):
    assert getattr(report, table) in (ROOT / "README.md").read_text(encoding="utf-8")


def test_two_runs_give_identical_reports():
    def once():
        docs = generate(40, 11)
        return build_report(
            {}, run(docs, STRATEGY_NAMES, MockModel.for_documents(docs, seed=5)), load_prices()
        )

    assert once().markdown() == once().markdown()


def test_report_survives_a_round_trip_through_the_run_file(tmp_path):
    docs = generate(16, 7)
    outcomes = run(docs, STRATEGY_NAMES, MockModel.for_documents(docs))
    write_run(tmp_path / "r.jsonl", {"x": 1}, outcomes)
    meta, again = read_run(tmp_path / "r.jsonl")
    assert meta == {"x": 1} and again == outcomes
    assert (
        build_report(meta, again, load_prices()).json() == build_report(meta, outcomes, load_prices()).json()
    )


def test_summary_numbers_are_consistent(report):
    for name, s in report.summary["strategies"].items():
        n = s["documents"]
        assert s["schema_valid"] <= s["parsed"] <= n
        c = s["counts"]
        assert c["tp"] == s["field_outcomes"]["correct"]
        assert c["fp"] == s["field_outcomes"]["wrong"] + s["field_outcomes"]["spurious"] + s["extra_keys"]
        assert c["fn"] == s["field_outcomes"]["wrong"] + s["field_outcomes"]["missing"]
        assert sum(s["valid_on_attempt"].values()) == n
        if name != "schema_repair":
            assert s["retries"] == 0
    assert json.loads(report.json())["meta"]["documents"] == 200


def test_version_matches_changelog():
    assert f"## [{__version__}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_methodology_rates_table_is_current():
    from sxbench.adapters.mock import rates_table

    assert rates_table() in (ROOT / "docs" / "methodology.md").read_text(encoding="utf-8")


def test_real_model_report_has_no_mock_wording():
    docs = generate(8, 7)
    outcomes = run(docs, ["rules"], None)
    text = build_report(
        {"model": "http:x", "documents": 8, "max_retries": 2}, outcomes, load_prices()
    ).markdown()
    assert "`http:x`, real endpoint; settings as recorded in the run file" in text
    assert "Simulated model" not in text
    assert "mock seed" not in text
    assert "sxbench generate" not in text


def test_mock_report_keeps_the_mock_note(report):
    text = report.markdown()
    assert "Simulated model" in text and "mock seed 0" in text
