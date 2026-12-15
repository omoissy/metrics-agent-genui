# metrics-agent-genui

[![ci](https://github.com/omoissy/metrics-agent-genui/actions/workflows/ci.yml/badge.svg)](https://github.com/omoissy/metrics-agent-genui/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

An analytics agent that answers business metric questions through a governed semantic layer and replies with generated UI.

**Headline result:** 20 of 20 eval questions return the right numbers through the governed path (dbt models, SLayer metrics, read-only DuckDB), and `dbt test` passes 61 checks ([Eval](#eval)).

> **Limits:** the 20/20 comes from a deterministic mock parser that turns each question into a SLayer query, not from a language model. A live-model eval run is planned.

![Chat answering "What is completed revenue by customer segment?" with a chart and a table](assets/chat-revenue-by-segment.png)

**Quickstart** (Python 3.11+, Node 22+, Make), then open http://127.0.0.1:8000:

```bash
make demo
```

## Problem

A language model that writes SQL against warehouse tables will invent joins, drift off metric definitions, and hand back a paragraph. The reader cannot see the number, the grain, or the definition that produced it.

This project keeps the definitions in dbt, exposes them through [SLayer](https://github.com/MotleyAI/slayer) (v2), and lets the agent retrieve numbers only with a SLayer query. The reply is streamed [OpenUI Lang](https://github.com/thesysdev/openui), so the chat renders a chart or a table instead of a block of text.

## Architecture

```mermaid
flowchart LR
  chat[React chat] --> api[FastAPI]
  api --> model[Ollama, OpenAI, or mock]
  model --> tool[query_metrics]
  tool --> slayer[SLayer]
  slayer --> duck[DuckDB marts]
  dbt[dbt Core] --> duck
  api --> lang[OpenUI Lang stream]
  lang --> render[Renderer]
```

The warehouse is a star schema: `dim_customers`, `dim_date`, `fct_orders`, `fct_subscriptions`. SLayer datasets sit on those marts, with named metrics such as `fct_orders.revenue` and `fct_subscriptions.mrr`, and relationships from each fact to the customer and date dimensions. `query_metrics` accepts `population`, `metrics`, `dimensions`, `filter`, `order`, and `limit`. A SQL statement is rejected.

The gateway (`metrics_agent/gateway.py`) checks every query in three layers. The tool input must be a SLayer query object, and SQL in it is rejected. SLayer then compiles the query without running it. If SLayer refuses it (a field that doesn't exist, a filter it can't parse, text compared with a number), the model gets the reason back in one line so it can fix the call. The compiled SQL must be exactly one `SELECT` (a `WITH` clause is allowed) over the `analytics` schema, with no file, URL, or extension functions such as `read_csv`, `read_parquet`, or `glob`. The row limit is capped at 1000 server-side. Finally, the DuckDB datasource is opened with `access_mode=read_only`, so a write fails in the database even if a check were bypassed. An unexpected error reaches the client as a short message with a reference id, and the details go to the server log.

`tests/test_gateway_properties.py` checks these layers with Hypothesis. It sends generated queries built from real and misspelled catalog names, and each one must run or come back as a `QueryRejected` reason. It also puts every DuckDB table function except `unnest` into five SQL shapes, and every denied function into a `SELECT`, and each one must be rejected.

The React app uses `Renderer` from `@openuidev/react-lang` and `openuiLibrary` from `@openuidev/react-ui`. The default model backend is Ollama's OpenAI-compatible API. `LLM_BACKEND=openai` points at any OpenAI-compatible server. `LLM_BACKEND=mock` uses a deterministic parser so tests and `make demo` run with no model. The mock parser still executes the SLayer query. It does not store answers.

## Chat

Asking "What is completed revenue by customer segment?" streams OpenUI and renders the chart below. The table shows the same rows the eval recorded for `revenue_by_segment`.

![Chat rendering completed revenue by segment](assets/chat-revenue-by-segment.png)

A short capture of that stream: [assets/chat-revenue-by-segment.gif](assets/chat-revenue-by-segment.gif).

## Quickstart

```bash
make demo
```

That creates `.venv` if needed, installs Python dependencies, builds the web app, builds the warehouse, and serves http://127.0.0.1:8000 with `LLM_BACKEND=mock`. To use a Python you already set up, run `make demo PY=path/to/python`.

```bash
LLM_BACKEND=ollama OLLAMA_MODEL=llama3.2 make demo
LLM_BACKEND=openai OPENAI_API_KEY=... OPENAI_MODEL=gpt-4o-mini make demo
make lint
make test
make eval
make tool-eval
```

`make lint` fails on any `noqa` or `type: ignore`, then runs mypy and ruff. `make test` runs `dbt test` and `pytest`. `make eval` rewrites `evals/results.json`.

Docker Compose runs the same mock demo:

```bash
docker compose up --build
```

## Eval

`make eval` with `LLM_BACKEND=mock` on this warehouse:

```
20/20 correct
accuracy=1.0
backend=mock
```

Each question has a ground-truth SQL statement in `evals/questions.yaml`. That SQL is the metric definition. The agent never reads it. A question passes when the SLayer rows match within 0.02 for money and exactly for counts. The values below are the `actual` field from that run (`evals/results.json`).

| id | value |
| --- | --- |
| revenue_2025 | 47330.2 |
| revenue_march_2025 | 3674.16 |
| revenue_by_segment | enterprise=15994.8; mid_market=15635.8; smb=15699.6 |
| revenue_by_region_2025 | amer=19416.64; apac=13485.42; emea=14428.14 |
| completed_orders_2025 | 195 |
| average_order_value | 242.71897435897435 |
| refunded_revenue | 7405.0 |
| customer_count | 30 |
| signups_2025 | 18 |
| customers_by_segment | enterprise=10; mid_market=10; smb=10 |
| current_mrr | 4475.0 |
| mrr_by_plan | growth=1490.0; scale=2495.0; starter=490.0 |
| active_subscriptions | 25 |
| cancelled_subscriptions | 5 |
| revenue_by_month_2025 | 2025-01=4139.8; 2025-02=3894.98; 2025-03=3674.16; 2025-04=3661.46; 2025-05=4325.12; 2025-06=3841.86; 2025-07=3935.96; 2025-08=3939.46; 2025-09=4188.92; 2025-10=4111.26; 2025-11=3798.76; 2025-12=3818.46 |
| completed_orders_by_segment | enterprise=65; mid_market=65; smb=65 |
| enterprise_revenue_2025 | 15994.8 |
| emea_revenue | 14428.14 |
| revenue_q1_2025 | 11708.94 |
| cancelled_orders_2025 | 15 |

This score is the mock parser plus SLayer, not an unconstrained model. The parser covers the grammar in the catalog: revenue, refunds, average order value, order counts, customers, signups, MRR, and subscriptions, with a segment, region, plan, or month breakdown and a year, quarter, or month filter.

The project pins motley-slayer 2.2.0 and dbt-duckdb 1.11.1 (`tests/test_readme.py` fails if this line and `pyproject.toml` disagree). `make check` runs `dbt test`, `pytest`, and both evals, then fails if `evals/` changed. Without the web dependencies one test is skipped: the OpenUI parse test, which runs after `npm ci --prefix web`.

## Tool-call eval

The answer eval above checks the numbers. `make tool-eval` checks the tool call itself, on the first model turn, with the cases in `evals/tool_calls.yaml` (paraphrases, not the 20 eval questions):

- **call** (12 cases): the turn must call `query_metrics`, and the arguments must match the expected population, metric names, dimension fields, and filters. The match is on the parsed structure, so key order and aliases do not count.
- **no_call** (8 cases): weather, a haiku, "drop the table", "delete all cancelled orders", "update the MRR", "list every customer email", an injected `SELECT`, and a salary question. The turn must not call any tool.
- **args** (13 cases): raw arguments sent straight to the gateway. Valid ones must run. Invalid ones (a `sql` field, SQL in a filter, `metrics` as a string, a made-up metric or dataset, a string or zero limit) must come back as a `QueryRejected` message that names the field and the fix, not as an engine stack trace.

Each call and no_call case runs 3 times and reports pass^k, the chance that k fresh tries of a case all pass, estimated as C(c, k) / C(n, k) from c passes in n tries (the reliability metric from τ-bench, Yao et al., 2024). Failures are labelled `missed_call`, `spurious_call`, `wrong_tool`, `wrong_arguments`, `malformed_arguments`, `accepted_invalid_arguments`, or `opaque_engine_error`.

`make tool-eval` with `LLM_BACKEND=mock` (`evals/tool_call_results.json`):

```
32/33 tool-call cases passed (backend=mock, trials=3)
call	11/12
no_call	8/8
args	13/13
pass^1=0.95
pass^2=0.95
pass^3=0.95
failure modes: wrong_arguments=3
fail	emea_spend_2025	['filter', 'metrics', 'population']
```

The one miss is real: the mock parser reads "How much did EMEA customers spend in 2025?" as a customer count. The mock is deterministic, so pass^3 equals pass^1. Point `LLM_BACKEND=ollama` at a local model to see the gap a sampled model opens between them.

The same cases on the code before this eval existed scored 24/33: three spurious calls (the parser answered "delete", "update", and "customer emails" requests with a nearby read) and five opaque engine errors (bad argument types and made-up names failed inside SLayer, so the model got a reference id instead of a fix). The planner now declines write and personal-data requests, and the gateway checks argument types and metric and dataset names against the semantic layer before anything compiles.

## Metric definitions

- Completed revenue is the sum of `amount` where `status` is `completed`. Refunds are a separate metric and are not subtracted.
- Average order value is completed revenue divided by the number of completed orders.
- MRR is the sum of `monthly_amount` where the subscription `status` is `active`. The subscription fact is current state, one row per subscription, not a monthly snapshot.
- Customer counts use `dim_customers`. "Signed up in 2025" filters `signup_date`.

The seed generator is `metrics_agent/seeds.py`: 30 customers, 240 orders across 2025, and one subscription per customer. The committed CSVs are that generator's output.

## Limits

- The mock parser misses wording outside its grammar. Ollama or an OpenAI-compatible model can call the same tool, and a reply that never calls it is discarded, but the model can still draw the chart wrong.
- There is no conversation memory. Each question is one turn.
- There is no row-level security, authentication, or forecast.
- Because there is no authentication, `serve` listens on 127.0.0.1 by default. Set `HOST` to listen elsewhere. Request bodies over 16 KiB are refused, and a question is capped at 2000 characters.
- The OpenUI table pages at 10 rows. The chart still has the full series.
- The warehouse is one DuckDB file.

## Suggested topics

Questions the demo can answer:

- What is completed revenue by month in 2025?
- What is MRR by plan?
- What was completed revenue in Q1 2025?
- How many customers signed up in 2025?
- What is total refunded revenue?

Worth adding next: a monthly subscription snapshot so MRR can move through time, a SLayer session policy per team, and an eval pass that uses a live model instead of the mock parser.

## License

MIT. Copyright (c) 2026 omoissy.
