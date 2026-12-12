PY ?= python3
ifneq ($(wildcard .venv/bin/python),)
PY := .venv/bin/python
endif

export PYTHONPATH := $(CURDIR)
export DO_NOT_TRACK := 1
export SLAYER_USAGE_REPORTING := off

.PHONY: demo warehouse test eval tool-eval serve

warehouse:
	$(PY) -m metrics_agent build

eval: warehouse
	LLM_BACKEND=mock $(PY) -m metrics_agent eval

tool-eval: warehouse
	LLM_BACKEND=$${LLM_BACKEND:-mock} $(PY) -m metrics_agent tool-eval

test: warehouse
	$(PY) -m metrics_agent test-dbt
	$(PY) -m pytest -q

serve:
	LLM_BACKEND=$${LLM_BACKEND:-ollama} $(PY) -m metrics_agent serve

demo:
	@if [ ! -x .venv/bin/python ]; then python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"; fi
	cd web && npm ci && npm run build
	LLM_BACKEND=$${LLM_BACKEND:-mock} .venv/bin/python -m metrics_agent build
	LLM_BACKEND=$${LLM_BACKEND:-mock} .venv/bin/python -m metrics_agent serve
