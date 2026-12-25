from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal

from fxetl.sources import Rate

# USD/PEN has stayed between 2.54 and 4.14 since 1997.
MIN_RATE = Decimal(1)
MAX_RATE = Decimal(10)
MAX_DECIMALS = 6


def find_problems(
    rates: Sequence[Rate], previous: Mapping[str, Decimal], today: date, max_jump: Decimal
) -> list[str]:
    """Describe every reason not to load the batch.

    `previous` holds the last known value of each rate type before the batch starts.
    """
    if not rates:
        return ["the source returned no rates"]

    problems = []
    seen = {}
    last = dict(previous)
    for rate in sorted(rates, key=lambda rate: rate.rate_date):
        label = f"{rate.rate_date} {rate.rate_type} {rate.value}"
        key = rate.rate_date, rate.rate_type
        if key in seen:
            problems.append(f"{label}: repeated date")
            continue
        seen[key] = rate.value
        if rate.rate_date > today + timedelta(days=1):
            problems.append(f"{label}: date is in the future")
        if not MIN_RATE <= rate.value <= MAX_RATE:
            problems.append(f"{label}: outside {MIN_RATE} to {MAX_RATE}")
            continue
        if -rate.value.as_tuple().exponent > MAX_DECIMALS:
            problems.append(f"{label}: more than {MAX_DECIMALS} decimals")
        before = last.get(rate.rate_type)
        if before is not None and abs(rate.value / before - 1) > max_jump:
            problems.append(f"{label}: moved more than {max_jump:.1%} from {before}")
        last[rate.rate_type] = rate.value

    for (day, rate_type), buy in seen.items():
        if rate_type == "buy" and buy > seen.get((day, "sell"), buy):
            problems.append(f"{day}: buy {buy} is above sell {seen[day, 'sell']}")
    return problems
