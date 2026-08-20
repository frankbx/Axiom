# Domain invariants

These rules are authoritative constraints for future implementations. Tests should state which
invariant they protect, especially for time, execution, and accounting behavior.

## Time and knowledge

1. **No future knowledge.** A calculation may consume only values available by its declared `as_of`.
   Publication time matters when it differs from the date represented by the data.
2. **No same-close execution.** A signal computed after trading day T closes may be filled no earlier
   than T+1.
3. **Explicit calendars.** Trading-day progression uses a market calendar, not weekday arithmetic.
4. **Effective-dated rules.** Market behavior is selected using the rule effective on the simulated
   date, not today's rule applied to all history.

## Prices and data

5. **Adjusted data is analytical.** Adjusted series may feed research and features but never orders,
   fills, cash movements, or ledger valuation entries that claim to be observed market prices.
6. **Raw inputs are immutable.** Corrections produce a new identifiable input version rather than an
   untraceable overwrite.
7. **Missing is not zero.** Missing, suspended, stale, and genuinely zero values remain distinct.

## Orders, positions, and accounting

8. **Events explain state.** Cash, positions, and account state must be reconstructable by replaying
   the ordered ledger inputs from a defined opening state.
9. **Conservation holds.** Every fill has balanced cash, quantity, fee, and position effects; no
   workflow may mutate only one side of the account.
10. **Availability is explicit.** Total quantity and currently sellable quantity are different state
    when market rules require it; sellable quantity cannot exceed total quantity.
11. **Rejections are not fills.** Submitted, accepted, rejected, partially filled, filled, and
    cancelled states must not be conflated.

## Operations and reproducibility

12. **Retries are idempotent.** Reapplying the same uniquely identified input cannot duplicate an
    ingestion, order, fill, ledger entry, or report.
13. **Replay is deterministic.** Equal code, configuration, input identity, and seed produce equal
    ordered events and results.
14. **External truth is reconciled.** When paper or future live adapters exist, unexplained divergence
    from the external account blocks new activity until resolved.
