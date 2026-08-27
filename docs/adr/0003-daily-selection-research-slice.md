# ADR 0003: Add a pure daily selection research slice before execution milestones

- Status: Accepted
- Date: 2026-08-26

## Context

The roadmap places the full strategy pipeline after the backtest loop and effective-dated market
rules. Product discovery now requires an earlier, independently testable answer to a narrower
question: which stocks exhibit a confirmed close-derived breakout in a relatively strong Shenwan
industry? This work must not invent order, fill, account, or broker behavior that belongs to later
milestones.

## Decision

Add an M2.1 research slice with two boundaries:

1. Extend the immutable Tushare data foundation with adjustment factors, daily liquidity and
   capitalization observations, effective-dated Shenwan memberships, and Shenwan industry daily
   bars. Raw A-share daily bars remain the observed-price source of truth.
2. Add a provider-neutral, pure daily screener that consumes explicit snapshot identities and typed
   records. It calculates adjusted research prices, Wilder ATR, consolidation, breakout volume,
   close confirmation, market breadth, and relative strength inside Axiom.

The screener emits research candidates and rejection diagnostics only. It creates no target
positions or orders and cannot mutate an account. A breakout on T-1 confirmed after the close of T
records the next explicit open session as the earliest possible execution session.

Tushare `stk_factor_pro` is not a strategy dependency. Its values may later be used for diagnostics,
but core features are calculated from `daily`, `adj_factor`, `daily_basic`, `index_member_all`, and
`sw_daily` observations.

## Consequences

### Positive

- Feature formulas and parameters are versioned in Axiom rather than hidden behind a vendor field.
- Adjustment factors remain separate from raw observed prices.
- Shenwan membership uses `in_date` and exclusive `out_date`, avoiding current-membership backfill.
- Candidate generation is deterministic, explainable, and testable without network access.
- Execution semantics remain deferred to the accepted roadmap.

### Trade-offs

- `SelectionConfig.research_v1()` contains transparent starting values, not validated production
  parameters. They require out-of-sample research before paper trading.
- Risk-warning, suspension, and limit-price ingestion are not part of this slice. Callers must supply
  an explicit blocked-instrument set; M4 remains responsible for authoritative tradeability.
- The first market state uses the stock cross-section instead of a dedicated broad-index data set.
- The public API is Python-first. End-to-end screening CLI workflow and persisted reports remain M7
  and M6 work respectively.

## Alternatives considered

- **Use `stk_factor_pro` values directly:** rejected because its ATR defaults to a different window,
  vendor calculations have no Axiom formula version, and adjusted values must not become execution
  prices.
- **Wait until M5:** rejected for the explicitly requested research feedback loop, provided the slice
  remains free of portfolio and execution behavior.
- **Implement execution alongside selection:** rejected because M3 and M4 invariants have not yet
  been delivered.
