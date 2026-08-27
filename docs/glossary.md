# Glossary

Use these terms consistently in code, tests, configuration, and documentation.

| Term | Meaning in Axiom |
| --- | --- |
| A-share | A mainland China equity instrument supported by the system's configured market rules |
| `as_of` | The latest instant whose already-available information a calculation may know |
| Trading day T | A session selected by the explicit market calendar, not simply a weekday |
| Signal date | The trading day whose available information produced an investment intent |
| Execution date | The trading day on which an order may be matched; it is never earlier than allowed by the signal time |
| Daily bar | One session's open, high, low, close, volume, and related observed values |
| Raw price | An observed market price before analytical adjustment |
| Adjusted series | A derived historical series used for comparability in research and features |
| Instrument | A uniquely identified tradable security plus its effective-dated metadata |
| Strategy intent | A score, ranking, or target exposure produced without directly mutating an account |
| Selection candidate | A research-screening result that has passed configured filters; it is not an order or a claim of tradeability |
| Confirmation session | The trading session whose close verifies that a prior close-derived signal remains valid |
| Target position | Desired portfolio exposure before order sizing and execution constraints |
| Order | An instruction submitted to a simulated or authorized external broker |
| Fill | A confirmed execution of some order quantity at an observed or simulated execution price |
| Position | Account ownership state, including total and currently sellable quantities |
| Ledger | The append-only accounting record from which account state can be reconstructed |
| Replay | Rebuilding deterministic state by applying ordered persisted inputs again |
| Idempotency | The property that retrying the same uniquely identified operation adds no duplicate effect |
| Run manifest | Immutable identities of code, configuration, data, rules, and assumptions used for one run |
| Golden test | A small, hand-calculated scenario whose complete expected outcome is fixed and reviewed |
