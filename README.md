# Axiom

Axiom is a personal, daily-frequency quantitative trading system for mainland China A-shares. It is
being developed as a Python modular monolith, beginning with deterministic backtesting and advancing
to paper trading only after the accounting and execution model are demonstrably correct.

The repository currently contains the engineering baseline, an immutable Tushare data foundation,
and a pure daily selection research slice. Matching, ledger, databases, web applications, and broker
integrations are not implemented.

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

## Data MVP

The first data foundation uses Tushare as a single source for explicitly requested, unadjusted A-share
daily bars, instrument metadata, and trading calendars. Install the project normally with
`uv sync --group dev`; the Tushare Python SDK is used at the provider boundary and its DataFrame never
crosses into the application layer. The local token is read from `src/token` by default, or from
`AXIOM_TUSHARE_TOKEN_FILE` when that environment variable is set. The token file is ignored by Git and
must contain one line only.

```powershell
axiom data fetch `
  --start 2024-01-01 `
  --end 2024-12-31 `
  --symbols 000001.SZ,600000.SH

axiom data validate --snapshot <snapshot-id>
axiom data query --snapshot <snapshot-id> --symbol 000001.SZ

axiom data fetch-instruments
axiom data fetch-calendar --exchange SSE --start 2024-01-01 --end 2024-12-31

axiom data fetch-adjustment-factors `
  --start 2024-01-01 --end 2024-12-31 --symbols 000001.SZ,600000.SH
axiom data fetch-daily-basic `
  --start 2024-01-01 --end 2024-12-31 --symbols 000001.SZ,600000.SH
axiom data fetch-sw-memberships
axiom data fetch-sw-daily `
  --start 2024-01-01 --end 2024-12-31 --industries 801780.SI
```

Raw responses, normalized Parquet files, and snapshot manifests are written below `data/`, which is
ignored by Git. The snapshot ID must be supplied when querying data for a reproducible backtest.

## Daily selection research

`axiom.selection.screen_daily_candidates` consumes explicit raw-bar, adjustment-factor,
daily-basic, instrument, calendar, Shenwan-membership, and Shenwan-daily snapshots. It calculates
ATR14, consolidation, breakout-volume confirmation, market breadth, and relative strength inside
Axiom; it does not depend on `stk_factor_pro` and never creates an order. The visible
`SelectionConfig.research_v1()` values are research starting assumptions rather than validated
trading parameters. See `docs/daily-selection.md` for the complete contract and limitations.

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
