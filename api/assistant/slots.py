"""Slots: a label and its figure as one piece of text, filled in by Python.

Sentences, from the AI or from simple.py, name a slot such as {lgbm_average_miss}.
They never hold a figure themselves, and check() refuses a sentence that does.
"""
import re
from datetime import date

from api.assistant.lookups import day_text, signed_percent

NAMES = {"lgbm": "LightGBM", "no_change": "no change", "ensemble": "the ensemble", "naive": "no change"}
SLOT = re.compile(r"\{(\w+)\}")
NUMBER_WORDS = re.compile(
    r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundreds?|thousands?|millions?|billions?|dozens?|"
    r"half|halves|thirds?|quarters?|tenths?|once|twice|thrice|doubled?|doubles|tripled?|triples|percent|percentage)\b", re.I)
NOT_PLAIN = re.compile(r"[<>{}$€₹%\[\]`]|https?:|www\.", re.I)


class Rejected(Exception):
    """The sentence may not be shown. The message says why, and never contains the visitor's words."""


def check(text, slots):
    """Only slots that exist, plain words, and no figure outside a slot."""
    if not text or not text.strip():
        raise Rejected("empty")
    unknown = [name for name in SLOT.findall(text) if name not in slots]
    if unknown:
        raise Rejected("unknown slot")
    words = SLOT.sub(" ", text)
    if any(ch.isnumeric() for ch in words):
        raise Rejected("a digit outside a slot")
    if NUMBER_WORDS.search(words):
        raise Rejected("a number word outside a slot")
    if NOT_PLAIN.search(words):
        raise Rejected("not plain text")


def fill(text, slots):
    """Check, fill, and start each sentence with a capital."""
    check(text, slots)
    filled = SLOT.sub(lambda m: slots[m[1]], text).strip()
    return re.sub(r"(^|[.!?] )([a-z])", lambda m: m[1] + m[2].upper(), filled)


# --- words for figures ---

def usd(value):
    return f"${abs(value):,.2f}"


def signed_usd(value):
    return ("+" if value > 0 else "\u2212" if value < 0 else "") + usd(value)


def percent(value):
    return f"{value:.2f}%"


def count(number, one, many=None):
    return f"{number:,} {one if number == 1 else many or one + 's'}"


def change_text(dollars, share):
    if dollars == 0:
        return "no change"
    return f"a {'rise' if dollars > 0 else 'fall'} of {usd(dollars)}, or {abs(share):.1f}%"


def miss_text(value):
    return "exactly right" if value == 0 else f"{usd(value)} too {'high' if value > 0 else 'low'}"


def joined(items):
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def month_text(month):
    return f"{date.fromisoformat(month + '-01'):%B %Y}"


CLOSER = {"lgbm": "LightGBM was closer than no change", "no_change": "no change was closer than LightGBM",
          "tie": "LightGBM and no change missed by the same amount"}


# --- one function for each lookup: its slots and its evidence card ---

def forecast_slots(r):
    made = day_text(r["made_on"])
    slots = {
        "forecast_day": made,
        "lgbm_forecast": f"LightGBM's forecast of {usd(r['lgbm_forecast_usd'])}",
        "lgbm_said": f"LightGBM forecast {usd(r['lgbm_forecast_usd'])}",
        "lgbm_change": change_text(r["lgbm_change_usd"], r["lgbm_change_percent"]),
        "base_price": f"gold's close of {usd(r['base_price_usd'])}",
        "live_or_backtest": "this forecast was made live" if r["live"]
                            else "this forecast is a backtest, filled in later as if made on that day"}
    facts = [("Close that day", usd(r["base_price_usd"])), ("LightGBM forecast", usd(r["lgbm_forecast_usd"]))]
    if r["ensemble_forecast_usd"] is not None:
        slots["ensemble_forecast"] = f"the ensemble's forecast of {usd(r['ensemble_forecast_usd'])}"
        slots["ensemble_said"] = f"the ensemble forecast {usd(r['ensemble_forecast_usd'])}"
        facts.append(("Ensemble forecast, on trial", usd(r["ensemble_forecast_usd"])))
    if r.get("range"):
        span = f"{usd(r['range']['low_usd'])} to {usd(r['range']['high_usd'])}"
        slots["price_range"] = f"an {r['range']['level_percent']}% price range of {span}"
        facts.append((f"{r['range']['level_percent']}% price range", span))
    if r["settled"]:
        slots |= {"actual_price": f"the real price of {usd(r['actual_price_usd'])}",
                  "real_close": f"gold closed at {usd(r['actual_price_usd'])}",
                  "lgbm_result": f"LightGBM was {miss_text(r['lgbm_miss_usd'])}",
                  "no_change_result": "assuming no change was " + {"lgbm": "further away, at ", "no_change": "closer, at ", "tie": "off by the same amount, at "}[r["closer"]]
                                      + miss_text(r["no_change_miss_usd"]),
                  "lgbm_miss": f"LightGBM's miss of {usd(r['lgbm_miss_usd'])}",
                  "no_change_miss": f"{usd(r['no_change_miss_usd'])} for assuming no change",
                  "closer": CLOSER[r["closer"]]}
        facts += [("Real price", usd(r["actual_price_usd"])), ("LightGBM miss", usd(r["lgbm_miss_usd"])),
                  ("No change miss", usd(r["no_change_miss_usd"]))]
    else:
        slots["result_state"] = "the result is not known yet"
    facts.append(("Kind", "Live" if r["live"] else "Backtest"))
    return slots, {"title": f"Forecast made on {made}", "facts": facts, "link": f"/forecasts?made={r['made_on']}"}


def get_forecast(r):
    slots, card = forecast_slots(r)
    slots["horizon"] = f"{r['horizon_days']} trading days"
    if r.get("due_on"):
        slots["due_day"] = day_text(r["due_on"])
    return slots, card


def get_track_record(r):
    lead, low_high = r["lgbm_advantage_usd"], r["advantage_95_interval_usd"]
    several = {"all": "settled forecast", "live": "live forecast", "backtest": "backtest"}[r["show"]]
    number = count(r["settled_forecasts"], several)
    if r["show"] == "all":
        number += f" ({r['live']} live and {count(r['backtest'], 'backtest')})"
    slots = {
        "verdict": r["verdict"],
        "settled_count": number,
        "live_count": count(r["live"], "live forecast"), "backtest_count": count(r["backtest"], "backtest"),
        "period": f"forecasts made from {day_text(r['first_made_on'])} to {day_text(r['last_made_on'])}",
        "lgbm_average_miss": f"LightGBM's average miss of {usd(r['lgbm_average_miss_usd'])}",
        "no_change_average_miss": f"{usd(r['no_change_average_miss_usd'])} for assuming no change",
        "average_misses_percent": f"{percent(r['lgbm_average_miss_percent'])} of the price, against "
                                  f"{percent(r['no_change_average_miss_percent'])} for no change",
        "lgbm_advantage": f"LightGBM's average miss is {usd(lead)} {'smaller' if lead > 0 else 'larger'} than no change's"
                          if lead else "both average misses are the same",
        "closer_count": f"LightGBM was closer than no change in {r['lgbm_closer']} of {r['settled_forecasts']}",
        "long_run_result": r["long_run"].rstrip(".")}
    facts = [("Settled forecasts", str(r["settled_forecasts"])), ("Of those live", str(r["live"])),
             ("LightGBM average miss", usd(r["lgbm_average_miss_usd"])),
             ("No change average miss", usd(r["no_change_average_miss_usd"])),
             ("LightGBM's advantage", signed_usd(lead))]
    if low_high:
        slots["advantage_interval"] = (f"the 95% interval of that difference runs from {signed_usd(low_high[0])} "
                                       f"to {signed_usd(low_high[1])}")
        slots["luck_verdict"] = "it could be luck" if r["could_be_luck"] else "luck alone is unlikely to explain it"
        facts.append(("95% interval", f"{signed_usd(low_high[0])} to {signed_usd(low_high[1])}"))
    else:
        slots["luck_verdict"] = "there are too few results to tell skill from luck"
    if r["always_same_call"]:
        slots["direction_result"] = (f"LightGBM called up or down correctly in {r['lgbm_direction_right']} of {r['direction_count']} "
                                     f"forecasts, and always saying \"{r['always_same_call']}\" would have been right in "
                                     f"{r['always_same_call_right']}")
        facts.append(("Direction right", f"{r['lgbm_direction_right']} of {r['direction_count']}"))
    if len(r["months"]) > 1:
        month = lambda m: f"{month_text(m['month'])} at {usd(m['lgbm_average_miss_usd'])}"
        ranked = sorted(r["months"], key=lambda m: m["lgbm_average_miss_usd"])
        slots["best_month"], slots["worst_month"] = month(ranked[0]), month(ranked[-1])
    link = "/track-record" + {"all": "", "live": "?show=live", "backtest": "?show=backtests"}[r["show"]]
    return slots, {"title": f"Track record, {day_text(r['first_made_on'])} to {day_text(r['last_made_on'])}", "facts": facts, "link": link}


def find_forecasts(r):
    first = r["forecasts"][0]
    slots, card = forecast_slots(first)
    who = "LightGBM's" if r["model"] == "lgbm" else NAMES[r["model"]] + "'s"
    key = {"lgbm": "lgbm_miss_usd", "naive": "no_change_miss_usd", "ensemble": "ensemble_miss_usd"}[r["model"]]
    many = r["forecasts"]
    card["title"] = {"biggest_miss": f"{who} biggest miss", "smallest_miss": f"{who} smallest miss",
                     "newest": "Newest forecast"}[r["kind"]].capitalize().replace("Lightgbm", "LightGBM")
    card["facts"].insert(0, ("Made on", day_text(first["made_on"])))
    if r["kind"] != "newest":
        slots["found_miss"] = (f"{who} {'biggest' if r['kind'] == 'biggest_miss' else 'smallest'} miss was "
                               f"{miss_text(first[key])}")
    slots["searched"] = f"{count(r['settled_forecasts'], 'settled forecast')}, {r['live']} {'was' if r['live'] == 1 else 'were'} made live"
    if len(many) > 1:
        show = lambda f: day_text(f["made_on"]) + (f" ({usd(f[key])})" if r["kind"] != "newest" else f" ({usd(f['lgbm_forecast_usd'])})")
        slots["others"] = joined([show(f) for f in many[1:]])
        card = {"title": card["title"], "link": card["link"],
                "facts": [(day_text(f["made_on"]), usd(f[key] if r["kind"] != "newest" else f["lgbm_forecast_usd"])) for f in many]}
    return slots, card


ALARM_TEXT = {"error_too_high": "LightGBM's error is above its limit", "worse_than_no_change": "LightGBM's error is larger than no change's",
              "drift": "too many inputs have drifted"}
OUTCOME = {"promoted": "the new model took over", "rejected": "the new model did not take over, and the old model stayed in use",
           "reset": "the new model took over, because the old one could not be tested fairly",
           "first": "it was the first model"}


def get_monitoring(r):
    limit, wait = r["error_limit_percent"], r["retrain_wait_days"]
    slots = {"check_day": day_text(r["checked_on"]), "retrain_wait": f"at least {count(wait, 'trading day')} between retrains"}
    facts = [("Checked on", day_text(r["checked_on"]))]
    names = {"drift": "drift", "error_too_high": "error", "worse_than_no_change": "error"}
    raised = list(dict.fromkeys(names[a] for a in r["alarms"]))
    slots["alarm_state"] = ("no check raised an alarm" if not raised else f"the {raised[0]} check raised an alarm" if len(raised) == 1
                            else "both the error check and the drift check raised an alarm")
    if r["alarms"]:
        slots["alarm_reason"] = joined([ALARM_TEXT[a] for a in r["alarms"]])
    if r["lgbm_error_percent"] is None:
        slots["error_result"] = "there was no error to check"
    else:
        other = r["no_change_error_percent"]
        beside = "" if other is None else f", against {percent(other)} for no change"
        slots["error_result"] = f"LightGBM's error over the last {r['error_window_results']} results was {percent(r['lgbm_error_percent'])}{beside}"
        slots["error_limit"] = f"the error limit of {limit:g}%"
        facts.append(("LightGBM error", percent(r["lgbm_error_percent"])))
        facts += [("No change error", percent(other))] if other is not None else []
        facts.append(("Error limit", f"{limit:g}%"))
    if r["drift_percent"] is None:
        slots["drift_result"] = "drift was not checked"
    else:
        checked = f" {r['inputs_checked']}" if r["inputs_checked"] else ""
        slots["drift_result"] = f"{r['drift_percent']}% of the{checked} checked inputs had drifted"
        slots["drift_limit"] = f"the drift limit of {r['drift_limit_percent']}%"
        facts += [("Inputs drifted", f"{r['drift_percent']}%"), ("Drift limit", f"{r['drift_limit_percent']}%")]
    if r["inputs_drifted"]:
        slots["drifted_inputs"] = joined(r["inputs_drifted"])
    elif r["inputs_drifted"] is None:
        slots["drifted_inputs"] = "not saved for that day"
    if r["last_retrain_data_day"] is None:
        slots["last_retrain"] = "no retrain has been recorded yet"
        slots["retrain_when"] = "the next alarm can start a retrain straight away"
    else:
        day, left = day_text(r["last_retrain_data_day"]), r["days_left_to_wait"]
        slots["last_retrain"] = f"the last retrain used data up to {day}"
        slots["retrain_when"] = ("the next alarm can start a retrain straight away" if not r["retrain_wait_started"]
                                 else f"no retrain can start for another {count(left, 'trading day')}" if left
                                 else "the wait is over, so an alarm can start a retrain")
        facts += [("Last retrain", day), ("Trading days left to wait", str(left))]
        result = r["last_retrain_result"]
        slots["retrain_result"] = OUTCOME[result["outcome"]] if result else "whether the new model won is not saved for that retrain"
        if result and result["new_model_average_miss_usd"] is not None:
            against = [f"{usd(result[k])} for {name}" for k, name in
                       [("old_model_average_miss_usd", "the old one"), ("no_change_average_miss_usd", "no change")] if result[k] is not None]
            slots["retrain_errors"] = f"the new model's average miss was {usd(result['new_model_average_miss_usd'])}, against {joined(against)}"
            facts.append(("Result", {"promoted": "New model in use", "reset": "New model in use", "first": "First model", "rejected": "Old model kept"}[result["outcome"]]))
    if r["ranges_scored"]:
        held, scored = r["ranges_held"], r["ranges_scored"]
        slots["range_result"] = f"the real price landed inside the range in {held} of {scored} cases, or {held / scored:.0%}"
    else:
        slots["range_result"] = "no price range has a result yet"
    slots["range_aim"] = f"the aim is {r['range_aim_percent']}%"
    link = "/monitoring" if r["newest"] else f"/monitoring?day={r['checked_on']}"
    return slots, {"title": "Daily check", "facts": facts, "link": link}


def get_price_history(r):
    span = f"from {day_text(r['first_day'])} to {day_text(r['last_day'])}"
    slots = {"period": span, "price_change": change_text(r["change_usd"], r["change_percent"]),
             "first_price": f"{usd(r['first_price_usd'])} on {day_text(r['first_day'])}",
             "last_price": f"{usd(r['last_price_usd'])} on {day_text(r['last_day'])}",
             "highest_price": f"{usd(r['highest_price_usd'])} on {day_text(r['highest_day'])}",
             "lowest_price": f"{usd(r['lowest_price_usd'])} on {day_text(r['lowest_day'])}"}
    return slots, {"title": f"Gold price {span}", "link": "/forecasts", "facts": [
        ("First close", usd(r["first_price_usd"])), ("Last close", usd(r["last_price_usd"])),
        ("Change", f"{signed_usd(r['change_usd'])} ({signed_percent(r['change_percent'])})"),
        ("Highest close", usd(r["highest_price_usd"])), ("Lowest close", usd(r["lowest_price_usd"]))]}


def get_project_facts(r):
    return {"explanation": r["text"].rstrip(".")}, {"title": r["title"], "facts": [], "link": r["link"]}


MAKERS = {f.__name__: f for f in (get_forecast, get_track_record, find_forecasts, get_monitoring, get_price_history, get_project_facts)}


def prepare(results):
    """The slots and evidence cards of one or two lookups. The second one's slots end in _2 where names repeat."""
    slots, cards = {}, []
    for result in results:
        more, card = MAKERS[result["lookup"]](result)
        slots |= {f"{name}_2" if name in slots else name: text for name, text in more.items()}
        cards.append({**card, "facts": [{"label": label, "value": value} for label, value in card["facts"]]})
    return slots, cards
