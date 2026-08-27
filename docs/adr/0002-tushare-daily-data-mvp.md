# ADR 0002: Start the data foundation with a Tushare single-source MVP

- Status: Accepted
- Date: 2026-08-26

## Context

Axiom needs a small, reproducible data path before adding multi-source routing, web scraping, or
paper-trading workflows. The initial product scope is mainland China A-shares at daily frequency.
The project already requires explicit knowledge time, immutable inputs, deterministic replay, and no
network access in unit tests.

## Decision

The first data foundation uses Tushare as its only live provider and supports unadjusted daily bars,
the current instrument master, and exchange trading calendars. It stores a deterministic serialized
representation of each SDK result under a raw data directory and normalized records in Parquet, with a
JSON manifest identifying each immutable snapshot.

The provider is accessed through a small Python SDK adapter and a provider-neutral port. The token is loaded
from `AXIOM_TUSHARE_TOKEN_FILE` when set, otherwise from the local development path `src/token`.
`/src/token` is ignored by Git and the token is never written to logs or manifests.

The snapshot manifest supplies the initial `as_of` boundary. Row-level publication timestamps,
AkShare, public web adapters, multi-source reconciliation, databases, schedulers, and real-time data
are deferred until a later milestone.

## Consequences

### Positive

- One source keeps the first end-to-end path small and debuggable.
- The provider port prevents Tushare fields from becoming the application contract.
- Raw payloads, normalized Parquet, and manifests support reproducible backtests.
- A later AkShare or web adapter can implement the same port without changing query consumers.
- The SDK remains confined to the adapter, so the core package does not depend on a vendor DataFrame
  type.

### Trade-offs

- The MVP has no automatic cross-source validation or fallback.
- Tushare availability, permissions, rate limits, and field revisions remain operational risks.
- Decimal values are serialized as strings in Parquet to avoid implicit binary floating-point or
  snapshot-dependent decimal scale changes; query consumers convert them back to `Decimal`.

## Alternatives considered

- **Three sources immediately:** rejected for the MVP because routing, conflict semantics, and source
  drift would obscure whether the core ingestion path is correct.
- **Only latest data without snapshots:** rejected because it conflicts with deterministic backtesting
  and the repository's no-future-data invariant.
- **Vendor SDK as the application contract:** rejected because it would leak DataFrame and vendor
  types into the domain boundary; the SDK is confined to the adapter.
