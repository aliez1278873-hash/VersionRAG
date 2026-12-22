"""Read-only integrity and recomputation checks for the delivered numbered runs."""

from phase3.resources import Path, digest, locked, new_run, read, save
from phase3.history import lines
from phase3.evaluate import score, dataset, summarize
from phase3.context_eval import summarize as summarize_windows, covers
from phase3.qa import authentic, CONFIG
from phase3.routing import route
from phase3.review import evaluate as review
from phase3.windows import render
import sys


def verify(folder):
    if not __debug__:
        raise RuntimeError("verification requires Python assertions")
    locked()
    cat = read("results/main-chunks.json")
    summary = {}
    for split, name, ctx in [
        ("dev", "003-dev", "005-dev-context"),
        ("history", "009-history", "010-history-context"),
        ("new", "007-eval", "008-context"),
    ]:
        rows = list(lines(Path("runs") / name / "retrieval.jsonl"))
        qs = {q["id"]: q for q in dataset(split)}
        assert len(rows) == len(qs) * (10 if split == "dev" else 5)
        assert len(rows) == len({(r["id"], r["name"]) for r in rows})
        for row in rows:
            x = row["trace"]
            q = qs[row["id"]]
            assert q["query"] == x["query"] and score(q, x, cat) == row["score"]
            assert len(x["final"]) == len(set(x["final"])) <= 5
            assert all(cat[k]["version"] in x["route"]["versions"] for k in x["final"])
            assert route(q["query"])["versions"] == x["route"]["versions"]
        assert summarize(rows) == read(Path("runs") / name / "metrics.json")
        contexts = list(lines(Path("runs") / ctx / "contexts.jsonl"))
        for c in contexts:
            assert all(authentic(y, cat) for y in c["items"])
            if c["mode"] == "window640":
                assert c["tokens"] <= 640
            assert c["positions"] == [
                next((j for j, item in enumerate(c["items"], 1) if covers(item, g)), None)
                for g in qs[c["id"]]["evidence"]
            ]
        assert summarize_windows(contexts) == read(Path("runs") / ctx / "metrics.json")
        summary[split] = dict(retrieval=len(rows), context=len(contexts))
    for split, source, annotation, target in [
        ("new", "011-model", "model", "016-review"),
        ("history", "015-history-qa", "history", "017-history-review"),
    ]:
        rows = list(lines(Path("runs") / source / "outputs.jsonl"))
        gold = {q["id"]: q for q in dataset(split)}
        if split == "new":
            assert CONFIG == read("runs/011-model/spec.json")["config"]
            assert {r["id"] for r in rows} == set(read("acceptance/generation.json"))
        for r in rows:
            assert r["trace"]["query"] == gold[r["id"]]["query"]
            assert r["trace"]["route"] == route(r["trace"]["query"])
            if r["called"]:
                assert r["usage"]["prompt_tokens"] > 0 and render(r["items"]) in r["prompt"]
                assert all(authentic(y, cat) for y in r["items"])
            if r["action"] == "answer":
                assert r["check"]["passed"]
        details, metrics = review(source, "acceptance/review-" + annotation + ".tsv", split)
        assert metrics == read(Path("runs") / target / "metrics.json")
        assert details == read(Path("runs") / target / "details.json")
        summary[split]["calls"] = sum(r["called"] for r in rows)
    output = {}
    p = Path("runs/008-context/contexts.jsonl")
    header, *reviews = Path("acceptance/review-context.tsv").read_text(encoding="utf8").splitlines()
    sha, *modes = header.split()
    assert digest(p.read_bytes()) == sha
    ids = [r["id"] for r in contexts if r["mode"] == "full"][4::5]
    assert ids == [s.split("|")[0] for s in reviews]
    for j, mode in enumerate(modes):
        checked = []
        for s in reviews:
            key, *counts, note = s.split("|")
            votes = counts[j]
            excerpts = next(r["items"] for r in contexts if r["id"] == key and r["mode"] == mode)
            assert len(votes) == len(excerpts)
            checked.extend(votes)
        output[mode] = dict(
            unrelated=checked.count("0"), total=len(checked), rate=checked.count("0") / len(checked)
        )
    summary["AI_sample"] = output
    save(folder / "checks.json", summary)
    print(summary)


if __name__ == "__main__":
    verify(new_run(sys.argv[1]))
