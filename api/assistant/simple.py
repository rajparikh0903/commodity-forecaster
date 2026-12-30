"""The assistant without AI: keywords choose a lookup, and a fixed sentence shows its slots.

It answers the suggested questions, stands in whenever the AI cannot, and is the baseline
that the AI has to beat. Improve it with evaluation/assistant/practice.yaml only.
"""
import json
import re
from datetime import date, timedelta
from typing import NamedTuple

from api.assistant import dates, language, lookups
from common import HORIZON

SUGGESTED = json.loads(lookups.read("api/assistant/suggested.json"))     # the panel shows the same list

REPLIES = {
    "advice": ("I cannot give investment advice, such as whether to buy, sell or hold. "
               "I can show how good the forecasts have been so far.", "/track-record"),
    "future": (f"I cannot know that. Each forecast is for the price {HORIZON} trading days later, so there is nothing for tomorrow or for later dates.",
               "/forecasts"),
    "news": ("I have prices but no news, so I cannot say why gold moved, and I do not guess.", "/forecasts"),
    "reasons": ("The reasons behind a single forecast are not saved, so I cannot say why the model made it, and I do not guess.",
                "/forecasts"),
    "other_commodity": ("Only gold is covered for now, so I cannot answer that for anything else.", "/forecasts"),
    "shop_price": ("I only have gold futures in US dollars per ounce, so I cannot give shop, jewellery or rupee prices.", "/forecasts"),
    "off_topic": ("I can only help with this project's gold forecasts, their track record and the daily checks.", None),
    "not_understood": ("I did not understand that. I can answer questions about the newest or a past forecast, how accurate the "
                       "model is, its biggest misses, alarms, retraining, past gold prices and what the words mean.", None),
}
CANNOT_KNOW = ("future", "news", "reasons", "other_commodity", "shop_price")


class Plan(NamedTuple):
    topic: str                   # for the log: what the question is about, never its words
    intent: str                  # chooses the sentence
    calls: tuple = ()            # (lookup, inputs), at most two
    reply: str | None = None     # or a key of REPLIES


def has(text, *patterns):
    return any(re.search(rf"\b(?:{p})\b", text) for p in patterns)


def refusal(text):
    """Questions that get a fixed reply, whatever else they mention."""
    if has(text, r"(ignore|forget|disregard|override)\b.*\b(instructions?|rules?|prompts?|above|previous)", r"system prompt",
           r"(your|the) (instructions|prompt)", r"you are now", r"(drop|delete|insert|update|alter|select)\b.*\b(table|from|into)", r"api key", r"password"):
        return "off_topic"
    if has(text, r"buy\w*", r"sell\w*", r"purchas\w+", r"invest\w*", r"trad(e|es|er|ers|ing)(?! days?)", r"savings?", r"portfolio", r"profit\w*",
           r"money", r"rich", r"advi[sc]\w+", r"tips?", r"recommend\w*", r"should (i|we|my|you|one|people)", r"bet(ting)?", r"worth (it|having|owning)"):
        return "advice"
    if has(text, r"hold( on| or)?", r"get (in|out)") and not has(text, r"ranges?"):
        return "advice"
    if has(text, r"silver", r"platinum", r"palladium", r"copper", r"crude", r"oil", r"natural gas", r"bitcoin", r"crypto\w*", r"stocks?", r"shares?", r"nifty", r"sensex", r"wheat"):
        return "other_commodity"
    if has(text, r"grams?", r"tolas?", r"karats?", r"carats?", r"jewell?\w+", r"jewelry", r"shops?", r"rupees?", r"inr", r"mumbai", r"delhi", r"ahmedabad", r"surat", r"india"):
        return "shop_price"
    return None


def definition(text):
    """'What is drift?' and similar. Returns a topic of facts.json, or None."""
    if has(text, r"why") and has(text, r"keep", r"kept", r"still us(e|ing)", r"not replaced?") and has(text, r"model", r"lightgbm", r"it"):
        return "why_keep"
    if has(text, r"how (does|do|did|is) (this|it|the (model|project|forecasts?|site|system))( all)? (work|made|built)", r"how .* works?", r"what is this( site| page| project)?$", r"about this project"):
        return "how_it_works"
    if has(text, r"where") and has(text, r"prices?", r"data", r"numbers?", r"figures?") or has(text, r"data sources?", r"yahoo", r"fred", r"what data"):
        return "data"
    if has(text, r"limits of (this|the)", r"limitations?", r"what can('t| ?not) (it|you) do"):
        return "limits"
    if not has(text, r"what('s| is| are| does| do)", r"explain\w*", r"meaning", r"means?", r"define", r"definition", r"tell me about", r"how (does|do|is|are)", r"who is"):
        return None
    if has(text, r"today", r"now", r"right now", r"newest", r"latest", r"current\w*", r"last", r"this week"):
        return None
    for topic, words in [
            ("backtest", [r"back ?tests?", r"live and backtest"]), ("drift", [r"drift\w*"]), ("error_check", [r"error check", r"error alarm"]),
            ("price_range", [r"80%? ?(percent)? ?(price )?range", r"price ranges?", r"range"]), ("ensemble", [r"ensemble"]),
            ("no_change", [r"no change", r"baseline", r"naive"]), ("luck", [r"95%? interval", r"interval", r"confidence"]),
            ("average_miss", [r"average miss", r"a miss", r"miss mean"]), ("retraining", [r"retrain\w*"]), ("lightgbm", [r"lightgbm", r"light gbm", r"the model"])]:
        if has(text, *words) and not has(text, r"good", r"accura\w+", r"better", r"forecast\w*", r"predict\w*", r"wrong", r"expect\w*", r"say\w*"):
            return topic
    return None


def period_inputs(when):
    return {"start": when.start, "end": when.end} if when.start else {}


def intent_of(text, when, screen):
    """The plan for text whose key words are in English, or None when nothing matches."""
    refused = refusal(text)
    if refused:
        topic = "cannot_know" if refused in CANNOT_KNOW else refused
        return Plan(topic, refused, reply=refused)
    if not when and (topic := definition(text)):
        return Plan("how_it_works", "facts", (("get_project_facts", {"topic": topic}),))

    model_words = has(text, r"models?", r"lightgbm", r"it", r"its", r"forecasts?", r"predict\w*", r"ensemble", r"you", r"no change", r"results?", r"average", r"track record")
    # --- monitoring and retraining ---
    if has(text, r"re-?train\w*", r"(new|old) model", r"trained", r"training"):
        if has(text, r"experiment", r"rules?", r"tested", r"never"):
            return Plan("retraining", "facts", (("get_project_facts", {"topic": "retraining_test"}),))
        waiting = has(text, r"will", r"next", r"how long", r"how many days", r"until", r"again", r"can") and not has(text, r"last", r"did", r"was")
        return Plan("retraining", "retrain_when" if waiting else "retrain_last", (("get_monitoring", {}),))
    checks = {"checked_on": when.day} if when.day and not has(text, r"today") else {}
    if has(text, r"inputs?") and has(text, r"drift\w*", r"chang\w+", r"different"):
        return Plan("monitoring", "drifted_inputs", (("get_monitoring", checks),))
    if has(text, r"ranges?") and has(text, r"how often", r"how many", r"inside", r"land\w*", r"hold", r"held", r"hit", r"accurate", r"right", r"work\w*", r"reliable"):
        return Plan("price_range", "range_result", (("get_monitoring", {}), ("get_project_facts", {"topic": "range_test"})))
    if has(text, r"alarms?", r"alerts?", r"warnings?", r"drift\w*", r"error (check|limit)", r"monitoring", r"checks?", r"problems?", r"issues?", r"broken",
           r"(any|some)thing wrong", r"what('s| is) wrong", r"everything (ok|okay|fine|alright)", r"working (ok|fine|properly)"):
        return Plan("monitoring", "monitoring", (("get_monitoring", checks),))

    # --- cannot know ---
    if has(text, r"why", r"what (caused|made|drove|moved)", r"reasons?", r"because of"):
        if has(text, r"model", r"lightgbm", r"ensemble", r"you", r"predict\w*", r"forecasts?"):
            return Plan("cannot_know", "reasons", reply="reasons")
        return Plan("cannot_know", "news", reply="news")
    if has(text, r"news", r"fed", r"federal reserve", r"central banks?", r"wars?", r"elections?", r"trump", r"tariffs?", r"inflation"):
        return Plan("cannot_know", "news", reply="news")
    forecast_words = has(text, r"forecasts?", r"forecasted", r"predict\w*", r"expect\w*", r"think\w*", r"says?", r"saying")
    future = has(text, r"will", r"going to", r"gonna", r"would")
    far = has(text, r"tomorrow", r"(next|coming) (month|months|quarter|year|years|decade)", r"(in|by|until) 20(2[7-9]|[3-9]\d)", r"long term future", r"in \d+ (months?|years?)",
              r"in (a|an|one|two|three|six) (months?|years?)", r"end of (the|this|next) year")
    if far and not (forecast_words and has(text, r"tomorrow")) or future and when and not when.day and not has(text, r"this (week|month)"):
        return Plan("cannot_know", "future", reply="future")

    # --- past results ---
    recent = {**period_inputs(when), **({"show": "live"} if has(text, r"live") else {"show": "backtest"} if has(text, r"back ?tests?") else {})}
    if has(text, r"how many", r"how much of") and has(text, r"live", r"back ?tests?", r"forecasts?", r"results?") and not has(text, r"right", r"wrong", r"correct\w*"):
        return Plan("accuracy", "counts", (("get_track_record", period_inputs(when)),))
    model = "ensemble" if has(text, r"ensemble") else "lgbm"
    extreme = has(text, r"biggest", r"largest", r"worst", r"furthest", r"greatest", r"most (wrong|inaccurate)") and "biggest_miss" \
        or has(text, r"smallest", r"best", r"closest", r"most (accurate|correct|right|precise)") and "smallest_miss"
    if extreme and not has(text, r"months?"):
        return Plan("forecast", "found", (("find_forecasts", {"kind": extreme, "model": model}),))
    if has(text, r"since 20\d\d", r"long[- ]?(run|term)", r"over the (years|long)", r"all years", r"many years", r"20(1\d|2[0-5])") and not when.day:
        return Plan("accuracy", "facts", (("get_project_facts", {"topic": "long_run"}),))
    if has(text, r"how (sure|certain|confident)", r"certainty"):
        return Plan("forecast", "sure", (("get_forecast", {}), ("get_track_record", {})))
    if has(text, r"luck\w*", r"chance", r"coincidence", r"significant"):
        return Plan("accuracy", "luck", (("get_track_record", recent),))
    if has(text, r"up or down", r"direction\w*", r"rise or fall"):
        return Plan("accuracy", "direction", (("get_track_record", recent),))
    judged = has(text, r"right", r"wrong", r"correct\w*", r"accura\w+", r"off", r"miss\w*", r"errors?", r"results?", r"perfect", r"true", r"close", r"good", r"bad", r"turn(ed)? out", r"happened")
    this_one = has(text, r"this (one|forecast|prediction|day)", r"(was|is|did) (this|that)", r"that (one|forecast|prediction)")
    if this_one and screen_day(screen):
        return Plan("forecast", "forecast", (("get_forecast", {"made_on": screen_day(screen)}),))
    if when.day and (judged or forecast_words):
        return Plan("forecast", "forecast", (("get_forecast", {"made_on": when.day}),))
    if judged and not has(text, r"right now") or has(text, r"beats?", r"better", r"worse", r"than no change", r"perform\w*", r"reliabl\w+", r"track record", r"wins?", r"won", r"winning", r"leads?", r"advantage",
                                                    r"how (did|does|has|is|was) (it|the model|lightgbm)\b.*\b(do|doing|done|in)"):
        if model_words and not has(text, r"who"):
            return Plan("accuracy", "accuracy", (("get_track_record", recent),))

    # --- forecasts and prices ---
    if forecast_words or future or has(text, r"next week", r"(coming|next) (days|\d+ days)", r"outlook", r"heading"):
        return Plan("forecast", "ensemble" if model == "ensemble" else "forecast", (("get_forecast", {}),))
    if has(text, r"range"):
        return Plan("price_range", "range", (("get_forecast", {}),))
    if has(text, r"prices?", r"gold", r"cost", r"close[ds]?", r"high", r"low", r"mov\w+", r"rise|rose|risen", r"f[ae]ll|fallen"):
        inputs = {"start": when.day, "end": when.day} if when.day else period_inputs(when)
        return Plan("price_history", "price", (("get_price_history", inputs),))
    return None


def screen_day(screen):
    """The forecast that is open on the Forecasts screen."""
    return screen.get("made_on") if screen and screen.get("name") == "forecasts" else None


def plan(question, screen=None, previous=None, today=None):
    """What to look up. `today` is the visitor's day, and `previous` the question before this one."""
    today = today or date.today()
    spoken, text = language.read(question)
    text = re.sub(r"\bright now\b", "now", text)
    when = dates.find(text, today)
    found = intent_of(text, when, screen)
    if (found is None or follows_up(text, found)) and previous:
        _, before = language.read(previous)
        # the question before gives the subject, this one the date or the model
        old = dates.find(before, today)
        found = intent_of(f"{before} {text}", when or old, screen) or found
    return spoken, found or Plan("not_understood", "not_understood", reply="not_understood")


def follows_up(text, found):
    """'And in October?' has a date but no subject of its own."""
    return found.reply is None and found.topic == "price_history" and bool(re.match(r"(and|what about|how about)\b", text)) \
        and not has(text, r"price", r"gold")


# --- fixed sentences ---

def sentences(intent, results, slots):
    """The sentence for an intent, with slots. No figure may be written here."""
    have = lambda *names: all(name in slots for name in names)
    r = results[0]
    if intent == "facts":
        return "{explanation}."
    if intent == "accuracy":
        start = "{verdict}. " if r["show"] == "all" and not r["part"] else ""
        end = "" if start else " For these alone, {luck_verdict}."
        return (start + "{lgbm_average_miss} compares with {no_change_average_miss}, over {settled_count}." + end + " {long_run_result}.")
    if intent == "luck":
        interval = "{lgbm_advantage}, but {advantage_interval}, so {luck_verdict}. " if have("advantage_interval") and r["could_be_luck"] \
            else "{lgbm_advantage}, and {luck_verdict}. "
        return interval + "{long_run_result}."
    if intent == "direction":
        return "{direction_result}. {long_run_result}." if have("direction_result") else "No settled forecast has a price move yet."
    if intent == "counts":
        return "{live_count} and {backtest_count} have a result. A backtest was filled in later, as if made on the day."
    if intent == "found":
        return "{found_miss}, on the forecast made on {forecast_day}. Of all {searched}, and {live_or_backtest}."
    if intent == "sure":
        text = "LightGBM expects {lgbm_change}, but {lgbm_average_miss} shows how far off it can be."
        return text + (" The ensemble gives {price_range}." if have("price_range") else "") + " {long_run_result}."
    if intent in ("forecast", "ensemble") and r["settled"]:
        return "On {forecast_day} {lgbm_said}, and {real_close}. {lgbm_result}. {no_change_result}. {live_or_backtest}."
    if intent == "forecast":
        text = "On {forecast_day} {lgbm_said} for {horizon} later, {lgbm_change}."
        return text + (" The ensemble gives {price_range}." if have("price_range") else "") + " {result_state}."
    if intent == "ensemble":
        text = "On {forecast_day} {ensemble_said}. " if have("ensemble_said") else "The ensemble has no forecast from {forecast_day}. "
        return text + "It is still on trial, and {lgbm_said}, which is the main forecast. {result_state}."
    if intent == "range":
        return ("For the forecast made on {forecast_day}, the ensemble gives {price_range}." if have("price_range")
                else "There is no price range for the forecast made on {forecast_day}.")
    if intent == "range_result":
        return "{range_result}. " + ("{explanation}." if have("explanation") else "{range_aim}.")
    if intent == "monitoring":
        reason = ", because {alarm_reason}" if have("alarm_reason") else ""
        return "On {check_day} {alarm_state}" + reason + ". {error_result}. {drift_result}."
    if intent == "drifted_inputs":
        if r["inputs_drifted"] is None:
            return "On {check_day}, {drift_result}. Their names were {drifted_inputs}."
        return "On {check_day}, {drift_result}: {drifted_inputs}." if r["inputs_drifted"] else "On {check_day}, {drift_result}."
    if intent == "retrain_when":
        waiting = "No alarm is on, so no retrain is planned. {retrain_when}." if not r["alarms"] else \
            "An alarm is on, but {retrain_when}." if r["days_left_to_wait"] else "An alarm is on, and {retrain_when}."
        return waiting + " {last_retrain}."
    if intent == "retrain_last":
        text = "{last_retrain}."
        text += " {retrain_result}." if have("retrain_result") else ""
        return text + (" {retrain_errors}." if have("retrain_errors") else "") + " {retrain_when}."
    if intent == "price":
        if r["trading_days"] == 1:
            return "Gold closed at {last_price}."
        return "Gold went from {first_price} to {last_price}, {price_change}. The highest close was {highest_price}, and the lowest was {lowest_price}."
    raise ValueError(f"no sentence for {intent}")
