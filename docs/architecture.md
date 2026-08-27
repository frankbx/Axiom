# Architecture

## Context

Axiom targets one personal mainland China A-share account at daily frequency. The system values
correct time semantics, reproducibility, and explainable accounting over throughput or distributed
scale. Backtesting and paper trading must share domain rules and execution assumptions without
sharing infrastructure concerns accidentally.

## Architectural style

Axiom is a Python modular monolith using a `src` layout. Modules will communicate through explicit
types and interfaces inside one process. This preserves fast local development and refactoring while
allowing external integrations to remain replaceable.

The dependency direction is inward:

```text
workflows / CLI
       |
       v
application services
       |
       v
domain model  <--- interfaces
       ^
       |
adapters: data, execution, persistence, reporting
```

Domain modules know nothing about files, networks, databases, user interfaces, schedulers, or broker
SDKs. Adapters implement interfaces owned by the inner layers. Workflow code assembles the parts and
controls transaction or retry boundaries.

## Intended module boundaries

The directories below describe future ownership; M0 intentionally implements none of their business
behavior.

| Area | Responsibility |
| --- | --- |
| `domain` | Values, entities, events, invariants, and pure state transitions |
| `market` | Trading calendars and effective-dated A-share rules |
| `data` | Provider interfaces, normalization, validation, and point-in-time access |
| `features` | Reproducible calculations from data available at an `as_of` |
| `universe` | Eligibility and investable-universe selection |
| `strategies` | Scores or target intent, never broker calls |
| `portfolio` | Target construction and allocation constraints |
| `risk` | Independent pre-trade and portfolio controls |
| `execution` | Orders, execution policies, and broker-neutral coordination |
| `backtest` | Trading-session clock and historical simulation |
| `brokers` | Simulated and, only when authorized, external broker adapters |
| `ledger` | Append-only accounting events and deterministic reconstruction |
| `reporting` | Performance, attribution, diagnostics, and run artifacts |
| `workflows` | End-to-end orchestration and idempotency boundaries |

## Time and price boundaries

Every time-sensitive data access must have an explicit knowledge time, represented conceptually as
`as_of`. A signal calculated after trading day T closes can influence orders for T+1 or later, never a
fill on T. Research may use adjusted series to form comparable historical features; execution and
accounting must use observed, unadjusted prices.

## Reproducibility

A run must eventually be identified by immutable inputs: code revision, configuration, data
identity, calendar and rules version, strategy parameters, and execution assumptions. Given the same
inputs, replay must produce the same ordered events and outputs.

## M0 exclusions

M0 contains no trading entities, strategies, market-data schemas, matching engine, ledger,
persistence, scheduler, web application, database, or broker integration. Those enter only through
their roadmap milestones and accepted architecture decisions.

## Data foundation MVP

The initial data implementation is deliberately smaller than the intended multi-source platform. It
uses one Tushare Python SDK adapter for unadjusted daily bars, instrument metadata, and trading
calendars. Provider-neutral records, validation, raw response retention, Parquet normalized storage,
and snapshot manifests are shared by all three datasets. A query must name a snapshot;
there is no implicit latest-data query in the backtest path.

AkShare, public web adapters, multi-source routing and reconciliation, row-level publication times,
and real-time data remain future extensions behind the same provider and query ports.

## Daily selection research slice

M2.1 extends the same immutable snapshot mechanism to Tushare adjustment factors, daily-basic
observations, effective-dated Shenwan memberships, and Shenwan industry bars. The `selection` module
is an inner, provider-neutral calculation boundary: it accepts typed observations and explicit input
snapshot identities and returns research candidates plus diagnostics. It imports no Tushare or
storage adapter and performs no portfolio, order, fill, or account behavior.

Raw prices and adjustment factors remain separately persisted. The selection module may construct
adjusted research values, but its output is investment research intent rather than an execution
price. See `docs/adr/0003-daily-selection-research-slice.md` and `docs/daily-selection.md`.
