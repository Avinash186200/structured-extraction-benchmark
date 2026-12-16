# Contributing

Issues and pull requests are welcome, above all new failure modes that the harness does not catch
yet, and document styles that break the generator's assumptions.

## Ground rules

1. **Synthetic data only.** Generated documents, invented business names, reserved `.example`
   hosts. No real invoices, tickets or personal data, even redacted.
2. **Every number has a command.** README tables come from `sxbench report`; a test checks them.
3. **Say what the mock assumes.** If you change `FAULT_RATES`, update the table in
   docs/methodology.md (a test checks it) and explain why in the pull request.
4. **Hand-computed tests for metrics.** A new metric comes with at least one case worked out on paper.
5. **Offline and keyless.** No network calls in tests. Real adapters are tested with fake transports.
6. **Simple words.** Short sentences. Explain why, not only what.

## Set up

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e . --no-deps
```

## Checks CI runs

```bash
pytest -q
sxbench demo
sxbench generate --out /tmp/sx/dataset.jsonl
sxbench run --dataset /tmp/sx/dataset.jsonl --out /tmp/sx/run.jsonl
sxbench report --run /tmp/sx/run.jsonl --out /tmp/sx/results
diff -r results /tmp/sx/results
ruff check .
ruff format --check .
```

## Changing anything that moves the numbers

Changes to the generator, the mock, the strategies, the metrics or the report change the committed
results. Regenerate them with the three commands at the top of `results/report.md`, copy the changed
tables into the README, and update any sentence in the README that quotes a number. If the generator
changed, update the pinned fingerprint in `tests/test_generator.py` and say why in the pull request.
