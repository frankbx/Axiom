# ADR 0001: Use a Python modular monolith

- Status: Accepted
- Date: 2026-08-20

## Context

Axiom initially serves one user, one A-share account, and daily-frequency workflows. Correct market
time, reproducible simulations, and trustworthy accounting are substantially more important than
horizontal scalability. Splitting early behavior across independently deployed services would add
network failure modes, duplicated schemas, operational overhead, and slower cross-module changes
without solving a current requirement.

The code still needs strong boundaries so research, backtesting, paper execution, persistence, and
future external adapters do not become inseparable.

## Decision

Build Axiom as one Python distribution using a `src` layout and explicit internal modules. Keep the
domain and application rules independent from infrastructure through interfaces owned by the inner
layers. Compose adapters and workflows in one process.

Use uv for environment and lock-file management, Ruff for formatting and linting, Pyright in strict
mode for static type checking, and pytest for deterministic tests. Unit tests do not access the
network.

Module boundaries are architectural boundaries even though they share a process. A new deployable
service requires a separate ADR supported by a measured isolation, reliability, or scaling need.

## Consequences

### Positive

- Local setup, debugging, testing, and deterministic replay remain straightforward.
- Domain changes can be made atomically across modules.
- A single lock file and quality pipeline reduce environmental drift.
- Interfaces leave room to replace data, storage, reporting, and broker adapters.

### Trade-offs

- Boundaries rely on dependency discipline and tests rather than network separation.
- Long-running or independently scaled work may eventually require process boundaries.
- Care is required to keep workflow and adapter concerns out of the domain model.

## Alternatives considered

- **Microservices:** rejected because the initial scale and ownership model do not justify distributed
  operations or consistency costs.
- **Notebook-first application:** rejected as the production architecture because notebooks make
  dependency direction, deterministic testing, and reusable workflows difficult to enforce.
- **Single unstructured package:** rejected because it would obscure ownership and make future
  execution and accounting changes unsafe.
