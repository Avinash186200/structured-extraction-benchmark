# Roadmap

What we plan to add next, roughly in order.

## Next

- **Valid-only scoring.** A second view that scores a document only if its reply was schema-valid,
  for pipelines that drop invalid records.
- **Consistency checks after validation.** Subtotal plus tax equals total; delivery after shipping;
  salary minimum below maximum. These catch some misread values that a schema cannot.
- **Repair for JSON mode.** The same loop with a field list instead of a schema, to separate what the
  schema buys from what the loop buys.
- **Several seeds.** Run the mock and the generator over a few seeds and report the spread.

## Later

- **Nested schemas.** Invoice line items, with list alignment in the scorer.
- **Longer documents.** Multi-page text, where truncation and token cost matter more.
- **Questions with no answer.** Documents that leave a required field out, where the right reply is
  to say so.
- **A record of real-model runs** that people contribute, each with its date, settings and the exact
  command, kept apart from the simulated results.

## Not planned

- A leaderboard of named models or vendors. Results depend on the date, the settings and the prompts.
- Real documents in the repo, even redacted ones.
