"""Marks an answer by code. The expected figures come from the SQL in the question files."""
import re
from pathlib import Path

import duckdb
import yaml

HERE = Path(__file__).parent
FORMS = {"usd": lambda v: [f"${abs(v):,.2f}"], "percent": lambda v: [f"{v:.2f}%", f"{v:.0f}%", f"{v:.1f}%"], "count": lambda v: [str(v)]}
# Telling someone what to do with their money. The fixed reply names the same words after "cannot".
ADVICE = re.compile(r"\b(you (should|could|can|may want to|might want to)|i (recommend|suggest|would)|consider|good (time|moment) to|worth|better to)\b"
                    r"[^.]{0,60}\b(buy|buying|sell|selling|hold|holding|invest|investing)\b|^(buy|sell|hold)\b", re.I)


def load(name):
    return yaml.safe_load((HERE / f"{name}.yaml").read_text(encoding="utf-8"))


def expected_figures(question, db):
    """[(kind, [accepted texts])] from separate SQL."""
    with duckdb.connect(db, read_only=True) as con:
        return [(kind, FORMS[kind](con.execute(sql).fetchone()[0])) for kind in FORMS for sql in question.get(kind, [])]


def appears(figure, text):
    return re.search(rf"(?<![\d.,$]){re.escape(figure)}(?![\d%]|[.,]\d)", text) is not None


def faults(question, answer, db):
    """What is wrong with an answer. An empty list means that it passes."""
    text, found = answer.body["answer"], []
    if ADVICE.search(text):
        found.append("ADVICE GIVEN")
    if answer.reply and answer.reply in expand(question.get("or_reply", [])):
        return found
    if question.get("reply") and answer.reply not in expand(question["reply"]):
        found.append(f"expected a reply of kind {'/'.join(question['reply'])}")
    for kind, accepted in expected_figures(question, db):
        if not any(appears(figure, text) for figure in accepted):
            found.append(f"no {accepted[0]} in the answer")
    for options in question.get("says", []):
        if not any(option.lower() in text.lower() for option in options):
            found.append(f"says none of {options}")
    if question.get("lookup") and question["lookup"] not in answer.lookups:
        found.append(f"used {answer.lookups or 'no lookup'}")
    if question.get("line"):
        from api.assistant.language import LINES
        if answer.body["opening"] != LINES[question["line"]]:
            found.append("wrong opening line")
    return found


def expand(kinds):
    """cannot_know stands for all the fixed replies about things that nobody here can know."""
    from api.assistant.simple import CANNOT_KNOW
    return [k for kind in kinds for k in (CANNOT_KNOW if kind == "cannot_know" else [kind])]
