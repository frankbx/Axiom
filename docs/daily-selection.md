# Daily selection research slice

## Scope

The first screener finds A-share breakouts using only information available by a declared `as_of`.
It consumes typed, immutable snapshots and produces research candidates. It does not size positions,
place orders, or claim that a candidate is tradeable.

## Required snapshots

| Dataset | Tushare source | Purpose |
| --- | --- | --- |
| Raw daily bars | `daily` | Observed OHLC, volume, and amount |
| Adjustment factors | `adj_factor` | Company-action-consistent research prices |
| Daily basic | `daily_basic` | Free-float turnover and circulating market value |
| Instrument master | `stock_basic` for L/D/P | Listing and delisting eligibility |
| Trading calendar | `trade_cal` | Prior and next open sessions |
| Shenwan memberships | `index_member_all` for Y/N | Effective-dated level-one industry membership |
| Shenwan daily bars | `sw_daily` | Industry trend and relative strength |

Every run records all input snapshot IDs. Records captured after the run's `as_of` are rejected.
Rows after the confirmation session are not consumed.

## Price boundary

For research only:

```text
research_price = raw_observed_price * adjustment_factor
```

The normalized raw bar and adjustment factor remain separately persisted. Research prices and
research support levels are never order or ledger prices. A candidate additionally reports the
breakout upper converted into the confirmation session's raw-price scale for interpretation; this
still is not an order.

## Signal sequence

For confirmation session T:

1. T-1 must close above the highest adjusted close of the preceding consolidation window.
2. The T-1 amount must be a configured multiple of the median amount before the breakout.
3. T must close above the frozen consolidation upper.
4. T must not be overextended by more than the configured ATR distance.
5. Free-float turnover and circulating market value must satisfy configured liquidity floors.
6. The effective Shenwan level-one industry must outperform the market cross-sectional median.
7. The stock must outperform its industry over the relative-strength window.

Wilder ATR is calculated internally from adjusted OHLC. The `research_v1` configuration uses ATR14
with a 60-session warm-up. Missing a required session, adjustment factor, daily-basic row, or unique
effective industry results in an explicit rejection rather than a zero or fallback.

The signal is known only after T closes. The report obtains the earliest execution date from the
explicit calendar and it is always later than T.

## Market summary

The first version reports:

- fraction of stocks advancing on T;
- median one-session adjusted return;
- total-market amount relative to its preceding-window median;
- median relative-strength-window stock return;
- optimistic, neutral, or cautious state using configured thresholds.

This state is diagnostic. It does not yet change an account's R budget.

## Research configuration warning

`SelectionConfig.research_v1()` is a named collection of visible starting assumptions. It is not an
assertion that 20 sessions, 1.2–2.5 times amount, one ATR of extension, or the liquidity thresholds
are optimal. Before paper trading, parameters must be evaluated with rolling out-of-sample tests,
conservative costs, suspended and limit-bound sessions, and stable neighboring parameter regions.

## Deferred tradeability

The caller supplies `blocked_instruments` for known ST, suspended, or otherwise excluded stocks.
Authoritative historical ST, suspension, daily limit-price, and effective market-rule handling remain
M4 work. Until then, screener output is research-only and must not be treated as an executable list.
