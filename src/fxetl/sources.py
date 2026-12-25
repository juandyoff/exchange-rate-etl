import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from fxetl.config import Config


class SourceError(Exception):
    """The source did not answer, or answered something that is not a list of rates."""


@dataclass(frozen=True)
class Rate:
    """Soles per US dollar."""

    rate_date: date
    rate_type: str
    value: Decimal


def http_session(backoff_seconds: float = 1) -> requests.Session:
    retry = Retry(
        total=3, backoff_factor=backoff_seconds, status_forcelist=(429, 500, 502, 503, 504)
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.mount("http://", HTTPAdapter(max_retries=retry))
    return session


def fetch_sunat(session: requests.Session, config: Config, start: date, end: date) -> list[Rate]:
    """The file only holds the current rate, so the requested window does not apply."""
    return parse_sunat(_get(session, config.sunat_url, config.timeout_seconds))


def fetch_bcrp(session: requests.Session, config: Config, start: date, end: date) -> list[Rate]:
    params = {
        "base": "USD",
        "quotes": "PEN",
        "providers": "BCRP",
        "from": start.isoformat(),
        "to": end.isoformat(),
    }
    return parse_frankfurter(_get(session, config.frankfurter_url, config.timeout_seconds, params))


def parse_sunat(text: str) -> list[Rate]:
    """Parse `25/12/2026|3.485|3.498|` (date, buy, sell)."""
    fields = text.strip().split("|")
    try:
        day, buy, sell, _ = fields
        rate_date = datetime.strptime(day, "%d/%m/%Y").date()
        rates = [Rate(rate_date, "buy", Decimal(buy)), Rate(rate_date, "sell", Decimal(sell))]
        if not all(rate.value.is_finite() for rate in rates):
            raise ValueError("rate is not a finite number")
        return rates
    except (ValueError, InvalidOperation) as error:
        raise SourceError(f"expected 'dd/mm/yyyy|buy|sell|', got {_excerpt(text)}") from error


def parse_frankfurter(text: str) -> list[Rate]:
    try:
        rows = json.loads(text, parse_float=Decimal, parse_int=Decimal)
    except json.JSONDecodeError as error:
        raise SourceError(f"expected JSON, got {_excerpt(text)}") from error
    if not isinstance(rows, list):
        raise SourceError(f"expected a JSON list, got {_excerpt(text)}")
    return [_frankfurter_rate(row) for row in rows]


def _frankfurter_rate(row: object) -> Rate:
    try:
        if (row["base"], row["quote"]) != ("USD", "PEN"):
            raise SourceError(f"expected USD/PEN, got {row['base']}/{row['quote']}")
        if not isinstance(row["rate"], Decimal):
            raise TypeError("rate is not a number")
        return Rate(date.fromisoformat(row["date"]), "close", row["rate"])
    except (KeyError, TypeError, ValueError) as error:
        raise SourceError(f"unexpected row: {_excerpt(str(row))}") from error


def _get(
    session: requests.Session, url: str, timeout: float, params: dict[str, str] | None = None
) -> str:
    try:
        response = session.get(url, params=params, timeout=timeout)
    except requests.RequestException as error:
        raise SourceError(f"request failed: {error}") from error
    if response.status_code != 200:
        raise SourceError(f"HTTP {response.status_code}: {_excerpt(response.text)}")
    return response.text


def _excerpt(text: str) -> str:
    return repr(text if len(text) <= 80 else text[:80] + "...")


@dataclass(frozen=True)
class Source:
    fetch: Callable[[requests.Session, Config, date, date], list[Rate]]
    # Calendar days without a new rate before `status` reports the source as stale.
    max_age_days: int


SOURCES = {
    "sunat": Source(fetch_sunat, max_age_days=3),
    "bcrp": Source(fetch_bcrp, max_age_days=14),
}
