# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [1.0.1] - 2026-12-20

### Fixed

- `sxbench report` refuses a run record whose `gold` is not an object, or whose `prediction` is
  neither an object nor null, as a usage error naming the line, instead of crashing.
- The report header for a run that did not use the mock now says "not the mock" rather than "real
  endpoint", which was wrong for a custom Python adapter.

## [1.0.0] - 2026-12-16

### Added

- A seeded generator of synthetic invoices, shipping notices, job posts and support tickets, in
  form, email and scan styles, with canonical gold answers and a pinned dataset fingerprint.
- Pydantic schemas for the four document types, with extra keys forbidden.
- Five extraction strategies: rules only, free text with scraping, JSON mode, schema-constrained,
  and schema-constrained with a bounded validate-and-repair loop.
- A one-method, vendor-neutral model adapter; a deterministic fault-injecting mock with documented
  rates; and an optional HTTP chat-completions adapter behind the `http` extra.
- Normalisers for dates, money, identifiers, codes, labels, booleans and lists, with ambiguous dates
  refused rather than guessed.
- Metrics: parse rate, schema-valid rate, field-level precision, recall and F1 (strict and
  normalised), exact match with Wilson intervals, retries, tokens, cost per 1,000 documents from an
  editable price table, simulated latency, and breakdowns by field, style and document type.
- `sxbench generate`, `run`, `report` and `demo`.
- A committed report that CI regenerates and diffs, a methodology, a beginner's build guide and a
  guide to running a real model.
