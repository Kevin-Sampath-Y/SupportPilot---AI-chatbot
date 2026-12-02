# Optional convenience wrapper. Windows users: use `python scripts/run_all.py` instead.
PY ?= python
setup:
	$(PY) -m pip install -r requirements-dev.txt && $(PY) -m pip install -e .
seed:
	$(PY) scripts/seed_db.py
ingest:
	$(PY) scripts/ingest_kb.py
api:
	uvicorn supportpilot.api.main:app --port 8000
customer:
	streamlit run src/supportpilot/ui/customer_app.py --server.port 8501
agent:
	streamlit run src/supportpilot/ui/agent_app.py --server.port 8502
demo:
	$(PY) scripts/run_demo.py
test:
	pytest -q
eval:
	$(PY) scripts/run_eval.py --mode offline
lint:
	ruff check .
all:
	$(PY) scripts/run_all.py
