import logging
from datetime import date, datetime, timedelta, timezone

import requests

from fxetl.config import Config
from fxetl.sources import SOURCES, SourceError
from fxetl.store import LoadResult, Store
from fxetl.validation import find_problems

HISTORY_START = date(1997, 1, 1)
# Days before the last stored rate that are read again to pick up corrections.
LOOKBACK = timedelta(days=14)

# Peru has no daylight saving time.
LIMA = timezone(timedelta(hours=-5))

log = logging.getLogger("fxetl")


class LoadError(Exception):
    pass


def lima_today() -> date:
    return datetime.now(LIMA).date()


def load_source(
    name: str,
    store: Store,
    session: requests.Session,
    config: Config,
    today: date,
    start: date | None = None,
    end: date | None = None,
) -> LoadResult:
    """Load one source completely or not at all, and record the run either way."""
    if start is None:
        last = store.last_date(name)
        start = last - LOOKBACK if last else HISTORY_START
    end = end or today

    try:
        rates = SOURCES[name].fetch(session, config, start, end)
        with store.transaction():
            result = _validate_and_store(name, rates, store, config, today)
    except (SourceError, LoadError) as error:
        store.log_run(name, start, end, error=str(error))
        raise LoadError(f"{name}: {error}") from error

    store.log_run(name, start, end, result)
    log.info(
        "%s: %d inserted, %d revised, %d unchanged",
        name,
        result.inserted,
        result.revised,
        result.unchanged,
    )
    return result


def _validate_and_store(name, rates, store, config, today) -> LoadResult:
    previous = {}
    if rates:
        day_before = min(rate.rate_date for rate in rates) - timedelta(days=1)
        previous = {r.rate_type: r.value for r in store.rates_in_force(name, day_before)}
    problems = find_problems(rates, previous, today, config.max_jump)
    if problems:
        for problem in problems:
            log.error("%s: %s", name, problem)
        raise LoadError(f"{len(problems)} problem(s), nothing loaded; first: {problems[0]}")
    return store.upsert(name, rates)
