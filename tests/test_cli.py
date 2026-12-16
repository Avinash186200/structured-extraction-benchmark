import json
import subprocess
import sys
from pathlib import Path

import pytest

from sxbench.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_generate_run_report(tmp_path, capsys):
    data, run, out = tmp_path / "d.jsonl", tmp_path / "r.jsonl", tmp_path / "res"
    assert main(["generate", "--n", "24", "--seed", "3", "--out", str(data)]) == 0
    lines = data.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 25 and json.loads(lines[0])["meta"]["seed"] == 3
    assert main(["run", "--dataset", str(data), "--out", str(run)]) == 0
    assert len(run.read_text(encoding="utf-8").splitlines()) == 1 + 5 * 24
    assert main(["report", "--run", str(run), "--out", str(out)]) == 0
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "Simulated model" in report and "`schema_repair`" in report
    summary = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert summary["strategies"]["schema"]["documents"] == 24
    assert "Strategy" in capsys.readouterr().out


def test_run_without_dataset_generates_in_memory(tmp_path):
    run = tmp_path / "r.jsonl"
    assert main(["run", "--n", "8", "--strategies", "rules,schema", "--out", str(run)]) == 0
    meta = json.loads(run.read_text(encoding="utf-8").splitlines()[0])["meta"]
    assert meta["strategies"] == ["rules", "schema"] and meta["documents"] == 8


def test_rules_only_run_needs_no_model(tmp_path):
    run = tmp_path / "r.jsonl"
    assert main(["run", "--n", "4", "--strategies", "rules", "--out", str(run)]) == 0
    assert json.loads(run.read_text(encoding="utf-8").splitlines()[0])["meta"]["model"] == "none"


def test_custom_prices_appear_in_the_report(tmp_path):
    run, prices, out = tmp_path / "r.jsonl", tmp_path / "p.toml", tmp_path / "res"
    prices.write_text("[tiers.mine]\ninput_per_million = 1\noutput_per_million = 1\n", encoding="utf-8")
    main(["run", "--n", "4", "--strategies", "schema", "--out", str(run)])
    assert main(["report", "--run", str(run), "--prices", str(prices), "--out", str(out)]) == 0
    assert "`mine`" in (out / "report.md").read_text(encoding="utf-8")


def test_demo(capsys):
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    for name in ("rules", "free_text", "json_mode", "schema", "schema_repair"):
        assert f"--- {name} ---" in out
    assert "attempt 2: ok" in out  # the default document needs one repair


@pytest.mark.parametrize(
    "argv",
    [
        ["run", "--strategies", "vibes", "--n", "2", "--out", "unused.jsonl"],
        ["run", "--max-retries", "-1", "--n", "2", "--out", "unused.jsonl"],
        ["run", "--model", "http", "--n", "2", "--out", "unused.jsonl"],
        ["run", "--dataset", "no/such/file.jsonl"],
        ["report", "--run", "no/such/run.jsonl"],
        ["demo", "--doc", "nope"],
    ],
)
def test_usage_errors_exit_2_without_a_traceback(argv, capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(argv) == 2
    assert capsys.readouterr().err.startswith("sxbench: ")
    assert not (tmp_path / "unused.jsonl").exists()


def test_bad_price_table_is_a_usage_error(tmp_path, capsys):
    run, prices = tmp_path / "r.jsonl", tmp_path / "p.toml"
    prices.write_text("nothing here\n", encoding="utf-8")
    main(["run", "--n", "2", "--strategies", "rules", "--out", str(run)])
    assert main(["report", "--run", str(run), "--prices", str(prices), "--out", str(tmp_path / "x")]) == 2


def test_module_entry_point():
    result = subprocess.run(
        [sys.executable, "-m", "sxbench", "--version"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={"PYTHONPATH": str(ROOT / "src"), "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")},
        check=False,
    )
    assert result.returncode == 0 and "1.0.0" in result.stdout
