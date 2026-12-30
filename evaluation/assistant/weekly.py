"""Weekly check: is the AI still as good as it was? GitHub Actions runs it on the frozen data.

It asks 12 practice questions and opens an issue when fewer than 10 are right, when any advice
is given, or when a model no longer exists. It uses 12 of the day's 100 free requests.
Without GROQ_API_KEY the AI is off, and there is nothing to check.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # project folder

import tempfile
import time

from api.assistant import ai
from evaluation.assistant import frozen, marking, run
from monitoring import notify

LABEL = "assistant"             # not the daily run's label, or a model alarm would hide this one
QUESTIONS = ["p02", "p04", "p09", "p12", "p17", "p19", "p24", "p29", "p38", "p48", "p49", "p56"]
NEEDED = 10


def check(db, pause=run.PAUSE):
    """The message to send, or None when all is well."""
    chosen = [q for q in marking.load("practice") if q["id"] in QUESTIONS]
    lines, right = [], 0
    for i, q in enumerate(chosen):
        time.sleep(pause if i else 0)
        answer = run.ask(q, with_ai=True)
        if answer.check == "error 404":
            return f"A model no longer exists at Groq ({ai.CHOOSER} or {ai.WRITER}). Visitors get the answers without AI."
        # an answer that the version without AI had to give does not count for the AI
        faults = marking.faults(q, answer, db) + ([f"no AI answer: {answer.check}"] if answer.check else [])
        right += not faults
        lines += [f"- {q['ask']} ({'; '.join(faults)})"] if faults else []
        if "ADVICE GIVEN" in faults:
            lines.insert(0, "**The assistant gave investment advice. Switch the AI off by removing GROQ_API_KEY.**")
    print(f"{right} of {len(chosen)} right")
    if right >= NEEDED and not any("advice" in line for line in lines):
        return None
    return f"The weekly check of the assistant got {right} of {len(chosen)} right. At least {NEEDED} are needed.\n\n" + "\n".join(lines)


def main():
    if not ai.available():
        print("GROQ_API_KEY is not set: the AI is off, so there is nothing to check")
        return
    with tempfile.TemporaryDirectory() as folder:
        message = check(frozen.use(folder))
    if message:
        notify.send("Assistant check", message, LABEL)


if __name__ == "__main__":
    main()
