# exchange-rate-etl

[![CI](https://github.com/juandyoff/exchange-rate-etl/actions/workflows/ci.yml/badge.svg)](https://github.com/juandyoff/exchange-rate-etl/actions/workflows/ci.yml)

Invoices, loans and claims in dollars have to be valued in soles with the rate of a given day.
This job loads the PEN/USD rate from public sources into SQLite every day, refuses values that
look wrong, and answers which rate was in force on a date, including weekends and holidays.

| Source | Rate | History |
|---|---|---|
| `sunat` | Official buy and sell, from the [file SUNAT publishes](https://www.sunat.gob.pe/a/txt/tipoCambio.txt) | Current day only |
| `bcrp` | Banking system close of the central bank, through the [Frankfurter API](https://frankfurter.dev) | Since 1997, some days late |

The central bank's own API answers scripts with a browser challenge, so its series is read from
Frankfurter, an open API that republishes it. Neither source needs a key.

## Run it

Requires Python 3.12.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

fx-etl load                          # first run: full history; later runs: new days
fx-etl rate 2026-07-28 --source bcrp
fx-etl status
```

Output of two loads in a row, a holiday and the status, on 2026-12-25:

```
$ fx-etl load
2026-12-25 10:14:09,151 INFO sunat: 2 inserted, 0 revised, 0 unchanged
2026-12-25 10:14:10,977 INFO bcrp: 7467 inserted, 0 revised, 0 unchanged
$ fx-etl load
2026-12-25 10:14:11,996 INFO sunat: 0 inserted, 0 revised, 2 unchanged
2026-12-25 10:14:12,931 INFO bcrp: 0 inserted, 0 revised, 9 unchanged
$ fx-etl rate 2026-07-28 --source bcrp
bcrp close 3.405  published 2026-07-24
$ fx-etl status
sunat  last rate 2026-12-25  ok
bcrp   last rate 2026-12-15  ok
```

`load` exits with 1 if any source failed and `status` exits with 1 if a source has gone quiet,
so a scheduler can alert on both.

| Variable | Default |
|---|---|
| `FX_DB_PATH` | `data/fx.sqlite` |
| `FX_MAX_JUMP` | `0.05` |
| `FX_TIMEOUT_SECONDS` | `20` |
| `FX_SUNAT_URL`, `FX_FRANKFURTER_URL` | the public addresses |

## Schedule it

SUNAT replaces its file every day, so a missed day cannot be recovered from that source. Run the
job more than once a day; the extra runs change nothing.

```bash
# cron
0 9,20 * * * cd /opt/exchange-rate-etl && .venv/bin/fx-etl load && .venv/bin/fx-etl status
```

```bat
:: Windows Task Scheduler, with FX_DB_PATH set to an absolute path
schtasks /create /tn "fx-etl" /sc hourly /mo 6 /tr "C:\exchange-rate-etl\.venv\Scripts\fx-etl.exe load"
```

## Tests

```bash
pytest
ruff check .
```

The tests run against a local HTTP server and need no internet access.

## Tables

| Table | Content |
|---|---|
| `exchange_rate` | One row per source, rate type and date |
| `rate_revision` | Old and new value of every corrected rate, written by a trigger |
| `etl_run` | Window, row counts and error of every run |
| `v_exchange_rate` | View with the rate as a decimal number, for reports |

## Design decisions

- **A batch loads completely or not at all.** Skipping only the bad row would move the last
  stored date past it, and the next run would not ask for it again. When a batch fails, nothing
  is stored and the next run retries the same window.
- **Every run reads the last 14 days again.** Published rates can be corrected. The primary key
  makes the overlap harmless, and a changed value keeps its previous one in `rate_revision`.
- **A change above 5 % in one step stops the load.** The largest move in the series since 1997 is
  3.4 %. If the jump is real, `fx-etl load --max-jump 0.10` accepts it.
- **Rates are stored as integers in millionths.** SQLite has no decimal type and binary floats
  would make an unchanged rate look like a correction.
- **A missing day is not filled in the table.** `rate` returns the last published value with its
  date, up to 7 days back, so nobody mistakes a carried rate for a published one.

## License

MIT for the code. The rates belong to their publishers; check their terms before reuse.
