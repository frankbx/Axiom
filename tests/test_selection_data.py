"""Offline ingestion tests for data required by the daily screener."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Final

import pytest

from axiom.data.models import (
    DataRequest,
    DataSource,
    IndustryCode,
    InstrumentId,
    SwDailyRequest,
    SwIndustryMembership,
    SwMembershipRequest,
)
from axiom.data.service import DataIngestionService
from axiom.data.storage import ParquetSnapshotStore
from axiom.data.tushare import (
    ADJUSTMENT_FACTOR_FIELDS,
    DAILY_BASIC_FIELDS,
    SW_DAILY_FIELDS,
    SW_MEMBERSHIP_FIELDS,
    TushareDailyBarProvider,
    TushareResponse,
)
from axiom.data.validation import DataValidationError, validate_sw_memberships

FIXED_NOW: Final[datetime] = datetime(2026, 8, 26, 8, 0, tzinfo=UTC)


class FixedClock:
    def now(self) -> datetime:
        return FIXED_NOW


class SelectionDataClient:
    """Small parameter-aware Tushare fake with no network access."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, Mapping[str, str], tuple[str, ...]]] = []

    def query(
        self,
        api_name: str,
        params: Mapping[str, str],
        fields: Sequence[str],
    ) -> TushareResponse:
        normalized_fields = tuple(fields)
        self.requests.append((api_name, params, normalized_fields))
        items = self._items(api_name, params)
        return TushareResponse(
            request_id=f"{api_name}-{len(self.requests)}",
            fields=normalized_fields,
            items=items,
            payload=b'{"code":0}',
        )

    def _items(self, api_name: str, params: Mapping[str, str]) -> tuple[tuple[object, ...], ...]:
        if api_name == "adj_factor":
            return (("000001.SZ", "20240102", "1.2345"),)
        if api_name == "daily_basic":
            return (
                (
                    "000001.SZ",
                    "20240102",
                    "10.20",
                    "1.2",
                    "1.8",
                    "100000",
                    "80000",
                    "60000",
                    "500000",
                    "300000",
                ),
            )
        if api_name == "index_member_all" and params["is_new"] == "Y":
            return (
                (
                    "801780.SI",
                    "银行",
                    "801782.SI",
                    "股份制银行",
                    "857821.SI",
                    "股份制银行",
                    "000001.SZ",
                    "平安银行",
                    "20211213",
                    "",
                    "Y",
                ),
            )
        if api_name == "index_member_all":
            return ()
        if api_name == "sw_daily":
            return (
                (
                    "801780.SI",
                    "20240102",
                    "银行",
                    "1000",
                    "990",
                    "1020",
                    "1010",
                    "10",
                    "1.0",
                    "10000",
                    "20000",
                ),
            )
        raise AssertionError(f"unexpected API: {api_name}")


def test_provider_normalizes_all_selection_reference_datasets() -> None:
    client = SelectionDataClient()
    provider = TushareDailyBarProvider(client, FixedClock())

    factors = provider.fetch_adjustment_factors(_data_request())
    basics = provider.fetch_daily_basic(_data_request())
    memberships = provider.fetch_sw_memberships(
        SwMembershipRequest(as_of=FIXED_NOW, request_id="members")
    )
    sw_daily = provider.fetch_sw_daily(_sw_request())

    assert str(factors.records[0].factor) == "1.2345"
    assert str(basics.records[0].free_float_turnover_rate) == "1.8"
    assert memberships.records[0].industry.value == "801780.SI"
    assert memberships.records[0].is_current is True
    assert str(sw_daily.records[0].close) == "1010"
    assert client.requests[0][2] == ADJUSTMENT_FACTOR_FIELDS
    assert client.requests[1][2] == DAILY_BASIC_FIELDS
    assert client.requests[2][2] == SW_MEMBERSHIP_FIELDS
    assert client.requests[4][2] == SW_DAILY_FIELDS


def test_selection_reference_snapshots_round_trip_and_are_idempotent(tmp_path: Path) -> None:
    provider = TushareDailyBarProvider(SelectionDataClient(), FixedClock())
    store = ParquetSnapshotStore(tmp_path)
    service = DataIngestionService(provider, store, FixedClock())

    factor_manifest = service.ingest_adjustment_factors(_data_request())
    factor_repeat = service.ingest_adjustment_factors(_data_request())
    basic_manifest = service.ingest_daily_basic(_data_request())
    member_manifest = service.ingest_sw_memberships(
        SwMembershipRequest(as_of=FIXED_NOW, request_id="members")
    )
    sw_manifest = service.ingest_sw_daily(_sw_request())

    assert factor_manifest.snapshot_id == factor_repeat.snapshot_id
    assert str(store.load_adjustment_factors(factor_manifest.snapshot_id)[0].factor) == "1.2345"
    assert store.load_daily_basic(basic_manifest.snapshot_id)[0].instrument.value == "000001.SZ"
    assert store.load_sw_memberships(member_manifest.snapshot_id)[0].industry_name == "银行"
    assert store.load_sw_daily(sw_manifest.snapshot_id)[0].industry.value == "801780.SI"


def test_cross_section_request_queries_by_session_and_filters_unrequested_rows() -> None:
    client = CrossSectionClient()
    provider = TushareDailyBarProvider(client, FixedClock())
    request = DataRequest(
        start_session=date(2024, 1, 2),
        end_session=date(2024, 1, 2),
        instruments=(
            InstrumentId("000001.SZ"),
            InstrumentId("000002.SZ"),
        ),
        as_of=FIXED_NOW,
        request_id="cross-section",
    )

    result = provider.fetch_adjustment_factors(request)

    assert client.params == {"trade_date": "20240102"}
    assert tuple(record.instrument.value for record in result.records) == (
        "000001.SZ",
        "000002.SZ",
    )


def test_membership_out_date_is_exclusive_and_overlaps_are_rejected() -> None:
    first = _membership("801780.SI", date(2020, 1, 1), date(2021, 1, 1))
    second = _membership("801790.SI", date(2021, 1, 1), None)

    validated = validate_sw_memberships((second, first))

    assert first.is_effective_on(date(2020, 12, 31)) is True
    assert first.is_effective_on(date(2021, 1, 1)) is False
    assert validated == (first, second)

    overlapping = _membership("801790.SI", date(2020, 12, 31), None)
    with pytest.raises(DataValidationError, match="overlapping"):
        validate_sw_memberships((first, overlapping))


def test_market_observation_request_rejects_sessions_after_as_of() -> None:
    with pytest.raises(ValueError, match="after as_of"):
        DataRequest(
            start_session=date(2026, 8, 26),
            end_session=date(2026, 8, 27),
            instruments=(InstrumentId("000001.SZ"),),
            as_of=FIXED_NOW,
            request_id="future-data",
        )


class CrossSectionClient:
    def __init__(self) -> None:
        self.params: Mapping[str, str] = {}

    def query(
        self,
        api_name: str,
        params: Mapping[str, str],
        fields: Sequence[str],
    ) -> TushareResponse:
        assert api_name == "adj_factor"
        self.params = params
        return TushareResponse(
            request_id="cross-section",
            fields=tuple(fields),
            items=(
                ("000001.SZ", "20240102", "1"),
                ("000002.SZ", "20240102", "1"),
                ("000003.SZ", "20240102", "1"),
            ),
            payload=b"{}",
        )


def _data_request() -> DataRequest:
    return DataRequest(
        start_session=date(2024, 1, 1),
        end_session=date(2024, 1, 31),
        instruments=(InstrumentId("000001.SZ"),),
        as_of=FIXED_NOW,
        request_id="selection-data",
    )


def _sw_request() -> SwDailyRequest:
    return SwDailyRequest(
        start_session=date(2024, 1, 1),
        end_session=date(2024, 1, 31),
        industries=(IndustryCode("801780.SI"),),
        as_of=FIXED_NOW,
        request_id="sw-daily",
    )


def _membership(
    industry: str,
    in_date: date,
    out_date: date | None,
) -> SwIndustryMembership:
    return SwIndustryMembership(
        instrument=InstrumentId("000001.SZ"),
        industry=IndustryCode(industry),
        industry_name=industry,
        in_date=in_date,
        out_date=out_date,
        is_current=out_date is None,
        source=DataSource.TUSHARE,
        captured_at=FIXED_NOW,
        source_record_id=f"000001.SZ:{industry}:{in_date.isoformat()}",
    )
