"""Scope, fallback and condition checks."""

import pytest

from phase3 import answers
from phase3.intents import inventory, plan
from phase3.proofs import documents
from phase3.routing import route
from phase3.scoped import SCOPED
from phase3.qa import Service


@pytest.mark.parametrize("key", list(SCOPED))
def test_capability_anchors(key):
    proof = SCOPED[key].bind(documents())
    assert proof["sources"] and all(s["text"].strip() for s in proof["sources"])


@pytest.mark.parametrize(
    "q,total",
    [
        ("V2 的 model_copy() 默认怎么复制，update 是否校验？", 2),
        ("V2，能不能同时排除默认值？", 1),
        ("V2，model_dump() 如何排除 None 和未设置的字段？", 1),
        ("Pydantic V1. 我的接口号是 2。如何定义别名？", 1),
        ("V1 到 V2，copy() 和 dict() 分别改为什么？", 1),
        ("V1 迁到 V2 后什么替代 validate_all？可以只对一个字段吗？", 2),
        ("In V2 what is the alias default? Also, what if it conflicts?", 2),
        ('In V2 can the default be "a?b"? Is it validated?', 2),
        ("Pydantic V2. How do I omit unset fields and how can I omit None?", 2),
        ("V2 的 model_dump 怎么用？那有什么例外呢？", 2),
        ("V2 的 JSON Schema 版本是多少，额外字段默认是允许还是拒绝？", 2),
    ],
)
def test_inventory(q, total):
    requests = inventory(q)
    assert len(requests) == total
    assert {t.request_id for t in plan(q, route(q)) if t.kind != "operand"} == {
        r.id for r in requests
    }


@pytest.mark.parametrize(
    "q,banned",
    [
        ("V2 如何排除 None 并保留默认值？", "exclude_defaults"),
        ("V2 model_copy 支持 by_alias=True 吗？", "2:export_alias"),
        ("V2 model_dump() 如何用 deep=True？", "2:copy"),
        ("V1 到 V2，dict() 改叫什么？它的返回值呢？", "table"),
        ("V1 用 model_copy() 默认深吗？", "1:copy"),
        ("V2 Can I give an alias the literal 'alpha'?", "2:alias"),
        ("V1 的 alias_generator 能否传异步函数？", "definition"),
    ],
)
def test_conditional_gap(q, banned):
    r = route(q)
    tasks = plan(q, r)
    for t in tasks:
        if t.kind == "operand" or (t.request_id == 1 and len(inventory(q)) > 1):
            continue
        assert t.kind != "rename"
        for p in answers.resolve(t, r, documents(), {}):
            if p:
                assert p.get("via") != banned and p["subject"] != banned


def test_summary_requires_evidence_and_all_goals():
    q = "V2 model_copy 默认深拷贝吗？"
    reqs = inventory(q)
    tasks = plan(q, route(q))
    empty = answers.entry(tasks[0], "fact", "unsupported")
    _, complete, action = answers.summarize(reqs, tasks, [empty])
    assert not complete and action not in ("answer", "mapping")
    with pytest.raises(RuntimeError):
        answers.summarize(reqs, tasks, [])


@pytest.fixture(scope="module")
def service():
    app = Service()
    yield app
    app.engine.db.close()


def test_fallback_cannot_claim_a_prior_fact(service, monkeypatch):
    def fail(*_):
        raise RuntimeError("backend unavailable")

    monkeypatch.setattr(answers, "model_hint", fail)
    x = service.answer("V2 的 model_copy 默认深拷贝吗？能稳定处理并发吗？")
    assert not x["complete"] and x["action"] == "partial"
    assert len(x["requests"]) == 2 and "并发" in x["visible"]
    assert "模型运行异常" in x["visible"] and "浅复制" in x["visible"]


@pytest.mark.parametrize(
    "q,subjects",
    [
        ("V2 Field(exclude=True) 时 include 还有作用吗？", ["field_exclude"]),
        ("In V2 can include override Field(exclude=True)?", ["field_exclude"]),
        ("V2 的 model_construct 碰到 extra='forbid' 怎么办？", ["constructed_extra"]),
        (
            "V2 的 default_factory 能与 default 同时用吗？能访问后面的字段吗？",
            ["factory_choice", "factory_order"],
        ),
        ("V1 迁到 V2，copy() 和 json() 改成了什么？", ["copy", "json"]),
        (
            "Going from V2 to V1, what were model_dump and model_copy called?",
            ["model_dump", "model_copy"],
        ),
        ("V2 model_copy 支持更新字段吗？内层模型如何独立复制？", ["copy_update", "copy_nested"]),
    ],
)
def test_specific_conditions(q, subjects):
    assert [x.subject for x in plan(q, route(q)) if x.kind != "operand"] == subjects


def test_owner_link():
    assert route("SDK is at version 8. What can I do with Pydantic V2?")["versions"] == ["2"]
    assert route("API at version 5 under Pydantic V1")["versions"] == ["1"]


def test_unrelated_true_rule_cannot_discharge_requirement():
    q = "V2 Field(exclude=True) 时 include 还有作用吗？"
    r = route(q)
    specific = plan(q, r)[0]
    p = answers.resolve(specific, r, documents(), {})[0]
    assert answers.supports(specific, p)
    p["via"] = "2:include"
    assert not answers.supports(specific, p)
    assert not answers.summarize(inventory(q), [specific], [p])[1]
