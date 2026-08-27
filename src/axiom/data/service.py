"""Application service for one-source daily-bar ingestion."""

from __future__ import annotations

from axiom.data.models import (
    CalendarRequest,
    DataRequest,
    InstrumentRequest,
    SnapshotManifest,
    SwDailyRequest,
    SwMembershipRequest,
)
from axiom.data.ports import Clock, MarketDataProvider, SnapshotStore
from axiom.data.validation import (
    validate_adjustment_factors,
    validate_calendar,
    validate_daily_bars,
    validate_daily_basic,
    validate_instruments,
    validate_sw_daily,
    validate_sw_memberships,
)


class DataIngestionService:
    """Fetch, validate, and atomically publish one daily-bar snapshot."""

    def __init__(self, provider: MarketDataProvider, store: SnapshotStore, clock: Clock) -> None:
        self._provider = provider
        self._store = store
        self._clock = clock

    def ingest(self, request: DataRequest) -> SnapshotManifest:
        result = self._provider.fetch_daily_bars(request)
        records = validate_daily_bars(request, result.records)
        return self._store.publish(request, records, result.raw_responses, self._clock.now())

    def ingest_instruments(self, request: InstrumentRequest) -> SnapshotManifest:
        """Fetch, validate, and publish an instrument-master snapshot."""

        result = self._provider.fetch_instruments(request)
        records = validate_instruments(result.records)
        return self._store.publish_instruments(
            request,
            records,
            result.raw_responses,
            self._clock.now(),
        )

    def ingest_calendar(self, request: CalendarRequest) -> SnapshotManifest:
        """Fetch, validate, and publish a trading-calendar snapshot."""

        result = self._provider.fetch_calendar(request)
        records = validate_calendar(request, result.records)
        return self._store.publish_calendar(
            request,
            records,
            result.raw_responses,
            self._clock.now(),
        )

    def ingest_adjustment_factors(self, request: DataRequest) -> SnapshotManifest:
        """Fetch, validate, and publish an adjustment-factor snapshot."""

        result = self._provider.fetch_adjustment_factors(request)
        records = validate_adjustment_factors(request, result.records)
        return self._store.publish_adjustment_factors(
            request,
            records,
            result.raw_responses,
            self._clock.now(),
        )

    def ingest_daily_basic(self, request: DataRequest) -> SnapshotManifest:
        """Fetch, validate, and publish a daily-basic snapshot."""

        result = self._provider.fetch_daily_basic(request)
        records = validate_daily_basic(request, result.records)
        return self._store.publish_daily_basic(
            request,
            records,
            result.raw_responses,
            self._clock.now(),
        )

    def ingest_sw_memberships(self, request: SwMembershipRequest) -> SnapshotManifest:
        """Fetch, validate, and publish effective-dated Shenwan memberships."""

        result = self._provider.fetch_sw_memberships(request)
        records = validate_sw_memberships(result.records)
        return self._store.publish_sw_memberships(
            request,
            records,
            result.raw_responses,
            self._clock.now(),
        )

    def ingest_sw_daily(self, request: SwDailyRequest) -> SnapshotManifest:
        """Fetch, validate, and publish Shenwan industry daily bars."""

        result = self._provider.fetch_sw_daily(request)
        records = validate_sw_daily(request, result.records)
        return self._store.publish_sw_daily(
            request,
            records,
            result.raw_responses,
            self._clock.now(),
        )
