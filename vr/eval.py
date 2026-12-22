"""No relevance feedback enters the retriever. Score source spans, not generated IDs."""

from vr.search import *
from vr.corpus import digest, save
import math, random, sys, numpy as np


def relevance(c, ev):
    return c["path"] == ev["path"] and c["start"] <= ev["start"] and c["end"] >= ev["end"]


def grade(q, x, catalog):
    gold = q["relevant_evidence"]

    def ranks(ids):
        return [
            next((i for i, key in enumerate(ids, 1) if relevance(catalog[key], ev)), None)
            for ev in gold
        ]

    found = [r for r in ranks(x["final"]) if r]
    x["gold_ranks"] = ranks(x["final"])
    v = q["target_version"]
    x["wrong"] = sum(catalog[i]["version"] != v for i in x["final"]) if v in ("1", "2") else None
    if gold:
        gain = lambda i: 1 / math.log2(i + 1)
        x["metrics"] = {
            **{"hit" + str(k): int(any(r <= k for r in found)) for k in (1, 3, 5)},
            "recall5": len(found) / len(gold),
            "mrr5": 1 / min(found) if found else 0.0,
            "ndcg5": sum(map(gain, found)) / sum(map(gain, range(1, len(gold) + 1))),
        }
    x.update(id=q["question_id"], category=q["query_type"])
    return x


def summary(rows):
    scored = [x for x in rows if "metrics" in x]
    if not scored:
        return {}
    versions = [x for x in scored if x["wrong"] is not None]
    count = sum(len(x["final"]) for x in versions)
    wrong = sum(x["wrong"] for x in versions)
    out = {k: np.mean([x["metrics"][k] for x in scored]) for k in scored[0]["metrics"]}
    out.update(
        n=len(scored),
        version_match=1 - wrong / count if count else None,
        wrong_fraction=wrong / count if count else None,
        any_wrong=np.mean([float(x["wrong"] > 0) for x in versions]) if versions else None,
        p50=np.percentile([x["ms"] for x in rows], 50),
        p95=np.percentile([x["ms"] for x in rows], 95),
    )
    for key in ("bm", "vec", "union", "input", "rerank_ms"):
        out[key] = np.mean([sum(b[key] for b in x["branches"]) for x in scored])
    return {k: round(float(v), 6) if v is not None else None for k, v in out.items()}


def run(split, plans, name="main", suffix=""):
    for file, h in read("bench/frozen.json").items():
        assert digest(Path(file).read_bytes()) == h
    questions = read("bench/" + split + ".json")
    e = Engine(name)
    tag = split + suffix
    save(
        "results/" + tag + "-plans.json",
        dict(
            index=e.info["key"],
            configs={label: asdict(p) for label, p in plans.items()},
            assets=digest(Path("assets.json").read_bytes()),
            seed=23,
            platform="Windows x64 CPU",
        ),
    )
    e.search("Pydantic warmup", Plan(rerank=5))
    rows = {label: [] for label in plans}
    rng = random.Random(23)
    with open("results/" + tag + ".jsonl", "w", encoding="utf8") as output:
        for q in questions:
            order = list(plans)
            rng.shuffle(order)
            for label in order:
                x = grade(q, e.search(q["question"], plans[label]), e.catalog)
                x["plan"] = label
                rows[label].append(x)
                print(json.dumps(x, ensure_ascii=False, allow_nan=False), file=output, flush=True)
            print(q["question_id"], flush=True)
    e.db.close()
    stats = {k: summary(group) for k, group in rows.items()}
    save("results/" + tag + "-summary.json", stats)
    print([(k, v["recall5"], v["mrr5"], int(v["p95"])) for k, v in stats.items()])
    return stats


def depth(n):
    return Plan(bm=n, vec=n, raw=n, cap=n, pool=n)


def tune():
    candidates = {}
    for n in (10, 20, 32):
        p = replace(depth(n), cap=4 * n)
        candidates["base" + str(n)] = depth(n)
        for w in (0.25, 0.5, 0.75):
            candidates[f"{n}-{w}"] = replace(p, lexical=w)
        candidates["dynamic" + str(n)] = replace(p, dynamic=True)
    stats = run("dev", candidates)
    # Prefer recall then MRR; ties prefer smaller budget. No test data is read for selection.
    best = max(
        (key for key in stats if "-" in key and not key.startswith("10-")),
        key=lambda k: (stats[k]["recall5"], stats[k]["mrr5"]),
    )
    chosen = candidates[best]
    save("bench/choice.json", asdict(chosen))
    print("selected", best)
    rank = {f"r{m}": replace(chosen, rerank=m) for m in (0, 5, 10, 20)}
    run("dev", rank, suffix="-rank")
    run("dev", {"flat": chosen}, "flat", "-flat")


if __name__ == "__main__":
    if "dev" in sys.argv:
        tune()
    elif "test" in sys.argv:
        run("test", {k: Plan(**v) for k, v in read("bench/plans.json").items()})
