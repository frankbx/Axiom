# Axiom

Axiom is a personal, daily-frequency quantitative trading system for mainland China A-shares. It is
being developed as a Python modular monolith, beginning with deterministic backtesting and advancing
to paper trading only after the accounting and execution model are demonstrably correct.

M0 establishes the engineering baseline only. No strategy, market-data, matching, ledger, database,
web, or broker functionality is implemented yet.

## Requirements

- Windows PowerShell
- Git
- Python 3.13
- [uv](https://docs.astral.sh/uv/)

The Python version is fixed in `.python-version` and constrained by `pyproject.toml`.

## Setup on Windows PowerShell

From the repository root:

```powershell
# Install uv once if it is not already available.
py -m pip install --user uv

# Confirm the installation even if the user Scripts directory is not on PATH.
py -m uv --version
py -m uv sync --group dev
```

The sync command creates `.venv`, installs Axiom in editable form, and installs the development
toolchain from the lock file.

## Verify the project

```powershell
py -m uv run python -c "import axiom; print(axiom.__version__)"
py -m uv run ruff format --check .
py -m uv run ruff check .
py -m uv run pyright
py -m uv run pytest
```

All five commands must succeed before a code change is considered complete.

## Repository map

```text
src/axiom/             Importable application package
tests/                 Deterministic tests; network access is blocked
docs/architecture.md   System boundaries and dependency direction
docs/domain-invariants.md
                       Trading and accounting rules that implementations must preserve
docs/glossary.md        Canonical project terminology
docs/adr/               Accepted architecture decisions
ROADMAP.md              Ordered delivery milestones and exit criteria
AGENTS.md               Persistent instructions for Codex and contributors
```

## Working agreement

Implement one independently verifiable behavior at a time. Every behavioral change requires tests,
all required checks must be green, and architecture decisions must be recorded rather than left only
in a chat transcript.
