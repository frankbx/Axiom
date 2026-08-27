"""Pure calculations for the first close-derived daily research screener."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from itertools import pairwise
from typing import Protocol, TypeVar

from axiom.data.models import (
    AdjustmentFactor,
    DailyBar,
    DailyBasic,
    Instrument,
    SwIndustryDailyBar,
    SwIndustryMembership,
)
from axiom.selection.models import (
    MarketRegime,
    MarketSummary,
    RejectionCount,
    RejectionReason,
    SelectionCandidate,
    SelectionConfig,
    SelectionInputs,
    SelectionReport,
    SelectionRequest,
)

ONE_HUNDRED = Decimal("100")


class DailySelectionError(ValueError):
    """Raised when a screening run cannot be evaluated safely."""


class _Captured(Protocol):
    @property
    def captured_at(self) -> datetime: ...


Captured = TypeVar("Captured", bound=_Captured)


@dataclass(frozen=True, slots=True)
class _AdjustedBar:
    session: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    amount: Decimal | None


@dataclass(frozen=True, slots=True)
class _EvaluationContext:
    request: SelectionRequest
    sessions: tuple[date, ...]
    breakout_session: date
    earliest_execution_session: date
    market_return_pct: Decimal
    daily_by_instrument: dict[str, dict[date, DailyBar]]
    factor_by_instrument: dict[str, dict[date, AdjustmentFactor]]
    basic_by_key: dict[tuple[str, date], DailyBasic]
    memberships_by_instrument: dict[str, tuple[SwIndustryMembership, ...]]
    sw_by_industry: dict[str, dict[date, SwIndustryDailyBar]]


def screen_daily_candidates(
    request: SelectionRequest,
    inputs: SelectionInputs,
) -> SelectionReport:
    """Select T-1 breakouts confirmed at the close of ``confirmation_session``.

    The result is research intent only. A signal confirmed after session T may execute no earlier
    than the next open session supplied by the explicit market calendar.
    """

    _validate_knowledge_time(request, inputs)
    sessions = _open_sessions(inputs, request.confirmation_session)
    try:
        confirmation_index = sessions.index(request.confirmation_session)
    except ValueError as error:
        raise DailySelectionError("confirmation_session is not an open market session") from error
    if confirmation_index == 0:
        raise DailySelectionError("calendar has no prior open session for breakout confirmation")
    if confirmation_index + 1 >= len(sessions):
        raise DailySelectionError("calendar has no next open session for eligible execution")

    breakout_session = sessions[confirmation_index - 1]
    daily_by_instrument = _daily_by_instrument(inputs.daily_bars, request.confirmation_session)
    factor_by_instrument = _factor_by_instrument(
        inputs.adjustment_factors, request.confirmation_session
    )
    market, market_return_pct = _market_summary(
        request.config,
        sessions,
        confirmation_index,
        daily_by_instrument,
        factor_by_instrument,
    )
    context = _EvaluationContext(
        request=request,
        sessions=sessions,
        breakout_session=breakout_session,
        earliest_execution_session=sessions[confirmation_index + 1],
        market_return_pct=market_return_pct,
        daily_by_instrument=daily_by_instrument,
        factor_by_instrument=factor_by_instrument,
        basic_by_key={record.business_key: record for record in inputs.daily_basic},
        memberships_by_instrument=_memberships_by_instrument(inputs.sw_memberships),
        sw_by_industry=_sw_by_industry(inputs.sw_daily, request.confirmation_session),
    )

    candidates: list[SelectionCandidate] = []
    rejections: Counter[RejectionReason] = Counter()
    for instrument in sorted(inputs.instruments, key=lambda item: item.instrument.value):
        candidate, rejection = _evaluate_instrument(instrument, context)
        if candidate is not None:
            candidates.append(candidate)
        elif rejection is not None:
            rejections[rejection] += 1

    ordered_candidates = tuple(
        sorted(
            candidates,
            key=lambda item: (
                -item.industry_excess_return_pct,
                -item.stock_excess_return_pct,
                item.instrument.value,
            ),
        )
    )
    rejection_counts = tuple(
        RejectionCount(reason=reason, count=count)
        for reason, count in sorted(rejections.items(), key=lambda item: item[0].value)
    )
    return SelectionReport(
        signal_session=request.confirmation_session,
        earliest_execution_session=context.earliest_execution_session,
        calculated_as_of=request.as_of,
        input_snapshot_ids=request.input_snapshot_ids,
        config=request.config,
        market=market,
        candidates=ordered_candidates,
        rejection_counts=rejection_counts,
    )


def _evaluate_instrument(
    instrument: Instrument,
    context: _EvaluationContext,
) -> tuple[SelectionCandidate | None, RejectionReason | None]:
    code = instrument.instrument.value
    config = context.request.config
    confirmation = context.request.confirmation_session
    if instrument.instrument in context.request.blocked_instruments:
        return None, RejectionReason.BLOCKED
    if not _is_active_on(instrument, confirmation):
        return None, RejectionReason.INACTIVE
    if (
        _listing_session_count(instrument, context.sessions, confirmation)
        < config.minimum_listing_sessions
    ):
        return None, RejectionReason.TOO_NEW

    daily = context.daily_by_instrument.get(code)
    factors = context.factor_by_instrument.get(code)
    if daily is None:
        return None, RejectionReason.INSUFFICIENT_HISTORY
    if factors is None:
        return None, RejectionReason.MISSING_ADJUSTMENT_FACTOR

    confirmation_index = context.sessions.index(confirmation)
    required_history = max(
        config.consolidation_sessions + 1,
        config.volume_sessions + 1,
        config.relative_strength_sessions,
        config.atr_warmup_sessions,
    )
    first_index = confirmation_index - required_history
    if first_index < 0:
        return None, RejectionReason.INSUFFICIENT_HISTORY
    required_sessions = context.sessions[first_index : confirmation_index + 1]
    if any(session not in daily for session in required_sessions):
        return None, RejectionReason.INSUFFICIENT_HISTORY
    if any(session not in factors for session in required_sessions):
        return None, RejectionReason.MISSING_ADJUSTMENT_FACTOR

    adjusted = tuple(
        _adjusted_bar(daily[session], factors[session]) for session in required_sessions
    )
    adjusted_by_session = {bar.session: bar for bar in adjusted}
    atr_by_session = _wilder_atr(adjusted, config.atr_sessions)
    breakout_atr = atr_by_session.get(context.breakout_session)
    confirmation_atr = atr_by_session.get(confirmation)
    if breakout_atr is None or confirmation_atr is None or breakout_atr <= 0:
        return None, RejectionReason.INSUFFICIENT_HISTORY

    breakout_index = context.sessions.index(context.breakout_session)
    consolidation_sessions = context.sessions[
        breakout_index - config.consolidation_sessions : breakout_index
    ]
    consolidation = tuple(adjusted_by_session[session] for session in consolidation_sessions)
    research_upper = max(bar.close for bar in consolidation)
    research_lower = min(bar.close for bar in consolidation)
    width_atr = (research_upper - research_lower) / breakout_atr
    if width_atr > config.max_consolidation_width_atr:
        return None, RejectionReason.CONSOLIDATION_TOO_WIDE

    breakout_bar = adjusted_by_session[context.breakout_session]
    if breakout_bar.close <= research_upper:
        return None, RejectionReason.NO_BREAKOUT
    volume_sessions = context.sessions[breakout_index - config.volume_sessions : breakout_index]
    baseline_amounts = tuple(
        adjusted_by_session[session].amount
        for session in volume_sessions
        if adjusted_by_session[session].amount is not None
    )
    if len(baseline_amounts) != config.volume_sessions or breakout_bar.amount is None:
        return None, RejectionReason.INSUFFICIENT_HISTORY
    median_amount = _median(tuple(value for value in baseline_amounts if value is not None))
    if median_amount <= 0:
        return None, RejectionReason.INSUFFICIENT_HISTORY
    breakout_volume_ratio = breakout_bar.amount / median_amount
    if not (
        config.min_breakout_volume_ratio
        <= breakout_volume_ratio
        <= config.max_breakout_volume_ratio
    ):
        return None, RejectionReason.VOLUME_NOT_CONFIRMING

    confirmation_bar = adjusted_by_session[confirmation]
    if confirmation_bar.close <= research_upper:
        return None, RejectionReason.CONFIRMATION_FAILED
    extension_atr = (confirmation_bar.close - research_upper) / confirmation_atr
    if extension_atr > config.max_confirmation_extension_atr:
        return None, RejectionReason.OVEREXTENDED

    basic = context.basic_by_key.get((code, confirmation))
    if (
        basic is None
        or basic.free_float_turnover_rate is None
        or basic.circ_mv_ten_thousand_cny is None
    ):
        return None, RejectionReason.MISSING_DAILY_BASIC
    if (
        basic.free_float_turnover_rate < config.min_free_float_turnover_rate
        or basic.circ_mv_ten_thousand_cny < config.min_circ_mv_ten_thousand_cny
    ):
        return None, RejectionReason.ILLIQUID

    memberships = tuple(
        membership
        for membership in context.memberships_by_instrument.get(code, ())
        if membership.is_effective_on(confirmation)
    )
    if len(memberships) != 1:
        return None, RejectionReason.MISSING_INDUSTRY
    membership = memberships[0]
    industry_daily = context.sw_by_industry.get(membership.industry.value)
    strength_start = context.sessions[confirmation_index - config.relative_strength_sessions]
    if (
        industry_daily is None
        or strength_start not in industry_daily
        or confirmation not in industry_daily
    ):
        return None, RejectionReason.MISSING_INDUSTRY_HISTORY

    stock_return = _return_pct(
        adjusted_by_session[strength_start].close,
        confirmation_bar.close,
    )
    industry_return = _return_pct(
        industry_daily[strength_start].close,
        industry_daily[confirmation].close,
    )
    industry_excess = industry_return - context.market_return_pct
    stock_excess = stock_return - industry_return
    if industry_excess <= config.min_industry_excess_return_pct:
        return None, RejectionReason.INDUSTRY_NOT_STRONG
    if stock_excess <= config.min_stock_excess_return_pct:
        return None, RejectionReason.STOCK_NOT_STRONG

    confirmation_factor = factors[confirmation].factor
    return (
        SelectionCandidate(
            instrument=instrument.instrument,
            breakout_session=context.breakout_session,
            confirmation_session=confirmation,
            industry_code=membership.industry.value,
            industry_name=membership.industry_name,
            research_breakout_upper=research_upper,
            raw_breakout_upper_at_confirmation=research_upper / confirmation_factor,
            research_atr=confirmation_atr,
            consolidation_width_atr=width_atr,
            breakout_volume_ratio=breakout_volume_ratio,
            confirmation_extension_atr=extension_atr,
            free_float_turnover_rate=basic.free_float_turnover_rate,
            circ_mv_ten_thousand_cny=basic.circ_mv_ten_thousand_cny,
            stock_return_pct=stock_return,
            industry_return_pct=industry_return,
            market_return_pct=context.market_return_pct,
            industry_excess_return_pct=industry_excess,
            stock_excess_return_pct=stock_excess,
        ),
        None,
    )


def _validate_knowledge_time(request: SelectionRequest, inputs: SelectionInputs) -> None:
    collections: tuple[Iterable[_Captured], ...] = (
        inputs.daily_bars,
        inputs.adjustment_factors,
        inputs.daily_basic,
        inputs.instruments,
        inputs.calendar,
        inputs.sw_memberships,
        inputs.sw_daily,
    )
    for records in collections:
        if any(record.captured_at > request.as_of for record in records):
            raise DailySelectionError("input contains records captured after selection as_of")


def _open_sessions(inputs: SelectionInputs, confirmation: date) -> tuple[date, ...]:
    del confirmation
    return tuple(sorted({record.session for record in inputs.calendar if record.is_open}))


def _daily_by_instrument(
    records: Iterable[DailyBar], confirmation: date
) -> dict[str, dict[date, DailyBar]]:
    result: dict[str, dict[date, DailyBar]] = {}
    for record in records:
        if record.session <= confirmation:
            result.setdefault(record.instrument.value, {})[record.session] = record
    return result


def _factor_by_instrument(
    records: Iterable[AdjustmentFactor], confirmation: date
) -> dict[str, dict[date, AdjustmentFactor]]:
    result: dict[str, dict[date, AdjustmentFactor]] = {}
    for record in records:
        if record.session <= confirmation:
            result.setdefault(record.instrument.value, {})[record.session] = record
    return result


def _memberships_by_instrument(
    records: Iterable[SwIndustryMembership],
) -> dict[str, tuple[SwIndustryMembership, ...]]:
    grouped: dict[str, list[SwIndustryMembership]] = {}
    for record in records:
        grouped.setdefault(record.instrument.value, []).append(record)
    return {
        instrument: tuple(sorted(values, key=lambda item: (item.in_date, item.industry.value)))
        for instrument, values in grouped.items()
    }


def _sw_by_industry(
    records: Iterable[SwIndustryDailyBar], confirmation: date
) -> dict[str, dict[date, SwIndustryDailyBar]]:
    result: dict[str, dict[date, SwIndustryDailyBar]] = {}
    for record in records:
        if record.session <= confirmation:
            result.setdefault(record.industry.value, {})[record.session] = record
    return result


def _market_summary(
    config: SelectionConfig,
    sessions: tuple[date, ...],
    confirmation_index: int,
    daily: dict[str, dict[date, DailyBar]],
    factors: dict[str, dict[date, AdjustmentFactor]],
) -> tuple[MarketSummary, Decimal]:
    if confirmation_index < max(config.relative_strength_sessions, config.volume_sessions):
        raise DailySelectionError("insufficient market history for configured screening windows")
    confirmation = sessions[confirmation_index]
    previous = sessions[confirmation_index - 1]
    strength_start = sessions[confirmation_index - config.relative_strength_sessions]
    returns: list[Decimal] = []
    daily_returns: list[Decimal] = []
    for instrument, instrument_daily in daily.items():
        instrument_factors = factors.get(instrument)
        if instrument_factors is None:
            continue
        required = (strength_start, previous, confirmation)
        if any(
            session not in instrument_daily or session not in instrument_factors
            for session in required
        ):
            continue
        start_close = (
            instrument_daily[strength_start].close * instrument_factors[strength_start].factor
        )
        previous_close = instrument_daily[previous].close * instrument_factors[previous].factor
        end_close = instrument_daily[confirmation].close * instrument_factors[confirmation].factor
        returns.append(_return_pct(start_close, end_close))
        daily_returns.append(_return_pct(previous_close, end_close))
    if not returns or not daily_returns:
        raise DailySelectionError("no complete cross-sectional observations for market summary")

    market_return = _median(tuple(returns))
    median_daily_return = _median(tuple(daily_returns))
    advancing = Decimal(sum(value > 0 for value in daily_returns)) / Decimal(len(daily_returns))
    turnover_ratio = _market_turnover_ratio(
        daily,
        sessions,
        confirmation_index,
        config.volume_sessions,
    )
    if (
        advancing >= config.optimistic_breadth_min
        and median_daily_return >= config.optimistic_median_return_pct_min
    ):
        regime = MarketRegime.OPTIMISTIC
    elif (
        advancing <= config.cautious_breadth_max
        or median_daily_return <= config.cautious_median_return_pct_max
    ):
        regime = MarketRegime.CAUTIOUS
    else:
        regime = MarketRegime.NEUTRAL
    return (
        MarketSummary(
            regime=regime,
            advancing_fraction=advancing,
            median_return_pct=median_daily_return,
            turnover_amount_ratio=turnover_ratio,
            observed_instruments=len(daily_returns),
        ),
        market_return,
    )


def _market_turnover_ratio(
    daily: dict[str, dict[date, DailyBar]],
    sessions: tuple[date, ...],
    confirmation_index: int,
    window: int,
) -> Decimal | None:
    totals: list[Decimal] = []
    for session in sessions[confirmation_index - window : confirmation_index + 1]:
        values = tuple(
            bar.turnover_thousand_cny
            for instrument_daily in daily.values()
            if (bar := instrument_daily.get(session)) is not None
            and bar.turnover_thousand_cny is not None
        )
        if not values:
            return None
        totals.append(sum(values, start=Decimal("0")))
    baseline = _median(tuple(totals[:-1]))
    return totals[-1] / baseline if baseline > 0 else None


def _adjusted_bar(bar: DailyBar, factor: AdjustmentFactor) -> _AdjustedBar:
    if bar.business_key != factor.business_key:
        raise DailySelectionError("daily bar and adjustment factor keys do not match")
    return _AdjustedBar(
        session=bar.session,
        open=bar.open * factor.factor,
        high=bar.high * factor.factor,
        low=bar.low * factor.factor,
        close=bar.close * factor.factor,
        amount=bar.turnover_thousand_cny,
    )


def _wilder_atr(bars: Sequence[_AdjustedBar], period: int) -> dict[date, Decimal]:
    if len(bars) <= period:
        return {}
    true_ranges = tuple(
        max(
            current.high - current.low,
            abs(current.high - previous.close),
            abs(current.low - previous.close),
        )
        for previous, current in pairwise(bars)
    )
    if len(true_ranges) < period:
        return {}
    atr = sum(true_ranges[:period], start=Decimal("0")) / Decimal(period)
    result = {bars[period].session: atr}
    for offset, true_range in enumerate(true_ranges[period:], start=period + 1):
        atr = (atr * Decimal(period - 1) + true_range) / Decimal(period)
        result[bars[offset].session] = atr
    return result


def _is_active_on(instrument: Instrument, session: date) -> bool:
    return (
        instrument.list_date is not None
        and instrument.list_date <= session
        and (instrument.delist_date is None or session < instrument.delist_date)
    )


def _listing_session_count(
    instrument: Instrument,
    sessions: Sequence[date],
    confirmation: date,
) -> int:
    if instrument.list_date is None:
        return 0
    return sum(instrument.list_date <= session <= confirmation for session in sessions)


def _return_pct(start: Decimal, end: Decimal) -> Decimal:
    if start <= 0:
        raise DailySelectionError("return start value must be positive")
    return (end / start - Decimal("1")) * ONE_HUNDRED


def _median(values: tuple[Decimal, ...]) -> Decimal:
    if not values:
        raise DailySelectionError("cannot calculate a median from no values")
    ordered = sorted(values)
    midpoint = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[midpoint]
    return (ordered[midpoint - 1] + ordered[midpoint]) / Decimal("2")
