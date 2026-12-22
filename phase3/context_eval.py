from phase3.evaluate import dataset, contains
from phase3.resources import Path, dump, json, new_run, read, save
from phase3.windows import windows, count, render
from statistics import mean
import sys


def covers(item, g):
    return contains(item, g) and g["quote"].strip() in item["text"]


def measure(q, trace, cat, mode, budget):
    gold = q["evidence"]
    kept = windows(trace, cat, mode, budget)
    rendered = render(kept)
    reached = [any(contains(cat[k], g) for k in trace["final"]) for g in gold]
    positions = [next((i for i, x in enumerate(kept, 1) if covers(x, g)), None) for g in gold]
    token_positions = []
    for g, pos in zip(gold, positions):
        if pos:
            prefix = render(kept[:pos])
            token_positions.append(
                count(prefix[: prefix.rfind(g["quote"].strip())]) / max(1, count(rendered))
            )
    return dict(
        id=q["id"],
        mode=mode if mode != "window" else "window" + str(budget),
        retrieved=trace["final"],
        items=kept,
        tokens=count(rendered),
        retrieved_gold=reached,
        positions=positions,
        relative_token=token_positions,
        unlabelled=sum(not any(covers(x, g) for g in gold) for x in kept),
    )


def summarize(rows):
    result = {}
    for mode in dict.fromkeys(x["mode"] for x in rows):
        group = [x for x in rows if x["mode"] == mode]
        pairs = [(r, bool(p)) for x in group for r, p in zip(x["retrieved_gold"], x["positions"])]
        n = sum(a for a, b in pairs)
        multi = [x for x in group if len(x["positions"]) > 1]
        rel = [p for x in group for p in x["relative_token"]]
        result[mode] = dict(
            n=len(group),
            gold=len(pairs),
            retrieved=n,
            kept=sum(a and b for a, b in pairs),
            added=sum(b and not a for a, b in pairs),
            retention=sum(a and b for a, b in pairs) / max(1, n),
            end_recall=mean(sum(map(bool, x["positions"])) / len(x["positions"]) for x in group),
            full=sum(all(x["positions"]) for x in group),
            multi_n=len(multi),
            multi_full=sum(all(x["positions"]) for x in multi),
            unlabelled=sum(x["unlabelled"] for x in group)
            / max(1, sum(len(x["items"]) for x in group)),
            tokens=mean(x["tokens"] for x in group),
            thirds=[sum(min(int(3 * p), 2) == j for p in rel) for j in range(3)],
        )
    return result


def run(folder, split, source, label, budgets):
    qs = {q["id"]: q for q in dataset(split)}
    cat = read("results/main-chunks.json")
    rows = []
    with (folder / "contexts.jsonl").open("x", encoding="utf8") as f:
        for row in map(
            json.loads, open(Path("runs") / source / "retrieval.jsonl", encoding="utf8")
        ):
            q = qs[row["id"]]
            if row["name"] != label or not q["evidence"]:
                continue
            for mode, budget in [("320", 0), ("800", 0), ("full", 0)] + [
                ("window", b) for b in budgets
            ]:
                x = measure(q, row["trace"], cat, mode, budget)
                rows.append(x)
                dump(f, x)
    result = summarize(rows)
    save(folder / "metrics.json", result)
    print(result)


if __name__ == "__main__":
    _, name, split, source, label, *budgets = sys.argv
    run(new_run(name), split, source, label, list(map(int, budgets)))
