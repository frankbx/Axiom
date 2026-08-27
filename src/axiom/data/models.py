"""Provider-neutral market-data records and request models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final


class DatasetKind(StrEnum):
    """Data sets supported by the first data foundation."""

    ADJUSTMENT_FACTOR = "adjustment_factor"
    DAILY_BAR = "daily_bar"
    DAILY_BASIC = "daily_basic"
    INSTRUMENT_MASTER = "instrument_master"
    SW_INDUSTRY_MEMBERSHIP = "sw_industry_membership"
    SW_INDUSTRY_DAILY = "sw_industry_daily"
    TRADING_CALENDAR = "trading_calendar"


class DataSource(StrEnum):
    """External or local origin of an observation."""

    TUSHARE = "tushare"


SCHEMA_VERSION: Final[int] = 1


@dataclass(frozen=True, slots=True)
class InstrumentId:
    """Canonical Tushare-style A-share identifier, for example ``000001.SZ``."""

    value: str

    def __post_init__(self) -> None:
        normalized = self.value.strip().upper()
        if len(normalized) != 9 or normalized[6] != ".":
            raise ValueError(f"Invalid instrument identifier: {self.value!r}")
        if not normalized[:6].isdigit() or normalized[7:] not in {"SH", "SZ", "BJ"}:
            raise ValueError(f"Invalid A-share instrument identifier: {self.value!r}")
        object.__setattr__(self, "value", normalized)

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class IndustryCode:
    """Canonical Shenwan industry-index identifier, for example ``801010.SI``."""

    value: str

    def __post_init__(self) -> None:
        normalized = self.value.strip().upper()
        if not normalized.endswith(".SI") or not normalized[:-3].isdigit():
            raise ValueError(f"Invalid Shenwan industry identifier: {self.value!r}")
        object.__setattr__(self, "value", normalized)

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class DataRequest:
    """A deterministic request for one historical daily-bar range."""

    start_session: date
    end_session: date
    instruments: tuple[InstrumentId, ...]
    as_of: datetime
    request_id: str

    def __post_init__(self) -> None:
        if self.start_session > self.end_session:
            raise ValueError("start_session must not be after end_session")
        if self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        if self.end_session > self.as_of.date():
            raise ValueError("end_session must not be after as_of date")
        if not self.request_id.strip():
            raise ValueError("request_id must not be empty")
        if not self.instruments:
            raise ValueError("at least one instrument is required")
        if len(set(self.instruments)) != len(self.instruments):
            raise ValueError("instruments must be unique")


@dataclass(frozen=True, slots=True)
class InstrumentRequest:
    """A request for listed, delisted, and suspended A-share metadata."""

    as_of: datetime
    request_id: str

    def __post_init__(self) -> None:
        if self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        if not self.request_id.strip():
            raise ValueError("request_id must not be empty")


@dataclass(frozen=True, slots=True)
class CalendarRequest:
    """A request for one exchange's trading calendar range."""

    exchange: str
    start_session: date
    end_session: date
    as_of: datetime
    request_id: str

    def __post_init__(self) -> None:
        if not self.exchange.strip():
            raise ValueError("exchange must not be empty")
        if self.start_session > self.end_session:
            raise ValueError("start_session must not be after end_session")
        if self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        if not self.request_id.strip():
            raise ValueError("request_id must not be empty")


@dataclass(frozen=True, slots=True)
class SwMembershipRequest:
    """Request all current and historical Shenwan 2021 industry memberships."""

    as_of: datetime
    request_id: str

    def __post_init__(self) -> None:
        if self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        if not self.request_id.strip():
            raise ValueError("request_id must not be empty")


@dataclass(frozen=True, slots=True)
class SwDailyRequest:
    """Request Shenwan industry daily bars for an explicit code and session range."""

    start_session: date
    end_session: date
    industries: tuple[IndustryCode, ...]
    as_of: datetime
    request_id: str

    def __post_init__(self) -> None:
        if self.start_session > self.end_session:
            raise ValueError("start_session must not be after end_session")
        if not self.industries:
            raise ValueError("at least one industry is required")
        if len(set(self.industries)) != len(self.industries):
            raise ValueError("industries must be unique")
        if self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        if self.end_session > self.as_of.date():
            raise ValueError("end_session must not be after as_of date")
        if not self.request_id.strip():
            raise ValueError("request_id must not be empty")


@dataclass(frozen=True, slots=True)
class DailyBar:
    """One unadjusted A-share daily observation.

    ``volume_lots`` is measured in lots (手), and ``turnover_thousand_cny`` is measured in
    thousand CNY, matching the Tushare daily endpoint. Prices are raw, unadjusted CNY values.
    """

    instrument: InstrumentId
    session: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    pre_close: Decimal | None
    change: Decimal | None
    pct_change: Decimal | None
    volume_lots: int
    turnover_thousand_cny: Decimal | None
    source: DataSource
    captured_at: datetime
    source_record_id: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.captured_at.tzinfo is None or self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        prices = (self.open, self.high, self.low, self.close)
        if any(price <= 0 for price in prices):
            raise ValueError("daily-bar prices must be positive")
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            raise ValueError("daily-bar OHLC values are inconsistent")
        if self.volume_lots < 0:
            raise ValueError("volume_lots must not be negative")
        if self.turnover_thousand_cny is not None and self.turnover_thousand_cny < 0:
            raise ValueError("turnover_thousand_cny must not be negative")
        if not self.source_record_id.strip():
            raise ValueError("source_record_id must not be empty")

    @property
    def business_key(self) -> tuple[str, date]:
        """Return the canonical uniqueness key for a daily bar."""

        return (self.instrument.value, self.session)


@dataclass(frozen=True, slots=True)
class AdjustmentFactor:
    """One analytical adjustment factor effective for an instrument session."""

    instrument: InstrumentId
    session: date
    factor: Decimal
    source: DataSource
    captured_at: datetime
    source_record_id: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.factor <= 0:
            raise ValueError("adjustment factor must be positive")
        if self.captured_at.tzinfo is None or self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        if not self.source_record_id.strip():
            raise ValueError("source_record_id must not be empty")

    @property
    def business_key(self) -> tuple[str, date]:
        return (self.instrument.value, self.session)


@dataclass(frozen=True, slots=True)
class DailyBasic:
    """One daily liquidity and capitalization observation.

    Share fields are measured in ten-thousand shares and market values in ten-thousand CNY,
    matching Tushare ``daily_basic``. Rates are percentages.
    """

    instrument: InstrumentId
    session: date
    close: Decimal
    turnover_rate: Decimal | None
    free_float_turnover_rate: Decimal | None
    total_share_ten_thousand: Decimal | None
    float_share_ten_thousand: Decimal | None
    free_share_ten_thousand: Decimal | None
    total_mv_ten_thousand_cny: Decimal | None
    circ_mv_ten_thousand_cny: Decimal | None
    source: DataSource
    captured_at: datetime
    source_record_id: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.close <= 0:
            raise ValueError("daily-basic close must be positive")
        optional_nonnegative = (
            self.turnover_rate,
            self.free_float_turnover_rate,
            self.total_share_ten_thousand,
            self.float_share_ten_thousand,
            self.free_share_ten_thousand,
            self.total_mv_ten_thousand_cny,
            self.circ_mv_ten_thousand_cny,
        )
        if any(value is not None and value < 0 for value in optional_nonnegative):
            raise ValueError("daily-basic rates, shares, and market values must not be negative")
        if self.captured_at.tzinfo is None or self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        if not self.source_record_id.strip():
            raise ValueError("source_record_id must not be empty")

    @property
    def business_key(self) -> tuple[str, date]:
        return (self.instrument.value, self.session)


@dataclass(frozen=True, slots=True)
class SwIndustryMembership:
    """Effective-dated level-one Shenwan 2021 industry membership."""

    instrument: InstrumentId
    industry: IndustryCode
    industry_name: str
    in_date: date
    out_date: date | None
    is_current: bool
    source: DataSource
    captured_at: datetime
    source_record_id: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.industry_name.strip():
            raise ValueError("industry_name must not be empty")
        if self.out_date is not None and self.out_date < self.in_date:
            raise ValueError("industry out_date must not be before in_date")
        if self.captured_at.tzinfo is None or self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        if not self.source_record_id.strip():
            raise ValueError("source_record_id must not be empty")

    @property
    def business_key(self) -> tuple[str, str, date]:
        return (self.instrument.value, self.industry.value, self.in_date)

    def is_effective_on(self, session: date) -> bool:
        """Return whether the membership is effective for ``session``."""

        return self.in_date <= session and (self.out_date is None or session < self.out_date)


@dataclass(frozen=True, slots=True)
class SwIndustryDailyBar:
    """One unadjusted Shenwan industry-index daily observation."""

    industry: IndustryCode
    session: date
    name: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    change: Decimal | None
    pct_change: Decimal | None
    volume_ten_thousand_shares: Decimal | None
    amount_ten_thousand_cny: Decimal | None
    source: DataSource
    captured_at: datetime
    source_record_id: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("industry name must not be empty")
        prices = (self.open, self.high, self.low, self.close)
        if any(price <= 0 for price in prices):
            raise ValueError("industry daily-bar prices must be positive")
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            raise ValueError("industry daily-bar OHLC values are inconsistent")
        optional_nonnegative = (self.volume_ten_thousand_shares, self.amount_ten_thousand_cny)
        if any(value is not None and value < 0 for value in optional_nonnegative):
            raise ValueError("industry daily volume and amount must not be negative")
        if self.captured_at.tzinfo is None or self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        if not self.source_record_id.strip():
            raise ValueError("source_record_id must not be empty")

    @property
    def business_key(self) -> tuple[str, date]:
        return (self.industry.value, self.session)


@dataclass(frozen=True, slots=True)
class Instrument:
    """A-share security metadata from the instrument master."""

    instrument: InstrumentId
    name: str
    exchange: str
    market: str | None
    list_status: str
    list_date: date | None
    delist_date: date | None
    source: DataSource
    captured_at: datetime
    source_record_id: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("instrument name must not be empty")
        if not self.exchange.strip() or not self.list_status.strip():
            raise ValueError("instrument exchange and list_status must not be empty")
        if self.captured_at.tzinfo is None or self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        if not self.source_record_id.strip():
            raise ValueError("source_record_id must not be empty")


@dataclass(frozen=True, slots=True)
class TradingCalendarRecord:
    """One exchange calendar date and its open/closed status."""

    exchange: str
    session: date
    is_open: bool
    pretrade_session: date | None
    source: DataSource
    captured_at: datetime
    source_record_id: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.exchange.strip():
            raise ValueError("exchange must not be empty")
        if self.captured_at.tzinfo is None or self.captured_at.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        if not self.source_record_id.strip():
            raise ValueError("source_record_id must not be empty")

    @property
    def business_key(self) -> tuple[str, date]:
        """Return the canonical uniqueness key for a calendar record."""

        return (self.exchange.upper(), self.session)


@dataclass(frozen=True, slots=True)
class RawResponse:
    """An immutable source response retained for reproducibility and diagnostics."""

    source: DataSource
    dataset: DatasetKind
    request_id: str
    captured_at: datetime
    payload: bytes


@dataclass(frozen=True, slots=True)
class ProviderResult:
    """Normalized records and their original provider responses."""

    records: tuple[DailyBar, ...]
    raw_responses: tuple[RawResponse, ...]


@dataclass(frozen=True, slots=True)
class InstrumentProviderResult:
    """Instrument records and their original provider responses."""

    records: tuple[Instrument, ...]
    raw_responses: tuple[RawResponse, ...]


@dataclass(frozen=True, slots=True)
class CalendarProviderResult:
    """Trading-calendar records and their original provider responses."""

    records: tuple[TradingCalendarRecord, ...]
    raw_responses: tuple[RawResponse, ...]


@dataclass(frozen=True, slots=True)
class AdjustmentFactorProviderResult:
    """Adjustment-factor records and their original provider responses."""

    records: tuple[AdjustmentFactor, ...]
    raw_responses: tuple[RawResponse, ...]


@dataclass(frozen=True, slots=True)
class DailyBasicProviderResult:
    """Daily-basic records and their original provider responses."""

    records: tuple[DailyBasic, ...]
    raw_responses: tuple[RawResponse, ...]


@dataclass(frozen=True, slots=True)
class SwMembershipProviderResult:
    """Shenwan membership records and their original provider responses."""

    records: tuple[SwIndustryMembership, ...]
    raw_responses: tuple[RawResponse, ...]


@dataclass(frozen=True, slots=True)
class SwDailyProviderResult:
    """Shenwan daily-bar records and their original provider responses."""

    records: tuple[SwIndustryDailyBar, ...]
    raw_responses: tuple[RawResponse, ...]


@dataclass(frozen=True, slots=True)
class SnapshotManifest:
    """Identity and provenance of one immutable normalized data snapshot."""

    snapshot_id: str
    dataset: DatasetKind
    as_of: datetime
    start_session: date | None
    end_session: date | None
    source: DataSource
    schema_version: int
    record_count: int
    content_hash: str
    request_ids: tuple[str, ...]
    created_at: datetime
