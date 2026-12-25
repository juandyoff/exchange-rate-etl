from decimal import Decimal
from pathlib import Path

import pytest

from fxetl.config import Config, ConfigError


def test_defaults_apply_without_variables():
    assert Config.from_env({}) == Config()


def test_variables_override_defaults():
    config = Config.from_env({"FX_DB_PATH": "/srv/fx.db", "FX_MAX_JUMP": "0.10"})
    assert config.db_path == Path("/srv/fx.db")
    assert config.max_jump == Decimal("0.10")


@pytest.mark.parametrize("value", ["", "abc", "0", "-1", "NaN", "Infinity"])
def test_invalid_number_names_the_variable(value):
    with pytest.raises(ConfigError, match="FX_MAX_JUMP"):
        Config.from_env({"FX_MAX_JUMP": value})
