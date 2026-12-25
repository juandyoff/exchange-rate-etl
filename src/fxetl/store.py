import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from importlib.resources import files
from pathlib import Path

from fxetl.sources import Rate

MICROS = 1_000_000


@dataclass(frozen=True)
class LoadResult:
    inserted: int = 0
    revised: int = 0
    unchanged: int = 0


@contextmanager
def open_store(path: Path) -> Iterator["Store"]:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        connection.executescript(files("fxetl").joinpath("schema.sql").read_text("utf-8"))
        yield Store(connection)
    finally:
        connection.close()


class Store:
    def __init__(self, connection: sqlite3.Connection):
        self._db = connection

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Take the write lock first, so two runs at once cannot act on the same stale read."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def last_date(self, source: str) -> date | None:
        query = "SELECT max(rate_date) FROM exchange_rate WHERE source = ?"
        (value,) = self._db.execute(query, (source,)).fetchone()
        return date.fromisoformat(value) if value else None

    def rates_in_force(self, source: str, day: date) -> list[Rate]:
        """The latest rate of each type published on or before `day`."""
        rows = self._db.execute(
            """
            SELECT max(rate_date), rate_type, rate_micros
            FROM exchange_rate
            WHERE source = ? AND rate_date <= ?
            GROUP BY rate_type
            ORDER BY rate_type
            """,
            (source, day.isoformat()),
        )
        return [
            Rate(date.fromisoformat(rate_date), rate_type, Decimal(micros) / MICROS)
            for rate_date, rate_type, micros in rows
        ]

    def upsert(self, source: str, rates: Iterable[Rate]) -> LoadResult:
        counts = {"inserted": 0, "revised": 0, "unchanged": 0}
        for rate in rates:
            key = source, rate.rate_type, rate.rate_date.isoformat()
            micros = int(rate.value * MICROS)
            stored = self._db.execute(
                "SELECT rate_micros FROM exchange_rate"
                " WHERE source = ? AND rate_type = ? AND rate_date = ?",
                key,
            ).fetchone()
            if stored is None:
                self._db.execute(
                    "INSERT INTO exchange_rate (source, rate_type, rate_date, rate_micros)"
                    " VALUES (?, ?, ?, ?)",
                    (*key, micros),
                )
                counts["inserted"] += 1
            elif stored[0] != micros:
                self._db.execute(
                    "UPDATE exchange_rate SET rate_micros = ?, loaded_at = CURRENT_TIMESTAMP"
                    " WHERE source = ? AND rate_type = ? AND rate_date = ?",
                    (micros, *key),
                )
                counts["revised"] += 1
            else:
                counts["unchanged"] += 1
        return LoadResult(**counts)

    def log_run(
        self,
        source: str,
        start: date,
        end: date,
        result: LoadResult | None = None,
        error: str | None = None,
    ) -> None:
        result = result or LoadResult()
        self._db.execute(
            "INSERT INTO etl_run (source, window_from, window_to, status, inserted, revised,"
            " unchanged, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                source,
                start.isoformat(),
                end.isoformat(),
                "failed" if error else "ok",
                result.inserted,
                result.revised,
                result.unchanged,
                error,
            ),
        )
