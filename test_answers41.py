"""Source integrity and evidence checks for supported API claims."""

from pathlib import Path

import pytest

from phase3 import qa, answers, proofs
from phase3.intents import plan
from phase3.routing import route
from phase3.resources import read

CAT = read("results/main-chunks.json")


@pytest.mark.parametrize("key", list(proofs.FACTS))
def test_fact_source_is_complete(key):
    docs = proofs.documents()
    proof = proofs.FACTS[key].bind(docs)
    for x in proof["sources"]:
        text = Path(x["path"]).read_bytes().decode().splitlines(True)
        assert x["text"] == "".join(text[x["start"] - 1 : x["end"]])
        assert x["url"].endswith(f"#L{x['start']}-L{x['end']}")
        assert x["tag"] in x["path"] and x["text"].strip()


@pytest.mark.parametrize(
    "q,expected",
    [
        ("Pydantic 2.10.6-beta.2 校验？", "unsupported"),
        ("Pydantic v1.10.15rc1", "unsupported"),
        ("Pydantic V2，字段的默认版本为 1", "single"),
        ("Pydantic V2 支持 SQLModel v0.0.9 吗？", "single"),
        ("Does Pydantic V2 require OpenAPI specification version 3.1?", "single"),
    ],
)
def test_release_scope(q, expected):
    assert route(q)["kind"] == expected


@pytest.mark.parametrize(
    "q,n",
    [
        ("V2 校验器里的 TypeError 会被包装吗，ValueError 呢？", 2),
        ("V2 的 JSON Schema 版本是多少，额外字段默认是允许还是拒绝？", 2),
        ("V2 的 model_copy 怎么用？还想知道上海天气？", 2),
        ("V1 迁到 V2，dict() 如何改？copy() 呢？", 2),
        ("V1 到 V2，dict 字段可以接收空列表吗，copy() 怎么改？", 2),
        ("V1 to V2, what replaces copy() and is it deep by default?", 2),
        ("V1 迁到 V2，dict()、copy() 和 json() 怎么改？", 3),
        ("V2 的 default_factory 支持异步工厂吗？", 2),
        ("V2 的 validation_alias 优先于 alias 吗？", 3),
    ],
)
def test_subquestions(q, n):
    assert len(plan(q, route(q))) >= n


@pytest.fixture(scope="module")
def app():
    service = qa.Service()
    yield service
    service.engine.db.close()


@pytest.mark.parametrize(
    "q,needle,line",
    [
        ("V1 迁移到 V2 后，dict 字段可以接收空列表吗？", "空列表也不能", 625),
        ("In V2 does a dict field still take a list of pairs?", "空列表也不能", 625),
        ("Pydantic V2 默认生成的 JSON Schema 版本是 2020-12 吗？", "2020-12", 784),
        ("V1 升级到 V2 后 json schema 的默认标准是什么？", "2020-12", 784),
        ("Which default JSON Schema draft does V2 use?", "2020-12", 784),
    ],
)
def test_authorized_claim_only(app, q, needle, line):
    x = app.answer(q)
    assert not x["called"] and x["action"] == "answer"
    assert needle in x["visible"] and f"#L{line}-L{line}" in x["visible"]
    assert x["parts"][0]["sources"][0]["text"].strip() in x["visible"]


def test_mixed(app):
    x = app.answer("V1 升级到 V2，dict() 改叫什么？返回值是否包含嵌套字典？")
    assert [p["status"] for p in x["parts"]] == ["mapping", "fact"]
    assert "RootModel" in x["visible"]
    x = app.answer("V2 迁回 V1，model_dump 对应什么，如何排除空值？")
    assert "exclude_none=True" in x["visible"] and "v1.10.15" in x["visible"]
    assert x["trace"]["route"]["versions"] == ["2"]
    x = app.answer("V1 迁到 V2，copy() 如何改？ghost_api() 呢？")
    assert x["action"] == "partial" and x["missing"] == ["ghost_api"]


def test_selected_scope(app):
    x = app.answer("如何启用严格模式？", target_version="2")
    assert all(CAT[i]["version"] == "2" for i in x["trace"]["final"])
    assert "strict=True" in x["visible"]
    x = app.answer("V2 的序列化方式？", target_version="1")
    assert x["action"] == "clarify" and not x["called"] and not x["trace"]["lanes"]
    assert app.answer("", target_version="1")["action"] == "clarify"


def test_bad_manifest_fails_closed(monkeypatch, app):
    monkeypatch.setattr(proofs, "PIN", "bad")
    x = app.answer("V2 默认 JSON Schema 版本？")
    assert x["action"] == "error" and "2020-12" not in x["visible"]


def test_backend_failure_is_explicit(app, monkeypatch):
    def fail(*args):
        raise RuntimeError("private trace should not leak")

    monkeypatch.setattr(answers, "model_hint", fail)
    x = app.answer("V2 如何调用 unfound_api()？")
    assert x["action"] == "error" and "模型运行异常" in x["visible"]
    assert "private trace" not in x["visible"]
    monkeypatch.setattr(app.engine, "search", lambda *a, **kw: fail())
    assert app.answer("V2 规则")["action"] == "error"


def test_anchor_must_be_unique():
    with pytest.raises(proofs.InvalidSource):
        proofs.locate(proofs.documents()[proofs.EXPORT], "exclude_none")


@pytest.mark.parametrize(
    "key",
    [
        "json_schema_extra",
        "my_json_schema",
        "json_schema",
        "redact_schema_data",
        "__pydantic_private__",
    ],
)
def test_phrase_cleanup_never_swallows_api(key):
    from phase3.intents import names

    assert key in names(f"V2 降级到 V1，{key} 和 model_copy 各自的旧名是什么？")
    assert "json" not in names("What is the default JSON Schema?")


def test_recover_all_explicit_identifiers(app):
    x = app.answer("从 V2 迁回 V1，json_schema_extra 和 __pydantic_private__ 旧名是什么？")
    assert x["action"] == "mapping" and set(x["found"]) == {
        "json_schema_extra",
        "__pydantic_private__",
    }
    assert all(p["status"] == "mapping" for p in x["parts"])
    q = "V2 默认 JSON Schema 版本与 my_schema_tag() 有关吗？"
    assert any(t.subject == "my_schema_tag" for t in plan(q, route(q)))


def test_wrong_callable_default_is_not_used():
    from phase3.intents import Task

    assert answers.resolve(
        Task("api", "by_alias", "schema() 的 by_alias 默认值"), route("V1"), proofs.documents(), {}
    ) == [None]


def test_definition_with_admonition():
    d = proofs.definition(proofs.documents(), "1", "frozen")
    assert "__hash__" in d["sources"][0]["text"]
    assert "validate_assignment" not in d["sources"][0]["text"]
