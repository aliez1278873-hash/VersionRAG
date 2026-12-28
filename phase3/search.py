"""Only this entry performs retrieval for v3. Index dimensions never identify a model."""

from time import perf_counter
import re, json
from pathlib import Path
import numpy as np
from phase3.resources import WEIGHTS, weight, digest, read
from phase3.embeddings import Encoder
from phase3.routing import route, api_names
from vr.search import fuse, replenish

GLOSS = read("phase3/glossary.json")
PAT = re.compile(
    r"[A-Za-z_][A-Za-z0-9_.]*|[0-9.]+|" + "|".join(sorted(GLOSS, key=len, reverse=True))
)


def rewrite(query):
    if not re.search("[一-龥]", query):
        return query
    parts = PAT.findall(query)
    return " ".join(GLOSS.get(p, p) for p in parts) or query


class Search:
    def __init__(self, index="002-index"):
        from local_runtime import activate

        activate()
        import duckdb

        self.catalog = read("results/main-chunks.json")
        self.db = duckdb.connect(read("results/main.json")["database"], read_only=True)
        self.db.execute("load fts;load vss;set threads=3")
        self.folder = Path("runs") / index
        self.encoders = {}

    def load(self, model):
        if model in self.encoders:
            return
        p = self.folder / (model + ".npz")
        meta = read(self.folder / "index.json")["indexes"][model]
        if digest(p.read_bytes()) != meta["sha"]:
            raise ValueError("incorrect index file")
        with np.load(p, allow_pickle=False) as arr:
            if str(arr["model"]) != model or str(arr["sha"]) != WEIGHTS[model][1]:
                raise ValueError("index model mismatch")
            ids = arr["ids"].tolist()
            if set(ids) != self.catalog.keys():
                raise ValueError("index catalog mismatch")
            mask = np.array([self.catalog[i]["version"] for i in ids])
            self.encoders[model] = (Encoder(model), arr["vectors"], ids, mask)

    def lane(self, model, text, versions):
        from raglite._metadata_filter import build_metadata_filter_sql

        self.load(model)
        enc, mat, ids, mask = self.encoders[model]
        vector = enc.encode([text], query=True)[0]
        sims = np.einsum("ij,j->i", mat, vector)
        branches = {}
        for v in versions:
            cond, params = build_metadata_filter_sql({"version": v}, dialect="duckdb")
            cond = cond.replace(":metadata_filter_", "$metadata_filter_")
            bm = self.db.execute(
                f"""select id, fts_main_chunk.match_bm25(id,$q) score from chunk
               where true {cond} and score is not null order by score desc,id limit 32""",
                dict(params, q=text),
            ).fetchall()
            scope = np.flatnonzero(mask == v)
            ranking = scope[np.argsort(-sims[scope], kind="stable")]
            hits, attempts = replenish(
                lambda n: [(ids[j], float(sims[j])) for j in ranking[:n]], 32, 32, 128
            )
            branches[v] = dict(bm=bm, vec=hits, attempts=attempts)
        return dict(model=model, text=text, branches=branches)

    def search(self, q, plan, *, target_version=None):
        start = perf_counter()
        r = route(q, target_version)
        versions = r["versions"]
        translated = rewrite(q)
        requested = {
            "original": [("bge", q)],
            "multilingual": [("mini", q)],
            "rewrite": [("bge", translated)],
            "dual": [("mini", q), ("bge", translated)],
        }[plan["method"]]
        lanes = [self.lane(model, text, versions) for model, text in requested] if versions else []
        branches = []
        names = api_names(q)
        for v in versions:
            scores = {}
            for lane in lanes:
                b = lane["branches"][v]
                b["fusion"] = fuse(b["bm"], b["vec"], plan["weight"])
                for item in b["fusion"]:
                    k = item["id"]
                    scores[k] = scores.get(k, 0) + item["rrf"] / len(lanes)
            for k in scores:
                c = self.catalog[k]
                if r["kind"] in ("forward", "reverse") and c["content_type"] == "migration":
                    scores[k] *= 1.25
                if any(n in c["apis"] for n in names):
                    scores[k] *= plan["exact"]
            branches.append(sorted(scores, key=scores.get, reverse=True))
        final = [b[j] for j in range(5) for b in branches if j < len(b)][:5]
        return dict(query=q, route=r, lanes=lanes, final=final, ms=1000 * (perf_counter() - start))
