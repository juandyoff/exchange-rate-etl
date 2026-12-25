from datetime import date
from decimal import Decimal

import pytest

from fxetl.sources import (
    Rate,
    SourceError,
    fetch_bcrp,
    fetch_sunat,
    http_session,
    parse_frankfurter,
    parse_sunat,
)

WINDOW = date(2026, 12, 10), date(2026, 12, 25)


def test_sunat_file_gives_buy_and_sell():
    assert parse_sunat("25/12/2026|3.485|3.498|\n") == [
        Rate(date(2026, 12, 25), "buy", Decimal("3.485")),
        Rate(date(2026, 12, 25), "sell", Decimal("3.498")),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "<!DOCTYPE html><html></html>",
        "2026-12-25|3.485|3.498|",
        "25/12/2026|3.485|",
        "25/12/2026|3,485|3,498|",
        "31/02/2026|3.485|3.498|",
        "25/12/2026|NaN|3.498|",
    ],
)
def test_sunat_rejects_other_formats(text):
    with pytest.raises(SourceError, match="dd/mm/yyyy"):
        parse_sunat(text)


def test_frankfurter_keeps_the_exact_decimals():
    rows = '[{"date":"2002-05-06","base":"USD","quote":"PEN","rate":3.45125}]'
    assert parse_frankfurter(rows) == [Rate(date(2002, 5, 6), "close", Decimal("3.45125"))]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("<!DOCTYPE html>", "expected JSON"),
        ('{"status":422}', "expected a JSON list"),
        ('[{"date":"2026-12-24"}]', "unexpected row"),
        ("[3]", "unexpected row"),
        ('[{"date":"2026-12-24","base":"USD","quote":"PEN","rate":null}]', "unexpected row"),
        ('[{"date":"24/12/2026","base":"USD","quote":"PEN","rate":3.4}]', "unexpected row"),
        ('[{"date":"2026-12-24","base":"EUR","quote":"PEN","rate":3.9}]', "EUR/PEN"),
    ],
)
def test_frankfurter_rejects_unexpected_payloads(text, message):
    with pytest.raises(SourceError, match=message):
        parse_frankfurter(text)


def test_bcrp_asks_only_for_the_window(fake, config):
    fetch_bcrp(http_session(), config, *WINDOW)
    assert fake.requests == [
        (
            "/rates",
            {
                "base": "USD",
                "quotes": "PEN",
                "providers": "BCRP",
                "from": "2026-12-10",
                "to": "2026-12-25",
            },
        )
    ]


def test_temporary_errors_are_retried(fake, config):
    fake.failures = [503, 429]
    assert len(fetch_sunat(http_session(backoff_seconds=0), config, *WINDOW)) == 2
    assert len(fake.requests) == 3


def test_gives_up_after_three_retries(fake, config):
    fake.failures = [503] * 10
    with pytest.raises(SourceError, match="request failed"):
        fetch_sunat(http_session(backoff_seconds=0), config, *WINDOW)
    assert len(fake.requests) == 4


def test_client_errors_are_not_retried(fake, config):
    fake.failures = [422]
    with pytest.raises(SourceError, match="HTTP 422: 'try later'"):
        fetch_bcrp(http_session(backoff_seconds=0), config, *WINDOW)
    assert len(fake.requests) == 1
