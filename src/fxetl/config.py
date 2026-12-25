import os
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    db_path: Path = Path("data/fx.sqlite")
    sunat_url: str = "https://www.sunat.gob.pe/a/txt/tipoCambio.txt"
    frankfurter_url: str = "https://api.frankfurter.dev/v2/rates"
    timeout_seconds: float = 20
    max_jump: Decimal = Decimal("0.05")

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Config":
        return cls(
            db_path=Path(env.get("FX_DB_PATH", cls.db_path)),
            sunat_url=env.get("FX_SUNAT_URL", cls.sunat_url),
            frankfurter_url=env.get("FX_FRANKFURTER_URL", cls.frankfurter_url),
            timeout_seconds=float(_positive(env, "FX_TIMEOUT_SECONDS", cls.timeout_seconds)),
            max_jump=_positive(env, "FX_MAX_JUMP", cls.max_jump),
        )


def _positive(env: Mapping[str, str], name: str, default: float | Decimal) -> Decimal:
    raw = env.get(name, str(default))
    try:
        value = Decimal(raw)
    except InvalidOperation:
        value = Decimal(0)
    if not value.is_finite() or value <= 0:
        raise ConfigError(f"{name} must be a positive number, got {raw!r}")
    return value
