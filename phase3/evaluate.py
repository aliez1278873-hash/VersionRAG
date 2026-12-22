"""Offline evaluation only. Search, windowing and generation have no access to labels."""

from phase3.resources import dump, locked, new_run, re, read, save
from phase3.search import Search
import sys, random, math
from statistics import mean
import numpy as np

BASE = {
    label: dict(method=m, weight=0.5, exact=1.0)
    for label, m in zip("ABCD", ["original", "multilingual", "rewrite", "dual"])
}
DEV = {
    **BASE,
    **{k + "x": dict(p, exact=1.15) for k, p in BASE.items()},
    **{k + "v": dict(BASE[k], weight=0.25) for k in "BD"},
}


def contains(c, g):
    return c["path"] == g["path"] and c["start"] <= g["start"] and c["end"] >= g["end"]


def score(q, x, cat):
    ranks = [
        next((j for j, k in enumerate(x["final"], 1) if contains(cat[k], g)), None)
        for g in q["evidence"]
    ]
    if not ranks:
        return dict(ranks=[])
    hit = [r for r in ranks if r]
    gain = lambda r: 1 / math.log2(1 + r)
    # Relevance counts unique gold-bearing chunks for binary nDCG.
    relevant = {k for k, c in cat.items() if any(contains(c, g) for g in q["evidence"])}
    ideal = sum(gain(i + 1) for i in range(min(5, len(relevant))))
    return dict(
        ranks=ranks,
        recall=len(hit) / len(ranks),
        mrr=1 / min(hit) if hit else 0,
        ndcg=sum(gain(r) for r in set(hit)) / ideal if ideal else 0,
        full=float(len(hit) == len(ranks)),
    )


def summarize(rows):
    out = {}
    for name in dict.fromkeys(x["name"] for x in rows):
        raw = [r for r in rows if r["name"] == name]
        stats = {}
        for lang in ["all", "zh", "en", "multi", "change", "pair"]:
            subset = [
                r for r in raw if r["score"]["ranks"] and lang in ("all", r["lang"], r["kind"])
            ]
            if subset:
                stats[lang] = {
                    k: mean(float(x["score"][k]) for x in subset)
                    for k in ["recall", "mrr", "ndcg", "full"]
                }
                stats[lang]["n"] = len(subset)
        pairs = {}
        for row in raw:
            if row["score"]["ranks"]:
                pairs.setdefault(row["intent"], {})[row["lang"]] = row["score"]["recall"]
        paired = [x for x in pairs.values() if len(x) == 2]
        if paired:
            stats["paired"] = dict(
                n=len(paired),
                zh=mean(x["zh"] for x in paired),
                en=mean(x["en"] for x in paired),
                gap=mean(x["en"] - x["zh"] for x in paired),
                both=sum(x["en"] == x["zh"] == 1 for x in paired),
                zh_only=sum(x["zh"] > x["en"] for x in paired),
                en_only=sum(x["zh"] < x["en"] for x in paired),
            )
        stats["ms"] = np.percentile([x["trace"]["ms"] for x in raw], [50, 95]).tolist()
        out[name] = stats
    return out


def dataset(split):
    if split != "history":
        return read("acceptance/" + split + ".json")
    return [
        dict(
            id=x["question_id"],
            query=x["question"],
            intent=x["question_id"],
            kind=x["query_type"],
            evidence=x["relevant_evidence"],
            lang="zh" if re.search("[一-龥]", x["question"]) else "en",
        )
        for x in read("bench/test.json")
    ]


def evaluate(run, split):
    locked()
    if split == "dev":
        plans = DEV
    else:
        plans = dict(BASE, E=read("phase3/config.json")["plan"])
    save(run / "plans.json", plans)
    e = Search(read("phase3/config.json")["index"])
    e.search("V2 warmup", BASE["D"])
    rng = random.Random(1701)
    rows = []
    with (run / "retrieval.jsonl").open("x", encoding="utf8") as f:
        for q in dataset(split):
            for name in rng.sample(list(plans), len(plans)):
                x = e.search(q["query"], plans[name])
                row = dict(
                    id=q["id"],
                    lang=q["lang"],
                    name=name,
                    kind=q["kind"],
                    intent=q["intent"],
                    trace=x,
                    score=score(q, x, e.catalog),
                )
                rows.append(row)
                dump(f, row)
    stats = summarize(rows)
    save(run / "metrics.json", stats)
    for n, v in stats.items():
        print(n, v["all"], v.get("paired"), v["ms"])
    if split == "dev":
        key = max(
            stats,
            key=lambda name: (stats[name]["all"]["recall"], stats[name]["all"]["mrr"], -len(name)),
        )
        save(
            run / "chosen.json",
            dict(
                candidate=key,
                plan=plans[key],
                criterion="macro Recall@5, then MRR@5, then shorter config key, then grid order",
            ),
        )
    e.db.close()


if __name__ == "__main__":
    evaluate(new_run(sys.argv[1]), sys.argv[2])
