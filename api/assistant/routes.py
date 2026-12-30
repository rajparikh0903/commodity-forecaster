"""POST /assistant/ask and GET /assistant/status."""
import json
import logging
import os
import time
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from api.assistant import service

ASK = "/assistant/ask"
MAX_LENGTH = 300
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_LENGTH)]

router = APIRouter()
log = logging.getLogger("assistant")
log.setLevel(logging.INFO)
if not log.handlers:
    log.addHandler(logging.StreamHandler())


class Screen(BaseModel):
    name: Literal["forecasts", "track-record", "monitoring"]
    made_on: date | None = None          # the forecast that is open


class Question(BaseModel):
    question: Text
    screen: Screen | None = None
    previous_question: Text | None = None


def enabled():
    """The off switch: ASSISTANT_ENABLED=false hides the panel. On when nothing is set."""
    return os.getenv("ASSISTANT_ENABLED", "true").strip().lower() not in ("false", "0", "no", "off")


def record(answer, seconds):
    """What people ask about, without their question, address or any key."""
    log.info(json.dumps({"event": "assistant", "topic": answer.topic, "source": answer.body["source"], "seconds": round(seconds, 2)}))


def unavailable(text):
    return service.body(text, None, status="unavailable")


@router.get("/assistant/status")
def status():
    """Whether to show the Ask button, and whether answers can be written by AI."""
    return {"enabled": enabled(), "ai": False}


@router.post(ASK)
def ask(asked: Question):
    """Answer a question about the forecasts. It only reads, and changes nothing."""
    if not enabled():
        return unavailable("The assistant is switched off.")
    started = time.monotonic()
    screen = asked.screen.model_dump() if asked.screen else None
    try:
        answer = service.answer_simply(asked.question, screen, asked.previous_question)
    except HTTPException:            # the database cannot be read right now
        return unavailable("The data cannot be read right now. Please try again in a minute.")
    record(answer, time.monotonic() - started)
    return answer.body
