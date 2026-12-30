"""Figures about past forecasts, worked out the same way as on the dashboard.

frontend/src/domain/statistics.ts holds the same formulas. Both are tested against
tests/fixtures/track_record.json, so they cannot drift apart.

A forecast is a dictionary: made_on, naive (the close that day), lgbm, ensemble, actual.
"""
import math

from common import HORIZON

MINIMUM_FOR_INTERVAL = 30      # with fewer results an interval says nothing useful


def cents(value):
    """Rounds halves up, as JavaScript does. Python's round() would sometimes differ by a cent."""
    return math.floor(value * 100 + 0.5) / 100


def miss(forecast, model):
    """Forecast minus real price, or None when either is missing."""
    guess, actual = forecast[model], forecast["actual"]
    return None if guess is None or actual is None else cents(guess - actual)


def size(forecast, model):
    return abs(miss(forecast, model))


def lead(forecast):
    """How much closer LightGBM was than no change. Below zero means it was further away."""
    return cents(size(forecast, "naive") - size(forecast, "lgbm"))


def mean(values):
    return sum(values) / len(values)


def average_misses(settled):
    """Average misses in dollars and percent, and who was closer how often. None without results."""
    if not settled:
        return None
    percent = lambda model: mean([size(f, model) / f["actual"] * 100 for f in settled])
    return {"count": len(settled),
            "lgbm": mean([size(f, "lgbm") for f in settled]),
            "naive": mean([size(f, "naive") for f in settled]),
            "lgbm_percent": percent("lgbm"), "naive_percent": percent("naive"),
            "lgbm_closer": sum(lead(f) > 0 for f in settled),
            "ties": sum(lead(f) == 0 for f in settled)}


def monthly_misses(settled):
    """The averages for each month in which forecasts were made, oldest first."""
    months = {}
    for f in settled:
        months.setdefault(f["made_on"].strftime("%Y-%m"), []).append(f)
    return [{"month": month, **average_misses(months[month])} for month in sorted(months)]


def t95(degrees):
    """Two-sided 95% point of Student's t. Accurate to 4 decimals from 20 degrees of freedom."""
    z = 1.959963984540054
    return (z + (z ** 3 + z) / (4 * degrees)
            + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * degrees ** 2)
            + (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / (384 * degrees ** 3))


def advantage(settled):
    """How much smaller LightGBM's miss is than no change's, with a 95% interval.

    Forecasts made on neighbouring days share most of their five days, so they are not
    independent. This is the Diebold-Mariano test with the small-sample correction of
    Harvey, Leybourne and Newbold, which allows for that overlap.
    """
    leads = [size(f, "naive") - size(f, "lgbm") for f in settled]
    n = len(leads)
    if n == 0:
        return None
    average = mean(leads)
    if n < MINIMUM_FOR_INTERVAL:
        return {"average": average, "count": n, "interval": None}

    def covariance(lag):
        return sum((leads[i] - average) * (leads[i - lag] - average) for i in range(lag, n)) / n

    lags = range(1, HORIZON)
    variance = covariance(0) + 2 * sum(covariance(lag) for lag in lags)
    if variance <= 0:       # the plain sum can come out below zero, fading weights cannot
        variance = covariance(0) + 2 * sum((1 - lag / HORIZON) * covariance(lag) for lag in lags)
    correction = (n + 1 - 2 * HORIZON + HORIZON * (HORIZON - 1) / n) / n
    reach = t95(n - 1) * math.sqrt(max(variance, 0) / n / correction)
    return {"average": average, "count": n, "interval": (average - reach, average + reach)}


def direction(settled):
    """How often LightGBM called up or down correctly, beside always making the better call."""
    sign = lambda value: (value > 0) - (value < 0)
    moved = [f for f in settled if f["actual"] != f["naive"]]
    up = sum(f["actual"] > f["naive"] for f in moved)
    down = len(moved) - up
    constant = None if not moved else ("up", up) if up > down else ("down", down)
    return {"count": len(moved), "constant": constant,
            "right": sum(sign(f["lgbm"] - f["naive"]) == sign(f["actual"] - f["naive"]) for f in moved)}


def verdict(lead):
    """The heading of the Track record screen, from advantage()."""
    if lead is None:
        return "No forecast has a result yet"
    if lead["interval"] is None:
        return f"Too early to tell, with only {lead['count']} result{'' if lead['count'] == 1 else 's'}"
    if cents(lead["average"]) == 0:
        return "LightGBM and no change are level"
    ahead = lead["average"] > 0
    low, high = lead["interval"]
    if low <= 0 <= high:
        return f"LightGBM is {'ahead' if ahead else 'behind'}, but it could be luck"
    return "LightGBM is ahead of no change" if ahead else "LightGBM is behind no change"
