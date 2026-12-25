CREATE TABLE IF NOT EXISTS exchange_rate (
    source      TEXT    NOT NULL,
    rate_type   TEXT    NOT NULL CHECK (rate_type IN ('buy', 'sell', 'close')),
    rate_date   TEXT    NOT NULL CHECK (rate_date IS date(rate_date)),
    rate_micros INTEGER NOT NULL CHECK (rate_micros > 0),
    loaded_at   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (source, rate_type, rate_date)
) STRICT, WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS rate_revision (
    source          TEXT    NOT NULL,
    rate_type       TEXT    NOT NULL,
    rate_date       TEXT    NOT NULL,
    old_rate_micros INTEGER NOT NULL,
    new_rate_micros INTEGER NOT NULL,
    revised_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TRIGGER IF NOT EXISTS keep_revision
AFTER UPDATE OF rate_micros ON exchange_rate
WHEN old.rate_micros <> new.rate_micros
BEGIN
    INSERT INTO rate_revision (source, rate_type, rate_date, old_rate_micros, new_rate_micros)
    VALUES (old.source, old.rate_type, old.rate_date, old.rate_micros, new.rate_micros);
END;

CREATE TABLE IF NOT EXISTS etl_run (
    run_id      INTEGER PRIMARY KEY,
    source      TEXT    NOT NULL,
    window_from TEXT    NOT NULL,
    window_to   TEXT    NOT NULL,
    status      TEXT    NOT NULL CHECK (status IN ('ok', 'failed')),
    inserted    INTEGER NOT NULL DEFAULT 0,
    revised     INTEGER NOT NULL DEFAULT 0,
    unchanged   INTEGER NOT NULL DEFAULT 0,
    error       TEXT,
    finished_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE VIEW IF NOT EXISTS v_exchange_rate AS
SELECT source, rate_type, rate_date, rate_micros / 1e6 AS pen_per_usd
FROM exchange_rate;
