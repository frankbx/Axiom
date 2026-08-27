"""Validation for normalized market-data records."""

from __future__ import annotations

from collections.abc import Iterable
from itertools import pairwise

from axiom.data.models import (
    AdjustmentFactor,
    CalendarRequest,
    DailyBar,
    DailyBasic,
    DataRequest,
    Instrument,
    SwDailyRequest,
    SwIndustryDailyBar,
    SwIndustryMembership,
    TradingCalendarRecord,
)


class DataValidationError(ValueError):
    """Raised when normalized data cannot safely enter a snapshot."""


def validate_daily_bars(request: DataRequest, records: Iterable[DailyBar]) -> tuple[DailyBar, ...]:
    """Validate, de-duplicate-check, and deterministically sort daily bars."""

    ordered = tuple(sorted(records, key=lambda record: record.business_key))
    seen: set[tuple[str, object]] = set()
    requested = {instrument.value for instrument in request.instruments}
    for record in ordered:
        if record.business_key in seen:
            raise DataValidationError(f"duplicate daily bar: {record.business_key}")
        seen.add(record.business_key)
        if record.instrument.value not in requested:
            raise DataValidationError(f"unexpected instrument: {record.instrument}")
        if not request.start_session <= record.session <= request.end_session:
            raise DataValidationError(f"daily bar outside request range: {record.business_key}")
    return ordered


def validate_instruments(records: Iterable[Instrument]) -> tuple[Instrument, ...]:
    """Validate and sort an instrument master snapshot."""

    ordered = tuple(sorted(records, key=lambda record: record.instrument.value))
    seen: set[str] = set()
    for record in ordered:
        key = record.instrument.value
        if key in seen:
            raise DataValidationError(f"duplicate instrument: {key}")
        seen.add(key)
    return ordered


def validate_calendar(
    request: CalendarRequest,
    records: Iterable[TradingCalendarRecord],
) -> tuple[TradingCalendarRecord, ...]:
    """Validate and sort one exchange calendar range."""

    ordered = tuple(sorted(records, key=lambda record: record.business_key))
    seen: set[tuple[str, object]] = set()
    for record in ordered:
        if record.business_key in seen:
            raise DataValidationError(f"duplicate calendar record: {record.business_key}")
        seen.add(record.business_key)
        if record.exchange.upper() != request.exchange.upper():
            raise DataValidationError(f"unexpected exchange: {record.exchange}")
        if not request.start_session <= record.session <= request.end_session:
            raise DataValidationError(
                f"calendar record outside request range: {record.business_key}"
            )
    return ordered


def validate_adjustment_factors(
    request: DataRequest, records: Iterable[AdjustmentFactor]
) -> tuple[AdjustmentFactor, ...]:
    """Validate adjustment factors against their requested instruments and range."""

    ordered = tuple(sorted(records, key=lambda record: record.business_key))
    _validate_instrument_session_records(request, ordered, "adjustment factor")
    return ordered


def validate_daily_basic(
    request: DataRequest, records: Iterable[DailyBasic]
) -> tuple[DailyBasic, ...]:
    """Validate daily-basic records against their requested instruments and range."""

    ordered = tuple(sorted(records, key=lambda record: record.business_key))
    _validate_instrument_session_records(request, ordered, "daily basic")
    return ordered


def validate_sw_memberships(
    records: Iterable[SwIndustryMembership],
) -> tuple[SwIndustryMembership, ...]:
    """Validate deterministic, non-overlapping level-one Shenwan memberships."""

    ordered = tuple(
        sorted(
            records,
            key=lambda record: (
                record.instrument.value,
                record.in_date,
                record.industry.value,
            ),
        )
    )
    seen: set[tuple[str, str, object]] = set()
    by_instrument: dict[str, list[SwIndustryMembership]] = {}
    for record in ordered:
        if record.business_key in seen:
            raise DataValidationError(f"duplicate Shenwan membership: {record.business_key}")
        seen.add(record.business_key)
        by_instrument.setdefault(record.instrument.value, []).append(record)

    for instrument, memberships in by_instrument.items():
        for previous, current in pairwise(memberships):
            if previous.out_date is None or current.in_date < previous.out_date:
                raise DataValidationError(f"overlapping Shenwan memberships: {instrument}")
    return ordered


def validate_sw_daily(
    request: SwDailyRequest, records: Iterable[SwIndustryDailyBar]
) -> tuple[SwIndustryDailyBar, ...]:
    """Validate Shenwan daily bars against the requested industries and range."""

    ordered = tuple(sorted(records, key=lambda record: record.business_key))
    seen: set[tuple[str, object]] = set()
    requested = {industry.value for industry in request.industries}
    for record in ordered:
        if record.business_key in seen:
            raise DataValidationError(f"duplicate Shenwan daily bar: {record.business_key}")
        seen.add(record.business_key)
        if record.industry.value not in requested:
            raise DataValidationError(f"unexpected Shenwan industry: {record.industry}")
        if not request.start_session <= record.session <= request.end_session:
            raise DataValidationError(
                f"Shenwan daily bar outside request range: {record.business_key}"
            )
    return ordered


def _validate_instrument_session_records(
    request: DataRequest,
    records: Iterable[AdjustmentFactor | DailyBasic],
    label: str,
) -> None:
    seen: set[tuple[str, object]] = set()
    requested = {instrument.value for instrument in request.instruments}
    for record in records:
        if record.business_key in seen:
            raise DataValidationError(f"duplicate {label}: {record.business_key}")
        seen.add(record.business_key)
        if record.instrument.value not in requested:
            raise DataValidationError(f"unexpected instrument in {label}: {record.instrument}")
        if not request.start_session <= record.session <= request.end_session:
            raise DataValidationError(f"{label} outside request range: {record.business_key}")
