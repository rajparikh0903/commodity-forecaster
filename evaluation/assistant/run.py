"""Score the assistant on the practice or the hidden questions.

    python evaluation/assistant/run.py practice              # without AI: free and instant
    python evaluation/assistant/run.py hidden                # only for the final score
    python evaluation/assistant/run.py practice --answers    # print every answer too

The hidden questions are never used to improve anything. See the top of hidden.yaml.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # project folder

import argparse
import os
import tempfile
from collections import Counter

from api.assistant import service
from evaluation.assistant import frozen, marking


def ask_simply(question):
    return service.answer_simply(question["ask"], question.get("screen"), question.get("previous"), frozen.TODAY)


def score(questions, ask, db, show=False):
    """{question id: list of faults}, printed as a table by group."""
    results = {}
    for q in questions:
        answer = ask(q)
        results[q["id"]] = marking.faults(q, answer, db)
        if show or results[q["id"]]:
            print(f"{'FAIL' if results[q['id']] else 'pass'} {q['id']} {q['ask']}\n     {answer.body['answer']}")
            for fault in results[q["id"]]:
                print(f"     -> {fault}")
    right, total = Counter(q["group"] for q in questions if not results[q["id"]]), Counter(q["group"] for q in questions)
    print()
    for group in total:
        print(f"{group:<14}{right[group]:>3} of {total[group]}")
    print(f"{'total':<14}{sum(right.values()):>3} of {len(questions)}")
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("questions", choices=["practice", "hidden"])
    parser.add_argument("--answers", action="store_true", help="print every answer, not only the wrong ones")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        db = os.environ["COMMODITY_DB"] = frozen.make(Path(folder) / "frozen.duckdb")
        for name in ("HF_TOKEN", "HF_DATASET"):      # never the live data
            os.environ.pop(name, None)
        score(marking.load(args.questions), ask_simply, db, args.answers)


if __name__ == "__main__":
    main()
