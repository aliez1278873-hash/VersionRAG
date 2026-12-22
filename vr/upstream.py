"""Run stock RAGLite hybrid_search on the same index, outside timed adapter ablations."""

import json, shutil
from vr.eval import grade, summary, read, save, Path
from local_runtime import configuration
from time import perf_counter


def main():
    path = Path(".cache/stock.db")
    shutil.copyfile(read("results/main.json")["database"], path)
    cfg = configuration(path)
    from raglite import hybrid_search

    catalog = read("results/main-chunks.json")
    adapted = {
        x["id"]: x
        for x in map(json.loads, open("results/test.jsonl", encoding="utf8"))
        if x["plan"] == "C"
    }
    rows = []
    hybrid_search("Pydantic warmup", num_results=5, config=cfg)
    with open("results/stock.jsonl", "w", encoding="utf8") as f:
        for q in read("bench/test.json"):
            t = perf_counter()
            ids, scores = hybrid_search(q["question"], num_results=5, config=cfg)
            row = grade(
                q,
                dict(
                    ms=(perf_counter() - t) * 1000,
                    final=ids,
                    scores=scores,
                    branches=[],
                    same=adapted[q["question_id"]]["final"] == ids,
                ),
                catalog,
            )
            rows.append(row)
            print(json.dumps(row), file=f, flush=True)
    stats = summary(rows)
    for k in ("bm", "vec", "input", "union", "rerank_ms"):
        stats.pop(k)
    stats["identical_lists"] = sum(r["same"] for r in rows)
    print(stats)
    save("results/stock-summary.json", stats)


if __name__ == "__main__":
    main()
