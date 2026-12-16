# Build guide: from "extract the fields" to a measured pipeline

This guide is for developers who have called an LLM and parsed its reply, and want to do it
reliably. You will walk through the harness one piece at a time, run each piece, and see what it
catches. It takes about an hour. You need Python 3.11 or newer. No API key, no GPU, no cloud account.

The model is a simulator: it knows the right answer and breaks it on purpose, at rates written in a
table. That makes every failure repeatable, which is what you want while learning. It does not tell
you how a real model behaves.

## Step 0. Set up

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt && pip install -e . --no-deps
pytest -q
sxbench demo
```

The demo takes one scanned invoice through all five strategies. Read the output once now; by the end
of the guide every line of it will make sense.

## Step 1. Look at the data

```bash
sxbench generate --out data/dataset.jsonl
```

Open `data/dataset.jsonl`. The first line is metadata. Every other line is a document with its
`text` and its `gold` answer. Compare the two for a few documents:

- the text says `Due: 11.03.2026`, the gold says `"due_date": "2026-03-11"`;
- the text says `INR 4,88,507.62`, the gold says `"subtotal": 488507.62`;
- the text of an `email` document has the facts in sentences, in a different order each time.

**Why it matters.** Gold answers are canonical: one way to write each value. Documents are not. The
whole job is to get from the second to the first.

**Try it.** Run `sxbench generate --seed 8 --out data/other.jsonl` and check that the documents
change. Run it again with `--seed 7` and check that the file is identical to the first one. A
benchmark you cannot regenerate exactly is a benchmark you cannot argue about.

## Step 2. Write the schema down

Open [`schemas.py`](src/sxbench/schemas.py). Each document type is a Pydantic model. Three choices
matter:

- `extra="forbid"`: a key that is not in the model is an error, not a silent extra column;
- `dt.date` for dates and `float` for money: the types say what "valid" means;
- `Literal[...]` and `StrEnum` for labels: `"Full Time"` is not `"full-time"`.

Try it in a Python shell:

```python
from sxbench.schemas import validate

validate(
    "invoice",
    {
        "invoice_number": "INV-1",
        "vendor_name": "X",
        "invoice_date": "Mar 4, 2026",
        "currency": "EUR",
        "subtotal": "1,200.00",
        "total": 10,
        "notes": "hi",
    },
)
```

You get three errors: the date cannot be read, the subtotal is not a number, and `notes` is not
allowed. Those error messages are what the repair loop will send back to the model in step 8.

`model_json_schema()` turns the same model into the JSON Schema that the `schema` strategies send.
One definition, used for both the request and the check.

## Step 3. Decide what "the same value" means

Before you score anything, decide when two values agree. Open
[`normalise.py`](src/sxbench/normalise.py) and try:

```python
from sxbench.normalise import parse_date, values_match

parse_date("Mar 4, 2026")  # 2026-03-04
parse_date("03/04/2026")  # None: 3 April or March 4?
values_match("money", "$1,913.68", 1913.68)  # True
values_match("money", "$1,913.68", 1913.68, strict=True)  # False
```

**Why it matters.** Without normalisation, `"$1,913.68"` for `1913.68` is an error, and you will
think your model is worse than it is. With careless normalisation, `03/04/2026` read as 3 March is a
silent wrong date, and you will think it is better than it is. The rule here: normalise what is
certain, refuse what is ambiguous. The report shows both views, so you can see how much the choice
matters.

## Step 4. Score fields, not documents

Open [`metrics.py`](src/sxbench/metrics.py). Each field gets one of five outcomes: correct, wrong
value, missing, invented, or both null. From those:

- **precision**: of the values the system wrote, how many were right;
- **recall**: of the values in the document, how many it got;
- **exact match**: every field right and no extra keys.

Work one example by hand. A ticket has 7 non-null gold values. The reply gets 5 right, writes the
wrong severity, leaves out the product, invents an order number and adds a `sentiment` key. That is
5 true positives; 3 false positives (wrong severity, invented order number, extra key); 2 false
negatives (wrong severity, missing product). Precision 5/8, recall 5/7. Now read
`test_hand_computed_case` in [`tests/test_metrics.py`](tests/test_metrics.py), which checks exactly
this.

## Step 5. Meet the simulator

Open [`adapters/mock.py`](src/sxbench/adapters/mock.py) and find `FAULT_RATES`. For each request
format there is a probability for each fault: a code fence, a trailing comma, a money string, a US
date, a missing field, an extra field, a cut-off reply, a misread value, an invented value.

Read the long comment at the top. The rates are assumptions, and the comment says why each format
gets the rates it does. If you disagree with one, change it and rerun: that is what the table is for.

**Try it.** `sxbench demo --doc job-0026` and `sxbench demo --doc sup-0059`. Find the fault behind
each problem the demo reports.

## Step 6. Strategies 1 and 2: free text, then JSON mode

Open [`strategies.py`](src/sxbench/strategies.py) and [`parsing.py`](src/sxbench/parsing.py).

`free_text` asks for the values and accepts any reply. `scrape` then does what everybody's first
version does: look inside a code fence, cut from the first `{` to the last `}`, remove trailing
commas, and if all else fails, read `key: value` lines.

`json_mode` asks for JSON and reads the reply with `json.loads`, nothing else. JSON modes promise
syntax, so the mock never breaks syntax in this mode, except by cutting a reply off.

```bash
sxbench run --dataset data/dataset.jsonl --strategies free_text,json_mode --out runs/a.jsonl
sxbench report --run runs/a.jsonl --out out/a
```

Look at "Problems in the first reply" in `out/a/report.md`. Scraping rescued almost every reply, and
most of them still fail validation. Getting JSON is not the same as getting the right types.

## Step 7. Strategy 3: send the schema

`schema` sends the JSON Schema with the request. The model now knows that `invoice_date` is a date
and `severity` is one of four words.

```bash
sxbench run --dataset data/dataset.jsonl --strategies json_mode,schema --out runs/b.jsonl
sxbench report --run runs/b.jsonl --out out/b
```

Two things to notice: the schema-valid rate jumps, and the input tokens per document nearly triple,
because the schema is sent, and billed, with every request.

## Step 8. Strategy 4: validate and repair

`run_schema_repair` is a short loop: ask, parse, validate; if there are errors, append the reply and
a message listing the errors, and ask again, at most `max_retries` times. Try different limits:

```bash
for r in 0 1 2 3; do
  sxbench run --dataset data/dataset.jsonl --strategies schema_repair --max-retries $r --out runs/r$r.jsonl
  sxbench report --run runs/r$r.jsonl --out out/r$r | grep schema_repair
done
```

With this simulator, schema-valid goes 81.0%, 95.5%, 98.0% and 100.0% for 0 to 3 retries, while
exact match goes 82.5%, 88.0%, 89.0% and 90.0%. With 0 retries the strategy is the same as `schema`,
as it should be. Each extra retry buys less, and exact match levels off near 90%, because a misread or
invented value is still valid JSON of the right type. A validator cannot see it, so a repair loop
cannot fix it. For those you need other checks: totals that add up, dates in order, a human sample.

## Step 9. The floor: no model at all

`rules` reads labelled lines with regular expressions. Look at "F1 by document style" in the report:
perfect on the `form` layout the rules were written for, worse on scans, poor on email prose. That is
the honest case for a model: not that it beats rules on your one form, but that it degrades less when
the layout changes.

## Step 10. Cost

The report's cost table uses [`prices.toml`](src/sxbench/prices.toml), which has made-up prices.
Copy it, put in what you pay, run all five strategies once, and report with your prices:

```bash
cp src/sxbench/prices.toml my-prices.toml        # then edit the numbers
sxbench run --dataset data/dataset.jsonl --out runs/all.jsonl
sxbench report --run runs/all.jsonl --prices my-prices.toml --out out/mine
```

"$ per 1k exact matches" is often the more useful column: a cheap strategy that needs a person to fix
half its records is not cheap.

## Step 11. Argue with an assumption

The simulator gives a schema-constrained reply a 5% chance of a bad date. A provider with strict
constrained decoding would make that close to zero. Set the `json_schema` rates for `money_string`,
`date_format`, `label_drift`, `list_as_string`, `missing_field` and `extra_field` to `0.0`, rerun,
and see how much of the repair loop's value disappears. Then put them back (`git checkout
src/sxbench/adapters/mock.py`), because the committed results and the tests depend on them.

## Step 12. A real model

When you are ready, [docs/your-own-model.md](docs/your-own-model.md) shows how to point the same
harness at a real endpoint, or plug in your own adapter. Start with `--n 20`.
