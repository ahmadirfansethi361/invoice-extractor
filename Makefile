.PHONY: install test lint data eval eval-llm run docker

install:
	pip install -e ".[dev]"

test:
	pytest -q

lint:
	ruff check . && ruff format --check .

data:
	python evals/generate.py --n 140 --seed 7 --out evals/data

eval: data
	python evals/run_eval.py --provider baseline

eval-llm: data
	python evals/run_eval.py --provider llm

run:
	uvicorn invoice_extractor.api:app --reload --app-dir src

docker:
	docker build -t invoice-extractor . && docker run --rm -p 8000:8000 --env-file .env invoice-extractor
