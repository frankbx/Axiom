"""Command-line entry point for the Axiom data MVP."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path

from axiom.data.models import (
    CalendarRequest,
    DataRequest,
    DatasetKind,
    IndustryCode,
    InstrumentId,
    InstrumentRequest,
    SnapshotManifest,
    SwDailyRequest,
    SwMembershipRequest,
)
from axiom.data.service import DataIngestionService
from axiom.data.storage import ParquetSnapshotStore
from axiom.data.tushare import SdkTushareClient, TushareDailyBarProvider, load_tushare_token


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``axiom`` command and return a process exit code."""

    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "data" and args.data_command == "fetch":
            return _fetch(args)
        if args.command == "data" and args.data_command == "fetch-instruments":
            return _fetch_instruments(args)
        if args.command == "data" and args.data_command == "fetch-calendar":
            return _fetch_calendar(args)
        if args.command == "data" and args.data_command == "fetch-adjustment-factors":
            return _fetch_adjustment_factors(args)
        if args.command == "data" and args.data_command == "fetch-daily-basic":
            return _fetch_daily_basic(args)
        if args.command == "data" and args.data_command == "fetch-sw-memberships":
            return _fetch_sw_memberships(args)
        if args.command == "data" and args.data_command == "fetch-sw-daily":
            return _fetch_sw_daily(args)
        if args.command == "data" and args.data_command == "validate":
            return _validate(args)
        if args.command == "data" and args.data_command == "query":
            return _query(args)
    except Exception as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    parser.error("a data subcommand is required")
    return 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="axiom")
    commands = parser.add_subparsers(dest="command")
    data = commands.add_parser("data", help="market data operations")
    data_commands = data.add_subparsers(dest="data_command")

    fetch = data_commands.add_parser("fetch", help="fetch Tushare daily bars")
    fetch.add_argument("--start", required=True, type=_parse_date)
    fetch.add_argument("--end", required=True, type=_parse_date)
    fetch.add_argument("--symbols", required=True, help="comma-separated Tushare symbols")
    fetch.add_argument("--data-root", type=Path, default=Path("data"))
    fetch.add_argument("--token-file", type=Path)
    fetch.add_argument("--as-of", type=_parse_datetime)

    fetch_instruments = data_commands.add_parser(
        "fetch-instruments",
        help="fetch the Tushare instrument master",
    )
    fetch_instruments.add_argument("--data-root", type=Path, default=Path("data"))
    fetch_instruments.add_argument("--token-file", type=Path)
    fetch_instruments.add_argument("--as-of", type=_parse_datetime)

    fetch_calendar = data_commands.add_parser(
        "fetch-calendar",
        help="fetch a Tushare trading calendar",
    )
    fetch_calendar.add_argument("--exchange", required=True)
    fetch_calendar.add_argument("--start", required=True, type=_parse_date)
    fetch_calendar.add_argument("--end", required=True, type=_parse_date)
    fetch_calendar.add_argument("--data-root", type=Path, default=Path("data"))
    fetch_calendar.add_argument("--token-file", type=Path)
    fetch_calendar.add_argument("--as-of", type=_parse_datetime)

    fetch_factors = data_commands.add_parser(
        "fetch-adjustment-factors",
        help="fetch Tushare adjustment factors",
    )
    _add_symbol_range_arguments(fetch_factors)

    fetch_daily_basic = data_commands.add_parser(
        "fetch-daily-basic",
        help="fetch Tushare daily liquidity and capitalization values",
    )
    _add_symbol_range_arguments(fetch_daily_basic)

    fetch_sw_memberships = data_commands.add_parser(
        "fetch-sw-memberships",
        help="fetch current and historical Shenwan memberships",
    )
    fetch_sw_memberships.add_argument("--data-root", type=Path, default=Path("data"))
    fetch_sw_memberships.add_argument("--token-file", type=Path)
    fetch_sw_memberships.add_argument("--as-of", type=_parse_datetime)

    fetch_sw_daily = data_commands.add_parser(
        "fetch-sw-daily",
        help="fetch Shenwan industry daily bars",
    )
    fetch_sw_daily.add_argument("--start", required=True, type=_parse_date)
    fetch_sw_daily.add_argument("--end", required=True, type=_parse_date)
    fetch_sw_daily.add_argument(
        "--industries",
        required=True,
        help="comma-separated Shenwan index codes",
    )
    fetch_sw_daily.add_argument("--data-root", type=Path, default=Path("data"))
    fetch_sw_daily.add_argument("--token-file", type=Path)
    fetch_sw_daily.add_argument("--as-of", type=_parse_datetime)

    validate = data_commands.add_parser("validate", help="validate a stored snapshot")
    validate.add_argument("--snapshot", required=True)
    validate.add_argument("--data-root", type=Path, default=Path("data"))

    query = data_commands.add_parser("query", help="query a stored snapshot")
    query.add_argument("--snapshot", required=True)
    query.add_argument("--symbol")
    query.add_argument("--start", type=_parse_date)
    query.add_argument("--end", type=_parse_date)
    query.add_argument("--data-root", type=Path, default=Path("data"))
    return parser


def _add_symbol_range_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--start", required=True, type=_parse_date)
    parser.add_argument("--end", required=True, type=_parse_date)
    parser.add_argument("--symbols", required=True, help="comma-separated Tushare symbols")
    parser.add_argument("--data-root", type=Path, default=Path("data"))
    parser.add_argument("--token-file", type=Path)
    parser.add_argument("--as-of", type=_parse_datetime)


def _fetch(args: argparse.Namespace) -> int:
    symbols = tuple(
        InstrumentId(value.strip()) for value in args.symbols.split(",") if value.strip()
    )
    token = load_tushare_token(args.token_file)
    now = datetime.now(UTC)
    request = DataRequest(
        start_session=args.start,
        end_session=args.end,
        instruments=symbols,
        as_of=args.as_of or now,
        request_id=f"cli-{now.strftime('%Y%m%dT%H%M%S%fZ')}",
    )
    provider = TushareDailyBarProvider(SdkTushareClient(token))
    store = ParquetSnapshotStore(args.data_root)
    manifest = DataIngestionService(provider, store, _SystemClock()).ingest(request)
    print(json.dumps(_manifest_output(manifest), ensure_ascii=False))
    return 0


def _validate(args: argparse.Namespace) -> int:
    store = ParquetSnapshotStore(args.data_root)
    manifest = store.load_manifest(args.snapshot)
    loaders = {
        DatasetKind.ADJUSTMENT_FACTOR: store.load_adjustment_factors,
        DatasetKind.DAILY_BAR: store.load_daily_bars,
        DatasetKind.DAILY_BASIC: store.load_daily_basic,
        DatasetKind.INSTRUMENT_MASTER: store.load_instruments,
        DatasetKind.SW_INDUSTRY_MEMBERSHIP: store.load_sw_memberships,
        DatasetKind.SW_INDUSTRY_DAILY: store.load_sw_daily,
        DatasetKind.TRADING_CALENDAR: store.load_calendar,
    }
    records = loaders[manifest.dataset](args.snapshot)
    if len(records) != manifest.record_count:
        raise ValueError("snapshot record count does not match manifest")
    print(json.dumps({"snapshot_id": manifest.snapshot_id, "valid": True}))
    return 0


def _fetch_instruments(args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    request = InstrumentRequest(
        as_of=args.as_of or now,
        request_id=f"cli-instruments-{now.strftime('%Y%m%dT%H%M%S%fZ')}",
    )
    provider = TushareDailyBarProvider(SdkTushareClient(load_tushare_token(args.token_file)))
    store = ParquetSnapshotStore(args.data_root)
    manifest = DataIngestionService(provider, store, _SystemClock()).ingest_instruments(request)
    print(json.dumps(_manifest_output(manifest), ensure_ascii=False))
    return 0


def _fetch_calendar(args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    request = CalendarRequest(
        exchange=args.exchange,
        start_session=args.start,
        end_session=args.end,
        as_of=args.as_of or now,
        request_id=f"cli-calendar-{now.strftime('%Y%m%dT%H%M%S%fZ')}",
    )
    provider = TushareDailyBarProvider(SdkTushareClient(load_tushare_token(args.token_file)))
    store = ParquetSnapshotStore(args.data_root)
    manifest = DataIngestionService(provider, store, _SystemClock()).ingest_calendar(request)
    print(json.dumps(_manifest_output(manifest), ensure_ascii=False))
    return 0


def _fetch_adjustment_factors(args: argparse.Namespace) -> int:
    request, provider, store, clock = _selection_data_components(args)
    manifest = DataIngestionService(provider, store, clock).ingest_adjustment_factors(request)
    print(json.dumps(_manifest_output(manifest), ensure_ascii=False))
    return 0


def _fetch_daily_basic(args: argparse.Namespace) -> int:
    request, provider, store, clock = _selection_data_components(args)
    manifest = DataIngestionService(provider, store, clock).ingest_daily_basic(request)
    print(json.dumps(_manifest_output(manifest), ensure_ascii=False))
    return 0


def _fetch_sw_memberships(args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    request = SwMembershipRequest(
        as_of=args.as_of or now,
        request_id=f"cli-sw-members-{now.strftime('%Y%m%dT%H%M%S%fZ')}",
    )
    provider = TushareDailyBarProvider(SdkTushareClient(load_tushare_token(args.token_file)))
    store = ParquetSnapshotStore(args.data_root)
    manifest = DataIngestionService(provider, store, _SystemClock()).ingest_sw_memberships(request)
    print(json.dumps(_manifest_output(manifest), ensure_ascii=False))
    return 0


def _fetch_sw_daily(args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    industries = tuple(
        IndustryCode(value.strip()) for value in args.industries.split(",") if value.strip()
    )
    request = SwDailyRequest(
        start_session=args.start,
        end_session=args.end,
        industries=industries,
        as_of=args.as_of or now,
        request_id=f"cli-sw-daily-{now.strftime('%Y%m%dT%H%M%S%fZ')}",
    )
    provider = TushareDailyBarProvider(SdkTushareClient(load_tushare_token(args.token_file)))
    store = ParquetSnapshotStore(args.data_root)
    manifest = DataIngestionService(provider, store, _SystemClock()).ingest_sw_daily(request)
    print(json.dumps(_manifest_output(manifest), ensure_ascii=False))
    return 0


def _selection_data_components(
    args: argparse.Namespace,
) -> tuple[DataRequest, TushareDailyBarProvider, ParquetSnapshotStore, _SystemClock]:
    now = datetime.now(UTC)
    instruments = tuple(
        InstrumentId(value.strip()) for value in args.symbols.split(",") if value.strip()
    )
    request = DataRequest(
        start_session=args.start,
        end_session=args.end,
        instruments=instruments,
        as_of=args.as_of or now,
        request_id=f"cli-selection-data-{now.strftime('%Y%m%dT%H%M%S%fZ')}",
    )
    provider = TushareDailyBarProvider(SdkTushareClient(load_tushare_token(args.token_file)))
    store = ParquetSnapshotStore(args.data_root)
    clock = _SystemClock()
    return request, provider, store, clock


def _query(args: argparse.Namespace) -> int:
    store = ParquetSnapshotStore(args.data_root)
    instruments = (args.symbol,) if args.symbol else None
    records = store.load_daily_bars(args.snapshot, instruments, args.start, args.end)
    for record in records:
        print(
            json.dumps(
                {
                    "instrument": record.instrument.value,
                    "session": record.session.isoformat(),
                    "open": str(record.open),
                    "high": str(record.high),
                    "low": str(record.low),
                    "close": str(record.close),
                    "volume_lots": record.volume_lots,
                    "turnover_thousand_cny": (
                        None
                        if record.turnover_thousand_cny is None
                        else str(record.turnover_thousand_cny)
                    ),
                },
                ensure_ascii=False,
            )
        )
    return 0


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


def _manifest_output(manifest: SnapshotManifest) -> dict[str, object]:
    return asdict(manifest)


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError("datetime must include a timezone offset")
    return parsed
