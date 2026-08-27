"""Immutable Parquet snapshot storage for normalized daily bars."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable, Sequence
from contextlib import suppress
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol, cast

# PyArrow does not currently ship complete Pyright stubs. Keep the untyped surface limited to this
# storage adapter; all records crossing its boundary remain fully typed Axiom models.
# pyright: reportMissingTypeStubs=false
import pyarrow as _pyarrow
import pyarrow.parquet as _parquet

from axiom.data.models import (
    AdjustmentFactor,
    CalendarRequest,
    DailyBar,
    DailyBasic,
    DataRequest,
    DatasetKind,
    DataSource,
    IndustryCode,
    Instrument,
    InstrumentId,
    InstrumentRequest,
    RawResponse,
    SnapshotManifest,
    SwDailyRequest,
    SwIndustryDailyBar,
    SwIndustryMembership,
    SwMembershipRequest,
    TradingCalendarRecord,
)
from axiom.data.ports import SnapshotStore

pa: Any = _pyarrow
pq: Any = _parquet


class _CapturedRecord(Protocol):
    @property
    def captured_at(self) -> datetime: ...


class SnapshotNotFoundError(FileNotFoundError):
    """Raised when a requested snapshot manifest does not exist."""


class ParquetSnapshotStore(SnapshotStore):
    """Store raw responses, normalized Parquet, and manifests under one data root."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def publish(
        self,
        request: DataRequest,
        records: Sequence[DailyBar],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        ordered = tuple(sorted(records, key=lambda record: record.business_key))
        canonical = json.dumps(
            {
                "dataset": DatasetKind.DAILY_BAR.value,
                "as_of": request.as_of.astimezone(UTC).isoformat(),
                "start_session": request.start_session.isoformat(),
                "end_session": request.end_session.isoformat(),
                "records": [_record_json(record) for record in ordered],
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        content_hash = hashlib.sha256(canonical).hexdigest()
        snapshot_id = content_hash[:20]
        manifest = SnapshotManifest(
            snapshot_id=snapshot_id,
            dataset=DatasetKind.DAILY_BAR,
            as_of=request.as_of.astimezone(UTC),
            start_session=request.start_session,
            end_session=request.end_session,
            source=DataSource.TUSHARE,
            schema_version=ordered[0].schema_version if ordered else 1,
            record_count=len(ordered),
            content_hash=content_hash,
            request_ids=tuple(response.request_id for response in raw_responses),
            created_at=created_at.astimezone(UTC),
        )
        manifest_path = self._manifest_path(snapshot_id)
        if manifest_path.exists():
            return self.load_manifest(snapshot_id)

        parquet_path = self._parquet_path(snapshot_id)
        raw_dir = self._raw_dir(snapshot_id)
        self._root.mkdir(parents=True, exist_ok=True)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        parquet_path.parent.mkdir(parents=True, exist_ok=True)
        raw_dir.mkdir(parents=True, exist_ok=True)
        try:
            _atomic_parquet_write(parquet_path, ordered)
            for index, response in enumerate(raw_responses):
                raw_path = raw_dir / f"{index:04d}-{_safe_name(response.request_id)}.json"
                _atomic_bytes_write(raw_path, response.payload)
            _atomic_text_write(
                manifest_path,
                json.dumps(_manifest_json(manifest), ensure_ascii=False, indent=2) + "\n",
            )
        except Exception:
            _remove_if_exists(parquet_path)
            _remove_tree_if_exists(raw_dir)
            _remove_if_exists(manifest_path)
            raise
        return manifest

    def publish_instruments(
        self,
        request: InstrumentRequest,
        records: Sequence[Instrument],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        """Publish an immutable instrument-master Parquet snapshot."""

        ordered = tuple(sorted(records, key=lambda record: record.instrument.value))
        return self._publish_generic(
            dataset=DatasetKind.INSTRUMENT_MASTER,
            as_of=request.as_of,
            start_session=None,
            end_session=None,
            source=DataSource.TUSHARE,
            schema_version=ordered[0].schema_version if ordered else 1,
            request_ids=tuple(response.request_id for response in raw_responses),
            raw_responses=raw_responses,
            records_for_hash=[_instrument_json(record) for record in ordered],
            rows=_instrument_rows(ordered),
            schema=_instrument_schema(),
            created_at=created_at,
        )

    def publish_calendar(
        self,
        request: CalendarRequest,
        records: Sequence[TradingCalendarRecord],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        """Publish an immutable trading-calendar Parquet snapshot."""

        ordered = tuple(sorted(records, key=lambda record: record.business_key))
        return self._publish_generic(
            dataset=DatasetKind.TRADING_CALENDAR,
            as_of=request.as_of,
            start_session=request.start_session,
            end_session=request.end_session,
            source=DataSource.TUSHARE,
            schema_version=ordered[0].schema_version if ordered else 1,
            request_ids=tuple(response.request_id for response in raw_responses),
            raw_responses=raw_responses,
            records_for_hash=[_calendar_json(record) for record in ordered],
            rows=_calendar_rows(ordered),
            schema=_calendar_schema(),
            created_at=created_at,
        )

    def publish_adjustment_factors(
        self,
        request: DataRequest,
        records: Sequence[AdjustmentFactor],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        ordered = tuple(sorted(records, key=lambda record: record.business_key))
        return self._publish_generic(
            dataset=DatasetKind.ADJUSTMENT_FACTOR,
            as_of=request.as_of,
            start_session=request.start_session,
            end_session=request.end_session,
            source=DataSource.TUSHARE,
            schema_version=ordered[0].schema_version if ordered else 1,
            request_ids=tuple(response.request_id for response in raw_responses),
            raw_responses=raw_responses,
            records_for_hash=[_adjustment_factor_json(record) for record in ordered],
            rows=_rows_with_capture(ordered, _adjustment_factor_json),
            schema=_adjustment_factor_schema(),
            created_at=created_at,
        )

    def publish_daily_basic(
        self,
        request: DataRequest,
        records: Sequence[DailyBasic],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        ordered = tuple(sorted(records, key=lambda record: record.business_key))
        return self._publish_generic(
            dataset=DatasetKind.DAILY_BASIC,
            as_of=request.as_of,
            start_session=request.start_session,
            end_session=request.end_session,
            source=DataSource.TUSHARE,
            schema_version=ordered[0].schema_version if ordered else 1,
            request_ids=tuple(response.request_id for response in raw_responses),
            raw_responses=raw_responses,
            records_for_hash=[_daily_basic_json(record) for record in ordered],
            rows=_rows_with_capture(ordered, _daily_basic_json),
            schema=_daily_basic_schema(),
            created_at=created_at,
        )

    def publish_sw_memberships(
        self,
        request: SwMembershipRequest,
        records: Sequence[SwIndustryMembership],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        ordered = tuple(sorted(records, key=lambda record: record.business_key))
        return self._publish_generic(
            dataset=DatasetKind.SW_INDUSTRY_MEMBERSHIP,
            as_of=request.as_of,
            start_session=None,
            end_session=None,
            source=DataSource.TUSHARE,
            schema_version=ordered[0].schema_version if ordered else 1,
            request_ids=tuple(response.request_id for response in raw_responses),
            raw_responses=raw_responses,
            records_for_hash=[_sw_membership_json(record) for record in ordered],
            rows=_rows_with_capture(ordered, _sw_membership_json),
            schema=_sw_membership_schema(),
            created_at=created_at,
        )

    def publish_sw_daily(
        self,
        request: SwDailyRequest,
        records: Sequence[SwIndustryDailyBar],
        raw_responses: Sequence[RawResponse],
        created_at: datetime,
    ) -> SnapshotManifest:
        ordered = tuple(sorted(records, key=lambda record: record.business_key))
        return self._publish_generic(
            dataset=DatasetKind.SW_INDUSTRY_DAILY,
            as_of=request.as_of,
            start_session=request.start_session,
            end_session=request.end_session,
            source=DataSource.TUSHARE,
            schema_version=ordered[0].schema_version if ordered else 1,
            request_ids=tuple(response.request_id for response in raw_responses),
            raw_responses=raw_responses,
            records_for_hash=[_sw_daily_json(record) for record in ordered],
            rows=_rows_with_capture(ordered, _sw_daily_json),
            schema=_sw_daily_schema(),
            created_at=created_at,
        )

    def load_manifest(self, snapshot_id: str) -> SnapshotManifest:
        path = self._manifest_path(snapshot_id)
        if not path.exists():
            raise SnapshotNotFoundError(f"Snapshot not found: {snapshot_id}")
        parsed: object = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError(f"Malformed snapshot manifest: {path}")
        return _manifest_from_json(cast(dict[str, object], parsed))

    def load_daily_bars(
        self,
        snapshot_id: str,
        instruments: Sequence[str] | None = None,
        start_session: date | None = None,
        end_session: date | None = None,
    ) -> tuple[DailyBar, ...]:
        self.load_manifest(snapshot_id)
        path = self._parquet_path(snapshot_id)
        if not path.exists():
            raise SnapshotNotFoundError(f"Snapshot data not found: {snapshot_id}")
        table = pq.read_table(path)
        rows = cast(list[dict[str, object]], table.to_pylist())
        requested = set(instruments) if instruments is not None else None
        records = tuple(
            _record_from_row(row)
            for row in rows
            if (requested is None or row["instrument"] in requested)
            and (start_session is None or _date_value(row["session"]) >= start_session)
            and (end_session is None or _date_value(row["session"]) <= end_session)
        )
        return tuple(sorted(records, key=lambda record: record.business_key))

    def load_instruments(self, snapshot_id: str) -> tuple[Instrument, ...]:
        """Load instrument records from an explicit snapshot."""

        manifest = self.load_manifest(snapshot_id)
        if manifest.dataset is not DatasetKind.INSTRUMENT_MASTER:
            raise ValueError(f"Snapshot is not an instrument master: {snapshot_id}")
        path = self._parquet_path(snapshot_id, DatasetKind.INSTRUMENT_MASTER)
        if not path.exists():
            raise SnapshotNotFoundError(f"Snapshot data not found: {snapshot_id}")
        rows = cast(list[dict[str, object]], pq.read_table(path).to_pylist())
        return tuple(
            sorted(
                (_instrument_from_row(row) for row in rows), key=lambda item: item.instrument.value
            )
        )

    def load_calendar(self, snapshot_id: str) -> tuple[TradingCalendarRecord, ...]:
        """Load trading-calendar records from an explicit snapshot."""

        manifest = self.load_manifest(snapshot_id)
        if manifest.dataset is not DatasetKind.TRADING_CALENDAR:
            raise ValueError(f"Snapshot is not a trading calendar: {snapshot_id}")
        path = self._parquet_path(snapshot_id, DatasetKind.TRADING_CALENDAR)
        if not path.exists():
            raise SnapshotNotFoundError(f"Snapshot data not found: {snapshot_id}")
        rows = cast(list[dict[str, object]], pq.read_table(path).to_pylist())
        return tuple(
            sorted((_calendar_from_row(row) for row in rows), key=lambda item: item.business_key)
        )

    def load_adjustment_factors(self, snapshot_id: str) -> tuple[AdjustmentFactor, ...]:
        rows = self._load_rows(snapshot_id, DatasetKind.ADJUSTMENT_FACTOR)
        return tuple(
            sorted(
                (_adjustment_factor_from_row(row) for row in rows),
                key=lambda item: item.business_key,
            )
        )

    def load_daily_basic(self, snapshot_id: str) -> tuple[DailyBasic, ...]:
        rows = self._load_rows(snapshot_id, DatasetKind.DAILY_BASIC)
        return tuple(
            sorted((_daily_basic_from_row(row) for row in rows), key=lambda item: item.business_key)
        )

    def load_sw_memberships(self, snapshot_id: str) -> tuple[SwIndustryMembership, ...]:
        rows = self._load_rows(snapshot_id, DatasetKind.SW_INDUSTRY_MEMBERSHIP)
        return tuple(
            sorted(
                (_sw_membership_from_row(row) for row in rows), key=lambda item: item.business_key
            )
        )

    def load_sw_daily(self, snapshot_id: str) -> tuple[SwIndustryDailyBar, ...]:
        rows = self._load_rows(snapshot_id, DatasetKind.SW_INDUSTRY_DAILY)
        return tuple(
            sorted((_sw_daily_from_row(row) for row in rows), key=lambda item: item.business_key)
        )

    def _load_rows(self, snapshot_id: str, dataset: DatasetKind) -> list[dict[str, object]]:
        manifest = self.load_manifest(snapshot_id)
        if manifest.dataset is not dataset:
            raise ValueError(f"Snapshot is not {dataset.value}: {snapshot_id}")
        path = self._parquet_path(snapshot_id, dataset)
        if not path.exists():
            raise SnapshotNotFoundError(f"Snapshot data not found: {snapshot_id}")
        return cast(list[dict[str, object]], pq.read_table(path).to_pylist())

    def _publish_generic(
        self,
        *,
        dataset: DatasetKind,
        as_of: datetime,
        start_session: date | None,
        end_session: date | None,
        source: DataSource,
        schema_version: int,
        request_ids: tuple[str, ...],
        raw_responses: Sequence[RawResponse],
        records_for_hash: Sequence[dict[str, object]],
        rows: Sequence[dict[str, object]],
        schema: Any,
        created_at: datetime,
    ) -> SnapshotManifest:
        canonical = json.dumps(
            {
                "dataset": dataset.value,
                "as_of": as_of.astimezone(UTC).isoformat(),
                "start_session": start_session.isoformat() if start_session else None,
                "end_session": end_session.isoformat() if end_session else None,
                "source": source.value,
                "records": records_for_hash,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        content_hash = hashlib.sha256(canonical).hexdigest()
        snapshot_id = content_hash[:20]
        manifest = SnapshotManifest(
            snapshot_id=snapshot_id,
            dataset=dataset,
            as_of=as_of.astimezone(UTC),
            start_session=start_session,
            end_session=end_session,
            source=source,
            schema_version=schema_version,
            record_count=len(rows),
            content_hash=content_hash,
            request_ids=request_ids,
            created_at=created_at.astimezone(UTC),
        )
        manifest_path = self._manifest_path(snapshot_id)
        if manifest_path.exists():
            return self.load_manifest(snapshot_id)
        parquet_path = self._parquet_path(snapshot_id, dataset)
        raw_dir = self._raw_dir(snapshot_id, dataset)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        parquet_path.parent.mkdir(parents=True, exist_ok=True)
        raw_dir.mkdir(parents=True, exist_ok=True)
        try:
            table = pa.Table.from_pylist(list(rows), schema=schema)
            _atomic_path_write(parquet_path, lambda temp: pq.write_table(table, temp))
            for index, response in enumerate(raw_responses):
                _atomic_bytes_write(
                    raw_dir / f"{index:04d}-{_safe_name(response.request_id)}.json",
                    response.payload,
                )
            _atomic_text_write(
                manifest_path,
                json.dumps(_manifest_json(manifest), ensure_ascii=False, indent=2) + "\n",
            )
        except Exception:
            _remove_if_exists(parquet_path)
            _remove_tree_if_exists(raw_dir)
            _remove_if_exists(manifest_path)
            raise
        return manifest

    def _manifest_path(self, snapshot_id: str) -> Path:
        return self._root / "manifests" / f"{snapshot_id}.json"

    def _parquet_path(self, snapshot_id: str, dataset: DatasetKind = DatasetKind.DAILY_BAR) -> Path:
        return self._root / "normalized" / dataset.value / f"{snapshot_id}.parquet"

    def _raw_dir(self, snapshot_id: str, dataset: DatasetKind = DatasetKind.DAILY_BAR) -> Path:
        return self._root / "raw" / "tushare" / dataset.value / snapshot_id


def _record_json(record: DailyBar) -> dict[str, object]:
    return {
        "instrument": record.instrument.value,
        "session": record.session.isoformat(),
        "open": str(record.open),
        "high": str(record.high),
        "low": str(record.low),
        "close": str(record.close),
        "pre_close": _decimal_text(record.pre_close),
        "change": _decimal_text(record.change),
        "pct_change": _decimal_text(record.pct_change),
        "volume_lots": record.volume_lots,
        "turnover_thousand_cny": _decimal_text(record.turnover_thousand_cny),
        "source": record.source.value,
        "source_record_id": record.source_record_id,
        "schema_version": record.schema_version,
    }


def _record_from_row(row: dict[str, object]) -> DailyBar:
    return DailyBar(
        instrument=_instrument(row["instrument"]),
        session=_date_value(row["session"]),
        open=_decimal_value(row["open"]),
        high=_decimal_value(row["high"]),
        low=_decimal_value(row["low"]),
        close=_decimal_value(row["close"]),
        pre_close=_optional_decimal_value(row["pre_close"]),
        change=_optional_decimal_value(row["change"]),
        pct_change=_optional_decimal_value(row["pct_change"]),
        volume_lots=_int_value(row["volume_lots"]),
        turnover_thousand_cny=_optional_decimal_value(row["turnover_thousand_cny"]),
        source=DataSource(str(row["source"])),
        captured_at=datetime.fromisoformat(str(row["captured_at"])),
        source_record_id=str(row["source_record_id"]),
        schema_version=_int_value(row["schema_version"]),
    )


def _instrument_json(record: Instrument) -> dict[str, object]:
    return {
        "instrument": record.instrument.value,
        "name": record.name,
        "exchange": record.exchange,
        "market": record.market,
        "list_status": record.list_status,
        "list_date": _optional_date_text(record.list_date),
        "delist_date": _optional_date_text(record.delist_date),
        "source": record.source.value,
        "source_record_id": record.source_record_id,
        "schema_version": record.schema_version,
    }


def _instrument_rows(records: Sequence[Instrument]) -> list[dict[str, object]]:
    return [
        {
            **_instrument_json(record),
            "captured_at": record.captured_at.astimezone(UTC).isoformat(),
        }
        for record in records
    ]


def _instrument_from_row(row: dict[str, object]) -> Instrument:
    return Instrument(
        instrument=_instrument(row["instrument"]),
        name=str(row["name"]),
        exchange=str(row["exchange"]),
        market=_optional_string_value(row["market"]),
        list_status=str(row["list_status"]),
        list_date=_optional_date_value(row["list_date"]),
        delist_date=_optional_date_value(row["delist_date"]),
        source=DataSource(str(row["source"])),
        captured_at=datetime.fromisoformat(str(row["captured_at"])),
        source_record_id=str(row["source_record_id"]),
        schema_version=_int_value(row["schema_version"]),
    )


def _calendar_json(record: TradingCalendarRecord) -> dict[str, object]:
    return {
        "exchange": record.exchange,
        "session": record.session.isoformat(),
        "is_open": record.is_open,
        "pretrade_session": _optional_date_text(record.pretrade_session),
        "source": record.source.value,
        "source_record_id": record.source_record_id,
        "schema_version": record.schema_version,
    }


def _calendar_rows(records: Sequence[TradingCalendarRecord]) -> list[dict[str, object]]:
    return [
        {
            **_calendar_json(record),
            "captured_at": record.captured_at.astimezone(UTC).isoformat(),
        }
        for record in records
    ]


def _calendar_from_row(row: dict[str, object]) -> TradingCalendarRecord:
    return TradingCalendarRecord(
        exchange=str(row["exchange"]),
        session=_date_value(row["session"]),
        is_open=_bool_value(row["is_open"]),
        pretrade_session=_optional_date_value(row["pretrade_session"]),
        source=DataSource(str(row["source"])),
        captured_at=datetime.fromisoformat(str(row["captured_at"])),
        source_record_id=str(row["source_record_id"]),
        schema_version=_int_value(row["schema_version"]),
    )


def _adjustment_factor_json(record: AdjustmentFactor) -> dict[str, object]:
    return {
        "instrument": record.instrument.value,
        "session": record.session.isoformat(),
        "factor": str(record.factor),
        "source": record.source.value,
        "source_record_id": record.source_record_id,
        "schema_version": record.schema_version,
    }


def _adjustment_factor_from_row(row: dict[str, object]) -> AdjustmentFactor:
    return AdjustmentFactor(
        instrument=_instrument(row["instrument"]),
        session=_date_value(row["session"]),
        factor=_decimal_value(row["factor"]),
        source=DataSource(str(row["source"])),
        captured_at=datetime.fromisoformat(str(row["captured_at"])),
        source_record_id=str(row["source_record_id"]),
        schema_version=_int_value(row["schema_version"]),
    )


def _daily_basic_json(record: DailyBasic) -> dict[str, object]:
    return {
        "instrument": record.instrument.value,
        "session": record.session.isoformat(),
        "close": str(record.close),
        "turnover_rate": _decimal_text(record.turnover_rate),
        "free_float_turnover_rate": _decimal_text(record.free_float_turnover_rate),
        "total_share_ten_thousand": _decimal_text(record.total_share_ten_thousand),
        "float_share_ten_thousand": _decimal_text(record.float_share_ten_thousand),
        "free_share_ten_thousand": _decimal_text(record.free_share_ten_thousand),
        "total_mv_ten_thousand_cny": _decimal_text(record.total_mv_ten_thousand_cny),
        "circ_mv_ten_thousand_cny": _decimal_text(record.circ_mv_ten_thousand_cny),
        "source": record.source.value,
        "source_record_id": record.source_record_id,
        "schema_version": record.schema_version,
    }


def _daily_basic_from_row(row: dict[str, object]) -> DailyBasic:
    return DailyBasic(
        instrument=_instrument(row["instrument"]),
        session=_date_value(row["session"]),
        close=_decimal_value(row["close"]),
        turnover_rate=_optional_decimal_value(row["turnover_rate"]),
        free_float_turnover_rate=_optional_decimal_value(row["free_float_turnover_rate"]),
        total_share_ten_thousand=_optional_decimal_value(row["total_share_ten_thousand"]),
        float_share_ten_thousand=_optional_decimal_value(row["float_share_ten_thousand"]),
        free_share_ten_thousand=_optional_decimal_value(row["free_share_ten_thousand"]),
        total_mv_ten_thousand_cny=_optional_decimal_value(row["total_mv_ten_thousand_cny"]),
        circ_mv_ten_thousand_cny=_optional_decimal_value(row["circ_mv_ten_thousand_cny"]),
        source=DataSource(str(row["source"])),
        captured_at=datetime.fromisoformat(str(row["captured_at"])),
        source_record_id=str(row["source_record_id"]),
        schema_version=_int_value(row["schema_version"]),
    )


def _sw_membership_json(record: SwIndustryMembership) -> dict[str, object]:
    return {
        "instrument": record.instrument.value,
        "industry": record.industry.value,
        "industry_name": record.industry_name,
        "in_date": record.in_date.isoformat(),
        "out_date": _optional_date_text(record.out_date),
        "is_current": record.is_current,
        "source": record.source.value,
        "source_record_id": record.source_record_id,
        "schema_version": record.schema_version,
    }


def _sw_membership_from_row(row: dict[str, object]) -> SwIndustryMembership:
    return SwIndustryMembership(
        instrument=_instrument(row["instrument"]),
        industry=IndustryCode(str(row["industry"])),
        industry_name=str(row["industry_name"]),
        in_date=_date_value(row["in_date"]),
        out_date=_optional_date_value(row["out_date"]),
        is_current=_bool_value(row["is_current"]),
        source=DataSource(str(row["source"])),
        captured_at=datetime.fromisoformat(str(row["captured_at"])),
        source_record_id=str(row["source_record_id"]),
        schema_version=_int_value(row["schema_version"]),
    )


def _sw_daily_json(record: SwIndustryDailyBar) -> dict[str, object]:
    return {
        "industry": record.industry.value,
        "session": record.session.isoformat(),
        "name": record.name,
        "open": str(record.open),
        "high": str(record.high),
        "low": str(record.low),
        "close": str(record.close),
        "change": _decimal_text(record.change),
        "pct_change": _decimal_text(record.pct_change),
        "volume_ten_thousand_shares": _decimal_text(record.volume_ten_thousand_shares),
        "amount_ten_thousand_cny": _decimal_text(record.amount_ten_thousand_cny),
        "source": record.source.value,
        "source_record_id": record.source_record_id,
        "schema_version": record.schema_version,
    }


def _sw_daily_from_row(row: dict[str, object]) -> SwIndustryDailyBar:
    return SwIndustryDailyBar(
        industry=IndustryCode(str(row["industry"])),
        session=_date_value(row["session"]),
        name=str(row["name"]),
        open=_decimal_value(row["open"]),
        high=_decimal_value(row["high"]),
        low=_decimal_value(row["low"]),
        close=_decimal_value(row["close"]),
        change=_optional_decimal_value(row["change"]),
        pct_change=_optional_decimal_value(row["pct_change"]),
        volume_ten_thousand_shares=_optional_decimal_value(row["volume_ten_thousand_shares"]),
        amount_ten_thousand_cny=_optional_decimal_value(row["amount_ten_thousand_cny"]),
        source=DataSource(str(row["source"])),
        captured_at=datetime.fromisoformat(str(row["captured_at"])),
        source_record_id=str(row["source_record_id"]),
        schema_version=_int_value(row["schema_version"]),
    )


def _rows_with_capture[CapturedRecord: _CapturedRecord](
    records: Sequence[CapturedRecord],
    serializer: Callable[[CapturedRecord], dict[str, object]],
) -> list[dict[str, object]]:
    return [
        {
            **serializer(record),
            "captured_at": record.captured_at.astimezone(UTC).isoformat(),
        }
        for record in records
    ]


def _instrument_schema() -> Any:
    return pa.schema(
        [
            ("instrument", pa.string()),
            ("name", pa.string()),
            ("exchange", pa.string()),
            ("market", pa.string()),
            ("list_status", pa.string()),
            ("list_date", pa.string()),
            ("delist_date", pa.string()),
            ("source", pa.string()),
            ("captured_at", pa.string()),
            ("source_record_id", pa.string()),
            ("schema_version", pa.int32()),
        ]
    )


def _calendar_schema() -> Any:
    return pa.schema(
        [
            ("exchange", pa.string()),
            ("session", pa.string()),
            ("is_open", pa.bool_()),
            ("pretrade_session", pa.string()),
            ("source", pa.string()),
            ("captured_at", pa.string()),
            ("source_record_id", pa.string()),
            ("schema_version", pa.int32()),
        ]
    )


def _adjustment_factor_schema() -> Any:
    return pa.schema(
        [
            ("instrument", pa.string()),
            ("session", pa.string()),
            ("factor", pa.string()),
            ("source", pa.string()),
            ("captured_at", pa.string()),
            ("source_record_id", pa.string()),
            ("schema_version", pa.int32()),
        ]
    )


def _daily_basic_schema() -> Any:
    return pa.schema(
        [
            ("instrument", pa.string()),
            ("session", pa.string()),
            ("close", pa.string()),
            ("turnover_rate", pa.string()),
            ("free_float_turnover_rate", pa.string()),
            ("total_share_ten_thousand", pa.string()),
            ("float_share_ten_thousand", pa.string()),
            ("free_share_ten_thousand", pa.string()),
            ("total_mv_ten_thousand_cny", pa.string()),
            ("circ_mv_ten_thousand_cny", pa.string()),
            ("source", pa.string()),
            ("captured_at", pa.string()),
            ("source_record_id", pa.string()),
            ("schema_version", pa.int32()),
        ]
    )


def _sw_membership_schema() -> Any:
    return pa.schema(
        [
            ("instrument", pa.string()),
            ("industry", pa.string()),
            ("industry_name", pa.string()),
            ("in_date", pa.string()),
            ("out_date", pa.string()),
            ("is_current", pa.bool_()),
            ("source", pa.string()),
            ("captured_at", pa.string()),
            ("source_record_id", pa.string()),
            ("schema_version", pa.int32()),
        ]
    )


def _sw_daily_schema() -> Any:
    return pa.schema(
        [
            ("industry", pa.string()),
            ("session", pa.string()),
            ("name", pa.string()),
            ("open", pa.string()),
            ("high", pa.string()),
            ("low", pa.string()),
            ("close", pa.string()),
            ("change", pa.string()),
            ("pct_change", pa.string()),
            ("volume_ten_thousand_shares", pa.string()),
            ("amount_ten_thousand_cny", pa.string()),
            ("source", pa.string()),
            ("captured_at", pa.string()),
            ("source_record_id", pa.string()),
            ("schema_version", pa.int32()),
        ]
    )


def _parquet_rows(records: Sequence[DailyBar]) -> list[dict[str, object]]:
    return [
        {
            **_record_json(record),
            "captured_at": record.captured_at.astimezone(UTC).isoformat(),
        }
        for record in records
    ]


def _atomic_parquet_write(path: Path, records: Sequence[DailyBar]) -> None:
    rows = _parquet_rows(records)
    schema = pa.schema(
        [
            ("instrument", pa.string()),
            ("session", pa.string()),
            ("open", pa.string()),
            ("high", pa.string()),
            ("low", pa.string()),
            ("close", pa.string()),
            ("pre_close", pa.string()),
            ("change", pa.string()),
            ("pct_change", pa.string()),
            ("volume_lots", pa.int64()),
            ("turnover_thousand_cny", pa.string()),
            ("source", pa.string()),
            ("captured_at", pa.string()),
            ("source_record_id", pa.string()),
            ("schema_version", pa.int32()),
        ]
    )
    table = pa.Table.from_pylist(rows, schema=schema)
    _atomic_path_write(path, lambda temp: pq.write_table(table, temp))


def _atomic_path_write(path: Path, writer: Callable[[str], None]) -> None:
    with tempfile.NamedTemporaryFile(
        dir=path.parent,
        prefix=f".{path.name}.",
        delete=False,
    ) as file:
        temp_path = Path(file.name)
    try:
        writer(str(temp_path))
        os.replace(temp_path, path)
    except Exception:
        _remove_if_exists(temp_path)
        raise


def _atomic_bytes_write(path: Path, value: bytes) -> None:
    def write(temp: str) -> None:
        Path(temp).write_bytes(value)

    _atomic_path_write(path, write)


def _atomic_text_write(path: Path, value: str) -> None:
    def write(temp: str) -> None:
        Path(temp).write_text(value, encoding="utf-8")

    _atomic_path_write(path, write)


def _manifest_json(manifest: SnapshotManifest) -> dict[str, object]:
    return {
        "snapshot_id": manifest.snapshot_id,
        "dataset": manifest.dataset.value,
        "as_of": manifest.as_of.isoformat(),
        "start_session": _optional_date_text(manifest.start_session),
        "end_session": _optional_date_text(manifest.end_session),
        "source": manifest.source.value,
        "schema_version": manifest.schema_version,
        "record_count": manifest.record_count,
        "content_hash": manifest.content_hash,
        "request_ids": list(manifest.request_ids),
        "created_at": manifest.created_at.isoformat(),
    }


def _manifest_from_json(value: dict[str, object]) -> SnapshotManifest:
    request_ids_value = value.get("request_ids")
    if not isinstance(request_ids_value, list):
        raise ValueError("Malformed request_ids in snapshot manifest")
    request_ids = cast(list[object], request_ids_value)
    if not all(isinstance(item, str) for item in request_ids):
        raise ValueError("Malformed request_ids in snapshot manifest")
    return SnapshotManifest(
        snapshot_id=str(value["snapshot_id"]),
        dataset=DatasetKind(str(value["dataset"])),
        as_of=datetime.fromisoformat(str(value["as_of"])),
        start_session=_optional_date_value(value["start_session"]),
        end_session=_optional_date_value(value["end_session"]),
        source=DataSource(str(value["source"])),
        schema_version=_int_value(value["schema_version"]),
        record_count=_int_value(value["record_count"]),
        content_hash=str(value["content_hash"]),
        request_ids=tuple(cast(str, item) for item in request_ids),
        created_at=datetime.fromisoformat(str(value["created_at"])),
    )


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", value)


def _remove_if_exists(path: Path) -> None:
    with suppress(FileNotFoundError):
        path.unlink()


def _remove_tree_if_exists(path: Path) -> None:
    if path.exists():
        for child in path.iterdir():
            if child.is_dir():
                _remove_tree_if_exists(child)
            else:
                _remove_if_exists(child)
        path.rmdir()


def _decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _optional_date_text(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def _instrument(value: object) -> InstrumentId:
    return InstrumentId(str(value))


def _date_value(value: object) -> date:
    return date.fromisoformat(str(value))


def _decimal_value(value: object) -> Decimal:
    return Decimal(str(value))


def _optional_decimal_value(value: object) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _optional_date_value(value: object) -> date | None:
    return None if value is None else date.fromisoformat(str(value))


def _optional_string_value(value: object) -> str | None:
    return None if value is None else str(value)


def _bool_value(value: object) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError(f"Expected a boolean value, got {value!r}")


def _int_value(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"Expected an integer-compatible value, got {value!r}")
    return int(value)
