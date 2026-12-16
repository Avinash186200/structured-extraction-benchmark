# Results

> **Simulated model.** These numbers come from a seeded mock that is given the right answer and
> breaks it at rates we chose (see `src/sxbench/adapters/mock.py`). They describe the simulator
> and the harness, not any real model. Use them to understand the metrics, then run your own model.

- Dataset: 200 synthetic documents, generator seed 7, fingerprint `243d297088d1`
- Model: `mock` (mock seed 0), repair retries at most 2
- Prices: `example-small` ($0.40 in, $1.60 out per million), `example-large` ($3.00 in, $12.00 out per million). The shipped example prices are made up; pass your own with `--prices`.
- Reproduce: `sxbench generate --out data/dataset.jsonl && sxbench run --dataset data/dataset.jsonl --out runs/run.jsonl && sxbench report --run runs/run.jsonl --out results`

Rates show the 95% Wilson interval in brackets. Precision, recall and F1 are micro-averaged over fields. See docs/methodology.md.

## Headline

| Strategy | Parsed | Schema-valid | Precision | Recall | F1 | F1, strict compare | Exact match | Retries per doc |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rules` | 100.0% | 44.0% (37-51) | 1.000 | 0.681 | 0.810 | 0.810 | 42.5% (36-49) | 0.000 |
| `free_text` | 95.0% | 22.0% (17-28) | 0.950 | 0.919 | 0.934 | 0.755 | 56.5% (50-63) | 0.000 |
| `json_mode` | 93.5% | 32.0% (26-39) | 0.958 | 0.904 | 0.930 | 0.843 | 56.0% (49-63) | 0.000 |
| `schema` | 97.0% | 81.0% (75-86) | 0.983 | 0.956 | 0.969 | 0.956 | 82.5% (77-87) | 0.000 |
| `schema_repair` | 100.0% | 98.0% (95-99) | 0.987 | 0.989 | 0.988 | 0.987 | 89.0% (84-93) | 0.235 |

## Cost against accuracy

| Strategy | Model calls per doc | Tokens in per doc | Tokens out per doc | $ per 1k docs, `example-small` | $ per 1k docs, `example-large` | $ per 1k exact matches, `example-small` | Mean latency ms | p95 latency ms | F1 | Exact match |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rules` | 0.000 | - | - | - | - | - | - | - | 0.810 | 42.5% |
| `json_mode` | 1.000 | 161 | 59 | $0.159 | $1.191 | $0.284 | 1436 | 1664 | 0.930 | 56.0% |
| `free_text` | 1.000 | 158 | 65 | $0.168 | $1.259 | $0.297 | 1550 | 1918 | 0.934 | 56.5% |
| `schema` | 1.000 | 464 | 59 | $0.280 | $2.099 | $0.339 | 1555 | 1803 | 0.969 | 82.5% |
| `schema_repair` | 1.235 | 603 | 73 | $0.357 | $2.681 | $0.402 | 1930 | 3322 | 0.988 | 89.0% |

## Problems in the first reply (documents affected)

| Strategy | Code fence | Prose around | Trailing comma | `key: value` lines | Cut off | Unreadable | Missing required | Extra key | Wrong type | Bad date | Bad label |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rules` | 0 | 0 | 0 | 0 | 0 | 0 | 112 | 0 | 0 | 0 | 0 |
| `free_text` | 60 | 58 | 19 | 63 | 8 | 10 | 16 | 36 | 66 | 45 | 54 |
| `json_mode` | 0 | 0 | 0 | 0 | 13 | 13 | 19 | 33 | 43 | 43 | 39 |
| `schema` | 0 | 0 | 0 | 0 | 6 | 6 | 5 | 8 | 3 | 12 | 6 |
| `schema_repair` | 0 | 0 | 0 | 0 | 6 | 6 | 5 | 8 | 3 | 12 | 6 |

## Field outcomes (normalised comparison)

| Strategy | Correct | Wrong value | Missing | Invented | Extra keys |
| --- | --- | --- | --- | --- | --- |
| `rules` | 1071 | 0 | 502 | 0 | 0 |
| `free_text` | 1446 | 31 | 96 | 9 | 36 |
| `json_mode` | 1422 | 22 | 129 | 8 | 33 |
| `schema` | 1503 | 15 | 55 | 3 | 8 |
| `schema_repair` | 1555 | 16 | 2 | 3 | 1 |

## Repair loop

| Strategy | Valid on | Never valid | Retries in total |
| --- | --- | --- | --- |
| `free_text` | attempt 1: 44 | 156 | 0 |
| `json_mode` | attempt 1: 64 | 136 | 0 |
| `schema` | attempt 1: 162 | 38 | 0 |
| `schema_repair` | attempt 1: 162, attempt 2: 29, attempt 3: 5 | 4 | 47 |

## F1 by document style

| Strategy | form | email | scan |
| --- | --- | --- | --- |
| `rules` | 1.000 | 0.377 | 0.903 |
| `free_text` | 0.946 | 0.939 | 0.917 |
| `json_mode` | 0.932 | 0.919 | 0.939 |
| `schema` | 0.959 | 0.979 | 0.969 |
| `schema_repair` | 0.986 | 0.989 | 0.989 |

## F1 by document type

| Strategy | invoice | shipping_notice | job_post | support_ticket |
| --- | --- | --- | --- | --- |
| `rules` | 0.840 | 0.735 | 0.747 | 0.904 |
| `free_text` | 0.927 | 0.945 | 0.934 | 0.932 |
| `json_mode` | 0.936 | 0.946 | 0.923 | 0.915 |
| `schema` | 0.946 | 0.997 | 0.969 | 0.965 |
| `schema_repair` | 0.974 | 0.999 | 0.990 | 0.990 |

## F1 per field

| Field | `rules` | `free_text` | `json_mode` | `schema` | `schema_repair` |
| --- | --- | --- | --- | --- | --- |
| `invoice.invoice_number` | 1.000 | 0.949 | 0.947 | 0.939 | 0.960 |
| `invoice.vendor_name` | 0.734 | 0.949 | 0.958 | 0.938 | 0.980 |
| `invoice.invoice_date` | 0.780 | 0.907 | 0.969 | 0.959 | 0.980 |
| `invoice.due_date` | 0.750 | 0.962 | 0.935 | 0.949 | 0.975 |
| `invoice.currency` | 1.000 | 0.939 | 0.969 | 0.949 | 0.970 |
| `invoice.subtotal` | 0.750 | 0.959 | 0.958 | 0.980 | 1.000 |
| `invoice.tax` | 0.762 | 0.921 | 0.919 | 0.909 | 0.937 |
| `invoice.total` | 0.734 | 0.938 | 0.938 | 0.959 | 0.980 |
| `invoice.po_number` | 1.000 | 0.898 | 0.913 | 1.000 | 1.000 |
| `shipping_notice.tracking_number` | 0.750 | 0.990 | 0.980 | 1.000 | 1.000 |
| `shipping_notice.carrier` | 0.734 | 0.980 | 0.939 | 1.000 | 1.000 |
| `shipping_notice.ship_date` | 0.718 | 0.950 | 0.949 | 1.000 | 1.000 |
| `shipping_notice.estimated_delivery` | 0.773 | 0.868 | 0.912 | 0.982 | 0.982 |
| `shipping_notice.origin_city` | 0.765 | 0.980 | 0.959 | 1.000 | 1.000 |
| `shipping_notice.destination_city` | 0.701 | 0.970 | 0.958 | 1.000 | 1.000 |
| `shipping_notice.weight_kg` | 0.701 | 0.949 | 0.969 | 1.000 | 1.000 |
| `shipping_notice.package_count` | 0.750 | 0.949 | 0.959 | 1.000 | 1.000 |
| `job_post.job_title` | 0.765 | 0.958 | 0.958 | 0.980 | 1.000 |
| `job_post.company_name` | 0.750 | 0.958 | 0.947 | 0.959 | 0.980 |
| `job_post.location` | 0.701 | 0.958 | 0.947 | 0.980 | 1.000 |
| `job_post.employment_type` | 0.750 | 0.958 | 0.947 | 0.949 | 0.980 |
| `job_post.remote` | 0.765 | 0.938 | 0.926 | 0.980 | 1.000 |
| `job_post.salary_min` | 0.746 | 0.944 | 0.927 | 0.972 | 1.000 |
| `job_post.salary_max` | 0.746 | 0.944 | 0.886 | 0.959 | 0.987 |
| `job_post.currency` | 0.746 | 0.946 | 0.901 | 0.958 | 0.959 |
| `job_post.skills` | 0.750 | 0.872 | 0.926 | 0.980 | 1.000 |
| `support_ticket.ticket_id` | 1.000 | 0.958 | 0.958 | 0.980 | 1.000 |
| `support_ticket.account_id` | 1.000 | 0.969 | 0.958 | 0.980 | 1.000 |
| `support_ticket.product` | 0.701 | 0.949 | 0.915 | 0.959 | 0.980 |
| `support_ticket.issue_category` | 1.000 | 0.969 | 0.926 | 0.959 | 0.980 |
| `support_ticket.severity` | 0.718 | 0.938 | 0.926 | 0.969 | 1.000 |
| `support_ticket.opened_on` | 0.718 | 0.875 | 0.842 | 0.959 | 0.980 |
| `support_ticket.order_number` | 1.000 | 0.954 | 0.906 | 0.984 | 1.000 |
| `support_ticket.refund_requested` | 1.000 | 0.938 | 0.958 | 0.959 | 0.980 |
