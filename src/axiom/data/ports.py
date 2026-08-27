"""Ports owned by the data application boundary."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

from axiom.data.models import (
    AdjustmentFactor,
    AdjustmentFactorProviderResult,
    CalendarProviderResult,
    CalendarRequest,
    DailyBar,
    DailyBasic,
    DailyBasicProviderResult,
    DataRequest,
    Instrument,
    InstrumentProviderResult,
    InstrumentRequest,
    ProviderResult,
    RawResponse,
    SnapshotManifest,
    SwDailyProviderResult,
    SwDailyRequest,
    SwIndustryDailyBar,
    SwIndustryMembership,
    SwMembershipProviderResult,
    SwMembershipRequest,
    TradingCalendarRecord,
)


class Clock(Protocol):
    """Source of timezone-aware instants, injectable for deterministic tests."""

    def now(self) -> datetime:
        """Return the current instant."""

        ...


class MarketDataProvider(Protocol):
    """Provider port for the first three market-data datasets."""

    def fetch_daily_bars(self, request: DataRequest) -> ProviderResult:
        """Fetch and normalize daily bars for a request."""

        ...

    def fetch_instruments(self, request: InstrumentRequest) -> InstrumentProviderResult:
        """Fetch and normalize an instrument master snapshot."""

        ...

    def fetch_calendar(self, request: CalendarRequest) -> CalendarProviderResult:
        """Fetch and normalize an exchange trading calendar range."""

        ...

    def fetch_adjustment_factors(self, request: DataRequest) -> AdjustmentFactorProviderResult:
        """Fetch and normalize adjustment factors for a request."""

        ...

    def fetch_daily_basic(self, request: DataRequest) -> DailyBasicProviderResult:
        """Fetch and normalize daily liquidity and capitalization values."""

        ...

    def fetch_sw_memberships(self, request: SwMembershipRequest) -> SwMembershipProviderResult:
        """Fetch current and historical Shenwan memberships."""

        ...

    def fetch_sw_daily(self, request: SwDailyRequest) -> SwDailyProviderResult:
        """Fetch and normalize Shenwan industry daily bars."""

        ...


class SnapshotStore(Protocol):
    """Persistence port for immutable raw and normalized snapshots."""

    def publish(
        self,
        request: DataRequest,
        records: Sequence[DailyBar],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        """Atomically publish one snapshot and return its manifest."""

        ...

    def publish_instruments(
        self,
        request: InstrumentRequest,
        records: Sequence[Instrument],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        """Atomically publish an instrument master snapshot."""

        ...

    def publish_calendar(
        self,
        request: CalendarRequest,
        records: Sequence[TradingCalendarRecord],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        """Atomically publish a trading-calendar snapshot."""

        ...

    def publish_adjustment_factors(
        self,
        request: DataRequest,
        records: Sequence[AdjustmentFactor],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        """Atomically publish an adjustment-factor snapshot."""

        ...

    def publish_daily_basic(
        self,
        request: DataRequest,
        records: Sequence[DailyBasic],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        """Atomically publish a daily-basic snapshot."""

        ...

    def publish_sw_memberships(
        self,
        request: SwMembershipRequest,
        records: Sequence[SwIndustryMembership],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        """Atomically publish a Shenwan membership snapshot."""

        ...

    def publish_sw_daily(
        self,
        request: SwDailyRequest,
        records: Sequence[SwIndustryDailyBar],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        """Atomically publish a Shenwan daily-bar snapshot."""

        ...

    def load_manifest(self, snapshot_id: str) -> SnapshotManifest:
        """Load a snapshot manifest by identity."""

        ...

    def load_daily_bars(
        self,
        snapshot_id: str,
        instruments: Sequence[str] | None = None,
        start_session: date | None = None,
        end_session: date | None = None,
    ) -> tuple[DailyBar, ...]:
        """Load sorted daily bars from an explicit snapshot."""

        ...

    def load_instruments(self, snapshot_id: str) -> tuple[Instrument, ...]:
        """Load instrument records from an explicit snapshot."""

        ...

    def load_calendar(self, snapshot_id: str) -> tuple[TradingCalendarRecord, ...]:
        """Load trading-calendar records from an explicit snapshot."""

        ...

    def load_adjustment_factors(self, snapshot_id: str) -> tuple[AdjustmentFactor, ...]:
        """Load adjustment factors from an explicit snapshot."""

        ...

    def load_daily_basic(self, snapshot_id: str) -> tuple[DailyBasic, ...]:
        """Load daily liquidity and capitalization records from an explicit snapshot."""

        ...

    def load_sw_memberships(self, snapshot_id: str) -> tuple[SwIndustryMembership, ...]:
        """Load Shenwan membership records from an explicit snapshot."""

        ...

    def load_sw_daily(self, snapshot_id: str) -> tuple[SwIndustryDailyBar, ...]:
        """Load Shenwan daily bars from an explicit snapshot."""

        ...


def default_data_root() -> Path:
    """Return the repository-local data root used by the CLI."""

    return Path("data")
