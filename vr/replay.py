import json, shutil, time
from pathlib import Path
from local_runtime import configuration, check_source, verify, MODELS
from phase1 import QUESTION


def main():
    check_source()
    for a in json.load(open("assets.json")):
        verify(MODELS / a["name"], a["sha256"])
    first = json.load(open("reports/latest.json"))
    target = first["evidence"]["chunk"]
    path = Path(".cache/replay.db")
    shutil.copyfile(first["database"], path)
    config = configuration(path)
    from raglite import keyword_search, vector_search, hybrid_search
    from raglite._search import reciprocal_rank_fusion
    from raglite._embed import embed_strings
    from raglite._database import create_database_engine
    from sqlalchemy import text

    vec = embed_strings([QUESTION], config=config)[0].astype(float).tolist()
    with create_database_engine(config).connect() as c:
        ids = (
            c.execute(
                text(
                    "select chunk_id from chunk_embedding order by array_cosine_distance(embedding,cast(:v as float[384]))"
                ),
                {"v": vec},
            )
            .scalars()
            .all()
        )
    print(ids, flush=True)
    rows = []
    for filt in (None, {"collection": "release"}):
        options = dict(config=config, metadata_filter=filt)
        for n in (6, 9, 12, 15, 16, 18, 24):
            start = time.perf_counter()
            b = keyword_search(QUESTION, num_results=n, **options)[0]
            v = vector_search(QUESTION, num_results=n, **options)[0]
            r, s = reciprocal_rank_fusion([v, b], weights=[0.75, 0.25])
            k = 8 if n == 16 else 3
            assert hybrid_search(QUESTION, num_results=k, oversample=n // k, **options)[0] == r[:k]
            ranks = [a.index(target) + 1 if target in a else None for a in [b, v, r]]
            rows.append(
                dict(
                    filter=filt,
                    depth=n,
                    k=k,
                    raw=ids[: max(10, n)],
                    bm=b,
                    vector=v,
                    fused=r,
                    scores=s,
                    ranks=ranks,
                    elapsed=time.perf_counter() - start,
                )
            )
            print(filt, n, len(v), ranks, flush=True)
    Path("results/replay.json").write_text(
        json.dumps(dict(query=QUESTION, target=target, rows=rows), indent=2)
    )


if __name__ == "__main__":
    main()
