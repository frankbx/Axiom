"""Offline tests for the Tushare single-source data MVP."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Final

import pytest

from axiom.data.models import (
    CalendarRequest,
    DataRequest,
    DataSource,
    InstrumentId,
    InstrumentRequest,
)
from axiom.data.service import DataIngestionService
from axiom.data.storage import ParquetSnapshotStore
from axiom.data.tushare import (
    CALENDAR_FIELDS,
    DAILY_FIELDS,
    INSTRUMENT_FIELDS,
    TushareDailyBarProvider,
    TushareResponse,
    TushareResponseError,
    load_tushare_token,
)
from axiom.data.validation import DataValidationError, validate_daily_bars

FIXED_NOW: Final[datetime] = datetime(2026, 8, 26, 8, 0, tzinfo=UTC)


class FixedClock:
    """Deterministic clock used by provider and ingestion tests."""

    def now(self) -> datetime:
        return FIXED_NOW


class FakeTushareClient:
    """In-memory Tushare client that never opens a network connection."""

    def __init__(
        self,
        rows: Sequence[Sequence[object]],
        responses: Mapping[str, Sequence[Sequence[object]]] | None = None,
    ) -> None:
        self.rows = tuple(tuple(row) for row in rows)
        self.responses = {
            name: tuple(tuple(row) for row in values) for name, values in (responses or {}).items()
        }
        self.requests: list[tuple[str, Mapping[str, str], tuple[str, ...]]] = []

    def query(
        self,
        api_name: str,
        params: Mapping[str, str],
        fields: Sequence[str],
    ) -> TushareResponse:
        normalized_fields = tuple(fields)
        self.requests.append((api_name, params, normalized_fields))
        response_key = (
            f"{api_name}:{params['list_status']}" if "list_status" in params else api_name
        )
        return TushareResponse(
            request_id="fake-request-1",
            fields=normalized_fields,
            items=self.responses.get(response_key, self.responses.get(api_name, self.rows)),
            payload=b'{"code": 0, "data": {"fields": [], "items": []}}',
        )


class FakeSdkFrame:
    """Small DataFrame-shaped object for testing the SDK boundary."""

    def __init__(self, rows: Sequence[Mapping[str, object]]) -> None:
        self._rows = tuple(rows)

    def to_dict(self, orient: str) -> list[Mapping[str, object]]:
        assert orient == "records"
        return list(self._rows)


class FakeSdkApi:
    """Fake object returned by ``tushare.pro_api``."""

    def query(self, api_name: str, fields: str, **params: str) -> FakeSdkFrame:
        assert api_name == "daily"
        assert fields == ",".join(DAILY_FIELDS)
        assert params["ts_code"] == "000001.SZ"
        return FakeSdkFrame(
            (
                {
                    "ts_code": "000001.SZ",
                    "trade_date": "20240102",
                    "open": "10.00",
                    "high": "10.50",
                    "low": "9.90",
                    "close": "10.20",
                    "pre_close": "9.80",
                    "change": "0.40",
                    "pct_chg": "4.08",
                    "vol": "1234",
                    "amount": "5678.901",
                },
            )
        )


class FakeTushareModule:
    """Fake module exposing the SDK's ``pro_api`` constructor."""

    def pro_api(self, token: str) -> FakeSdkApi:
        assert token == "test-token"
        return FakeSdkApi()


def _request() -> DataRequest:
    return DataRequest(
        start_session=date(2024, 1, 1),
        end_session=date(2024, 1, 31),
        instruments=(InstrumentId("000001.SZ"),),
        as_of=FIXED_NOW,
        request_id="test-request-1",
    )


def _row(session: str = "20240102") -> tuple[object, ...]:
    return (
        "000001.SZ",
        session,
        "10.00",
        "10.50",
        "9.90",
        "10.20",
        "9.80",
        "0.40",
        "4.08",
        "1234",
        "5678.901",
    )


def test_tushare_provider_normalizes_unadjusted_daily_bar() -> None:
    client = FakeTushareClient((_row(),))
    result = TushareDailyBarProvider(client, FixedClock()).fetch_daily_bars(_request())

    assert len(result.records) == 1
    bar = result.records[0]
    assert bar.instrument.value == "000001.SZ"
    assert bar.session == date(2024, 1, 2)
    assert str(bar.close) == "10.20"
    assert bar.volume_lots == 1234
    assert str(bar.turnover_thousand_cny) == "5678.901"
    assert bar.source is DataSource.TUSHARE
    assert result.raw_responses[0].source is DataSource.TUSHARE
    assert client.requests[0][0] == "daily"
    assert client.requests[0][2] == DAILY_FIELDS


def test_sdk_client_converts_dataframe_at_the_adapter_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import axiom.data.tushare as tushare_adapter

    monkeypatch.setattr(tushare_adapter, "_tushare", FakeTushareModule())
    from axiom.data.tushare import SdkTushareClient

    response = SdkTushareClient("test-token").query(
        "daily",
        {"ts_code": "000001.SZ"},
        DAILY_FIELDS,
    )

    assert response.fields == DAILY_FIELDS
    assert response.items[0][0] == "000001.SZ"
    assert response.request_id.startswith("sdk-")


def test_tushare_provider_rejects_fractional_lot_volume() -> None:
    row = list(_row())
    row[9] = "1234.5"
    client = FakeTushareClient((tuple(row),))

    with pytest.raises(TushareResponseError, match="vol must be an integer"):
        TushareDailyBarProvider(client, FixedClock()).fetch_daily_bars(_request())


def test_token_loader_strips_only_the_explicit_token_file(tmp_path: Path) -> None:
    token_file = tmp_path / "tushare.token"
    token_file.write_text("  test-token\n", encoding="utf-8")

    assert load_tushare_token(token_file) == "test-token"


def test_tushare_provider_fetches_instruments_and_calendar() -> None:
    client = FakeTushareClient(
        (),
        responses={
            "stock_basic:L": (("000001.SZ", "PingAn", "MAIN", "L", "19910403", "", "SZ"),),
            "stock_basic:D": (
                ("000002.SZ", "Delisted", "MAIN", "D", "19910129", "20240131", "SZ"),
            ),
            "stock_basic:P": (),
            "trade_cal": (("SSE", "20240102", 1, "20231229"),),
        },
    )
    provider = TushareDailyBarProvider(client, FixedClock())
    instrument_result = provider.fetch_instruments(
        InstrumentRequest(as_of=FIXED_NOW, request_id="instrument-request")
    )
    calendar_result = provider.fetch_calendar(
        CalendarRequest(
            exchange="SSE",
            start_session=date(2024, 1, 1),
            end_session=date(2024, 1, 31),
            as_of=FIXED_NOW,
            request_id="calendar-request",
        )
    )

    assert instrument_result.records[0].name == "PingAn"
    assert instrument_result.records[1].list_status == "D"
    assert instrument_result.raw_responses[0].dataset.value == "instrument_master"
    assert calendar_result.records[0].is_open is True
    assert calendar_result.records[0].pretrade_session == date(2023, 12, 29)
    assert calendar_result.raw_responses[0].dataset.value == "trading_calendar"
    assert client.requests[0][2] == INSTRUMENT_FIELDS
    assert client.requests[3][2] == CALENDAR_FIELDS


def test_instrument_and_calendar_snapshots_round_trip(tmp_path: Path) -> None:
    client = FakeTushareClient(
        (),
        responses={
            "stock_basic:L": (("000001.SZ", "PingAn", "MAIN", "L", "19910403", "", "SZ"),),
            "stock_basic:D": (
                ("000002.SZ", "Delisted", "MAIN", "D", "19910129", "20240131", "SZ"),
            ),
            "stock_basic:P": (),
            "trade_cal": (("SSE", "20240102", 1, "20231229"),),
        },
    )
    provider = TushareDailyBarProvider(client, FixedClock())
    store = ParquetSnapshotStore(tmp_path)
    service = DataIngestionService(provider, store, FixedClock())

    instrument_manifest = service.ingest_instruments(
        InstrumentRequest(as_of=FIXED_NOW, request_id="instrument-request")
    )
    calendar_manifest = service.ingest_calendar(
        CalendarRequest(
            exchange="SSE",
            start_session=date(2024, 1, 1),
            end_session=date(2024, 1, 31),
            as_of=FIXED_NOW,
            request_id="calendar-request",
        )
    )

    assert (
        store.load_instruments(instrument_manifest.snapshot_id)[0].instrument.value == "000001.SZ"
    )
    assert store.load_calendar(calendar_manifest.snapshot_id)[0].session == date(2024, 1, 2)


def test_validation_rejects_duplicate_daily_bar() -> None:
    provider = TushareDailyBarProvider(FakeTushareClient((_row(), _row())), FixedClock())
    result = provider.fetch_daily_bars(_request())

    with pytest.raises(DataValidationError, match="duplicate daily bar"):
        validate_daily_bars(_request(), result.records)


def test_ingestion_publishes_and_replays_an_immutable_snapshot(tmp_path: Path) -> None:
    provider = TushareDailyBarProvider(FakeTushareClient((_row(),)), FixedClock())
    store = ParquetSnapshotStore(tmp_path)
    service = DataIngestionService(provider, store, FixedClock())

    first = service.ingest(_request())
    second = service.ingest(_request())

    assert first.snapshot_id == second.snapshot_id
    assert first.record_count == 1
    assert (tmp_path / "manifests" / f"{first.snapshot_id}.json").exists()
    assert (tmp_path / "normalized" / "daily_bar" / f"{first.snapshot_id}.parquet").exists()
    assert (
        len(list((tmp_path / "raw" / "tushare" / "daily_bar" / first.snapshot_id).glob("*.json")))
        == 1
    )

    records = store.load_daily_bars(first.snapshot_id, instruments=("000001.SZ",))
    assert len(records) == 1
    assert str(records[0].close) == "10.20"
