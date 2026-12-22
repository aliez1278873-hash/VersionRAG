import sys
from phase3.qa import Service, CONFIG, generate
from phase3.resources import dump, locked, new_run, read, save


def run(folder, split):
    locked()
    service = Service()
    selection = (
        read("acceptance/generation.json")
        if split == "new"
        else ["D01orig", "D08orig", "D13orig", "D17orig"]
    )
    save(folder / "spec.json", dict(config=CONFIG, selection=selection, split=split))
    with (folder / "outputs.jsonl").open("x", encoding="utf8") as f:
        for q in read("acceptance/" + split + ".json"):
            if q["id"] not in selection:
                continue
            trace = service.engine.search(q["query"], CONFIG["plan"])
            for label, args in CONFIG["comparison"].items():
                out = generate(service.engine, trace, *args)
                dump(f, dict(id=q["id"], arm=label, trace=trace, **out))
                print(
                    q["id"],
                    label,
                    out["action"],
                    int(out.get("ms", 0)),
                    out.get("raw", "")[:100],
                    flush=True,
                )
    service.engine.db.close()


if __name__ == "__main__":
    run(new_run(sys.argv[1]), sys.argv[2])
