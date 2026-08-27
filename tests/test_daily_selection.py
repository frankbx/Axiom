"""Deterministic tests for the first close-derived daily screener."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Final

import pytest

from axiom.data.models import (
    AdjustmentFactor,
    DailyBar,
    DailyBasic,
    DataSource,
    IndustryCode,
    Instrument,
    InstrumentId,
    SwIndustryDailyBar,
    SwIndustryMembership,
    TradingCalendarRecord,
)
from axiom.selection import (
    DailySelectionError,
    RejectionReason,
    SelectionConfig,
    SelectionInputs,
    SelectionRequest,
    screen_daily_candidates,
)

CAPTURED_AT: Final[datetime] = datetime(2026, 8, 26, 10, 0, tzinfo=UTC)
START: Final[date] = date(2024, 1, 1)
CANDIDATE: Final[InstrumentId] = InstrumentId("000001.SZ")
MARKET_ONE: Final[InstrumentId] = InstrumentId("600001.SH")
MARKET_TWO: Final[InstrumentId] = InstrumentId("600002.SH")
INDUSTRY: Final[IndustryCode] = IndustryCode("801780.SI")


def test_screener_confirms_breakout_and_separates_adjusted_research_price() -> None:
    request, inputs = _selection_case()

    report = screen_daily_candidates(request, inputs)
    repeated = screen_daily_candidates(request, inputs)

    assert report == repeated
    assert report.signal_session == _session(64)
    assert report.earliest_execution_session == _session(65)
    assert len(report.candidates) == 1
    candidate = report.candidates[0]
    assert candidate.instrument == CANDIDATE
    assert candidate.breakout_session == _session(63)
    assert candidate.industry_code == INDUSTRY.value
    assert candidate.breakout_volume_ratio == Decimal("1.5")
    assert candidate.raw_breakout_upper_at_confirmation == Decimal("5.10")
    assert candidate.research_breakout_upper == Decimal("10.20")
    assert candidate.industry_excess_return_pct > 0
    assert candidate.stock_excess_return_pct > 0


def test_screener_rejects_breakout_that_does_not_hold_at_confirmation_close() -> None:
    request, inputs = _selection_case(confirmation_adjusted_close=Decimal("10.10"))

    report = screen_daily_candidates(request, inputs)

    assert report.candidates == ()
    counts = {item.reason: item.count for item in report.rejection_counts}
    assert counts[RejectionReason.CONFIRMATION_FAILED] == 1


def test_screener_rejects_records_captured_after_declared_as_of() -> None:
    request, inputs = _selection_case()
    future_bar = _daily_bar(
        CANDIDATE,
        64,
        Decimal("5.275"),
        Decimal("1200"),
        captured_at=request.as_of + timedelta(seconds=1),
    )
    daily = tuple(
        record for record in inputs.daily_bars if record.business_key != future_bar.business_key
    )
    changed = SelectionInputs(
        daily_bars=(*daily, future_bar),
        adjustment_factors=inputs.adjustment_factors,
        daily_basic=inputs.daily_basic,
        instruments=inputs.instruments,
        calendar=inputs.calendar,
        sw_memberships=inputs.sw_memberships,
        sw_daily=inputs.sw_daily,
    )

    with pytest.raises(DailySelectionError, match="captured after"):
        screen_daily_candidates(request, changed)


def test_selection_config_rejects_negative_liquidity_threshold() -> None:
    with pytest.raises(ValueError, match="must not be negative"):
        replace(
            SelectionConfig.research_v1(),
            min_circ_mv_ten_thousand_cny=Decimal("-1"),
        )


def test_screener_rejects_missing_adjustment_factor_in_required_history() -> None:
    request, inputs = _selection_case()
    factors = tuple(
        record
        for record in inputs.adjustment_factors
        if record.business_key != (CANDIDATE.value, _session(50))
    )
    changed = SelectionInputs(
        daily_bars=inputs.daily_bars,
        adjustment_factors=factors,
        daily_basic=inputs.daily_basic,
        instruments=inputs.instruments,
        calendar=inputs.calendar,
        sw_memberships=inputs.sw_memberships,
        sw_daily=inputs.sw_daily,
    )

    report = screen_daily_candidates(request, changed)

    counts = {item.reason: item.count for item in report.rejection_counts}
    assert report.candidates == ()
    assert counts[RejectionReason.MISSING_ADJUSTMENT_FACTOR] == 1


def _selection_case(
    confirmation_adjusted_close: Decimal = Decimal("10.55"),
) -> tuple[SelectionRequest, SelectionInputs]:
    sessions = tuple(_session(offset) for offset in range(66))
    calendar = tuple(
        TradingCalendarRecord(
            exchange="SSE",
            session=session,
            is_open=True,
            pretrade_session=sessions[index - 1] if index else None,
            source=DataSource.TUSHARE,
            captured_at=CAPTURED_AT,
            source_record_id=f"SSE:{session.isoformat()}",
        )
        for index, session in enumerate(sessions)
    )

    candidate_adjusted: list[Decimal] = []
    for offset in range(66):
        if offset < 43:
            close = Decimal("9.80") + Decimal(offset) * Decimal("0.005")
        elif offset <= 62:
            close = Decimal("10.00") if offset % 2 else Decimal("10.20")
        elif offset == 63:
            close = Decimal("10.50")
        elif offset == 64:
            close = confirmation_adjusted_close
        else:
            close = confirmation_adjusted_close
        candidate_adjusted.append(close)

    daily: list[DailyBar] = []
    factors: list[AdjustmentFactor] = []
    for offset, adjusted_close in enumerate(candidate_adjusted):
        factor = Decimal("2") if offset >= 64 else Decimal("1")
        raw_close = adjusted_close / factor
        amount = Decimal("1500") if offset == 63 else Decimal("1000")
        if offset == 64:
            amount = Decimal("1200")
        daily.append(_daily_bar(CANDIDATE, offset, raw_close, amount))
        factors.append(_factor(CANDIDATE, offset, factor))

    for instrument, total_return in (
        (MARKET_ONE, Decimal("1.0")),
        (MARKET_TWO, Decimal("1.5")),
    ):
        closes = _market_closes(total_return)
        for offset, close in enumerate(closes):
            daily.append(_daily_bar(instrument, offset, close, Decimal("1000")))
            factors.append(_factor(instrument, offset, Decimal("1")))

    instruments = (
        Instrument(
            instrument=CANDIDATE,
            name="平安银行",
            exchange="SZ",
            market="主板",
            list_status="L",
            list_date=START,
            delist_date=None,
            source=DataSource.TUSHARE,
            captured_at=CAPTURED_AT,
            source_record_id=CANDIDATE.value,
        ),
    )
    basics = (
        DailyBasic(
            instrument=CANDIDATE,
            session=_session(64),
            close=confirmation_adjusted_close / Decimal("2"),
            turnover_rate=Decimal("0.8"),
            free_float_turnover_rate=Decimal("1.0"),
            total_share_ten_thousand=Decimal("100000"),
            float_share_ten_thousand=Decimal("80000"),
            free_share_ten_thousand=Decimal("60000"),
            total_mv_ten_thousand_cny=Decimal("500000"),
            circ_mv_ten_thousand_cny=Decimal("300000"),
            source=DataSource.TUSHARE,
            captured_at=CAPTURED_AT,
            source_record_id=f"{CANDIDATE.value}:{_session(64).isoformat()}",
        ),
    )
    memberships = (
        SwIndustryMembership(
            instrument=CANDIDATE,
            industry=INDUSTRY,
            industry_name="银行",
            in_date=START,
            out_date=None,
            is_current=True,
            source=DataSource.TUSHARE,
            captured_at=CAPTURED_AT,
            source_record_id=f"{CANDIDATE.value}:{INDUSTRY.value}:{START.isoformat()}",
        ),
    )
    industry_start = Decimal("100")
    industry_end = Decimal("103")
    sw_daily = (
        _sw_bar(44, industry_start),
        _sw_bar(64, industry_end),
    )
    request = SelectionRequest(
        confirmation_session=_session(64),
        as_of=CAPTURED_AT,
        config=SelectionConfig.research_v1(),
        blocked_instruments=frozenset(),
        input_snapshot_ids=("daily", "factor", "basic", "instrument", "calendar", "member", "sw"),
    )
    return request, SelectionInputs(
        daily_bars=tuple(daily),
        adjustment_factors=tuple(factors),
        daily_basic=basics,
        instruments=instruments,
        calendar=calendar,
        sw_memberships=memberships,
        sw_daily=sw_daily,
    )


def _session(offset: int) -> date:
    return START + timedelta(days=offset)


def _daily_bar(
    instrument: InstrumentId,
    offset: int,
    close: Decimal,
    amount: Decimal,
    captured_at: datetime = CAPTURED_AT,
) -> DailyBar:
    return DailyBar(
        instrument=instrument,
        session=_session(offset),
        open=close,
        high=close + Decimal("0.25"),
        low=close - Decimal("0.25"),
        close=close,
        pre_close=None,
        change=None,
        pct_change=None,
        volume_lots=1000,
        turnover_thousand_cny=amount,
        source=DataSource.TUSHARE,
        captured_at=captured_at,
        source_record_id=f"{instrument.value}:{_session(offset).isoformat()}",
    )


def _factor(instrument: InstrumentId, offset: int, factor: Decimal) -> AdjustmentFactor:
    return AdjustmentFactor(
        instrument=instrument,
        session=_session(offset),
        factor=factor,
        source=DataSource.TUSHARE,
        captured_at=CAPTURED_AT,
        source_record_id=f"{instrument.value}:{_session(offset).isoformat()}",
    )


def _market_closes(total_return_pct: Decimal) -> tuple[Decimal, ...]:
    start = Decimal("10")
    end = start * (Decimal("1") + total_return_pct / Decimal("100"))
    result = [start for _ in range(66)]
    for offset in range(44, 65):
        fraction = Decimal(offset - 44) / Decimal("20")
        result[offset] = start + (end - start) * fraction
    result[65] = end
    return tuple(result)


def _sw_bar(offset: int, close: Decimal) -> SwIndustryDailyBar:
    return SwIndustryDailyBar(
        industry=INDUSTRY,
        session=_session(offset),
        name="银行",
        open=close,
        high=close + Decimal("1"),
        low=close - Decimal("1"),
        close=close,
        change=None,
        pct_change=None,
        volume_ten_thousand_shares=Decimal("10000"),
        amount_ten_thousand_cny=Decimal("100000"),
        source=DataSource.TUSHARE,
        captured_at=CAPTURED_AT,
        source_record_id=f"{INDUSTRY.value}:{_session(offset).isoformat()}",
    )
