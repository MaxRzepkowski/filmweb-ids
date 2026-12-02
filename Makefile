.PHONY: check fix

# The single local and CI gate: lint, formatting, types, tests.
check:
	uv run --frozen ruff check .
	uv run --frozen ruff format --check .
	uv run --frozen mypy
	uv run --frozen pytest -q

fix:
	uv run --frozen ruff format .
	uv run --frozen ruff check --fix .
