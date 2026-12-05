.PHONY: install test run api dashboard benchmark
install:
	python -m pip install -e '.[test]'
test:
	pytest -q
run:
	python -m voiceguard.cli --input data/sample_calls.jsonl --output report.json
api:
	uvicorn voiceguard.api:app --host 0.0.0.0 --port 8000
dashboard:
	streamlit run dashboard.py
benchmark:
	python benchmarks/generate_workload.py --calls 100000 --output data/benchmark_calls.jsonl
	python -m voiceguard.cli --input data/benchmark_calls.jsonl --output benchmarks/benchmark_report.json
