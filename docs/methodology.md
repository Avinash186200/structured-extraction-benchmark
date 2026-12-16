# Methodology

This page says exactly what each number in the report means and how it is computed. If something
here disagrees with the code, the code is right and this page has a bug.

## 1. Data

`sxbench generate` writes synthetic documents from a seeded generator
([`generator.py`](../src/sxbench/generator.py)). Nothing is copied from real documents.

- **Four types**, 50 of each in the default 200: invoices, shipping notices, job posts and support
  tickets. Each has a Pydantic schema in [`schemas.py`](../src/sxbench/schemas.py) with 8 or 9
  fields, some optional.
- **Three styles**, cycled: `form` (labelled lines), `email` (the same facts as sentences, in a
  varying order) and `scan` (a form after a bad scan: upper-case labels, odd separators, values
  pushed onto the next line, page furniture).
- **Messy values.** Dates are written five ways (`2026-03-14`, `14 March 2026`, `Mar 14, 2026`,
  `14.03.2026`, `2026/03/14`). Money is written with symbols, codes before or after, Indian digit
  grouping for INR (`1,20,450.00`) and decimal commas for EUR (`7.782,30 EUR`). Some weights are
  given in pounds with kilograms in brackets. Invoices carry an order date next to the invoice date,
  which is a trap for anyone who takes the first date they see.
- **Gold answers are canonical**: ISO dates, plain numbers, labels from a fixed list.

The same seed gives the same bytes on any machine. The report prints a fingerprint (sha256 over the
documents) so two people can check that they scored the same data. A test pins it.

There is no train/test split, because nothing here is trained. The only thing tuned on this data is
the rules baseline, which was written by looking at the `form` template (see section 3).

## 2. Strategies

All four model strategies send the same system prompt and the document between `<document>` tags
([`prompts.py`](../src/sxbench/prompts.py)).

| Strategy | Request | Reply is read by | Then |
| --- | --- | --- | --- |
| `rules` | no model | regular expressions over labelled lines ([`rules.py`](../src/sxbench/rules.py)) | validate |
| `free_text` | `text`: field names listed, any reply allowed | `scrape`: code fences, first `{` to last `}`, trailing commas removed, then `key: value` lines | validate |
| `json_mode` | `json`: field names listed, reply must be JSON | `parse_strict`: the whole reply must be one JSON object | validate |
| `schema` | `json_schema`: the JSON Schema from the Pydantic model | `parse_strict` | validate |
| `schema_repair` | as `schema` | `parse_strict` | if not valid, send the errors back and ask again, at most `max_retries` times (default 2) |

**Validation** is `Model.model_validate(reply)` in Pydantic's default (lax) mode, with
`extra="forbid"`. Lax mode accepts the string `"450.00"` for a number and rejects `"1,200.00"`. It
accepts ISO date strings and rejects `Mar 14, 2026`.

**The repair turn** appends the model's reply as an assistant message and a user message that lists
the problems, one per line, as `field: Pydantic message`. If the reply could not be parsed, the
message says it is not a valid JSON object, and that it was cut off if the adapter reported
truncation. The **final prediction is the last reply**, even if it is still invalid.

## 3. The rules baseline

The rules read `Label: value` on one line, find identifiers with a fixed shape anywhere
(`INV-12345`, `TCK-12345`), and use keywords for the ticket category and refunds. They do not read
sentences, and they miss a value that a scan pushed onto the next line.

The same person wrote the generator and the rules, while looking at the `form` template. So on
`form` documents the rules are close to a best case (F1 1.000 in the committed run). Their score on
`email` documents is the useful part: it is what happens when the layout is not the one you wrote
rules for.

## 4. Metrics

### Parse rate

Share of documents whose **final** reply produced a dict. For `free_text` this includes anything
`scrape` could rescue, so it is generous on purpose: it shows what scraping buys. For `rules` it is
always 100%.

### Schema-valid rate

Share of documents whose final dict passes Pydantic validation. A reply can be schema-valid and
wrong, and schema-invalid and right after normalisation. The two views measure different things.

### Field outcomes, precision, recall, F1

Every schema field of every document gets one outcome ([`metrics.py`](../src/sxbench/metrics.py)):

| Outcome | Gold | Prediction | Counts as |
| --- | --- | --- | --- |
| correct | a value | the same value | true positive |
| wrong value | a value | a different value | false positive and false negative |
| missing | a value | null, empty or absent | false negative |
| invented | null | a value | false positive |
| both null | null | null, empty or absent | nothing |

A key that is not in the schema, with a non-null value, adds one false positive ("extra key").

Fields are scored on whatever dict the reply produced, **valid or not**. So a reply with one bad
date still gets credit for its other eight fields. If you only accept valid records in production,
the exact-match column among valid documents is closer to what you would keep; that view is on the
roadmap.

Precision, recall and F1 are **micro-averaged**: true positives, false positives and false negatives
are summed over all fields and documents, then the ratios are taken. Fields with more non-null values
weigh more. Per-field F1 uses that field's counts only; extra keys are not charged to any field.

### Strict and normalised comparison

"Same value" is decided in one of two ways ([`normalise.py`](../src/sxbench/normalise.py)):

- **strict**: the JSON values are equal as they stand. `240` and `240.0` are equal (JSON has one
  number type); `true` and `1` are not.
- **normalised** (the default, used everywhere unless a column says strict): both sides go through
  a normaliser for the field's kind first.

| Kind | Normalisation | Examples treated as equal |
| --- | --- | --- |
| `text` | Unicode NFKC, whitespace collapsed, case folded, trailing full stop removed | `Bluefen Labs.` and `bluefen  labs` |
| `id` | spaces removed, upper case; hyphens and digits kept | `inv-20431` and `INV-20431`, but not `INV20431` |
| `code` | upper case; `$ € £ ₹` map to `USD EUR GBP INR`, and `Rs`/`Rs.` to `INR` | `€` and `EUR` |
| `date` | parsed from ISO, `14 March 2026`, `Mar 14, 2026` (also `Sept`), `14.03.2026`, `2026/03/14`, and `d/m/y` or `m/d/y` **only when unambiguous** | `Mar 14, 2026` and `2026-03-14` |
| `money` | symbols, codes and `Rs`/`Rs.` removed, separators read (below), rounded to cents | `$1,913.68`, `1.913,68 EUR` and `1913.68` |
| `number` | as money, rounded to 3 places | `41.7` and `"41.7"` |
| `int` | as number, must be whole | `7`, `7.0` and `"7"` |
| `bool` | `true/yes/y/1` and `false/no/n/0` | `"yes"` and `true` |
| `enum` | case folded, spaces and underscores become hyphens | `Full Time`, `FULL_TIME` and `full-time` |
| `list` | a set of normalised strings; a comma-separated string is split | `"Python, SQL"` and `["sql", "python"]` |

**Not supported.** These forms are refused (they never match) unless the row says otherwise. The
generator never writes them, so they do not affect the committed results, but a real model might:

| Kind | Form | What happens |
| --- | --- | --- |
| `money` | space as thousands separator, `1 200,50` | refused |
| `money` | code glued to the number, `USD1200` | refused |
| `money` | apostrophe as thousands separator, `1'200.50` | refused |
| `money` | negative in brackets, `(1,200.00)` | refused |
| `money` | suffixes such as `1.2k`, or words such as `Rupees 5` | refused |
| `money` | one dot as a thousands separator, `1.200` | read as 1.2 (wrong) |
| `date` | `14th of March 2026`, `14-Mar-2026` | refused |
| `date` | a time attached, `2026-03-14T10:00` | refused |
| `date` | two-digit years, `14/03/26`; month and year only, `March 2026` | refused |

**Separators in amounts.** If both `,` and `.` appear, the last one is the decimal mark. A single `,`
followed by exactly two digits at the end is a decimal comma (`389,12`); any other `,` groups
thousands. Several dots group thousands (`1.234.567`); a single dot is a decimal point. So
`7.782` reads as 7.782, not 7,782. The generator never writes that form.

**Ambiguous dates are refused**, not guessed. `03/04/2026` could be 3 April or 4 March, so it never
matches anything. The mock writes US-order dates (`MM/DD/YYYY`) some of the time, and those with a
day of 12 or less count as wrong. That is deliberate: a pipeline that guesses here will be wrong
about half the time without knowing it.

A value that is present but cannot be read becomes an `Unparsed` marker, which equals nothing. It
counts as a wrong value, not a missing one.

### Exact match

A document is an exact match when every field is correct or both-null and there are no extra keys,
under normalised comparison. Wilson 95% intervals are shown for this and for the schema-valid rate.
They cover counting noise on these 200 documents only.

### Retries, calls, tokens, cost, latency

- **Retries per doc**: model calls after the first, averaged over all documents.
- **Tokens**: the adapter's counts. The mock counts with `ceil(characters / 4)`
  ([`tokens.py`](../src/sxbench/tokens.py)) over every message sent, **plus the JSON Schema** for
  schema requests, because providers bill the schema as input. Repair turns resend the whole
  conversation, so their input tokens grow with each retry.
- **Cost**: for each tier in the price table,
  `(input tokens x input price + output tokens x output price) / 1,000,000`, averaged per document
  and shown per 1,000 documents. "Per 1k exact matches" divides by the exact-match rate. The
  shipped prices are made up; edit `prices.toml`.
- **Latency**: the sum over a document's calls. The mock simulates
  `250 + 0.4 x input tokens + 18 x output tokens + up to 120` milliseconds, with seeded jitter. It
  is there so the report has a latency column to fill, not as an estimate of anything. The p95 is
  the nearest-rank 95th percentile over documents.

### Problems in the first reply

Counted on each document's **first** reply, before any repair:

- signs the scraper saw: a code fence, prose around the JSON, a trailing comma it removed, or
  `key: value` lines it fell back to;
- "cut off": the adapter reported that the reply hit the token limit;
- "unreadable": no dict could be read;
- validation errors, grouped: missing required (absent or null), extra key, wrong type, bad date,
  bad label (a value outside an enum or literal).

## 5. The mock model

[`mock.py`](../src/sxbench/adapters/mock.py) is a fault injector, not a model. It is given the answer
key, starts from the gold answer and breaks it. For each document and request format it rolls each
fault once, at these rates:

| Fault | `text` | `json` | `json_schema` |
| --- | --- | --- | --- |
| `kv_lines` | 0.25 | 0.00 | 0.00 |
| `prose` | 0.50 | 0.00 | 0.00 |
| `fence` | 0.45 | 0.00 | 0.00 |
| `trailing_comma` | 0.12 | 0.00 | 0.00 |
| `single_quotes` | 0.05 | 0.00 | 0.00 |
| `money_string` | 0.40 | 0.30 | 0.05 |
| `date_format` | 0.40 | 0.35 | 0.05 |
| `label_drift` | 0.30 | 0.25 | 0.04 |
| `list_as_string` | 0.30 | 0.20 | 0.03 |
| `missing_field` | 0.12 | 0.10 | 0.04 |
| `extra_field` | 0.25 | 0.20 | 0.03 |
| `truncate` | 0.03 | 0.03 | 0.03 |
| `misread` | 0.08 | 0.08 | 0.08 |
| `invented` | 0.05 | 0.05 | 0.05 |

`text` is the free-text request, `json` is JSON mode and `json_schema` is used by both schema
strategies. A fault that cannot apply (no money field in a ticket, no null field to invent) does not
happen, so observed counts are lower than rate x documents. Fences and trailing commas only apply
when the reply is JSON-shaped, not `key: value` lines.

What the faults do: `money_string` writes `"$1,913.68"` for a number; `date_format` writes
`Mar 14, 2026`, `03/14/2026` or `14/03/2026`; `label_drift` writes `Full Time`, `HIGH` or `€`;
`list_as_string` writes `"Python, SQL"`; `missing_field` drops a key; `extra_field` adds a key the
schema does not have; `truncate` cuts the reply at 40-90% of its length; `misread` puts a plausible
wrong value in one field (the subtotal as the total, pounds as kilograms, a date a few days off);
`invented` fills an optional field the document does not mention.

**These rates are our assumptions**, chosen to show common failure modes, not measured from any
model. The reasoning: free text has no format contract; JSON mode guarantees syntax but not types;
a schema tells the model the types and allowed values, so drift is rare. We model a provider that is
*given* the schema without enforcing it while decoding. A provider with strict constrained decoding
would push the `json_schema` type and missing-field rates towards zero. `misread`, `invented` and
`truncate` are the same in every format, on the assumption that the request format does not change
how well the model reads.

**On a repair turn** the mock fixes each fault the feedback names (by field name, or the words
"valid JSON" for syntax) with probability 0.8. It never fixes `misread` or `invented`, because the
reply is valid and no validator can name them. A new reply can be cut off again, at the same rate.

Everything is seeded with sha256 over (mock seed, format, document, attempt), so results do not
depend on Python's hash randomisation or on the order documents are run in.

## 6. What this does not measure

- How often any real model makes these mistakes. Only a run against that model can say.
- Nested objects and long lists. Every field here is a scalar, except one short list of skills.
- Long documents. Ours are 118-339 characters; real ones run to pages.
- Documents with conflicting or missing information, where the right answer is "not stated".
- Wall-clock latency and real token counts. Both are simulated for the mock.
