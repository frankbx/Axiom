# Coding standards

This document defines Axiom's coding standard. It applies to production code, tests, scripts,
configuration, and generated interfaces committed to the repository.

The terms **MUST**, **MUST NOT**, **SHOULD**, and **MAY** are normative. A **MUST** rule can be
overridden only by an accepted architecture decision record (ADR) and explicit approval for the task.

## How standards are enforced

Every rule needs an enforcement path. Mechanical rules belong in `pyproject.toml`; domain rules
belong in executable tests; architectural and design rules belong in focused review checks.

| Source | Responsibility | Enforcement |
| --- | --- | --- |
| `pyproject.toml` | Formatting, linting, type checking, and test configuration | Automated |
| `AGENTS.md` | Durable repository constraints and required commands | Every Codex task |
| This document | Detailed implementation and review rules | Development and review |
| `docs/domain-invariants.md` | Time, price, execution, and accounting invariants | Tests and review |
| `tests/architecture/` | Allowed module dependency direction | Automated when introduced |
| `docs/adr/` | Approved architecture decisions and exceptions | Explicit review |

## Python source and style

- The project **MUST** use the Python version fixed by `.python-version` and `pyproject.toml`.
- Importable code **MUST** live below `src/axiom`; tests **MUST** live below `tests`.
- Source **MUST** pass Ruff formatting and linting with the repository configuration.
- Modules, functions, methods, and variables **MUST** use `snake_case`.
- Classes, protocols, enums, and exceptions **MUST** use `PascalCase`.
- Constants **MUST** use `UPPER_SNAKE_CASE`.
- Wildcard imports **MUST NOT** be used.
- Application and domain modules **MUST NOT** use `print`; output belongs at a CLI or reporting
  boundary. Temporary debugging output **MUST** be removed before completion.
- Filesystem paths **SHOULD** use `pathlib.Path` rather than manual string concatenation.
- Functions and modules **SHOULD** have one clear responsibility. Extracting a unit should improve
  its contract or testability, not merely reduce its line count.
- Comments **SHOULD** explain intent, constraints, or surprising behavior rather than restating code.

The Ruff rules in `pyproject.toml` are the automated baseline. Rule families for unused arguments,
timezone safety, `pathlib`, and accidental `print` calls should be enabled incrementally when the
repository can adopt them without blanket suppressions.

## Types and domain values

- Pyright **MUST** remain in strict mode.
- Public functions, methods, classes, and attributes **MUST** have complete types.
- Unbounded `Any` **MUST NOT** cross an adapter boundary. External untyped values **MUST** be parsed,
  validated, and narrowed before entering application or domain code.
- Core domain concepts **MUST NOT** be represented by untyped dictionaries.
- `None` **MUST NOT** ambiguously mean missing, invalid, rejected, and unavailable. Use a dedicated
  value, enum, or result type when those states affect behavior.
- Boolean parameters **SHOULD NOT** be used when callers cannot understand their meaning at the call
  site; prefer an enum or separate operation.
- Immutable domain value objects **SHOULD** use frozen, slotted dataclasses unless identity or
  controlled mutation is part of their documented behavior.
- Collection return types **SHOULD** expose the narrowest useful interface and must not leak mutable
  internal state.

Example:

```python
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: str
```

## Numbers, money, and units

- Money, fees, and prices requiring exact arithmetic **MUST** use `Decimal` or a documented integer
  minor-unit representation. They **MUST NOT** accumulate in binary floating point.
- A `Decimal` **MUST** be constructed from a string, integer, or another exact value, never a float.
- Rounding **MUST** occur only at an explicit market, order, or fee boundary and **MUST** name its
  rounding policy.
- Share and lot quantities **MUST** use integers.
- Units and currencies **MUST** be represented by domain types or made explicit in schema and field
  names. Different units or currencies **MUST NOT** be combined implicitly.
- Numeric constants that encode a market rule **MUST** be effective-dated configuration or a named
  rule, not an unexplained literal in strategy or execution code.

```python
from decimal import Decimal

price = Decimal("10.25")  # Exact and allowed.
```

## Dates, time, and market knowledge

- A trading session date **MUST** use `datetime.date`.
- An intraday event timestamp **MUST** be timezone-aware. Naive `datetime` values **MUST NOT** enter
  domain or persisted state.
- Persisted instants **SHOULD** use UTC; conversion to a market timezone belongs at an explicit
  boundary.
- Domain and application logic **MUST NOT** call `date.today()` or `datetime.now()` directly. Current
  time **MUST** be supplied through an injected clock.
- Historical calculations and data access **MUST** declare an `as_of` when knowledge time can change
  the result.
- Trading-session progression **MUST** use a market calendar, not weekday arithmetic.
- Signal time and eligible execution time **MUST** be separate values. A close-derived T signal may
  not fill on T.
- Market rules **MUST** be selected by their effective date rather than applying today's rules to all
  history.

## Determinism and state

- Equal code, configuration, input identity, and random seed **MUST** produce equal ordered results.
- Code **MUST NOT** rely on implicit ordering from sets, mappings, filesystems, providers, or
  databases when ordering affects results. It **MUST** sort explicitly.
- Random behavior **MUST** receive an injected generator or seed, and the seed **MUST** be recorded in
  the run manifest.
- Domain logic **MUST NOT** read environment variables, the current directory, the network, the
  system clock, or global mutable state.
- Input collections and tabular data **SHOULD NOT** be mutated in place unless ownership and mutation
  are explicit in the API.
- Missing, suspended, stale, rejected, and numeric zero values **MUST** remain distinct.
- A failure **MUST NOT** silently fall back to newer data, a zero value, or an alternate execution
  assumption.
- Retried operations **MUST** be idempotent at ingestion, workflow, simulated-order, fill, ledger, and
  report boundaries.

## Architecture and dependencies

The allowed dependency direction is inward:

```text
CLI / workflows
       |
       v
application services
       |
       v
domain model  <--- ports / interfaces
       ^
       |
adapters: data, execution, persistence, reporting
```

- Domain code **MUST** depend only on the standard library and other domain modules.
- Domain code **MUST NOT** import adapters, workflows, notebooks, CLI code, broker SDKs, or storage
  implementations.
- Strategies **MUST** express scores, rankings, targets, or other investment intent. They **MUST NOT**
  mutate accounts or invoke a broker.
- Interfaces needed by inner layers **MUST** be owned by those inner layers. Adapters implement them.
- Third-party SDK types **MUST NOT** cross adapter boundaries.
- Workflows own composition, retries, transaction boundaries, and idempotency coordination.
- Notebooks **MAY** explore ideas but **MUST NOT** be imported by production code. Reusable behavior
  belongs under `src/axiom` with tests.
- A new deployable service, database, framework, or broker dependency requires an accepted ADR and a
  demonstrated requirement.

Architecture tests should eventually enforce at least that `domain` does not import outward layers.
Prefer a small standard-library AST test before adding an architecture-only dependency.

## Errors and expected rejections

Code must distinguish normal domain outcomes from programming or infrastructure failures:

- Expected domain rejection, such as insufficient funds or an untradeable instrument, **SHOULD** be a
  typed result rather than an exception used for ordinary control flow.
- Invalid configuration or malformed boundary input **MAY** raise a focused validation exception.
- Infrastructure failures **MUST** retain their cause and be handled at an adapter or workflow
  boundary.
- Bare `except:` **MUST NOT** be used.
- Broad `Exception` **MUST NOT** be caught except at a process boundary that records failure and
  exits or rejects the operation safely.
- Wrapped exceptions **MUST** use `raise ... from error` to retain causality.
- Exceptions **MUST NOT** be swallowed while the workflow continues to emit trading or accounting
  results.
- Error messages **SHOULD** identify the failed operation and object, but **MUST NOT** reveal secrets,
  tokens, private keys, or private account details.
- An error **SHOULD** be logged once at the boundary that owns its disposition, avoiding duplicate
  stack traces from every layer.

## Testing

- Tests **MUST** be deterministic, independent of execution order, and free of network access.
- Unit tests **MUST NOT** depend on a real clock, external account, downloaded dataset, or remote
  service.
- Test names **MUST** describe an observable behavior or protected invariant.
- Every behavior change **MUST** cover the successful path and relevant boundary, rejection, missing
  data, time, and retry cases.
- Every bug fix **MUST** include a regression test that fails without the fix.
- Domain tests **SHOULD** use real value objects. Use fakes at ports rather than mocking internal
  implementation details.
- Ledger, fees, matching, position availability, and mark-to-market behavior **MUST** have small,
  hand-calculated golden scenarios.
- Assertions **MUST** verify externally meaningful results, not private call order unless call order
  is the contract.
- Coverage is a diagnostic signal. Critical invariant branches **MUST** have explicit tests; a global
  percentage **MUST NOT** substitute for meaningful cases.

Tests should grow toward this structure as the corresponding milestones arrive:

```text
tests/
|-- unit/
|-- integration/
|-- golden/
|-- architecture/
`-- fixtures/
```

## Tabular and market data

These rules become active when M2 introduces tabular data:

- Column names **MUST** use `snake_case` and have a documented schema.
- Instrument identifiers **MUST** use one canonical representation selected by an ADR.
- Dates, timestamps, prices, quantities, currencies, and units **MUST** have explicit types.
- Rows **MUST** be sorted explicitly before any order-dependent calculation.
- Daily-bar data **MUST** validate uniqueness for its canonical instrument and trading-date key.
- Raw observed prices and adjustment factors **MUST** be stored separately.
- Transformations **SHOULD** return new values instead of mutating caller-owned frames.
- DataFrame types **MUST NOT** spread into the core domain model. Convert at the data or feature
  boundary.

## Logging, configuration, and secrets

- Library code **MUST** use the project logging boundary rather than configuring global logging.
- Logs **SHOULD** be structured around stable fields such as run, session, instrument, order, and
  operation identifiers.
- Credentials, tokens, private keys, private account identifiers, and raw private responses **MUST
  NOT** be committed or logged.
- Secrets **MUST** enter through an approved runtime boundary, never a checked-in configuration file.
- Configuration affecting results **MUST** be validated, serializable, and captured in the run
  manifest.
- A default **MUST NOT** conceal a material trading, price, time, or fee assumption.

## Documentation and comments

- Public domain types and interfaces **MUST** have docstrings describing their contract when the
  contract is not obvious from types alone.
- Docstrings for financial values **MUST** state units, currency, rounding, and relevant time semantics.
- Comments **MUST NOT** duplicate straightforward code.
- Deferred work **SHOULD** identify a milestone or tracked issue, for example:

```python
# TODO(M4): Apply effective-dated A-share quantity rules.
```

- Architecture-boundary changes **MUST** add or update an ADR and affected documentation in the same
  change.
- Code examples in documentation **SHOULD** follow the same formatting and type rules as production
  code.

## Dependencies

- Prefer the standard library when it meets the requirement clearly.
- A new dependency **MUST** have a stated purpose and be added through uv so `pyproject.toml` and
  `uv.lock` remain consistent.
- Runtime dependencies **MUST NOT** be added for test-only convenience.
- Production frameworks, storage systems, broker SDKs, and remote services require the roadmap
  milestone and architecture approval that put them in scope.
- Broad suppressions, unbounded dependency versions, and copied vendored code **SHOULD** be avoided.

## Definition of done

Before reporting a code task complete, confirm all applicable items:

- [ ] The implementation stays within the current task and roadmap milestone.
- [ ] New or changed behavior has meaningful tests.
- [ ] Time, `as_of`, price, currency, quantity, and unit semantics are explicit.
- [ ] No unbounded `Any`, ambiguous dictionary, hidden global state, or implicit ordering was added.
- [ ] Unit tests do not depend on the network, real clock, external account, or mutable shared data.
- [ ] Documentation and ADRs reflect changed behavior or boundaries.
- [ ] `pyproject.toml` and `uv.lock` agree.
- [ ] `uv run ruff format --check .` passes.
- [ ] `uv run ruff check .` passes.
- [ ] `uv run pyright` passes in strict mode.
- [ ] `uv run pytest` passes.
- [ ] The final diff has been reviewed for the project-specific risks in `AGENTS.md`.
