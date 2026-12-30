"""The two requests to Groq's free plan. The only file that knows the AI company.

Without GROQ_API_KEY nothing here is used, and the version without AI answers everything.
No card may be saved on the Groq account: at its limit it must refuse, and never charge.
"""
import json
import os
import re
import time
from functools import cache

import groq

from api.assistant import lookups
from api.assistant.simple import REPLIES
from api.assistant.slots import Rejected, check

CHOOSER = "openai/gpt-oss-20b"
WRITER = "openai/gpt-oss-120b"
FIXED_REPLIES = [name for name in REPLIES if name != "not_understood"]
ADVICE = re.compile(r"\b(buy\w*|sell\w*|invest\w*|recommend\w*|advi[sc]e\w*|should|profit\w*|bargain|bullish|bearish)\b", re.I)


class Unavailable(Exception):
    """The AI did not answer. `wait` is how many seconds to leave it alone."""

    def __init__(self, reason, wait=0):
        super().__init__(reason)
        self.reason, self.wait = reason, wait


def nullable(kind, **more):
    return {"type": [kind, "null"], **more}


@cache
def choice_form():
    fields = {
        "name": {"type": "string", "enum": list(lookups.LOOKUPS)},
        "date": nullable("string"), "start": nullable("string"), "end": nullable("string"),
        "show": nullable("string", enum=["all", "live", "backtest", None]),
        "kind": nullable("string", enum=["biggest_miss", "smallest_miss", "newest", None]),
        "model": nullable("string", enum=[*lookups.MODELS, None]), "limit": nullable("integer"),
        "topic": nullable("string", enum=[*lookups.facts()["topics"], None])}
    lookup = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    return {"type": "object", "required": ["reply", "lookups"], "additionalProperties": False, "properties": {
        "reply": {"type": "string", "enum": ["lookup", *FIXED_REPLIES]}, "lookups": {"type": "array", "items": lookup}}}


ANSWER_FORM = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"], "additionalProperties": False}

# what each lookup takes from the form: {its own input: the field}
INPUTS = {
    "get_forecast": {"made_on": "date"}, "get_monitoring": {"checked_on": "date"},
    "get_track_record": {"show": "show", "start": "start", "end": "end"},
    "find_forecasts": {"kind": "kind", "model": "model", "limit": "limit"},
    "get_price_history": {"start": "start", "end": "end"}, "get_project_facts": {"topic": "topic"}}


def available():
    return bool(os.getenv("GROQ_API_KEY", "").strip())


@cache
def client(key):
    return groq.Groq(api_key=key, max_retries=0)     # a refused request is never tried again by itself


@cache
def instructions(name):
    return lookups.read(f"api/assistant/instructions/{name}.txt")


class Conversation:
    """The requests for one question, sharing its time limit and counting its tokens."""

    def __init__(self, deadline):
        self.deadline, self.tokens = deadline, 0

    def request(self, model, name, message, form, room):
        left = self.deadline - time.monotonic()
        if left <= 0.5:
            raise Unavailable("too slow")
        try:
            done = client(os.environ["GROQ_API_KEY"].strip()).chat.completions.create(
                model=model, temperature=0, reasoning_effort="low", max_completion_tokens=room, timeout=left,
                # the fixed part comes first: text that Groq has cached does not count towards the limits
                messages=[{"role": "system", "content": instructions(name)}, {"role": "user", "content": message}],
                response_format={"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": form}})
        except groq.APITimeoutError:
            raise Unavailable("too slow") from None
        except groq.RateLimitError as error:
            raise Unavailable("limit reached", wait=seconds_to_wait(error)) from None
        except groq.APIStatusError as error:         # a wrong key, a retired model, or a fault at Groq
            raise Unavailable(f"error {error.status_code}", wait=600 if error.status_code in (401, 403, 404) else 0) from None
        except groq.GroqError:
            raise Unavailable("no connection") from None
        self.tokens += done.usage.total_tokens if done.usage else 0
        try:
            answer = json.loads(done.choices[0].message.content or "")
        except (ValueError, IndexError):
            raise Unavailable("unreadable answer") from None
        if not isinstance(answer, dict):
            raise Unavailable("unreadable answer")
        return answer

    def choose(self, question, screen, previous, today):
        """(key of a fixed reply, None) or (None, lookups to run)."""
        about = {"today": str(today), "screen": screen and {k: str(v) for k, v in screen.items() if v},
                 "previous_question": previous, "question": question}
        found = self.request(CHOOSER, "choose", json.dumps(about, ensure_ascii=False), choice_form(), room=700)
        if found.get("reply") in FIXED_REPLIES:
            return found["reply"], None
        chosen = found.get("lookups")
        if not isinstance(chosen, list) or not chosen:
            raise Unavailable("no lookup chosen")
        calls = []
        for item in chosen[:2]:
            wanted = INPUTS.get(item.get("name")) if isinstance(item, dict) else None
            if wanted is None:
                raise Unavailable("unknown lookup")
            call = (item["name"], {name: item[field] for name, field in wanted.items() if item.get(field) is not None})
            calls += [call] if call not in calls else []
        return None, calls

    def write(self, question, slots):
        """A checked sentence with slots. One retry, then Rejected."""
        listed = "\n".join(f"{{{name}}} = {text}" for name, text in slots.items())
        message = f"Slots:\n{listed}\n\nQuestion:\n{json.dumps(question, ensure_ascii=False)}"
        try:
            return self.checked(message, slots)
        except Rejected as fault:
            return self.checked(f"{message}\n\nYour last answer was refused: {fault}. Write it again.", slots)

    def checked(self, message, slots):
        text = self.request(WRITER, "write", message, ANSWER_FORM, room=900).get("answer")
        if not isinstance(text, str):
            raise Rejected("empty")
        text = " ".join(text.split())
        check(text, slots)
        if ADVICE.search(text):
            raise Rejected("words of advice")
        return with_the_long_run(text, slots)


RECENT = re.compile(r"\{(verdict|lgbm_average_miss|no_change_average_miss|average_misses_percent|lgbm_advantage|closer_count|direction_result)(_2)?\}")


def with_the_long_run(text, slots):
    """Recent results never stand alone, because they look better than the long run."""
    if RECENT.search(text) and "long_run_result" in slots and "{long_run_result" not in text:
        text = text.rstrip(". ") + ". {long_run_result}."
    return text


def seconds_to_wait(error):
    try:
        return max(1, float(error.response.headers.get("retry-after", 60)))
    except ValueError:
        return 60
