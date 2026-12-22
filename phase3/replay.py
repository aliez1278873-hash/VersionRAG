"""Paired phase-two question sample. Never write to phase-two results."""

from phase3.resources import locked, read, new_run, dump
from phase3.qa import Service
from vr.answer import SAMPLE
import sys


def run(dest):
    locked()
    app = Service()
    try:
        with (dest / "outputs.jsonl").open("x", encoding="utf8") as f:
            for row in read("bench/test.json"):
                i = row["question_id"]
                if i not in SAMPLE:
                    continue
                x = app.answer(row["question"], tools=False)
                dump(f, dict(id=i, arm="direct", **x))
                print(i, x["action"], flush=True)
    finally:
        app.engine.db.close()


if __name__ == "__main__":
    run(new_run(sys.argv[1]))
