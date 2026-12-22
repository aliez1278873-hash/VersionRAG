from pathlib import Path
import json, math
import pytest
from vr.search import Engine, Plan, route, fuse, replenish
from vr.corpus import sections, digest, read, chunks
from vr.eval import grade
from vr.answer import inspect_answer
from vr.ask import validate
from vr.demo import lookup
from vr.index import build


@pytest.mark.parametrize(
    "q,expected",
    [
        ("V1 如何配置？", "1"),
        ("Pydantic 2.10 field_validator", "2"),
        ("V2 如何配置", "2"),
        ("对比 V1 和 V2", "both"),
        ("旧版升级到新版", "2"),
        ("parse_obj 与 model_validate 有什么区别", "both"),
        ("Which API?", "none"),
        ("V1.10.15 fields", "1"),
    ],
)
def test_route(q, expected):
    assert route(q)[1] == expected


def test_budget():
    with pytest.raises(ValueError):
        Plan(cap=5)
    with pytest.raises(ValueError):
        Plan(lexical=1.2)


def test_replenish():
    values = [("a", 1), ("a", 0.9), ("b", 0.8), ("c", 0.5)]
    out, steps = replenish(lambda n: values[:n], 3, 2, 3)
    assert out == [("a", 1), ("b", 0.8)]
    assert [s["depth"] for s in steps] == [2, 3]
    assert len(replenish(lambda n: [], 3, 1, 32)[1]) == 1
    assert len(replenish(lambda n: values[:n], 7, 2, 64)[1]) == 3


def test_rrf():
    from local_runtime import activate

    activate()
    from raglite._search import reciprocal_rank_fusion

    bm = [("a", 5), ("b", 3)]
    vec = [("b", 0.5), ("c", 0.4)]
    for w in (0.25, 0.5, 0.75):
        ids, scores = reciprocal_rank_fusion([["b", "c"], ["a", "b"]], weights=[1 - w, w])
        got = fuse(bm, vec, w)
        assert ids == [r["id"] for r in got]
        assert scores == pytest.approx([r["rrf"] for r in got])


def test_code_and_headers():
    lines = [
        "# Top\n",
        "## API\n",
        "Parameters\n",
        "```python\n",
        "# comment\n",
        "x = 42\n",
        "```\n",
        "## Next\n",
    ]
    blocks = list(sections(lines, 12))
    assert any(a <= 4 and b >= 7 and h == ["Top", "API"] and code for a, b, h, code in blocks)


def test_freeze():
    for file, h in read("bench/frozen.json").items():
        assert digest(Path(file).read_bytes()) == h
        for q in read(file):
            for e in q["relevant_evidence"]:
                lines = Path(e["path"]).read_text(encoding="utf8").splitlines()
                assert e["quote"] == "\n".join(lines[e["start"] - 1 : e["end"]])
    assert len(read("bench/test.json")) >= 50


def test_metrics():
    ev = [dict(path=p, start=10, end=11) for p in ("a", "b")]
    x = grade(
        dict(relevant_evidence=ev, target_version="both", question_id="X", query_type="compare"),
        dict(final=["a"]),
        dict(a=ev[0]),
    )
    assert x["metrics"]["recall5"] == 0.5 and x["metrics"]["hit1"] == 1
    assert x["metrics"]["ndcg5"] == pytest.approx(1 / (1 + 1 / math.log2(3)))


def test_candidates():
    rows = list(map(json.loads, Path("results/test.jsonl").read_text(encoding="utf8").splitlines()))
    assert len(rows) == len(read("bench/test.json")) * len(read("bench/plans.json"))
    assert all(len(x["final"]) == len(set(x["final"])) <= 5 for x in rows)
    assert all(not x["wrong"] for x in rows if x["plan"] in ("I", "Pre", "Post"))
    assert read("results/stock-summary.json")["identical_lists"] == 58


def test_sources():
    for d in read("corpus/manifest.json"):
        assert d["tag"] in d["path"]
        for c in chunks(d):
            assert c["body"] and c["tag"] == d["tag"] and d["commit"] in c["source_url"]


@pytest.fixture(scope="module")
def engine():
    e = Engine()
    yield e
    e.db.close()


def test_metadata_and_reopen(engine):
    engine.audit()
    assert read("results/main.json")["stats"]["all"]["documents"] == 17
    before = Path(engine.info["database"]).stat().st_mtime_ns
    build()
    assert Path(engine.info["database"]).stat().st_mtime_ns == before


def test_pre_filter(engine):
    for v in ["1", "2"]:
        x = engine.search(f"V{v} validate", Plan(policy="pre"))
        assert x["final"] and all(engine.catalog[k]["version"] == v for k in x["final"])
    assert engine.search("validate", Plan(policy="pre"))["clarify"]


def test_citation(engine):
    r = lookup(engine, "Migrate V1 update_forward_refs to V2")
    a = r["citations"][0]
    assert a["new"] == "model_rebuild()"
    c = engine.catalog[a["chunk"]]
    assert validate(a, [c], "2")
    assert not validate(dict(a, quote="false"), [c], "2")
    assert not validate(a, [], "2")
    assert not validate(a, [c], "1")
    assert not validate(dict(a, url="invalid"), [c], "2")
    for answer in ("[9] absent", "[1] unsupported statement", "unreferenced"):
        assert not inspect_answer(answer, [dict(c, excerpt=c["body"])], [a["chunk"]], "2")[
            "literal_support"
        ]


def test_negative():
    items = [
        json.loads(x)
        for x in Path("results/generation.jsonl").read_text(encoding="utf8").splitlines()
    ]
    assert len([x for x in items if "raw" in x]) >= 10
    assert [x["action"] for x in items[-3:]] == ["abstain", "abstain", "clarify"]
    assert (
        digest(Path("results/generation.jsonl").read_bytes())
        == read("results/generation-review.json")["raw_sha256"]
    )


def test_definition(engine):
    for q in ("V2 model_copy()", "V1 __fields__", "V2 frozen_instance"):
        result = lookup(engine, q)
        assert result["action"] == "definition"
        assert result["citations"][0]["tag"].startswith(q[:2].lower())
    assert lookup(engine, "V2 validate_fake_missing_name")["action"] == "evidence"
    assert lookup(engine, "如何定义校验器？")["action"] == "clarify"
