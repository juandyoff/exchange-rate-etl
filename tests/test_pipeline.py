import json
import sqlite3
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from fxetl.pipeline import LoadError, load_source
from fxetl.sources import http_session
from fxetl.store import LoadResult, open_store

TODAY = date(2026, 12, 25)


@pytest.fixture
def store(config):
    with open_store(config.db_path) as store:
        yield store


@pytest.fixture
def load(store, config):
    def run(source="bcrp", config=config, **window):
        return load_source(source, store, http_session(0), config, TODAY, **window)

    return run


def bcrp(*rows):
    return json.dumps(
        [{"date": day, "base": "USD", "quote": "PEN", "rate": rate} for day, rate in rows]
    )


def runs(config):
    connection = sqlite3.connect(config.db_path)
    rows = connection.execute("SELECT status, inserted, revised, unchanged, error FROM etl_run")
    result = rows.fetchall()
    connection.close()
    return result


def test_first_run_asks_for_the_full_history(fake, load):
    load()
    assert fake.requests[0][1]["from"] == "1997-01-01"
    assert fake.requests[0][1]["to"] == "2026-12-25"


def test_next_run_reads_two_weeks_before_the_last_stored_date(fake, load):
    load()
    load()
    assert fake.requests[1][1]["from"] == "2026-12-10"


def test_explicit_window_wins(fake, load):
    load(start=date(2020, 1, 1), end=date(2020, 12, 31))
    assert fake.requests[0][1]["from"] == "2020-01-01"
    assert fake.requests[0][1]["to"] == "2020-12-31"


def test_incremental_run_adds_new_days_and_applies_corrections(fake, load, config):
    fake.bcrp = bcrp(("2026-12-22", 3.48), ("2026-12-23", 3.485))
    assert load() == LoadResult(inserted=2)
    fake.bcrp = bcrp(("2026-12-22", 3.48), ("2026-12-23", 3.487), ("2026-12-24", 3.49))
    assert load() == LoadResult(inserted=1, revised=1, unchanged=1)
    assert load() == LoadResult(unchanged=3)
    assert [run[:4] for run in runs(config)] == [("ok", 2, 0, 0), ("ok", 1, 1, 1), ("ok", 0, 0, 3)]


def test_one_bad_row_blocks_the_batch_and_the_window_is_retried(fake, load, store, config):
    fake.bcrp = bcrp(("2026-12-22", 3.48))
    load()
    fake.bcrp = bcrp(("2026-12-23", 3.485), ("2026-12-24", 34.9))
    with pytest.raises(LoadError, match="nothing loaded; first: 2026-12-24 close 34.9"):
        load()
    assert store.last_date("bcrp") == date(2026, 12, 22)
    assert runs(config)[-1][0] == "failed"

    fake.bcrp = bcrp(("2026-12-23", 3.485), ("2026-12-24", 3.49))
    assert load() == LoadResult(inserted=2)
    assert fake.requests[-1][1]["from"] == fake.requests[-2][1]["from"]


def test_a_real_jump_loads_once_the_limit_is_raised(fake, load, config):
    fake.bcrp = bcrp(("2026-12-22", 3.48))
    load()
    fake.bcrp = bcrp(("2026-12-23", 3.70))
    with pytest.raises(LoadError, match="moved more than 5.0% from 3.48"):
        load()
    assert load(config=replace(config, max_jump=Decimal("0.10"))) == LoadResult(inserted=1)


def test_an_html_page_with_status_200_is_a_failed_run(fake, load, config):
    fake.bcrp = "<!DOCTYPE html><html></html>"
    with pytest.raises(LoadError, match="bcrp: expected JSON"):
        load()
    assert "expected JSON" in runs(config)[0][-1]


def test_an_empty_answer_is_a_failed_run(fake, load):
    fake.bcrp = "[]"
    with pytest.raises(LoadError, match="returned no rates"):
        load()
