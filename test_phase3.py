"""Offline targeted tests. Synthetic guard fixtures are never used for quality scores."""

import json
from pathlib import Path
import numpy as np
import pytest
from phase3.routing import route, mapping
from phase3.search import Search, rewrite
from phase3.resources import locked, read, digest, new_run
from phase3.windows import atomic, piece, windows, render, count
from phase3.qa import check, authentic, Service, CONFIG
from phase3.context_eval import measure
from phase3.evaluate import score


@pytest.mark.parametrize(
    "query,kind,target",
    [
        ("Pydantic V2 迁移到 V1，model_dump 怎么改？", "reverse", "1"),
        ("从 Pydantic 2.10.6 降级到 1.10.15 怎么迁移？", "reverse", "1"),
        ("Pydantic 2.7 的 model_copy 如何使用？", "unsupported", None),
        ("V1 到 V2 迁移，copy 和 turbo_delete 怎么改？", "forward", "2"),
        ("字段默认值", "clarify", None),
        ("V1 和 V2 比较", "compare", None),
        ("Pydantic V3", "unsupported", None),
        ("Pydantic 2.10.5", "unsupported", None),
        ("V2.10", "single", "2"),
        ("V1.10.15", "single", "1"),
        ("从 V2 降级到 V2", "clarify", None),
        ("V2 migration", "clarify", None),
        ("升级到 V2 后，V1 的方法可用吗？", "forward", "2"),
        ("Migrating to V1 while preserving V2 semantics", "reverse", "1"),
        ("V1 → V2 → V1", "clarify", None),
    ],
)
def test_version(query, kind, target):
    r = route(query)
    assert r["kind"] == kind and r.get("target") == target
    assert all(v in r["notice"] for v in ["1.10.15", "2.10.6"])


@pytest.mark.parametrize("q", ["", "  ", "问" * 601])
def test_invalid(q):
    with pytest.raises(ValueError):
        route(q)


def test_rewrite_preserves_identifier():
    assert "BaseModel.model_dump" in rewrite("V2 如何调用 BaseModel.model_dump？")
    assert rewrite("Which model?") == "Which model?"


@pytest.fixture(scope="module")
def catalog():
    return read("results/main-chunks.json")


def test_direction_and_partial(catalog):
    for q, key, answer in [
        ("Pydantic V2 迁移到 V1，model_dump 怎么改？", "model_dump", "dict"),
        ("V1 到 V2 迁移，copy 和 turbo_delete 怎么改？", "copy", "model_copy"),
    ]:
        x = mapping(q, route(q), catalog)
        c = x["found"][key]
        assert c["destination"] == answer and "#L" in c["url"] and c["tag"] == "v2.10.6"
        if key == "copy":
            assert x["action"] == "partial" and x["missing"] == ["turbo_delete"]
        else:
            assert x["action"] == "mapping"


def test_fixture_hashes_and_gold():
    locked()
    for path, expected in read("acceptance/direction.lock.json").items():
        assert digest(Path(path).read_bytes()) == expected
    qs = read("acceptance/new.json")
    assert len(qs) == 70 and len({q["intent"] for q in qs}) == 50
    assert len([q for q in qs if len(q["evidence"]) == 2]) == 10
    for q in qs + read("acceptance/direction.json"):
        for g in q["evidence"]:
            assert g["quote"] == "\n".join(
                Path(g["path"]).read_text(encoding="utf8").splitlines()[g["start"] - 1 : g["end"]]
            )
    assert len(set(read("acceptance/generation.json"))) == 24


def test_immutable_runs():
    with pytest.raises(FileExistsError):
        new_run("007-eval")
    with pytest.raises(ValueError):
        new_run("002-../../results")


def test_index_identity():
    for model in ["bge", "mini"]:
        meta = read("runs/002-index/index.json")
        with np.load(f"runs/002-index/{model}.npz", allow_pickle=False) as z:
            assert str(z["model"]) == model and str(z["sha"]) == meta["models"][model]["sha256"]
            assert z["vectors"].shape == (1069, 384)
            assert np.linalg.norm(z["vectors"], axis=1) == pytest.approx(1, abs=1e-5)


def test_code_atomic():
    fence = chr(96) * 3
    code = f"{fence}python\n# heading\n\nprint(12)\n{fence}\n"
    body = "Intro\n" + code + "next\n"
    assert code in [body[a:b] for a, b in atomic(body)]


def test_no_evaluation_dependency():
    for module in ["qa", "windows", "search", "routing"]:
        src = Path(f"phase3/{module}.py").read_text(encoding="utf8")
        assert not any(
            x in src for x in ["acceptance/", "bench/", "relevant_evidence", "expected_answer"]
        )


def test_evidence_guard(catalog):
    c = next(c for c in catalog.values() if "One exception will be raised" in c["body"])
    ref = piece(c, 0, len(c["body"]))
    key = ref["id"]
    trace = dict(route=route("V1 validation exception"), final=[key])

    def guard(raw="[1] Only a single exception is raised.", item=ref, allowed=None, t=trace):
        return check(
            "V1 validation exception",
            raw,
            [item],
            catalog,
            t,
            {key} if allowed is None else allowed,
            "A",
        )

    good = guard()
    assert good["passed"] and good["semantic"] == "pending"
    assert not guard("No citation")["format"]
    assert not guard("[7] Valid?")["range"]
    assert not guard("[1,2] mixed")["passed"]
    assert not guard("[1] use create_fake_token")["passed"]
    assert not guard("[1] " + ref["heading"].split(" / ")[-1])["passed"]
    assert not guard("[1] V2 exception")["version"]
    assert not guard(item=dict(ref, url="https://invalid"))["source"]
    assert not guard(item=dict(ref, text="forged"))["passed"]
    assert not guard(allowed=set())["membership"]
    assert not guard(t=dict(trace, final=[]))["membership"]
    assert not guard(t=dict(trace, route=route("compare V1 and V2")))["version"]
    assert authentic(ref, catalog)


def test_metrics_not_hit_rate():
    gold = [dict(path="a", start=1, end=2), dict(path="b", start=2, end=3)]
    result = score(dict(evidence=gold), dict(final=["A"]), dict(A=gold[0], B=gold[1]))
    assert result["mrr"] == 1 and result["recall"] == 0.5 and result["full"] == 0


def test_production_integration():
    app = Service()
    try:
        assert app.answer("Pydantic V3 rules")["action"] == "unsupported"
        assert app.answer("Unknown version")["action"] == "clarify"
        out = app.answer("V1 到 V2 迁移，copy 和 turbo_delete 怎么改？")
        assert not out["called"] and out["missing"] == ["turbo_delete"]
        trace = app.engine.search("V1 和 V2 比较 model_validate 和 parse_obj", CONFIG["plan"])
        assert [x["model"] for x in trace["lanes"]] == ["mini", "bge"]
        assert len(trace["final"]) == len(set(trace["final"])) == 5
        items = windows(trace, app.engine.catalog, budget=CONFIG["budget"])
        assert {x["version"] for x in items} == {"1", "2"}
        assert count(render(items)) <= CONFIG["budget"]
        assert all(authentic(x, app.engine.catalog) for x in items)
    finally:
        app.engine.db.close()
