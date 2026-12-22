"""Aggregate human-readable, hash-bound AI review codes, never reuse labels on a rerun."""

import sys
from statistics import mean
from collections import Counter
import numpy as np
from phase3.history import lines
from phase3.resources import Path, read, save, digest, new_run, locked
from phase3.context_eval import contains, covers
from phase3.evaluate import dataset


def evaluate(source, annotations, split):
    path = Path("runs") / source / "outputs.jsonl"
    header, *records = Path(annotations).read_text(encoding="utf8").splitlines()
    sha, *arms = header.split()
    if digest(path.read_bytes()) != sha:
        raise ValueError("different run: re-review actual outputs")
    codes = {}
    for line in records:
        if not line:
            continue
        key, *grades, note = line.split("|")
        for arm, grade in zip(arms, grades, strict=True):
            codes[key, arm] = (grade, note)
    gold = {x["id"]: x["evidence"] for x in dataset(split)}
    cat = read("results/main-chunks.json")
    rows = []
    for x in lines(path):
        key = x["id"]
        grade, note = codes.pop((key, x["arm"]))
        targets = gold[key]
        answered = x["action"] == "answer"
        ck = x.get("check", {})
        items = x.get("items", [])
        cited = [items[i - 1] for i in ck.get("numbers", [])] if ck.get("range") else []
        raw, refs, support = grade[0], grade[1:-1], grade[-1] if answered else "-"
        if answered:
            assert refs and len(refs) == len(cited) and set(refs) <= set("yn") and support in "ypn"
        else:
            assert len(grade) == 1
        assert raw in "cpwu-"
        got = [any(contains(cat[i], g) for i in x["trace"]["final"]) for g in targets]
        kept = [any(covers(y, g) for y in items) for g in targets]
        links = [any(covers(y, g) for y in cited) for g in targets]
        if not targets:
            final = "clarify" if not x["called"] else "wrong" if answered else "refusal"
        else:
            final = (
                {"c": "correct", "w": "wrong", "p": "partial"}[raw] if answered else "false_refusal"
            )
        stage = "ok"
        if targets and final != "correct":
            if not all(got):
                stage = "retrieval"
            elif not all(kept):
                stage = "construction"
            elif not answered and raw == "c":
                stage = "guard_or_citation"
            else:
                stage = "model"
        rows.append(
            dict(
                id=key,
                arm=x["arm"],
                raw_grade=raw,
                action=x["action"],
                final=final,
                call=x["called"],
                ms=x.get("ms"),
                answerable=bool(targets),
                retrieved=got,
                kept=kept,
                cited=links,
                checks=ck,
                finish=x.get("finish"),
                citation_votes=refs,
                support=support,
                note=note,
                first_loss=stage,
            )
        )
    assert not codes
    metrics = {}
    for arm in arms:
        group = [x for x in rows if x["arm"] == arm]
        calls = [x for x in group if x["call"]]
        pos = [x for x in calls if x["answerable"]]
        neg = [x for x in calls if not x["answerable"]]
        shown = [x for x in pos if x["action"] == "answer"]
        refs = "".join(x["citation_votes"] for x in shown)
        metrics[arm] = dict(
            calls=len(calls),
            positive=len(pos),
            negative=len(neg),
            clarify=len(group) - len(calls),
            stages={k: sum(all(x[k]) for x in pos) for k in ("retrieved", "kept", "cited")},
            raw=Counter(x["raw_grade"] for x in pos),
            outcomes=Counter(x["final"] for x in pos),
            first_loss=Counter(x["first_loss"] for x in pos),
            refused=sum(x["final"] == "refusal" for x in neg),
            valid=[refs.count("y"), len(refs)],
            supported=[sum(x["support"] == "y" for x in shown), len(shown)],
            grounded_correct=sum(x["final"] == "correct" and x["support"] == "y" for x in shown),
            checks={
                k: sum(bool(x["checks"][k]) for x in pos)
                for k in [
                    "format",
                    "range",
                    "source",
                    "membership",
                    "version",
                    "related_proxy",
                    "passed",
                ]
            },
            ms=np.percentile([x["ms"] for x in calls], [50, 95]).tolist(),
        )
    return dict(sha=sha, review="AI candidate, human pending", rows=rows), metrics


def main(dest, source, annotations, split):
    locked()
    detail, metrics = evaluate(source, annotations, split)
    save(dest / "details.json", detail)
    save(dest / "metrics.json", metrics)
    for k, x in metrics.items():
        print(
            k,
            x["stages"],
            x["raw"],
            x["outcomes"],
            x["valid"],
            x["supported"],
            x["grounded_correct"],
            x["ms"],
        )


if __name__ == "__main__":
    main(new_run(sys.argv[1]), *sys.argv[2:])
