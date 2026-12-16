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


def test_build_guide_retry_sweep_numbers():
    """Step 8 of BUILD_GUIDE.md quotes these; they must be what the code produces."""
    docs = generate(200, 7)
    model = MockModel.for_documents(docs)
    valid, exact = [], []
    for retries in range(4):
        s = build_report({}, run(docs, ["schema_repair"], model, max_retries=retries), load_prices())
        row = s.summary["strategies"]["schema_repair"]
        valid.append(f"{100 * row['schema_valid'] / 200:.1f}%")
        exact.append(f"{100 * row['exact_match'] / 200:.1f}%")
    assert valid == ["81.0%", "95.5%", "98.0%", "100.0%"]
    assert exact == ["82.5%", "88.0%", "89.0%", "90.0%"]
    guide = " ".join((ROOT / "BUILD_GUIDE.md").read_text(encoding="utf-8").split())
    assert f"schema-valid goes {valid[0]}, {valid[1]}, {valid[2]} and {valid[3]} for 0 to 3 retries" in guide
    assert f"exact match goes {exact[0]}, {exact[1]}, {exact[2]} and {exact[3]}" in guide


def test_readme_prose_numbers(report):
    st = report.summary["strategies"]
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    tier = "example-small"
    extra = st["schema_repair"]["cost_per_1k_docs"][tier] / st["schema"]["cost_per_1k_docs"][tier] - 1
    assert f"It costs about {round(100 * extra)}% more per document" in readme
    assert round(100 * extra) == 28
    retries = st["schema_repair"]["retries"] / st["schema_repair"]["documents"]
    assert f"with {retries:.3f} extra calls per document" in readme
    assert retries == 0.235
    pct = {name: f"{100 * s['schema_valid'] / s['documents']:.1f}%" for name, s in st.items()}
    assert (
        f"Schema-valid goes from {pct['json_mode']} with JSON mode to {pct['schema']} with a schema" in readme
    )
    assert f"takes schema-valid from {pct['schema']} to {pct['schema_repair']}" in readme
    exact = f"{100 * st['schema_repair']['exact_match'] / 200:.1f}%"
    assert f"only {exact} are an exact match" in readme
    free = st["free_text"]
    assert f"F1 is {free['f1']:.3f} with normalised comparison and {free['f1_strict']:.3f} strict" in readme
    tokens = (
        st["free_text"]["tokens_in_per_doc"],
        st["json_mode"]["tokens_in_per_doc"],
        st["schema"]["tokens_in_per_doc"],
    )
    assert f"({tokens[0]:.0f}-{tokens[1]:.0f} to {tokens[2]:.0f} per document)" in readme
    surviving = st["schema_repair"]["field_outcomes"]
    assert (
        f"{surviving['wrong']} wrong values and {surviving['spurious']} invented ones survive repair"
        in readme
    )
