"""Tushare Pro SDK adapter with file-based token loading."""

# The Tushare package currently has no complete Pyright stubs. Keep the untyped SDK surface inside
# this adapter; every value crossing into Axiom records is validated and narrowed below.
# pyright: reportMissingTypeStubs=false

from __future__ import annotations

import hashlib
import json
import math
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol, TypeVar, cast

import tushare as _tushare

from axiom.data.models import (
    AdjustmentFactor,
    AdjustmentFactorProviderResult,
    CalendarProviderResult,
    CalendarRequest,
    DailyBar,
    DailyBasic,
    DailyBasicProviderResult,
    DataRequest,
    DatasetKind,
    DataSource,
    IndustryCode,
    Instrument,
    InstrumentId,
    InstrumentProviderResult,
    InstrumentRequest,
    ProviderResult,
    RawResponse,
    SwDailyProviderResult,
    SwDailyRequest,
    SwIndustryDailyBar,
    SwIndustryMembership,
    SwMembershipProviderResult,
    SwMembershipRequest,
    TradingCalendarRecord,
)
from axiom.data.ports import Clock

DAILY_FIELDS: tuple[str, ...] = (
    "ts_code",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "change",
    "pct_chg",
    "vol",
    "amount",
)
INSTRUMENT_FIELDS: tuple[str, ...] = (
    "ts_code",
    "name",
    "market",
    "list_status",
    "list_date",
    "delist_date",
    "exchange",
)
CALENDAR_FIELDS: tuple[str, ...] = (
    "exchange",
    "cal_date",
    "is_open",
    "pretrade_date",
)
ADJUSTMENT_FACTOR_FIELDS: tuple[str, ...] = (
    "ts_code",
    "trade_date",
    "adj_factor",
)
DAILY_BASIC_FIELDS: tuple[str, ...] = (
    "ts_code",
    "trade_date",
    "close",
    "turnover_rate",
    "turnover_rate_f",
    "total_share",
    "float_share",
    "free_share",
    "total_mv",
    "circ_mv",
)
SW_MEMBERSHIP_FIELDS: tuple[str, ...] = (
    "l1_code",
    "l1_name",
    "l2_code",
    "l2_name",
    "l3_code",
    "l3_name",
    "ts_code",
    "name",
    "in_date",
    "out_date",
    "is_new",
)
SW_DAILY_FIELDS: tuple[str, ...] = (
    "ts_code",
    "trade_date",
    "name",
    "open",
    "low",
    "high",
    "close",
    "change",
    "pct_change",
    "vol",
    "amount",
)

NormalizedRecord = TypeVar("NormalizedRecord")


class TushareError(RuntimeError):
    """Base error for Tushare configuration, SDK, and response failures."""


class TushareTokenError(TushareError):
    """Raised when the Tushare token cannot be loaded safely."""


class TushareResponseError(TushareError):
    """Raised when Tushare returns an unsuccessful or malformed response."""


@dataclass(frozen=True, slots=True)
class TushareResponse:
    """Validated response data extracted from a Tushare SDK DataFrame."""

    request_id: str
    fields: tuple[str, ...]
    items: tuple[tuple[object, ...], ...]
    payload: bytes


class TushareClient(Protocol):
    """Small client port used by the provider and offline tests."""

    def query(
        self,
        api_name: str,
        params: Mapping[str, str],
        fields: Sequence[str],
    ) -> TushareResponse:
        """Execute one Tushare API request through the configured client."""

        ...


class SystemClock:
    """UTC system clock used only at the outer adapter boundary."""

    def now(self) -> datetime:
        return datetime.now(UTC)


def default_token_path() -> Path:
    """Return the source-tree token path, with an environment override."""

    override = os.environ.get("AXIOM_TUSHARE_TOKEN_FILE")
    if override:
        return Path(override).expanduser()
    return Path(__file__).resolve().parents[2] / "token"


def load_tushare_token(path: Path | None = None) -> str:
    """Load a one-line token without exposing it in logs or exception messages."""

    token_path = path or default_token_path()
    try:
        token = token_path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise TushareTokenError(f"Unable to read Tushare token file: {token_path}") from error
    if not token:
        raise TushareTokenError(f"Tushare token file is empty: {token_path}")
    return token


class SdkTushareClient:
    """Tushare Pro Python SDK client.

    The SDK's DataFrame is converted to Axiom's typed response at this boundary, so no pandas or
    vendor-specific object enters the application layer.
    """

    def __init__(self, token: str) -> None:
        if not token.strip():
            raise TushareTokenError("Tushare token must not be empty")
        try:
            tushare_module: Any = _tushare
            self._api: Any = tushare_module.pro_api(token)
        except Exception as error:
            raise TushareError("Unable to initialize the Tushare SDK") from error

    def query(
        self,
        api_name: str,
        params: Mapping[str, str],
        fields: Sequence[str],
    ) -> TushareResponse:
        try:
            frame: Any = self._api.query(
                api_name,
                fields=",".join(fields),
                **dict(params),
            )
            rows: object = frame.to_dict(orient="records")
        except Exception as error:
            raise TushareError(f"Tushare SDK query failed for {api_name}") from error
        if not isinstance(rows, list):
            raise TushareResponseError(f"Tushare SDK returned malformed rows for {api_name}")

        normalized_rows: list[tuple[object, ...]] = []
        raw_rows: list[dict[str, object]] = []
        for raw_row in cast(list[object], rows):
            if not isinstance(raw_row, Mapping):
                raise TushareResponseError(f"Tushare SDK returned a malformed row for {api_name}")
            row = cast(Mapping[str, object], raw_row)
            values = tuple(row.get(field) for field in fields)
            normalized_rows.append(values)
            raw_rows.append({field: _json_value(row.get(field)) for field in fields})

        payload = json.dumps(
            {
                "api_name": api_name,
                "params": dict(params),
                "fields": list(fields),
                "items": raw_rows,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        request_id = f"sdk-{hashlib.sha256(payload).hexdigest()[:16]}"
        return TushareResponse(request_id, tuple(fields), tuple(normalized_rows), payload)


class TushareDailyBarProvider:
    """Fetch the first three standardized datasets from Tushare."""

    def __init__(self, client: TushareClient, clock: Clock | None = None) -> None:
        self._client = client
        self._clock = clock or SystemClock()

    def fetch_daily_bars(self, request: DataRequest) -> ProviderResult:
        records, raw_responses = self._fetch_instrument_session_records(
            request=request,
            api_name="daily",
            fields=DAILY_FIELDS,
            dataset=DatasetKind.DAILY_BAR,
            converter=_to_daily_bar,
        )
        return ProviderResult(tuple(records), tuple(raw_responses))

    def fetch_instruments(self, request: InstrumentRequest) -> InstrumentProviderResult:
        """Fetch listed, delisted, and suspended A-share instrument metadata."""

        captured_at = self._clock.now()
        records: list[Instrument] = []
        raw_responses: list[RawResponse] = []
        for list_status in ("L", "D", "P"):
            response = self._client.query(
                "stock_basic",
                {"list_status": list_status},
                INSTRUMENT_FIELDS,
            )
            raw_responses.append(
                RawResponse(
                    source=DataSource.TUSHARE,
                    dataset=DatasetKind.INSTRUMENT_MASTER,
                    request_id=response.request_id,
                    captured_at=captured_at,
                    payload=response.payload,
                )
            )
            records.extend(
                _to_instrument(_row_mapping(response.fields, row), captured_at)
                for row in response.items
            )
        return InstrumentProviderResult(tuple(records), tuple(raw_responses))

    def fetch_calendar(self, request: CalendarRequest) -> CalendarProviderResult:
        """Fetch one exchange's open and closed trading sessions."""

        captured_at = self._clock.now()
        params = {
            "exchange": request.exchange.upper(),
            "start_date": request.start_session.strftime("%Y%m%d"),
            "end_date": request.end_session.strftime("%Y%m%d"),
        }
        response = self._client.query("trade_cal", params, CALENDAR_FIELDS)
        raw = RawResponse(
            source=DataSource.TUSHARE,
            dataset=DatasetKind.TRADING_CALENDAR,
            request_id=response.request_id,
            captured_at=captured_at,
            payload=response.payload,
        )
        records = tuple(
            _to_calendar_record(_row_mapping(response.fields, row), captured_at)
            for row in response.items
        )
        return CalendarProviderResult(records, (raw,))

    def fetch_adjustment_factors(self, request: DataRequest) -> AdjustmentFactorProviderResult:
        """Fetch analytical adjustment factors without constructing adjusted prices."""

        records, raw_responses = self._fetch_instrument_session_records(
            request=request,
            api_name="adj_factor",
            fields=ADJUSTMENT_FACTOR_FIELDS,
            dataset=DatasetKind.ADJUSTMENT_FACTOR,
            converter=_to_adjustment_factor,
        )
        return AdjustmentFactorProviderResult(tuple(records), tuple(raw_responses))

    def fetch_daily_basic(self, request: DataRequest) -> DailyBasicProviderResult:
        """Fetch daily liquidity, share-count, and capitalization observations."""

        records, raw_responses = self._fetch_instrument_session_records(
            request=request,
            api_name="daily_basic",
            fields=DAILY_BASIC_FIELDS,
            dataset=DatasetKind.DAILY_BASIC,
            converter=_to_daily_basic,
        )
        return DailyBasicProviderResult(tuple(records), tuple(raw_responses))

    def fetch_sw_memberships(self, request: SwMembershipRequest) -> SwMembershipProviderResult:
        """Fetch both current and removed Shenwan 2021 membership rows."""

        captured_at = self._clock.now()
        records: list[SwIndustryMembership] = []
        raw_responses: list[RawResponse] = []
        for is_new in ("Y", "N"):
            response = self._client.query(
                "index_member_all",
                {"is_new": is_new},
                SW_MEMBERSHIP_FIELDS,
            )
            raw_responses.append(
                RawResponse(
                    source=DataSource.TUSHARE,
                    dataset=DatasetKind.SW_INDUSTRY_MEMBERSHIP,
                    request_id=response.request_id,
                    captured_at=captured_at,
                    payload=response.payload,
                )
            )
            records.extend(
                _to_sw_membership(_row_mapping(response.fields, row), captured_at)
                for row in response.items
            )
        return SwMembershipProviderResult(tuple(records), tuple(raw_responses))

    def fetch_sw_daily(self, request: SwDailyRequest) -> SwDailyProviderResult:
        """Fetch Shenwan industry bars for explicit industry codes."""

        captured_at = self._clock.now()
        records: list[SwIndustryDailyBar] = []
        raw_responses: list[RawResponse] = []
        for industry in request.industries:
            params = {
                "ts_code": industry.value,
                "start_date": request.start_session.strftime("%Y%m%d"),
                "end_date": request.end_session.strftime("%Y%m%d"),
            }
            response = self._client.query("sw_daily", params, SW_DAILY_FIELDS)
            raw_responses.append(
                RawResponse(
                    source=DataSource.TUSHARE,
                    dataset=DatasetKind.SW_INDUSTRY_DAILY,
                    request_id=response.request_id,
                    captured_at=captured_at,
                    payload=response.payload,
                )
            )
            records.extend(
                _to_sw_daily(_row_mapping(response.fields, row), captured_at)
                for row in response.items
            )
        return SwDailyProviderResult(tuple(records), tuple(raw_responses))

    def _fetch_instrument_session_records(
        self,
        *,
        request: DataRequest,
        api_name: str,
        fields: Sequence[str],
        dataset: DatasetKind,
        converter: Callable[[Mapping[str, object], datetime], NormalizedRecord],
    ) -> tuple[list[NormalizedRecord], list[RawResponse]]:
        captured_at = self._clock.now()
        records: list[NormalizedRecord] = []
        raw_responses: list[RawResponse] = []
        requested = {instrument.value for instrument in request.instruments}
        sessions = _calendar_dates(request.start_session, request.end_session)

        if len(request.instruments) > len(sessions):
            parameter_sets = ({"trade_date": session.strftime("%Y%m%d")} for session in sessions)
        else:
            parameter_sets = (
                {
                    "ts_code": instrument.value,
                    "start_date": request.start_session.strftime("%Y%m%d"),
                    "end_date": request.end_session.strftime("%Y%m%d"),
                }
                for instrument in request.instruments
            )

        for params in parameter_sets:
            response = self._client.query(api_name, params, fields)
            raw_responses.append(
                RawResponse(
                    source=DataSource.TUSHARE,
                    dataset=dataset,
                    request_id=response.request_id,
                    captured_at=captured_at,
                    payload=response.payload,
                )
            )
            for row in response.items:
                values = _row_mapping(response.fields, row)
                instrument = values.get("ts_code")
                if isinstance(instrument, str) and instrument.upper() in requested:
                    records.append(converter(values, captured_at))
        return records, raw_responses


def _json_value(value: object) -> object:
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _row_mapping(fields: Sequence[str], row: Sequence[object]) -> Mapping[str, object]:
    if len(fields) != len(row):
        raise TushareResponseError("Tushare row length does not match fields")
    return dict(zip(fields, row, strict=True))


def _decimal(value: object, field: str, required: bool = True) -> Decimal | None:
    if value is None or value == "":
        if required:
            raise TushareResponseError(f"Tushare field {field} is missing")
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise TushareResponseError(f"Tushare field {field} is not numeric") from error
    if not parsed.is_finite():
        raise TushareResponseError(f"Tushare field {field} is not finite")
    return parsed


def _date(value: object, field: str) -> date:
    if not isinstance(value, str) or len(value) != 8:
        raise TushareResponseError(f"Tushare field {field} is not YYYYMMDD")
    try:
        return date.fromisoformat(f"{value[:4]}-{value[4:6]}-{value[6:]}")
    except ValueError as error:
        raise TushareResponseError(f"Tushare field {field} is not a valid date") from error


def _to_daily_bar(values: Mapping[str, object], captured_at: datetime) -> DailyBar:
    instrument_value = values.get("ts_code")
    if not isinstance(instrument_value, str):
        raise TushareResponseError("Tushare field ts_code is missing")
    instrument = InstrumentId(instrument_value)
    session = _date(values.get("trade_date"), "trade_date")
    open_price = _decimal(values.get("open"), "open")
    high_price = _decimal(values.get("high"), "high")
    low_price = _decimal(values.get("low"), "low")
    close_price = _decimal(values.get("close"), "close")
    volume = _decimal(values.get("vol"), "vol")
    if volume is None or volume != volume.to_integral_value():
        raise TushareResponseError("Tushare field vol must be an integer number of lots")
    assert open_price is not None
    assert high_price is not None
    assert low_price is not None
    assert close_price is not None
    return DailyBar(
        instrument=instrument,
        session=session,
        open=open_price,
        high=high_price,
        low=low_price,
        close=close_price,
        pre_close=_decimal(values.get("pre_close"), "pre_close", required=False),
        change=_decimal(values.get("change"), "change", required=False),
        pct_change=_decimal(values.get("pct_chg"), "pct_chg", required=False),
        volume_lots=int(volume),
        turnover_thousand_cny=_decimal(values.get("amount"), "amount", required=False),
        source=DataSource.TUSHARE,
        captured_at=captured_at,
        source_record_id=f"{instrument.value}:{session.isoformat()}",
    )


def _to_instrument(values: Mapping[str, object], captured_at: datetime) -> Instrument:
    instrument_value = values.get("ts_code")
    name = values.get("name")
    exchange = values.get("exchange")
    list_status = values.get("list_status")
    if not all(isinstance(value, str) for value in (instrument_value, name, exchange, list_status)):
        raise TushareResponseError("Tushare stock_basic response is missing required fields")
    instrument = InstrumentId(cast(str, instrument_value))
    return Instrument(
        instrument=instrument,
        name=cast(str, name),
        exchange=cast(str, exchange),
        market=_optional_string(values.get("market")),
        list_status=cast(str, list_status),
        list_date=_optional_date(values.get("list_date"), "list_date"),
        delist_date=_optional_date(values.get("delist_date"), "delist_date"),
        source=DataSource.TUSHARE,
        captured_at=captured_at,
        source_record_id=instrument.value,
    )


def _to_calendar_record(
    values: Mapping[str, object],
    captured_at: datetime,
) -> TradingCalendarRecord:
    exchange = values.get("exchange")
    if not isinstance(exchange, str):
        raise TushareResponseError("Tushare trade_cal response is missing exchange")
    session = _date(values.get("cal_date"), "cal_date")
    is_open = _boolean(values.get("is_open"), "is_open")
    return TradingCalendarRecord(
        exchange=exchange,
        session=session,
        is_open=is_open,
        pretrade_session=_optional_date(values.get("pretrade_date"), "pretrade_date"),
        source=DataSource.TUSHARE,
        captured_at=captured_at,
        source_record_id=f"{exchange.upper()}:{session.isoformat()}",
    )


def _to_adjustment_factor(values: Mapping[str, object], captured_at: datetime) -> AdjustmentFactor:
    instrument = _instrument_id(values)
    session = _date(values.get("trade_date"), "trade_date")
    factor = _decimal(values.get("adj_factor"), "adj_factor")
    assert factor is not None
    return AdjustmentFactor(
        instrument=instrument,
        session=session,
        factor=factor,
        source=DataSource.TUSHARE,
        captured_at=captured_at,
        source_record_id=f"{instrument.value}:{session.isoformat()}",
    )


def _to_daily_basic(values: Mapping[str, object], captured_at: datetime) -> DailyBasic:
    instrument = _instrument_id(values)
    session = _date(values.get("trade_date"), "trade_date")
    close = _decimal(values.get("close"), "close")
    assert close is not None
    return DailyBasic(
        instrument=instrument,
        session=session,
        close=close,
        turnover_rate=_decimal(values.get("turnover_rate"), "turnover_rate", required=False),
        free_float_turnover_rate=_decimal(
            values.get("turnover_rate_f"), "turnover_rate_f", required=False
        ),
        total_share_ten_thousand=_decimal(values.get("total_share"), "total_share", required=False),
        float_share_ten_thousand=_decimal(values.get("float_share"), "float_share", required=False),
        free_share_ten_thousand=_decimal(values.get("free_share"), "free_share", required=False),
        total_mv_ten_thousand_cny=_decimal(values.get("total_mv"), "total_mv", required=False),
        circ_mv_ten_thousand_cny=_decimal(values.get("circ_mv"), "circ_mv", required=False),
        source=DataSource.TUSHARE,
        captured_at=captured_at,
        source_record_id=f"{instrument.value}:{session.isoformat()}",
    )


def _to_sw_membership(values: Mapping[str, object], captured_at: datetime) -> SwIndustryMembership:
    instrument = _instrument_id(values)
    industry_value = values.get("l1_code")
    industry_name = values.get("l1_name")
    is_new = values.get("is_new")
    if not isinstance(industry_value, str) or not isinstance(industry_name, str):
        raise TushareResponseError("Tushare index_member_all response is missing L1 industry")
    if is_new not in {"Y", "N"}:
        raise TushareResponseError("Tushare index_member_all is_new must be Y or N")
    in_date = _date(values.get("in_date"), "in_date")
    out_date = _optional_date(values.get("out_date"), "out_date")
    industry = IndustryCode(industry_value)
    return SwIndustryMembership(
        instrument=instrument,
        industry=industry,
        industry_name=industry_name,
        in_date=in_date,
        out_date=out_date,
        is_current=is_new == "Y",
        source=DataSource.TUSHARE,
        captured_at=captured_at,
        source_record_id=(f"{instrument.value}:{industry.value}:{in_date.isoformat()}"),
    )


def _to_sw_daily(values: Mapping[str, object], captured_at: datetime) -> SwIndustryDailyBar:
    industry_value = values.get("ts_code")
    name = values.get("name")
    if not isinstance(industry_value, str) or not isinstance(name, str):
        raise TushareResponseError("Tushare sw_daily response is missing code or name")
    session = _date(values.get("trade_date"), "trade_date")
    industry = IndustryCode(industry_value)
    open_price = _decimal(values.get("open"), "open")
    high_price = _decimal(values.get("high"), "high")
    low_price = _decimal(values.get("low"), "low")
    close_price = _decimal(values.get("close"), "close")
    assert open_price is not None
    assert high_price is not None
    assert low_price is not None
    assert close_price is not None
    return SwIndustryDailyBar(
        industry=industry,
        session=session,
        name=name,
        open=open_price,
        high=high_price,
        low=low_price,
        close=close_price,
        change=_decimal(values.get("change"), "change", required=False),
        pct_change=_decimal(values.get("pct_change"), "pct_change", required=False),
        volume_ten_thousand_shares=_decimal(values.get("vol"), "vol", required=False),
        amount_ten_thousand_cny=_decimal(values.get("amount"), "amount", required=False),
        source=DataSource.TUSHARE,
        captured_at=captured_at,
        source_record_id=f"{industry.value}:{session.isoformat()}",
    )


def _instrument_id(values: Mapping[str, object]) -> InstrumentId:
    instrument_value = values.get("ts_code")
    if not isinstance(instrument_value, str):
        raise TushareResponseError("Tushare field ts_code is missing")
    return InstrumentId(instrument_value)


def _calendar_dates(start: date, end: date) -> tuple[date, ...]:
    return tuple(start + timedelta(days=offset) for offset in range((end - start).days + 1))


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _optional_date(value: object, field: str) -> date | None:
    if value is None or value == "":
        return None
    return _date(value, field)


def _boolean(value: object, field: str) -> bool:
    if value in (1, "1", True):
        return True
    if value in (0, "0", False):
        return False
    raise TushareResponseError(f"Tushare field {field} is not boolean")
