# Repository Guidelines

## Project Structure & Module Organization
This repository hosts interview exercises, with active work in `exercises/01-fastapi-sample/`.
- API source: `exercises/01-fastapi-sample/sql_app/` (`main.py`, `crud.py`, `models.py`, `schemas.py`, `database.py`)
- Unit tests: `exercises/01-fastapi-sample/sql_app/tests/`
- Integration tests: `exercises/01-fastapi-sample/.integration/`
- CI workflow: `.github/workflows/fastapi-sample.yaml`
- Submission/ops scripts: `exercises/01-fastapi-sample/submit.sh`, `manage/receive.sh`

## Build, Test, and Development Commands
Run commands from `exercises/01-fastapi-sample/`.
- `uv sync --locked`: install pinned dependencies
- `make dev`: run FastAPI with reload for local development
- `make run`: run API on `0.0.0.0:8000` (no reload)
- `make test-unit`: run unit tests (`sql_app/tests`)
- `make test-integration`: run integration tests (`.integration`)
- `make test`: run all tests
- `make lint`: run format/lint/type checks (`ruff`, `mypy`)
- `make docker-build && make docker-run`: build container and run full test suite in Docker

## Coding Style & Naming Conventions
Target Python `3.13` (`>=3.13,<3.15`), 4-space indentation, and type hints on public functions.
- Formatting: `uv run ruff format .`
- Linting: `uv run ruff check .`
- Type checks: `uv run mypy . --config-file ./pyproject.toml`
- Naming: modules/functions/variables in `snake_case`, classes in `PascalCase`, tests as `test_*.py`.
Keep API behavior explicit (status codes, validation, auth checks) and avoid hidden side effects.

## Testing Guidelines
Use `pytest` for both unit and integration coverage.
- Add/adjust tests with every behavior change.
- Prefer clear, scenario-based test names (for example, `test_delete_user_not_found`).
- Keep auth edge cases, filtering/sorting behavior, and error responses covered.
Before submitting, run `make test` locally or `make docker-run` for parity with submission flow.

## Commit & Pull Request Guidelines
Follow the existing commit style: concise, imperative subject with optional Conventional Commit prefix.
Examples: `feat(sql-app): add token auth`, `fix: submit.sh rsync issue on macOS`, `docs: update Q4 docs`.
- Keep commits focused and logically grouped.
- Open PRs against `main`; describe what changed, why, and how it was tested.
- Link related issues/tasks when available.
- For API behavior changes, include request/response examples or test evidence.
- For interview submission, ensure all work is on `submit`, branch is fast-forwardable from `main`, and run `bash submit.sh`.
