PY ?= python3
ifneq ($(wildcard .venv/bin/python),)
PY := .venv/bin/python
endif

export PYTHONPATH := $(CURDIR)
export DO_NOT_TRACK := 1
export SLAYER_USAGE_REPORTING := off

.PHONY: demo warehouse test eval tool-eval check ask serve lint typecheck no-suppressions fmt

warehouse:
	$(PY) -m metrics_agent build

eval: warehouse
	LLM_BACKEND=mock $(PY) -m metrics_agent eval

tool-eval: warehouse
	LLM_BACKEND=$${LLM_BACKEND:-mock} $(PY) -m metrics_agent tool-eval

test: warehouse
	$(PY) -m metrics_agent test-dbt
	$(PY) -m pytest -q

## Fix the cause instead of silencing the tool: no noqa or type: ignore anywhere.
no-suppressions:
	@if grep -rnE '#[[:space:]]*(noqa|type:[[:space:]]*ignore)' --include='*.py' metrics_agent tests; then \
		echo "Remove the suppression above and fix what it hid."; exit 1; fi

typecheck:
	$(PY) -m mypy

lint: no-suppressions typecheck
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

fmt:
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .

## Ask one question from the command line: make ask Q="What is current MRR?"
ask: warehouse
	LLM_BACKEND=$${LLM_BACKEND:-mock} $(PY) -m metrics_agent ask "$(Q)"

## Proof a change works: rerun both evals and fail if their committed results change.
check: test eval tool-eval
	git diff --exit-code -- evals/

serve:
	LLM_BACKEND=$${LLM_BACKEND:-ollama} $(PY) -m metrics_agent serve

# demo makes .venv on a fresh clone, unless you pass PY=... to use another Python.
DEMO_PY := $(if $(filter command line environment,$(origin PY)),$(PY),.venv/bin/python)

demo:
	@if [ "$(DEMO_PY)" = .venv/bin/python ] && [ ! -x .venv/bin/python ]; then python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"; fi
	cd web && npm ci && npm run build
	LLM_BACKEND=$${LLM_BACKEND:-mock} $(DEMO_PY) -m metrics_agent build
	LLM_BACKEND=$${LLM_BACKEND:-mock} $(DEMO_PY) -m metrics_agent serve
