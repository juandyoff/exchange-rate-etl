import argparse
import logging
import sqlite3
import sys
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from fxetl.config import Config, ConfigError
from fxetl.pipeline import LoadError, lima_today, load_source
from fxetl.sources import SOURCES, http_session
from fxetl.store import Store, open_store

# The longest gap in the BCRP series since 1997 is 6 days.
MAX_CARRY = timedelta(days=7)

log = logging.getLogger("fxetl")


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", force=True
    )
    args = _parser().parse_args(argv)
    try:
        config = Config.from_env()
        with open_store(config.db_path) as store:
            return args.run(args, store, config)
    except ConfigError as error:
        log.error("%s", error)
        return 2
    except (OSError, sqlite3.Error) as error:
        log.error("database %s: %s", config.db_path, error)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fx-etl", description="Daily PEN/USD exchange rates into SQLite."
    )
    commands = parser.add_subparsers(required=True)

    load = commands.add_parser("load", help="load new rates; safe to run again")
    load.add_argument("--source", choices=SOURCES, help="default: all")
    load.add_argument(
        "--from", dest="start", type=_date, metavar="DATE", help="reload from here (bcrp only)"
    )
    load.add_argument("--to", dest="end", type=_date, metavar="DATE")
    load.add_argument(
        "--max-jump", type=_fraction, help="largest accepted change between days, e.g. 0.05"
    )
    load.set_defaults(run=_load)

    rate = commands.add_parser("rate", help="show the rate in force on a date")
    rate.add_argument("date", type=_date)
    rate.add_argument("--source", choices=SOURCES, default="sunat")
    rate.set_defaults(run=_rate)

    status = commands.add_parser("status", help="show the last rate per source; fails if stale")
    status.set_defaults(run=_status)
    return parser


def _load(args: argparse.Namespace, store: Store, config: Config) -> int:
    if args.max_jump:
        config = replace(config, max_jump=args.max_jump)
    today = lima_today()
    if args.end and not args.start:
        log.error("--to needs --from")
        return 2
    if args.start and args.start > (args.end or today):
        log.error("--from must not be after --to")
        return 2

    failed = False
    with http_session() as session:
        for name in [args.source] if args.source else SOURCES:
            try:
                load_source(name, store, session, config, today, args.start, args.end)
            except LoadError as error:
                log.error("%s", error)
                failed = True
    return int(failed)


def _rate(args: argparse.Namespace, store: Store, config: Config) -> int:
    rates = [
        rate
        for rate in store.rates_in_force(args.source, args.date)
        if args.date - rate.rate_date <= MAX_CARRY
    ]
    if not rates:
        log.error("%s has no rate within %d days before %s", args.source, MAX_CARRY.days, args.date)
        return 1
    for rate in rates:
        print(f"{args.source} {rate.rate_type:<5} {rate.value}  published {rate.rate_date}")
    return 0


def _status(args: argparse.Namespace, store: Store, config: Config) -> int:
    today = lima_today()
    any_stale = False
    for name, source in SOURCES.items():
        last = store.last_date(name)
        stale = last is None or (today - last).days > source.max_age_days
        any_stale |= stale
        print(f"{name:<6} last rate {str(last or 'none'):<10}  {'STALE' if stale else 'ok'}")
    return int(any_stale)


def _date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a YYYY-MM-DD date") from None


def _fraction(text: str) -> Decimal:
    try:
        return Config.from_env({"FX_MAX_JUMP": text}).max_jump
    except ConfigError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive number") from None


if __name__ == "__main__":
    sys.exit(main())
