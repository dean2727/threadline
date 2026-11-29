.PHONY: test lint gen ui dev check

test:
	uv run pytest

lint:
	uv run ruff check src tests && uv run ruff format --check src tests && uv run lint-imports && uv run pyright && uv run python -m threadline.versioned

gen:
	uv run python scripts/export_schema.py schema
	mkdir -p ui/src/api && cd ui && pnpm dlx --package openapi-typescript@7 --package typescript@5 openapi-typescript ../schema/openapi.json -o src/api/schema.gen.ts

ui: gen
	cd ui && pnpm run build

dev:
	cd ui && pnpm run dev

check: lint test
