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

## M2 — Data foundation (MVP complete)

Delivered the Tushare-only vertical slice: provider-neutral daily-bar, instrument-master, and
trading-calendar records; immutable raw ingestion; normalized Parquet storage; snapshot manifests;
validation; and explicit-snapshot queries. Add AkShare, public web adapters, multi-source
reconciliation, and broader datasets only after this slice is verified.

## M2.1 — Daily selection research slice (complete)

Extend immutable snapshots to adjustment factors, daily liquidity/capitalization data, and
effective-dated Shenwan industry data. Produce deterministic, close-confirmed breakout research
candidates without portfolio, execution, or account behavior. Keep all material screening parameters
explicit and record every input snapshot identity.

Exit criterion: adjusted research prices remain separate from raw prices; a T-1 breakout requires a
T close confirmation; the earliest execution session is later than T; missing and future-captured
inputs reject safely; offline tests cover provider normalization, snapshot replay, corporate-action
continuity, and false-breakout rejection.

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
