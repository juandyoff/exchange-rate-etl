from datetime import date

import pytest

from fxetl import cli


@pytest.fixture(autouse=True)
def environment(config, monkeypatch):
    monkeypatch.setenv("FX_DB_PATH", str(config.db_path))
    monkeypatch.setenv("FX_SUNAT_URL", config.sunat_url)
    monkeypatch.setenv("FX_FRANKFURTER_URL", config.frankfurter_url)
    monkeypatch.setattr(cli, "lima_today", lambda: date(2026, 12, 25))


def test_load_then_query_a_holiday(capsys):
    assert cli.main(["load"]) == 0
    assert cli.main(["rate", "2026-12-27"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "sunat buy   3.485  published 2026-12-25",
        "sunat sell  3.498  published 2026-12-25",
    ]


def test_one_failing_source_does_not_stop_the_other(fake, capsys):
    fake.sunat = "maintenance"
    assert cli.main(["load"]) == 1
    assert cli.main(["rate", "2026-12-24", "--source", "bcrp"]) == 0
    assert "3.4915" in capsys.readouterr().out


def test_source_option_loads_only_that_source(fake):
    assert cli.main(["load", "--source", "sunat"]) == 0
    assert [path for path, _ in fake.requests] == ["/sunat"]


def test_rate_is_not_carried_more_than_a_week():
    cli.main(["load"])
    assert cli.main(["rate", "2027-01-01"]) == 0
    assert cli.main(["rate", "2027-01-02"]) == 1


def test_status_fails_when_a_source_is_stale(capsys, monkeypatch):
    assert cli.main(["status"]) == 1
    cli.main(["load"])
    assert cli.main(["status"]) == 0
    monkeypatch.setattr(cli, "lima_today", lambda: date(2026, 12, 29))
    capsys.readouterr()
    assert cli.main(["status"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "sunat  last rate 2026-12-25  STALE",
        "bcrp   last rate 2026-12-24  ok",
    ]


@pytest.mark.parametrize(
    "arguments",
    [
        ["load", "--from", "25/12/2026"],
        ["load", "--max-jump", "-1"],
        ["load", "--source", "sbs"],
        ["rate", "2026-02-31"],
        [],
    ],
)
def test_invalid_arguments(arguments):
    with pytest.raises(SystemExit) as stopped:
        cli.main(arguments)
    assert stopped.value.code == 2


@pytest.mark.parametrize(
    "window", [["--from", "2026-12-20", "--to", "2026-12-01"], ["--to", "2026-12-01"]]
)
def test_invalid_window_is_rejected(fake, window):
    assert cli.main(["load", *window]) == 2
    assert fake.requests == []


def test_invalid_environment_is_reported(monkeypatch):
    monkeypatch.setenv("FX_TIMEOUT_SECONDS", "soon")
    assert cli.main(["load"]) == 2


def test_a_file_that_is_not_a_database(config):
    config.db_path.write_text("not a database, just a long enough text file" * 50)
    assert cli.main(["load"]) == 1
