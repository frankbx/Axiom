# Axiom repository guidance

This file contains durable instructions for every Codex task in this repository. Read it before
planning or editing, then read the documentation and tests closest to the code being changed.

## Product scope

- Axiom is a personal quantitative trading system for mainland China A-shares.
- The initial frequency is daily bars, with one long-only account.
- Delivery proceeds from deterministic backtesting to paper trading. Live trading is out of scope
  until it is explicitly authorized in a future milestone.
- Keep Axiom a Python modular monolith. Do not add services, web frameworks, databases, broker
  integrations, or production infrastructure unless a later accepted decision requires them.

## Non-negotiable domain rules

- A signal computed after the close of trading day T may be filled no earlier than trading day T+1.
- Prevent look-ahead bias: a calculation may use only information available at its declared `as_of`.
- Keep adjusted research series separate from real execution prices. Adjusted prices must never be
  written to orders, fills, cash movements, or the account ledger.
- Design the future ledger as an append-only, deterministic, replayable record. Account state must be
  reconstructable from its persisted inputs.
- Workflows that ingest data, run a session, submit simulated orders, or apply external events must be
  idempotent. Retrying the same operation must not duplicate effects.
- Model market rules explicitly and by effective date. Do not scatter unexplained constants through
  strategies or execution code.

See `docs/domain-invariants.md` before changing behavior related to time, prices, execution, or
accounting.

## Architecture boundaries

- Domain code must not import adapters, workflow orchestration, notebooks, or command-line code.
- Strategies will express investment intent; they must not mutate accounts or call brokers directly.
- Market data, execution, persistence, and reporting integrations belong behind explicit interfaces.
- Keep notebooks exploratory. Production behavior belongs in `src/axiom` and must be tested.
- Prefer the standard library until a dependency provides clear, documented value.

## Engineering workflow

- Read and comply with `docs/coding-standards.md` before editing Python code, tests, configuration,
  or documentation that defines code behavior. Its **MUST** rules are mandatory; any exception
  requires an accepted ADR and explicit approval in the task.
- Make the smallest coherent change that satisfies the current acceptance criteria.
- Do not implement speculative future milestones while completing the current task.
- Add or update tests for every behavioral change, including negative and boundary cases.
- Unit tests must be deterministic and must not access the network. Use explicit local fixtures.
- Preserve unrelated user changes. Review `git diff` before reporting completion.
- Record architecture changes in `docs/adr/`; update affected documentation in the same change.
- Never commit credentials, account identifiers, tokens, private keys, or downloaded market data.

## Required verification

From the repository root, run all commands before declaring a code change complete:

```powershell
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest
```

Also run a focused test first when one exists. If a required command cannot run, report the exact
failure and do not describe the task as verified.

## Code review rules

Prioritize findings involving future-data leakage, signal/execution date confusion, adjusted prices
entering execution or accounting, non-idempotent retries, irreproducible results, cash or position
conservation errors, and missing boundary tests. Formatting belongs to the automated checks above.
