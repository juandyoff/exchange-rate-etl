import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from fxetl.sources import Rate
from fxetl.store import LoadResult, open_store


@pytest.fixture
def path(tmp_path):
    return tmp_path / "new-folder" / "fx.sqlite"


@pytest.fixture
def store(path):
    with open_store(path) as store:
        yield store


def rate(day, value, rate_type="close"):
    return Rate(date(2026, 12, day), rate_type, Decimal(value))


def query(path, sql):
    connection = sqlite3.connect(path)
    try:
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


def test_loading_twice_changes_nothing(store, path):
    rates = [rate(23, "3.48"), rate(24, "3.49")]
    assert store.upsert("bcrp", rates) == LoadResult(inserted=2)
    before = query(path, "SELECT * FROM exchange_rate")
    assert store.upsert("bcrp", rates) == LoadResult(unchanged=2)
    assert query(path, "SELECT * FROM exchange_rate") == before
    assert query(path, "SELECT * FROM rate_revision") == []


def test_a_correction_keeps_the_old_value(store, path):
    store.upsert("bcrp", [rate(24, "3.49")])
    assert store.upsert("bcrp", [rate(24, "3.4915")]) == LoadResult(revised=1)
    assert query(path, "SELECT pen_per_usd FROM v_exchange_rate") == [(3.4915,)]
    revisions = "SELECT rate_date, old_rate_micros, new_rate_micros FROM rate_revision"
    assert query(path, revisions) == [("2026-12-24", 3_490_000, 3_491_500)]


def test_sources_do_not_overwrite_each_other(store):
    store.upsert("bcrp", [rate(24, "3.49")])
    assert store.upsert("other", [rate(24, "3.50")]) == LoadResult(inserted=1)
    assert store.rates_in_force("bcrp", date(2026, 12, 24)) == [rate(24, "3.49")]


def test_rate_in_force_falls_back_to_the_last_published_day(store):
    store.upsert("sunat", [rate(18, "3.47", "buy"), rate(18, "3.48", "sell")])
    store.upsert("sunat", [rate(21, "3.50", "buy"), rate(21, "3.51", "sell")])
    assert store.rates_in_force("sunat", date(2026, 12, 20)) == [
        rate(18, "3.47", "buy"),
        rate(18, "3.48", "sell"),
    ]
    assert store.rates_in_force("sunat", date(2026, 12, 17)) == []


def test_failed_transaction_leaves_no_rows(store):
    with pytest.raises(RuntimeError), store.transaction():
        store.upsert("bcrp", [rate(24, "3.49")])
        raise RuntimeError
    assert store.last_date("bcrp") is None


@pytest.mark.parametrize(
    "values",
    ["'bcrp', 'close', '2026-02-31', 3490000", "'bcrp', 'mid', '2026-12-24', 3490000"],
)
def test_the_schema_rejects_invalid_rows(store, path, values):
    connection = sqlite3.connect(path)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO exchange_rate (source, rate_type, rate_date, rate_micros)"
            f" VALUES ({values})"
        )
    connection.close()
