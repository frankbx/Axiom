"""Typed inputs and outputs for the first daily research screener."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from axiom.data.models import (
    AdjustmentFactor,
    DailyBar,
    DailyBasic,
    Instrument,
    InstrumentId,
    SwIndustryDailyBar,
    SwIndustryMembership,
    TradingCalendarRecord,
)


class MarketRegime(StrEnum):
    """Coarse close-of-session market state derived from the stock cross-section."""

    OPTIMISTIC = "optimistic"
    NEUTRAL = "neutral"
    CAUTIOUS = "cautious"


class RejectionReason(StrEnum):
    """Stable reason codes explaining why an instrument was not selected."""

    BLOCKED = "blocked"
    INACTIVE = "inactive"
    INSUFFICIENT_HISTORY = "insufficient_history"
    MISSING_ADJUSTMENT_FACTOR = "missing_adjustment_factor"
    MISSING_DAILY_BASIC = "missing_daily_basic"
    MISSING_INDUSTRY = "missing_industry"
    MISSING_INDUSTRY_HISTORY = "missing_industry_history"
    TOO_NEW = "too_new"
    ILLIQUID = "illiquid"
    NO_BREAKOUT = "no_breakout"
    CONSOLIDATION_TOO_WIDE = "consolidation_too_wide"
    VOLUME_NOT_CONFIRMING = "volume_not_confirming"
    CONFIRMATION_FAILED = "confirmation_failed"
    OVEREXTENDED = "overextended"
    INDUSTRY_NOT_STRONG = "industry_not_strong"
    STOCK_NOT_STRONG = "stock_not_strong"


@dataclass(frozen=True, slots=True)
class SelectionConfig:
    """All material assumptions for one deterministic screening run."""

    consolidation_sessions: int
    atr_sessions: int
    atr_warmup_sessions: int
    relative_strength_sessions: int
    volume_sessions: int
    minimum_listing_sessions: int
    max_consolidation_width_atr: Decimal
    min_breakout_volume_ratio: Decimal
    max_breakout_volume_ratio: Decimal
    max_confirmation_extension_atr: Decimal
    min_free_float_turnover_rate: Decimal
    min_circ_mv_ten_thousand_cny: Decimal
    min_industry_excess_return_pct: Decimal
    min_stock_excess_return_pct: Decimal
    optimistic_breadth_min: Decimal
    optimistic_median_return_pct_min: Decimal
    cautious_breadth_max: Decimal
    cautious_median_return_pct_max: Decimal

    def __post_init__(self) -> None:
        positive_integers = (
            self.consolidation_sessions,
            self.atr_sessions,
            self.atr_warmup_sessions,
            self.relative_strength_sessions,
            self.volume_sessions,
            self.minimum_listing_sessions,
        )
        if any(value <= 0 for value in positive_integers):
            raise ValueError("selection session parameters must be positive")
        if self.atr_warmup_sessions < self.atr_sessions + 1:
            raise ValueError("atr_warmup_sessions must exceed atr_sessions")
        if not Decimal("0") <= self.cautious_breadth_max <= Decimal("1"):
            raise ValueError("cautious_breadth_max must be between zero and one")
        if not Decimal("0") <= self.optimistic_breadth_min <= Decimal("1"):
            raise ValueError("optimistic_breadth_min must be between zero and one")
        if self.cautious_breadth_max >= self.optimistic_breadth_min:
            raise ValueError("cautious breadth must be below optimistic breadth")
        if self.min_breakout_volume_ratio > self.max_breakout_volume_ratio:
            raise ValueError("minimum breakout volume ratio must not exceed maximum")
        nonnegative = (
            self.max_consolidation_width_atr,
            self.min_breakout_volume_ratio,
            self.max_breakout_volume_ratio,
            self.max_confirmation_extension_atr,
            self.min_free_float_turnover_rate,
            self.min_circ_mv_ten_thousand_cny,
        )
        if any(value < 0 for value in nonnegative):
            raise ValueError(
                "selection risk, volume, and liquidity thresholds must not be negative"
            )

    @classmethod
    def research_v1(cls) -> SelectionConfig:
        """Return explicit, unvalidated research starting values for the first screener."""

        return cls(
            consolidation_sessions=20,
            atr_sessions=14,
            atr_warmup_sessions=60,
            relative_strength_sessions=20,
            volume_sessions=20,
            minimum_listing_sessions=60,
            max_consolidation_width_atr=Decimal("4"),
            min_breakout_volume_ratio=Decimal("1.2"),
            max_breakout_volume_ratio=Decimal("2.5"),
            max_confirmation_extension_atr=Decimal("1"),
            min_free_float_turnover_rate=Decimal("0.5"),
            min_circ_mv_ten_thousand_cny=Decimal("200000"),
            min_industry_excess_return_pct=Decimal("0"),
            min_stock_excess_return_pct=Decimal("0"),
            optimistic_breadth_min=Decimal("0.55"),
            optimistic_median_return_pct_min=Decimal("0.3"),
            cautious_breadth_max=Decimal("0.40"),
            cautious_median_return_pct_max=Decimal("-0.3"),
        )


@dataclass(frozen=True, slots=True)
class SelectionInputs:
    """Provider-neutral immutable observations consumed by the screener."""

    daily_bars: tuple[DailyBar, ...]
    adjustment_factors: tuple[AdjustmentFactor, ...]
    daily_basic: tuple[DailyBasic, ...]
    instruments: tuple[Instrument, ...]
    calendar: tuple[TradingCalendarRecord, ...]
    sw_memberships: tuple[SwIndustryMembership, ...]
    sw_daily: tuple[SwIndustryDailyBar, ...]


@dataclass(frozen=True, slots=True)
class SelectionRequest:
    """One close-derived screening request that creates no orders or account effects."""

    confirmation_session: date
    as_of: datetime
    config: SelectionConfig
    blocked_instruments: frozenset[InstrumentId]
    input_snapshot_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise ValueError("as_of must be timezone-aware")
        if not self.input_snapshot_ids:
            raise ValueError("at least one input snapshot id is required")
        if len(set(self.input_snapshot_ids)) != len(self.input_snapshot_ids):
            raise ValueError("input snapshot ids must be unique")


@dataclass(frozen=True, slots=True)
class MarketSummary:
    """Cross-sectional market facts known at the confirmation close."""

    regime: MarketRegime
    advancing_fraction: Decimal
    median_return_pct: Decimal
    turnover_amount_ratio: Decimal | None
    observed_instruments: int


@dataclass(frozen=True, slots=True)
class SelectionCandidate:
    """One confirmed research candidate, not an order or target position."""

    instrument: InstrumentId
    breakout_session: date
    confirmation_session: date
    industry_code: str
    industry_name: str
    research_breakout_upper: Decimal
    raw_breakout_upper_at_confirmation: Decimal
    research_atr: Decimal
    consolidation_width_atr: Decimal
    breakout_volume_ratio: Decimal
    confirmation_extension_atr: Decimal
    free_float_turnover_rate: Decimal
    circ_mv_ten_thousand_cny: Decimal
    stock_return_pct: Decimal
    industry_return_pct: Decimal
    market_return_pct: Decimal
    industry_excess_return_pct: Decimal
    stock_excess_return_pct: Decimal


@dataclass(frozen=True, slots=True)
class RejectionCount:
    """Number of instruments rejected for one first-failing rule."""

    reason: RejectionReason
    count: int


@dataclass(frozen=True, slots=True)
class SelectionReport:
    """Deterministic output of one daily research screening run."""

    signal_session: date
    earliest_execution_session: date
    calculated_as_of: datetime
    input_snapshot_ids: tuple[str, ...]
    config: SelectionConfig
    market: MarketSummary
    candidates: tuple[SelectionCandidate, ...]
    rejection_counts: tuple[RejectionCount, ...]
