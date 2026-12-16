# Running a real model

Everything in this repo runs on the mock. To measure a real model you have two options. Neither is
run in CI, and no number in this repo comes from either.

Before you start, a warning about cost: a full run is 200 documents x 4 model strategies, plus
repair turns, so a little over 800 calls. Try `--n 20` first.

## Option 1: an HTTP chat-completions endpoint

Many hosted APIs and local inference servers accept `POST {base}/chat/completions` with `model`,
`messages`, `max_tokens` and `response_format`. If yours does:

```bash
pip install -e ".[http]"                  # adds httpx
export SXBENCH_API_KEY=...                # read from the environment only; never put it in a file
sxbench run --model http \
  --base-url https://your-endpoint.example/v1 \
  --model-name your-model-id \
  --n 20 --out runs/real.jsonl
sxbench report --run runs/real.jsonl --prices my-prices.toml --out out/real
```

For a local server that needs no key, add `--no-key`. To read the key from another variable, pass
`--api-key-env NAME`.

What the adapter sends ([`http.py`](../src/sxbench/adapters/http.py)):

| Strategy | `response_format` |
| --- | --- |
| `free_text` | not sent |
| `json_mode` | `{"type": "json_object"}` |
| `schema`, `schema_repair` | `{"type": "json_schema", "json_schema": {"name": ..., "schema": ..., "strict": false}}` |

`--strict-schema` sets `"strict": true`. Some providers then enforce the schema while decoding, which
should bring type errors close to zero. Some strict modes also refuse schemas with optional fields,
which ours have. Check what your provider supports, and write down the settings next to any number
you share.

Token counts come from the provider's `usage` field when it is present; otherwise the rough local
counter is used. Latency is wall-clock time for the HTTP call, including the network.

## Option 2: your own adapter

Any object with a `name` and a `complete(request) -> Reply` method works
([`base.py`](../src/sxbench/adapters/base.py)):

```python
from sxbench.adapters.base import Reply, Request
from sxbench.generator import generate
from sxbench.runner import run
from sxbench.strategies import STRATEGY_NAMES


class MyModel:
    name = "my-model"

    def complete(self, request: Request) -> Reply:
        # request.messages: system, user, and on repair turns assistant + user pairs
        # request.response_format: "text", "json" or "json_schema"
        # request.schema: the JSON Schema when response_format is "json_schema"
        text, tokens_in, tokens_out, ms, hit_limit = call_your_model(request)
        return Reply(text, tokens_in, tokens_out, ms, truncated=hit_limit)


docs = generate(20, seed=7)
outcomes = run(docs, STRATEGY_NAMES, MyModel())
```

Then `write_run` and `build_report` from `sxbench.runner` and `sxbench.report`, or follow what
`cmd_run` and `cmd_report` in [`cli.py`](../src/sxbench/cli.py) do.

## Reading real results

- **Run more than once.** Use temperature 0 if your provider allows it, and still expect some
  variation between runs.
- **Keep the dataset fixed.** The fingerprint in the report header tells you two runs used the same
  documents.
- **Look at the replies.** The run file (`runs/*.jsonl`) keeps the final reply of every document.
  Read twenty of them before you trust a rate.
- **Synthetic is not your data.** A model that does well here can still fail on your layouts. Add a
  few of your own documents, with gold answers you checked by hand, before you decide.
