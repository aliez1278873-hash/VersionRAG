"""Single-process search. No labels or expected answers are available here."""

from dataclasses import dataclass, replace, asdict
from time import perf_counter
from vr.corpus import read, Path, re
from local_runtime import configuration
import duckdb, json


@dataclass(frozen=True)
class Plan:
    bm: int = 10
    vec: int = 10
    raw: int = 10
    cap: int = 10
    pool: int = 10
    rerank: int = 0
    k: int = 5
    lexical: float = 0.25
    constant: int = 60
    dynamic: bool = False
    policy: str = "off"
    migration_bonus: float = 1.0
    exact_bonus: float = 1.0

    def __post_init__(self):
        if not (
            0 <= self.lexical <= 1
            and self.constant > 0
            and self.k > 0
            and self.pool >= self.k
            and 0 <= self.rerank <= self.pool
            and 0 <= self.raw <= self.cap
            and min(self.bm, self.vec) >= 0
        ):
            raise ValueError("invalid search budget")


def route(q):
    t = q.lower()
    versions = set(re.findall(r"(?<![a-z0-9])v\s*([12])(?=\D|$)|(?<=pydantic )([12])(?=\D|$)", t))
    versions = {a or b for a, b in versions}
    for word, v in [("第一版", "1"), ("第二版", "2"), ("旧版", "1"), ("新版", "2")]:
        if word in q:
            versions.add(v)
    if re.search(r"migrat|upgrad|迁移|升级|v1\s*(?:to|到|→)\s*v2", t):
        return "migration", "2"
    if len(versions) == 2 or ("model_validate" in t and "parse_obj" in t and not versions):
        return "compare", "both"
    v = next(iter(versions), "none")
    if re.search("error|forbidden|parsing|missing|too_long|错误|报错|弃用", t):
        return "error", v
    if re.search("parameter|default|argument|option|参数|默认|how to|如何", t):
        return "parameter", v
    if re.search(r"\w_\w|\w\(|\w\.\w|@[a-z]|[a-z][A-Z]", q):
        return "api", v
    return "concept", v


def fuse(bm, vec, weight, k=60):
    """Ranks shown from 1, denominator starts at k to match RAGLite."""
    table = {}
    for name, ranking, w in [("v", vec, 1 - weight), ("b", bm, weight)]:
        for i, (identity, score) in enumerate(ranking):
            row = table.setdefault(
                identity, dict(id=identity, b=None, v=None, bc=0.0, vc=0.0, rerank=None)
            )
            row[name] = i + 1
            row[name + "c"] = w / (k + i)
            row[name + "score"] = score
    for row in table.values():
        row["rrf"] = row["bc"] + row["vc"]
    rows = sorted(table.values(), key=lambda r: -r["rrf"])
    for rank, row in enumerate(rows, 1):
        row["fusion"] = rank
    return rows


def replenish(fetch, want, depth, cap):
    seen = {}
    attempts = []
    while want and depth:
        t = perf_counter()
        hits = fetch(depth)
        seen = {}
        for key, score in hits:
            seen.setdefault(key, score)
        attempts.append(
            dict(depth=depth, raw=len(hits), unique=len(seen), ms=(perf_counter() - t) * 1000)
        )
        if len(seen) >= want or len(hits) < depth or depth >= cap:
            break
        depth = min(cap, depth * 2)
    return list(seen.items())[:want], attempts


class Engine:
    def __init__(self, name="main"):
        self.info = read(f"results/{name}.json")
        self.catalog = read(f"results/{name}-chunks.json")
        path = Path(self.info["database"])
        self.cfg = configuration(path)
        self.db = duckdb.connect(path.as_posix(), read_only=True)
        self.db.execute("LOAD fts; LOAD vss; SET threads=3; SET hnsw_ef_search=40")
        self.audit()

    def audit(self):
        db = self.db
        stats = self.info["stats"]["all"]
        for table, key in [
            ("document", "documents"),
            ("chunk", "chunks"),
            ("chunk_embedding", "vectors"),
            ("fts_main_chunk.docs", "chunks"),
        ]:
            assert db.execute("select count(*) from " + table).fetchone()[0] == stats[key]
        import json

        for identity, body, metadata in db.execute("select id,body,metadata from chunk").fetchall():
            c = self.catalog[identity]
            assert body == c["body"]
            m = json.loads(metadata)
            for key in (
                "chunk_id",
                "document_id",
                "library",
                "version",
                "source_url",
                "heading_path",
                "section",
                "content_type",
                "content_hash",
            ):
                assert m[key] == [c[key]] and c[key]
        assert db.execute("select count(distinct chunk_id) from chunk_embedding").fetchone()[
            0
        ] == len(self.catalog)

    def search(self, q, p):
        from raglite._embed import embed_strings
        from raglite._metadata_filter import build_metadata_filter_sql

        start = perf_counter()
        kind, target = route(q)
        wt = (
            dict(api=0.75, parameter=0.6, error=0.75, migration=0.65, compare=0.5, concept=0.25)[
                kind
            ]
            if p.dynamic
            else p.lexical
        )
        result = dict(query=q, kind=kind, target=target, weight=wt, branches=[], final=[])
        if target == "none" and p.policy != "off":
            result["clarify"] = True
        else:
            versions = ["1", "2"] if target == "both" and p.policy != "off" else [target]
            vector = (
                embed_strings([q], config=self.cfg)[0].astype(float).tolist() if p.vec else None
            )
            for v in versions:
                restrict = p.policy == "pre" and v in ("1", "2")
                sql, params = build_metadata_filter_sql(
                    {"version": v} if restrict else None, dialect="duckdb"
                )
                sql = sql.replace(":metadata_filter_", "$metadata_filter_")
                t = perf_counter()
                bm = (
                    self.db.execute(
                        f"""select id,fts_main_chunk.match_bm25(id,$q) as score from chunk
                where true {sql} and score is not null order by score desc,id limit $n""",
                        dict(params, q=q, n=p.bm),
                    ).fetchall()
                    if p.bm
                    else []
                )
                bt = perf_counter() - t

                def fetch(n):
                    condition = (
                        f"where chunk_id in (select id from chunk where true {sql})"
                        if restrict
                        else ""
                    )
                    return self.db.execute(
                        f"""select chunk_id,1-array_cosine_distance(embedding,$vector::float[384]) as sim
                    from chunk_embedding {condition} order by sim desc,chunk_id limit $n""",
                        dict(params, vector=json.dumps(vector), n=n),
                    ).fetchall()

                vec, attempts = replenish(fetch, p.vec, p.raw, p.cap)
                rows = fuse(bm, vec, wt, p.constant)
                for r in rows:
                    c = self.catalog[r["id"]]
                    r["adjusted"] = r["rrf"] * (
                        1.5 if p.policy == "boost" and c["version"] == v else 1.0
                    )
                    if kind == "migration" and c["content_type"] == "migration":
                        r["adjusted"] *= p.migration_bonus
                    if p.exact_bonus != 1.0:
                        tokens = re.findall(r"[a-zA-Z]+_[a-zA-Z_]+|[A-Z][a-z]+[A-Z][a-zA-Z]+", q)
                        if any(token in c["apis"] for token in tokens):
                            r["adjusted"] *= p.exact_bonus
                pool = sorted(rows, key=lambda r: -r["adjusted"])[: p.pool]
                if p.policy == "post":
                    pool = [r for r in pool if self.catalog[r["id"]]["version"] == v]
                candidates = pool[: p.rerank]
                t = perf_counter()
                if candidates:
                    docs = [self.catalog[r["id"]] for r in candidates]
                    scores = self.cfg.reranker.rank(
                        query=q, docs=[c["heading_path"] + "\n" + c["body"] for c in docs]
                    ).results
                    pool = [candidates[s.doc_id] for s in scores]
                    for i, s in enumerate(scores):
                        pool[i].update(rerank=i + 1, cross=float(s.score))
                result["branches"].append(
                    dict(
                        version=v,
                        attempts=attempts,
                        bm_ms=bt * 1000,
                        rerank_ms=(perf_counter() - t) * 1000,
                        bm=len(bm),
                        vec=len(vec),
                        union=len(rows),
                        pool=min(len(rows), p.pool),
                        input=len(candidates),
                        rows=rows,
                        ranked=[r["id"] for r in pool],
                    )
                )
            lists = [b["ranked"] for b in result["branches"]]
            result["final"] = [a[i] for i in range(p.k) for a in lists if len(a) > i][: p.k]
        result["ms"] = (perf_counter() - start) * 1000
        return result
