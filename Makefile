.PHONY: setup start test

setup:
	uv sync --extra dev --extra openai

start:
	uv run uvicorn server:app --reload --port 5050

test:
	uv run pytest tests/ -v
