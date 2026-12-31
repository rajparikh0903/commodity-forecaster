"""The six read-only lookups. Every figure the assistant shows comes from here.

Each one returns a small dictionary whose names carry the unit (_usd, _percent, _days).
Differences and verdicts are worked out here too, so nothing after this has to calculate.
"""
import json
from datetime import date
from functools import cache
from pathlib import Path

import yaml

from api import db, stats
from commodities import load
from common import DRIFT_FEATURES, HORIZON, LIVE_SINCE

ROOT = Path(__file__).resolve().parents[2]
COMMODITY = db.FIRST                         # the assistant answers about this one only
COMMODITIES = (COMMODITY,)
FIRST_LIVE_DAY = date.fromisoformat(LIVE_SINCE)
DRIFT_CHECK_CHANGED = date(2026, 12, 30)     # it checked 12 inputs before this day
MODELS = ("lgbm", "ensemble", "naive")
MAX_ROWS = 12


class NoData(Exception):
    """Nothing to show. The message is written for the visitor."""


class BadInput(ValueError):
    """A lookup was called with something it does not accept."""


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


@cache
def settings():
    return yaml.safe_load(read("configs/settings.yaml"))


@cache
def facts():
    return json.loads(read("api/assistant/facts.json"))


@cache
def long_run(commodity=COMMODITY):
    return json.loads(read("evaluation/results.json"))[commodity]


# --- words for figures ---

def day_text(day):
    return f"{day.day} {day:%B %Y}"


def long_day_text(day):
    return f"{day:%A} {day_text(day)}"


def edge_text(percent):
    """How an error compares with no change's: '4.5% larger than assuming no change'."""
    if percent == 0:
        return "the same as assuming no change"
    return f"{abs(percent):.1f}% {'smaller' if percent > 0 else 'larger'} than assuming no change"


def signed_percent(value):
    return f"{value:+.1f}%".replace("-", "\u2212")


# --- inputs ---

def as_day(value, name="date"):
    if value is None or type(value) is date:
        return value
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BadInput(f"{name} must be written as YYYY-MM-DD") from None


def one_of(value, allowed, name):
    if value not in allowed:
        raise BadInput(f"{name} must be one of {', '.join(allowed)}")
    return value


# --- data ---

def all_forecasts(commodity=COMMODITY):
    """One dictionary per day, oldest first, with prices in whole cents, as on the dashboard."""
    if not db.has_table("prediction_log"):
        raise NoData("There are no forecasts yet.")
    source = "MAX(source)" if db.has_column("prediction_log", "source") else "NULL"
    rows = db.query(f"""
        SELECT made_on, {source} AS source, MAX(base_price) AS naive, MAX(actual_price) AS actual,
               MAX(pred_price) FILTER (model = 'lgbm') AS lgbm,
               MAX(pred_price) FILTER (model = 'ensemble') AS ensemble
        FROM {db.rows_of("prediction_log", commodity)} GROUP BY made_on ORDER BY made_on
    """)
    rows = [{k: stats.cents(v) if isinstance(v, float) else v for k, v in row.items()}
            for row in rows if row["lgbm"] is not None]
    if not rows:
        raise NoData("There are no forecasts yet.")
    return rows


def is_live(forecast):
    """Made on its day. A database from before the change does not say so, but its date does."""
    return forecast["source"] == "live" if forecast["source"] else forecast["made_on"] >= FIRST_LIVE_DAY


def split(settled):
    live = sum(is_live(f) for f in settled)
    return {"live": live, "backtest": len(settled) - live}


def nearest(day, days):
    return min(days, key=lambda other: (abs(other - day), other > day))


def about(commodity, forecasts):
    return {"commodity": commodity, "data_until": forecasts[-1]["made_on"]}


def summary(forecast):
    """One forecast and, once it is known, its result."""
    lgbm, naive, actual = forecast["lgbm"], forecast["naive"], forecast["actual"]
    change = stats.cents(lgbm - naive)
    out = {"made_on": forecast["made_on"], "live": is_live(forecast), "settled": actual is not None,
           "base_price_usd": naive, "lgbm_forecast_usd": lgbm, "lgbm_change_usd": change,
           "lgbm_change_percent": round(change / naive * 100, 1), "ensemble_forecast_usd": forecast["ensemble"],
           "actual_price_usd": actual}
    if actual is not None:
        lead = stats.lead(forecast)
        out |= {f"{name}_miss_usd": stats.miss(forecast, model)       # below zero: the forecast was too low
                for name, model in [("lgbm", "lgbm"), ("no_change", "naive"), ("ensemble", "ensemble")]}
        out["closer"] = "lgbm" if lead > 0 else "no_change" if lead < 0 else "tie"
        out["lgbm_direction_right"] = None if actual == naive else (lgbm - naive) * (actual - naive) > 0
    return out


def price_range(made_on, commodity):
    if not db.has_table("forecast_range"):
        return None
    rows = db.query(f"SELECT level, low, high, inside FROM {db.rows_of('forecast_range', commodity)} WHERE made_on = ? AND low IS NOT NULL",
                    [made_on])
    if not rows:
        return None
    r = rows[0]
    return {"level_percent": round(r["level"] * 100), "low_usd": stats.cents(r["low"]),
            "high_usd": stats.cents(r["high"]), "held": r["inside"]}


def due_day(made_on, commodity):
    """The day whose close decides the forecast, or None while it is still ahead."""
    table = load(commodity).daily_table
    if not db.has_table(table):
        return None
    rows = db.query(f"SELECT CAST(date AS DATE) AS day FROM {table} WHERE date > ? ORDER BY date LIMIT 1 OFFSET ?",
                    [made_on, HORIZON - 1])
    return rows[0]["day"] if rows else None


# --- the lookups ---

def get_forecast(made_on=None, commodity=COMMODITY):
    """The forecasts made on one day, or the newest ones."""
    one_of(commodity, COMMODITIES, "commodity")
    made_on = as_day(made_on, "made_on")
    forecasts = all_forecasts(commodity)
    newest = forecasts[-1]
    if made_on is None:
        found = newest
    else:
        found = next((f for f in forecasts if f["made_on"] == made_on), None)
    if found is None:
        if made_on > newest["made_on"]:
            raise NoData(f"There is no forecast made on {long_day_text(made_on)}. The newest was made on "
                         f"{day_text(newest['made_on'])}, and it looks {HORIZON} trading days ahead.")
        close = nearest(made_on, [f["made_on"] for f in forecasts])
        raise NoData(f"There is no forecast made on {long_day_text(made_on)}. "
                     f"The nearest one was made on {day_text(close)}.")
    return {"lookup": "get_forecast", **about(commodity, forecasts), "newest": found is newest,
            "horizon_days": HORIZON, **summary(found), "due_on": due_day(found["made_on"], commodity),
            "range": price_range(found["made_on"], commodity)}


def get_track_record(show="all", start=None, end=None, commodity=COMMODITY):
    """How good the settled forecasts were, with the luck and the long run beside them."""
    one_of(commodity, COMMODITIES, "commodity")
    one_of(show, ("all", "live", "backtest"), "show")
    start, end = as_day(start, "start"), as_day(end, "end")
    if start and end and start > end:
        raise BadInput("start must not be after end")
    forecasts = all_forecasts(commodity)
    settled = [f for f in forecasts if f["actual"] is not None
               and (show == "all" or is_live(f) == (show == "live"))
               and (start is None or f["made_on"] >= start) and (end is None or f["made_on"] <= end)]
    if not settled:
        what = {"all": "forecast", "live": "live forecast", "backtest": "backtest"}[show]
        when = "" if start is None and end is None else " made in that period"
        raise NoData(f"No {what}{when} has a result yet. Each result arrives {HORIZON} trading days after its forecast.")
    misses, lead, calls = stats.average_misses(settled), stats.advantage(settled), stats.direction(settled)
    interval = lead["interval"]
    months = stats.monthly_misses(settled)[-MAX_ROWS:]
    constant = calls["constant"]
    return {
        "lookup": "get_track_record", **about(commodity, forecasts), "show": show, "part": bool(start or end),
        "first_made_on": settled[0]["made_on"], "last_made_on": settled[-1]["made_on"],
        "settled_forecasts": misses["count"], **split(settled),
        "lgbm_average_miss_usd": stats.cents(misses["lgbm"]), "no_change_average_miss_usd": stats.cents(misses["naive"]),
        "lgbm_average_miss_percent": stats.cents(misses["lgbm_percent"]),
        "no_change_average_miss_percent": stats.cents(misses["naive_percent"]),
        "lgbm_closer": misses["lgbm_closer"], "ties": misses["ties"],
        "lgbm_advantage_usd": stats.cents(lead["average"]),
        "advantage_95_interval_usd": None if interval is None else [stats.cents(v) for v in interval],
        "could_be_luck": None if interval is None else interval[0] <= 0 <= interval[1],
        "verdict": stats.verdict(lead),
        "direction_count": calls["count"], "lgbm_direction_right": calls["right"],
        "always_same_call": constant and constant[0], "always_same_call_right": constant and constant[1],
        "months": [{"month": m["month"], "settled_forecasts": m["count"], "lgbm_average_miss_usd": stats.cents(m["lgbm"]),
                    "no_change_average_miss_usd": stats.cents(m["naive"])} for m in months],
        "long_run": fact_values(commodity)["long_run"],
    }


def find_forecasts(kind="biggest_miss", model="lgbm", limit=1, commodity=COMMODITY):
    """The biggest or smallest misses, or the newest forecasts."""
    one_of(commodity, COMMODITIES, "commodity")
    one_of(kind, ("biggest_miss", "smallest_miss", "newest"), "kind")
    one_of(model, MODELS, "model")
    if type(limit) is not int or not 1 <= limit <= 10:
        raise BadInput("limit must be a whole number from 1 to 10")
    forecasts = all_forecasts(commodity)
    if kind == "newest":
        found = forecasts[::-1]
    else:
        found = [f for f in forecasts if stats.miss(f, model) is not None]
        found.sort(key=lambda f: stats.size(f, model), reverse=kind == "biggest_miss")
    if not found:
        raise NoData(f"No forecast by {'the ensemble' if model == 'ensemble' else 'this model'} has a result yet.")
    settled = [f for f in forecasts if f["actual"] is not None]
    return {"lookup": "find_forecasts", **about(commodity, forecasts), "kind": kind, "model": model,
            "settled_forecasts": len(settled), **split(settled),
            "forecasts": [summary(f) for f in found[:limit]]}


def drifted_inputs(commodity, day):
    """How many inputs were checked that day, and the names of those that drifted. None when not saved."""
    if db.has_table("drift_detail"):
        rows = db.query("SELECT input, drifted FROM drift_detail WHERE commodity = ? AND checked_on = ? ORDER BY input",
                        [commodity, day])
        if rows:
            return len(rows), [facts()["inputs"].get(r["input"], r["input"]) for r in rows if r["drifted"]]
    if day == DRIFT_CHECK_CHANGED:      # both rules were used that day
        return None, None
    return (12 if day < DRIFT_CHECK_CHANGED else len(DRIFT_FEATURES)), None


def retrain_state(commodity, wait):
    """The last retrain, how it ended, and how long an alarm still has to wait."""
    logged, table = db.last_retrain(commodity), load(commodity).daily_table
    last = logged or db.earlier_retrain(commodity)
    if last is None:
        return {"last_retrain_data_day": None, "days_since_retrain": None, "days_left_to_wait": 0,
                "retrain_wait_started": False, "last_retrain_result": None}
    result = None
    if db.has_table("retrain_result"):
        rows = db.query("""SELECT outcome, champion_version, new_error_usd, old_error_usd, naive_error_usd
                           FROM retrain_result WHERE commodity = ? AND data_day = ? ORDER BY rowid DESC LIMIT 1""",
                        [commodity, last])
        if rows:
            r = rows[0]
            result = {"outcome": r["outcome"], "version_in_use": r["champion_version"],
                      **{f"{ours}_average_miss_usd": None if r[theirs] is None else stats.cents(r[theirs])
                         for ours, theirs in [("new_model", "new_error_usd"), ("old_model", "old_error_usd"),
                                              ("no_change", "naive_error_usd")]}}
    since = db.query(f"SELECT COUNT(*) AS n FROM {table} WHERE date > ?", [last])[0]["n"] \
        if db.has_table(table) else sum(f["made_on"] > last for f in all_forecasts(commodity))
    return {"last_retrain_data_day": last, "days_since_retrain": since, "days_left_to_wait": max(0, wait - since) if logged else 0,
            "retrain_wait_started": logged is not None, "last_retrain_result": result}


def get_monitoring(checked_on=None, commodity=COMMODITY):
    """Both checks of one day, what raised an alarm, and where retraining stands."""
    one_of(commodity, COMMODITIES, "commodity")
    checked_on = as_day(checked_on, "checked_on")
    errors, drifts = db.error_checks(commodity), db.drift_checks(commodity)
    days = sorted(errors.keys() | drifts.keys())
    if not days:
        raise NoData("No daily check has been saved yet.")
    day = checked_on or days[-1]
    if day not in days:
        if day > days[-1]:
            raise NoData(f"There is no check from {long_day_text(day)}. The newest is from {day_text(days[-1])}.")
        raise NoData(f"There is no check from {long_day_text(day)}. The nearest one is from {day_text(nearest(day, days))}.")
    rules = settings()["monitoring"]
    limits = {"error_limit_percent": round(load(commodity).retrain_threshold * 100, 2),
              "drift_limit_percent": round(rules["drift_share_threshold"] * 100), "retrain_wait_days": rules["retrain_wait_days"],
              "error_window_results": rules["rolling_window_days"]}
    error, drift = errors.get(day, {}), drifts.get(day, {})
    lgbm, naive, share = error.get("lgbm_mape"), error.get("naive_mape"), drift.get("drift_share")
    alarms = []
    if error.get("error_alarm"):
        alarms += ["error_too_high"] if lgbm > limits["error_limit_percent"] else []
        alarms += ["worse_than_no_change"] if naive is not None and lgbm > naive else []
    if drift.get("drift_alarm"):
        alarms.append("drift")
    checked, drifted = drifted_inputs(commodity, day) if share is not None else (None, None)
    held = db.range_results(commodity)
    return {
        "lookup": "get_monitoring", **about(commodity, all_forecasts(commodity)), "checked_on": day, "newest": day == days[-1],
        "lgbm_error_percent": None if lgbm is None else stats.cents(lgbm),
        "no_change_error_percent": None if naive is None else stats.cents(naive),
        "drift_percent": None if share is None else round(share * 100),
        "error_alarm": error.get("error_alarm"), "drift_alarm": drift.get("drift_alarm"), "alarms": alarms,
        "inputs_checked": checked, "inputs_drifted": drifted, **limits, **retrain_state(commodity, limits["retrain_wait_days"]),
        "ranges_scored": held["scored"], "ranges_held": held["inside"],
        "range_aim_percent": round(settings()["ensemble"]["range_level"] * 100),
    }


def get_price_history(start=None, end=None, commodity=COMMODITY):
    """Closing prices between two days. Without dates, the last 5 trading days."""
    one_of(commodity, COMMODITIES, "commodity")
    start, end = as_day(start, "start"), as_day(end, "end")
    if start and end and start > end:
        raise BadInput("start must not be after end")
    table = load(commodity).daily_table
    if not db.has_table(table):
        raise NoData("There are no saved prices yet.")
    rows = db.query(f"SELECT CAST(date AS DATE) AS day, {db.price_column(table)} AS price FROM {table} ORDER BY date")
    if not rows:
        raise NoData("There are no saved prices yet.")
    first_day, last_day = rows[0]["day"], rows[-1]["day"]
    found = [r for r in rows if (end is None or r["day"] <= end)]
    found = found[-HORIZON - 1:] if start is None else [r for r in found if r["day"] >= start]
    if not found:
        raise NoData(f"There are no prices for that period. They run from {day_text(first_day)} to {day_text(last_day)}.")
    first, last = found[0], found[-1]
    high, low = max(found, key=lambda r: r["price"]), min(found, key=lambda r: r["price"])
    change = stats.cents(last["price"]) - stats.cents(first["price"])
    point = lambda name, r: {f"{name}_day": r["day"], f"{name}_price_usd": stats.cents(r["price"])}
    return {"lookup": "get_price_history", "commodity": commodity, "data_until": last_day, "trading_days": len(found),
            **point("first", first), **point("last", last), **point("highest", high), **point("lowest", low),
            "change_usd": stats.cents(change), "change_percent": round(change / first["price"] * 100, 1)}


def fact_values(commodity=COMMODITY):
    """Everything that the {names} in facts.json can stand for, as text."""
    saved, rules, trial = long_run(commodity), settings()["monitoring"], settings()["ensemble"]
    accuracy, tried, retrains = saved["accuracy"], saved["settings"], saved["retraining"]
    start = min(r["first_year"] for r in accuracy["results"])
    old = {r["model"]: r for r in accuracy["results"] if r["first_year"] == start}
    new = {r["model"]: r for r in accuracy["results"] if r["first_year"] != start}
    rule = {(r["rule"], r["wait_days"]): signed_percent(r["edge_percent"]) for r in retrains["rules"]}
    until = lambda section: day_text(date.fromisoformat(saved[section]["data_until"]))
    first, last = old["lgbm"]["first_year"], old["lgbm"]["last_year"]
    return {
        "first_year": first, "last_year": last, "recent_first_year": new["lgbm"]["first_year"],
        "long_run": f"From {first} to {last} LightGBM's error was {edge_text(old['lgbm']['edge_percent'])}.",
        "ensemble_edge": edge_text(old["ensemble"]["edge_percent"]),
        "lgbm_recent_edge": edge_text(new["lgbm"]["edge_percent"]), "lgbm_recent_luck": f"{new['lgbm']['luck_percent']}%",
        "ensemble_recent_edge": edge_text(new["ensemble"]["edge_percent"]),
        "years_lost": accuracy["lgbm_years_lost"], "years": accuracy["years"], "accuracy_until": until("accuracy"),
        "range_held": f"{saved['price_range']['held_percent']}%", "range_until": until("price_range"),
        "range_level": f"{trial['range_level']:.0%}", "takeover_days": trial["takeover_days"],
        **{f"{model}_{end}": signed_percent(tried[model][f"{end}_edge_percent"])
           for model in ("lgbm", "ensemble") for end in ("lowest", "highest")},
        "retraining_first_year": retrains["first_year"], "never_edge": rule["never", None],
        "rule_edge": rule[retrains["in_use"]["rule"], retrains["in_use"]["wait_days"]],
        "retrain_wait": rules["retrain_wait_days"], "rolling_window": rules["rolling_window_days"],
        "error_limit": f"{load(commodity).retrain_threshold:.0%}", "drift_limit": f"{rules['drift_share_threshold']:.0%}",
        "compare_window": settings()["registry"]["compare_window_days"],
        "horizon": HORIZON, "live_since": day_text(FIRST_LIVE_DAY),
    }


def get_project_facts(topic=None, commodity=COMMODITY):
    """One short text about the project, its long-run tests or a word."""
    one_of(commodity, COMMODITIES, "commodity")
    fact = facts()["topics"][one_of(topic, tuple(facts()["topics"]), "topic")]
    values = fact_values(commodity)
    return {"lookup": "get_project_facts", "commodity": commodity, "topic": topic, "title": fact["title"].format(**values),
            "text": fact["text"].format(**values), "link": fact["link"]}


LOOKUPS = {f.__name__: f for f in (get_forecast, get_track_record, find_forecasts, get_monitoring,
                                   get_price_history, get_project_facts)}
