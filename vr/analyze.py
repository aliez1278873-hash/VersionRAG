"""Derive breakdowns, stage losses and matched examples from the immutable raw logs."""

from vr.eval import read, summary, save, relevance
from pathlib import Path
import json, re


def analyze():
    questions = {q["question_id"]: q for q in read("bench/test.json")}
    cat = read("results/main-chunks.json")
    plans = read("results/test-plans.json")["configs"]
    data = {name: {} for name in plans}
    for x in map(json.loads, Path("results/test.jsonl").read_text(encoding="utf8").splitlines()):
        assert x["id"] not in data[x["plan"]]
        data[x["plan"]][x["id"]] = x
    groups = {}
    examples = {}
    for name, rows in data.items():
        assert rows.keys() == questions.keys()
        sub = {}
        for key, x in rows.items():
            q = questions[key]
            language = "zh" if re.search("[一-龥]", q["question"]) else "en"
            for bucket in (q["query_type"], language):
                sub.setdefault(bucket, []).append(x)
        groups[name] = {key: summary(xs) for key, xs in sub.items()}
        examples[name] = {
            outcome: [
                key
                for key, x in rows.items()
                if "metrics" in x and bool(x["metrics"]["hit5"]) == flag
            ]
            for outcome, flag in [("hit", True), ("miss", False)]
        }
        assert summary(list(rows.values())) == read("results/test-summary.json")[name]
    save("results/categories.json", groups)
    save("results/examples.json", examples)
    loss = {}
    for label in ("C", "D", "E", "F", "H", "I"):
        out = []
        for key, x in data[label].items():
            for ev in questions[key]["relevant_evidence"]:
                ids = {i for i, c in cat.items() if relevance(c, ev)}
                r = next((r for b in x["branches"] for r in b["rows"] if r["id"] in ids), {})
                out.append(
                    dict(
                        id=key,
                        category=x["category"],
                        b=r.get("b"),
                        v=r.get("v"),
                        fusion=r.get("fusion"),
                        final=bool(ids.intersection(x["final"])),
                    )
                )
        loss[label] = out
        print(
            label,
            "gold",
            len(out),
            "BM1 excluded",
            [(r["id"], r["category"]) for r in out if r["b"] == 1 and not r["final"]],
            "bm<=5 excluded",
            sum((r["b"] or 99) <= 5 and not r["final"] for r in out),
            "refill",
            sum(
                any(len(b["attempts"]) > 1 for b in x["branches"])
                for x in data[label].values()
                if "metrics" in x
            ),
        )
    saves = {}
    for a, b in [("C", "D"), ("D", "E"), ("E", "F"), ("F", "H"), ("H", "I"), ("Pre", "Exact")]:
        diff = {
            i: [x["gold_ranks"], data[b][i]["gold_ranks"]]
            for i, x in data[a].items()
            if x["gold_ranks"] != data[b][i]["gold_ranks"]
        }
        saves[a + b] = diff
        print(
            a + b,
            len(diff),
            [i for i in diff if data[a][i]["metrics"]["hit5"] != data[b][i]["metrics"]["hit5"]],
        )
    save("results/deltas.json", saves)
    save("results/loss.json", loss)
    for cat in ["api", "concept", "migration", "zh", "en", "compare", "multi", "error"]:
        print(
            cat,
            [
                (
                    name,
                    groups[name][cat]["n"],
                    groups[name][cat]["recall5"],
                    groups[name][cat]["mrr5"],
                )
                for name in ["C", "F", "H", "I", "Exact"]
            ],
        )


if __name__ == "__main__":
    analyze()
