# structured-extraction-benchmark

[![ci](https://github.com/Avinash186200/structured-extraction-benchmark/actions/workflows/ci.yml/badge.svg)](https://github.com/Avinash186200/structured-extraction-benchmark/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)
![Runtime dependency: pydantic](https://img.shields.io/badge/runtime%20dependency-pydantic-brightgreen.svg)

A benchmark harness for one question: what is the most reliable way to get schema-valid JSON out of
an LLM? It compares five extraction strategies on seeded, synthetic documents, scores every field
against gold with normalisation-aware comparison, and puts accuracy next to tokens, cost and
latency. Runs offline, on CPU, with no API keys.

> **The model here is a simulator.** In tests, CI and every table below, the "model" is a seeded mock
> that is given the right answer and then breaks it at rates we chose (code fences, trailing commas,
> `"1,200.00"` as a string, missing fields, extra fields, US-order dates, cut-off replies, misread
> values). The numbers describe that simulator and this harness. They are not measurements of any
> real model, and they should not be quoted as such. To measure a real model, see
> [docs/your-own-model.md](docs/your-own-model.md).

## Scenario

An operations team gets invoices, shipping notices, job posts and support tickets by email, as
pasted text and as bad scans. They want each one as a row in a database. A first prototype asks an
LLM to "extract the fields" and pulls JSON out of the reply with a regular expression. It works in
the demo. In the first week it stores `"1,204.50"` in a number column, reads `03/04/2026` the wrong
way round, and crashes on a reply that starts with "Sure! Here is the JSON". Someone suggests JSON
mode, someone else a schema, someone else a retry loop. Before choosing, the team wants a harness
that shows what each option fixes, what it cannot fix, and what it costs per thousand documents.

## What it does

- **A seeded generator** of messy documents in four types and three styles (labelled form, email
  prose, bad scan), with dates and money written the way people write them. The gold answer is
  canonical. Same seed, same bytes.
- **Five strategies**, each in a few lines of [`strategies.py`](src/sxbench/strategies.py):

| Strategy | Asks for | Reads the reply by | On failure |
| --- | --- | --- | --- |
| `rules` | no model | regular expressions | - |
| `free_text` | the values, any format | scraping: fences, braces, trailing commas, `key: value` lines | - |
| `json_mode` | a JSON object | `json.loads` on the whole reply | - |
| `schema` | JSON matching a JSON Schema from Pydantic | `json.loads` | - |
| `schema_repair` | the same | `json.loads` | send Pydantic's errors back, at most 2 retries |

- **Metrics**: parse rate, schema-valid rate, field-level precision, recall and F1 (strict and
  normalised), exact match per document, retries, tokens, cost per 1,000 documents from a price table
  you edit, latency, and a per-field breakdown. See [docs/methodology.md](docs/methodology.md).
- **A vendor-neutral adapter**: one method, `complete(request) -> reply`. A deterministic mock for
  tests and CI, and an optional HTTP adapter for real endpoints (key from the environment only).
- **A command line**: `sxbench generate`, `run`, `report` and `demo`.

## How it works

```mermaid
flowchart LR
  G["generate<br/>(seed 7)"] --> D["200 documents<br/>+ gold answers"]
  D --> S{"strategy"}
  S -- rules --> R["regular expressions"]
  S -- free_text / json_mode / schema / schema_repair --> A["adapter.complete()<br/>mock or real model"]
  A --> P["scrape or strict parse"]
  P --> V{"Pydantic<br/>validate"}
  V -- "invalid, schema_repair,<br/>retries left" --> F["errors sent back<br/>as a new turn"] --> A
  V -- valid, or out of retries --> O["final dict"]
  R --> V2["Pydantic validate"] --> O
  O --> M["score each field against gold<br/>strict and normalised"]
  M --> Rep["results/report.md<br/>results/results.json"]
```

The schema comes from the Pydantic model with `extra="forbid"`, so an invented key is a validation
error, not a silent extra column. Validation is the same for every strategy, so "schema-valid" means
one thing across the table.

## Results

All documents are synthetic and the model is the mock (seed 0). Reproduce every table with the three
commands below; the output is committed in [results/report.md](results/report.md), CI regenerates it
and diffs it, and a test fails if the tables here drift from the code.
The results were produced with pydantic 2.13.4; other versions can change token counts and the
repair numbers, so `requirements.txt` pins it.

```bash
sxbench generate --out data/dataset.jsonl
sxbench run --dataset data/dataset.jsonl --out runs/run.jsonl
sxbench report --run runs/run.jsonl --out results
```

### Headline (200 documents, simulated model)

| Strategy | Parsed | Schema-valid | Precision | Recall | F1 | F1, strict compare | Exact match | Retries per doc |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rules` | 100.0% | 44.0% (37-51) | 1.000 | 0.681 | 0.810 | 0.810 | 42.5% (36-49) | 0.000 |
| `free_text` | 95.0% | 22.0% (17-28) | 0.950 | 0.919 | 0.934 | 0.755 | 56.5% (50-63) | 0.000 |
| `json_mode` | 93.5% | 32.0% (26-39) | 0.958 | 0.904 | 0.930 | 0.843 | 56.0% (49-63) | 0.000 |
| `schema` | 97.0% | 81.0% (75-86) | 0.983 | 0.956 | 0.969 | 0.956 | 82.5% (77-87) | 0.000 |
| `schema_repair` | 100.0% | 98.0% (95-99) | 0.987 | 0.989 | 0.988 | 0.987 | 89.0% (84-93) | 0.235 |

Brackets are 95% Wilson intervals. F1 is micro-averaged over fields; "strict compare" means the JSON
value must equal gold exactly, with no normalisation.

### Cost against accuracy (made-up example prices)

| Strategy | Model calls per doc | Tokens in per doc | Tokens out per doc | $ per 1k docs, `example-small` | $ per 1k docs, `example-large` | $ per 1k exact matches, `example-small` | Mean latency ms | p95 latency ms | F1 | Exact match |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rules` | 0.000 | - | - | - | - | - | - | - | 0.810 | 42.5% |
| `json_mode` | 1.000 | 161 | 59 | $0.159 | $1.191 | $0.284 | 1436 | 1664 | 0.930 | 56.0% |
| `free_text` | 1.000 | 158 | 65 | $0.168 | $1.259 | $0.297 | 1550 | 1918 | 0.934 | 56.5% |
| `schema` | 1.000 | 464 | 59 | $0.280 | $2.099 | $0.339 | 1555 | 1803 | 0.969 | 82.5% |
| `schema_repair` | 1.235 | 603 | 73 | $0.357 | $2.681 | $0.402 | 1930 | 3322 | 0.988 | 89.0% |

Sorted by cost. Prices in [`prices.toml`](src/sxbench/prices.toml) are invented for illustration;
copy the file, put in what you pay, and pass `--prices`. Latency is simulated by a formula in the
mock (see the methodology), so read it only relative to the other rows.

### Problems in the first reply (documents affected, of 200)

| Strategy | Code fence | Prose around | Trailing comma | `key: value` lines | Cut off | Unreadable | Missing required | Extra key | Wrong type | Bad date | Bad label |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rules` | 0 | 0 | 0 | 0 | 0 | 0 | 112 | 0 | 0 | 0 | 0 |
| `free_text` | 60 | 58 | 19 | 63 | 8 | 10 | 16 | 36 | 66 | 45 | 54 |
| `json_mode` | 0 | 0 | 0 | 0 | 13 | 13 | 19 | 33 | 43 | 43 | 39 |
| `schema` | 0 | 0 | 0 | 0 | 6 | 6 | 5 | 8 | 3 | 12 | 6 |
| `schema_repair` | 0 | 0 | 0 | 0 | 6 | 6 | 5 | 8 | 3 | 12 | 6 |

### Where the field errors are

| Strategy | Correct | Wrong value | Missing | Invented | Extra keys |
| --- | --- | --- | --- | --- | --- |
| `rules` | 1071 | 0 | 502 | 0 | 0 |
| `free_text` | 1446 | 31 | 96 | 9 | 36 |
| `json_mode` | 1422 | 22 | 129 | 8 | 33 |
| `schema` | 1503 | 15 | 55 | 3 | 8 |
| `schema_repair` | 1555 | 16 | 2 | 3 | 1 |

### The repair loop

| Strategy | Valid on | Never valid | Retries in total |
| --- | --- | --- | --- |
| `free_text` | attempt 1: 44 | 156 | 0 |
| `json_mode` | attempt 1: 64 | 136 | 0 |
| `schema` | attempt 1: 162 | 38 | 0 |
| `schema_repair` | attempt 1: 162, attempt 2: 29, attempt 3: 5 | 4 | 47 |

### By document style

| Strategy | form | email | scan |
| --- | --- | --- | --- |
| `rules` | 1.000 | 0.377 | 0.903 |
| `free_text` | 0.946 | 0.939 | 0.917 |
| `json_mode` | 0.932 | 0.919 | 0.939 |
| `schema` | 0.959 | 0.979 | 0.969 |
| `schema_repair` | 0.986 | 0.989 | 0.989 |

What the tables say, about this simulator:

- **A schema is the biggest single step.** Schema-valid goes from 32.0% with JSON mode to 81.0% with
  a schema. The mock's rates make that so, and the direction matches the reasoning in the
  methodology: JSON mode fixes syntax, not types, dates or labels.
- **The repair loop takes schema-valid from 81.0% to 98.0%,** with 0.235 extra calls per document on
  average. It costs about 28% more per document than one schema call (the whole conversation is
  resent), and the p95 latency nearly doubles, because the slow documents are the ones that retry.
- **Valid is not correct.** After repair, 98.0% of documents are schema-valid but only 89.0% are an
  exact match. The gap is misread and invented values: the reply is well formed, so no validator can
  see the mistake, and repair cannot fix it. 16 wrong values and 3 invented ones survive repair.
- **Normalisation changes the story for free text.** Its F1 is 0.934 with normalised comparison and
  0.755 strict. Most of its "errors" are formats (`$1,913.68`, `Mar 14, 2026`), not wrong facts. On
  facts it is level with JSON mode here (F1 0.934 and 0.930). That only helps if your downstream code
  normalises; if it does not, those records break your database.
- **Scraping is generous and hides problems.** `free_text` parses 95% of replies, many of them only
  after cutting out fences and prose or falling back to `key: value` lines. Only 22% are schema-valid.
- **A schema costs input tokens.** The JSON Schema is sent with every request and nearly triples
  input tokens here (158-161 to 464 per document), because our documents are short. On long
  documents the schema is a smaller share.
- **Rules are perfect where they were written and poor elsewhere.** F1 1.000 on the `form` layout
  they were written for, 0.903 on scans (values pushed to the next line are missed) and 0.377 on
  email prose. They never return a wrong value in this run, only nothing, and they cost nothing.
- **Some numbers are fixed by assumption.** The mock gives every format the same 3% truncation, 8%
  misread and 5% invented rates. So "repair cannot fix content errors" is built in, and the
  exact-match ceiling of about 90% is a consequence of those rates, not a finding.
- **Some differences are chance.** On the first reply, 13 `json_mode` replies are cut off against 8
  for `free_text` and 6 for the schema strategies, all at the same 3% rate; that is why `json_mode`
  parses less often. The mock misreads a value in 23 free-text replies against 17 in JSON mode and
  16 with a schema, all at the same 8% rate. Both gaps come from this seed, not from the format.

Tests (`python -m pytest -q`, Windows 11, Python 3.11.9): **184 passed**. CI runs them on
Ubuntu with Python 3.11 and 3.12.

## Key concepts

- **Parse rate and schema-valid rate.** Parsing asks "is there a JSON object?". Validation asks "does
  it have the right keys, types and allowed values?". A pipeline can be at 100% on the first and
  much lower on the second.
- **JSON mode and schema-constrained output.** JSON mode promises syntax. A schema tells the model
  the shape. Some providers also enforce the schema while decoding ("strict" structured output),
  which removes type errors but not wrong values.
- **Validate and repair.** Validate the reply against the schema; on failure, send the errors back
  and ask again, a bounded number of times. It fixes what a validator can see. It costs a call and
  the resent context each time.
- **Field-level precision and recall.** Precision: of the values the system wrote, how many were
  right. Recall: of the values in the document, how many it got. Missing a value hurts recall;
  inventing one hurts precision; a wrong value hurts both.
- **Normalisation-aware comparison.** Decide what counts as "the same value" before you score:
  `Mar 14, 2026` and `2026-03-14` are one date; `03/04/2026` is no date at all until you know the
  convention.
- **Micro-averaging.** Sum the counts over all fields, then divide. Common fields weigh more than
  rare ones. Per-field tables show the rare ones.

## Quick start

```bash
git clone https://github.com/Avinash186200/structured-extraction-benchmark.git
cd structured-extraction-benchmark
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt && pip install -e . --no-deps

sxbench demo                                  # one document through all five strategies
sxbench demo --doc sup-0007                   # another document
sxbench generate --out data/dataset.jsonl     # 200 seeded documents
sxbench run --dataset data/dataset.jsonl --out runs/run.jsonl
sxbench report --run runs/run.jsonl --out out # report.md and results.json
pytest -q
```

Without installing, `python -m sxbench ...` works the same with `PYTHONPATH=src`.

New to structured extraction? [BUILD_GUIDE.md](BUILD_GUIDE.md) builds the harness step by step. To
measure a real model, see [docs/your-own-model.md](docs/your-own-model.md).

## Layout

```text
src/sxbench/
  schemas.py          the four Pydantic models and how each field is compared
  generator.py        seeded synthetic documents with gold answers
  normalise.py        dates, money, ids, labels and lists to one canonical form
  prompts.py          the prompt text for each strategy
  parsing.py          strict parse and best-effort scraping of a reply
  rules.py            the rules-only baseline
  strategies.py       the five strategies and the repair loop
  metrics.py          field outcomes, precision, recall, F1, exact match, Wilson intervals
  tokens.py           rough token counter and the price table loader
  prices.toml         made-up example prices; edit your own copy
  runner.py           strategies x documents, and the run file
  report.py           report.md and results.json
  cli.py              generate, run, report and demo
  adapters/
    base.py           Request, Reply and the ModelAdapter protocol
    mock.py           the seeded fault-injecting simulator
    http.py           optional HTTP chat-completions adapter (the `http` extra)
results/              the committed report, checked by CI
docs/                 methodology, running a real model
tests/                pytest suite (offline)
```

## Limitations

- **Simulated model.** Every number above comes from a mock whose error rates we chose. They show
  that the harness, metrics and repair loop work, and what each strategy can and cannot catch. They
  say nothing about how often a real model makes these mistakes, and the ranking of strategies
  could differ for a real model.
- **The mock's rates are assumptions.** Especially: that the request format does not change how
  often a model misreads, and that a schema without strict decoding still drifts 3-5% of the time.
  Change `FAULT_RATES` and the conclusions about size, though not about direction, can change.
- **Synthetic, short, flat documents.** 118 to 339 characters, scalar fields plus one short list, one
  author. No nested line items, no multi-page documents, no conflicting information, no real scans.
- **The rules baseline is optimistic on forms** because one person wrote both the generator and the
  rules. Its score on email prose is the honest part.
- **Fields are scored even when the reply is invalid.** That suits a pipeline that keeps partial
  records. If yours drops invalid records, read the schema-valid and exact-match columns.
- **Token counts are a four-characters-per-token estimate** for the mock, and the prices are made up.
  The cost column is useful for comparing strategies with each other, not for a budget.
- **Latency is a formula** in the mock, not a measurement.
- **One run, one seed.** The intervals cover counting noise on 200 documents. They do not cover a
  different generator seed, mock seed or set of rates.
- **The HTTP adapter is not tested against a live endpoint** in this repo; its tests use a fake
  transport. A failed HTTP call stops the run instead of being recorded as a failure.
- **Tested on Windows locally; CI is set up for Linux.** Not tested on macOS.

## References

- [JSON Schema](https://json-schema.org/specification): the schema language the strategies send.
- [Pydantic documentation](https://docs.pydantic.dev/latest/): models, validation errors and
  `model_json_schema`.
- [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259): the JSON format, and why a trailing comma is
  not allowed.
- [ISO 8601](https://www.iso.org/iso-8601-date-and-time-format.html) dates, which the gold answers
  use.

The benchmark does not reproduce any published result, and its numbers cannot be compared with
other benchmarks.

## License

MIT. See [LICENSE](LICENSE).
