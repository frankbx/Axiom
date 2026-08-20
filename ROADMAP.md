# Axiom roadmap

Milestones are delivered in order. A later milestone may be refined as the system teaches us more,
but it must not silently weaken an earlier invariant.

## M0 — Engineering baseline (complete)

- Establish a Git repository and Python `src` layout.
- Pin Python and configure uv, Ruff, Pyright, and pytest.
- Document scope, architecture, terminology, invariants, and the initial decision record.
- Prove that the package imports and all quality gates run locally.

Exit criterion: package import, formatting, linting, type checking, and tests all pass from a clean
uv environment.

## M1 — Domain kernel

Define typed value objects and state transitions for money, instruments, orders, fills, positions,
accounts, and trading dates. Use small hand-calculated fixtures and property-focused tests. Do not
add persistence or external data providers.

## M2 — Data foundation

Define provider-neutral schemas, immutable raw ingestion, normalized daily-bar storage, trading
calendar handling, data validation, and point-in-time queries. Start with local fixtures before
connecting a remote provider.

## M3 — Minimal backtest loop

Build a deterministic trading-session clock, simulated broker, append-only account ledger, and
mark-to-market calculation. Validate the complete result against hand-calculated golden scenarios.

## M4 — A-share market rules

Add effective-dated tradeability, sellable-quantity handling, suspensions, price constraints,
quantity rules, and fees. Each rule needs accepted and rejected examples.

## M5 — Strategy pipeline

Separate universe selection, features, scoring, target weights, portfolio constraints, risk checks,
and order planning. Demonstrate the pipeline with a deliberately simple daily strategy.

## M6 — Reporting and reproducibility

Persist a run manifest containing code, configuration, data identity, and execution assumptions.
Produce equity, drawdown, turnover, exposure, benchmark, order, fill, and position outputs.

## M7 — Command-line workflows

Provide composable commands for data validation, backtesting, and report generation with useful exit
codes and structured logs. Re-running a completed workflow must be safe.

## M8 — Paper trading

Run the daily pipeline against a simulated broker with durable state, idempotent retries, recovery,
reconciliation, and alerts. Live-account connectivity remains a separate, explicitly authorized
future decision.

## M9 — Stabilization

Exercise failure recovery, corrupted inputs, interrupted workflows, deterministic replay,
performance limits, security boundaries, and the full operational readiness checklist.
