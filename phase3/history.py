"""Re-score archived phase two records without rebuilding its DB or rerunning the model."""

import json, sys
from collections import Counter
from statistics import mean
from phase3.resources import new_run, read, save, digest, locked, Path
from phase3.evaluate import dataset, contains
from phase3.context_eval import covers
from vr.demo import lookup
from phase3.search import Search


def lines(path):
    with open(path, encoding="utf8") as f:
        yield from map(json.loads, f)


class Replay:
    def __init__(self, records):
        self.records = records
        self.e = Search()
        self.db = self.e.db
        self.catalog = self.e.catalog

    def search(self, q, plan):
        return self.records[q]


def run(folder, context):
    locked()
    qs = {x["id"]: x for x in dataset("history")}
    records = {(r["plan"], r["id"]): r for r in lines("results/test.jsonl")}
    assert len(records) == 812
    replay = Replay({x["query"]: records["PreMig", i] for i, x in qs.items()})
    contexts = {
        x["id"]: x
        for x in lines(Path("runs") / context / "contexts.jsonl")
        if x["mode"] == "window640"
    }
    positive = [q for q in qs.values() if q["evidence"]]

    def recall(plan, i):
        return records[plan, i]["metrics"]["recall5"]

    baseline = {
        plan: {
            l: mean(recall(plan, q["id"]) for q in positive if l in ("all", q["lang"]))
            for l in ("zh", "en", "all")
        }
        for plan in ("Exact", "PreMig", "I")
    }
    diff = [q["id"] for q in positive if recall("Exact", q["id"]) != recall("PreMig", q["id"])]
    rows = []
    for q in positive:
        x = lookup(replay, q["query"])
        row = dict(id=q["id"], action=x["action"])
        if x["action"] == "evidence":
            for s in (320, 800, 10**6):
                row[str(s) if s < 10**6 else "full"] = all(
                    any(
                        contains(c, g) and g["quote"].strip() in c["body"][:s]
                        for c in x["contexts"]
                    )
                    for g in q["evidence"]
                )
            row["E_window"] = all(contexts[q["id"]]["positions"])
        rows.append(row)
    display = [x for x in rows if x["action"] == "evidence"]
    summary = {k: sum(x[k] for x in display) for k in ["320", "800", "full", "E_window"]}
    review = read("results/generation-review.json")
    assert digest(Path("results/generation.jsonl").read_bytes()) == review["raw_sha256"]
    audit = {x["id"]: x for x in review["rows"]}
    model = []
    for x in lines("results/generation.jsonl"):
        i = x["id"]
        if "raw" not in x:
            continue
        gold = qs[i]["evidence"]
        found = [any(contains(c, g) for c in x["retrieved"]) for g in gold]
        kept = [any(covers(dict(c, text=c["excerpt"]), g) for c in x["retrieved"]) for g in gold]
        model.append(
            dict(
                **audit[i],
                retrieved=found,
                kept=kept,
                missing=x["missing"],
                literal=x["check"]["literal_support"],
                unknown="UNKNOWN" in x["raw"].upper()
            )
        )
    result = dict(
        baseline=baseline,
        only_differences=diff,
        n=len(display),
        coverage=summary,
        raw=Counter(x["raw_grade"] for x in model),
        calls=len(model),
        positive_full=[sum(all(x[k]) for x in model if x["kept"]) for k in ("retrieved", "kept")],
    )
    save(folder / "details.json", dict(display=rows, model=model))
    save(folder / "metrics.json", result)
    print(result)
    replay.db.close()


if __name__ == "__main__":
    run(new_run(sys.argv[1]), sys.argv[2])
