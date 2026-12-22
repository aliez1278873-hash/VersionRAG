"""Post-lock route-only validation. No generation or parameter selection."""

from phase3.routing import route, mapping
from phase3.resources import Path, locked, digest, read, new_run, save
from phase3.history import lines
from phase3.evaluate import dataset
import sys


def run(folder):
    locked()
    for p, h in read("acceptance/direction.lock.json").items():
        assert digest(Path(p).read_bytes()) == h
    sample = read("acceptance/direction.json")
    holdout = [
        dict(id=x["id"], query=x["query"], expected=x["expected"], actual=route(x["query"])["kind"])
        for x in sample
    ]
    catalog = read("results/main-chunks.json")
    summary = {
        "independent_direction": [sum(x["expected"] == x["actual"] for x in holdout), len(holdout)]
    }
    save(folder / "independent.json", holdout)
    for split, name in [("new", "007-eval"), ("history", "009-history"), ("dev", "003-dev")]:
        old = {x["id"]: x["trace"] for x in lines(Path("runs") / name / "retrieval.jsonl")}
        output = []
        for q in dataset(split):
            prior = old[q["id"]]["route"]
            r = route(q["query"])
            tool = mapping(q["query"], r, catalog)
            row = dict(id=q["id"], query=q["query"], old=prior, actual=r, tool=tool)
            if split == "new":
                target = q["target"]
                decision = {"none": "clarify", "unsupported": "unsupported", "both": "compare"}.get(
                    target,
                    (
                        ("forward" if target == "2" else "reverse")
                        if q["kind"] == "change"
                        else "single"
                    ),
                )
                row["ok"] = r["kind"] == decision and r.get("target", target) == target
                if tool:
                    row["exact_mapping"] = [t["destination"] for t in tool["found"].values()] == [
                        q["answer"]
                    ]
            output.append(row)
        save(folder / (split + ".json"), output)
        summary[split] = dict(
            changed=[x["id"] for x in output if x["actual"] != x["old"]],
            failures=[x["id"] for x in output if not x.get("ok", True)],
            mappings=[x["id"] for x in output if x.get("exact_mapping")],
            wrong_mappings=[x["id"] for x in output if x.get("exact_mapping") == False],
        )
    save(folder / "metrics.json", summary)
    print(summary)


if __name__ == "__main__":
    run(new_run(sys.argv[1]))
