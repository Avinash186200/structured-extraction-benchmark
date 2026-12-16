# Security

## API keys

- The repo contains no keys and needs none. Tests, CI and every committed number use the mock.
- The optional HTTP adapter reads a key from an environment variable (`SXBENCH_API_KEY` by default)
  when it starts. It does not write the key to disk, print it, or put it in run files or reports.
- Do not put keys in `prices.toml`, run files or command lines that end up in shell history; use the
  environment.
- CI scans the full git history with gitleaks.

## Data

- Every document is generated. Business, carrier and product names are invented; cities are real
  place names. There is no personal data.
- Run files (`runs/*.jsonl`) store the final reply of every document. If you run a real model on
  your own documents, treat those files like the documents themselves. `runs/` and `data/` are in
  `.gitignore` for that reason.

## Model output is untrusted input

The harness parses and validates replies, and never executes them. If you build on it, keep it that
way: a reply is data from outside your system, even when the model is yours.

## Reporting a problem

Please open an issue with a failing test. If you think it should not be public yet, use GitHub's
private vulnerability reporting on this repo, if it is enabled.
