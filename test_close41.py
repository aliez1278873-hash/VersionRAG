"""V1/V2 paired contracts and mutations. No benchmark lookup."""

from dataclasses import replace
import pytest

from phase3 import answers as policy
from phase3.intents import inventory, plan
from phase3.routing import route
from phase3.qa import Service


@pytest.fixture(scope="module")
def app():
    svc = Service()
    yield svc
    svc.engine.db.close()


def subjects(x):
    return {p["subject"] for p in x["parts"]}


@pytest.mark.parametrize(
    "word,subject,retain",
    [
        ("未设置字段", "exclude_unset", "未设置"),
        ("值为 None 的字段", "none", "None"),
        ("等于默认值 7 的字段", "exclude_defaults", "默认值 7"),
    ],
)
@pytest.mark.parametrize("reverse", [False, True])
def test_change_one_verb_only(app, word, subject, retain, reverse):
    other = "排除未设置字段" if subject == "none" else "过滤 None"
    for keep in (False, True):
        chunks = [other, ("保留" if keep else "排除") + word, "按别名输出"]
        q = "V2 model_dump() 如何" + "并".join(chunks[::-1] if reverse else chunks) + "？"
        x = app.answer(q)
        assert not x["called"]
        positive = {"export_alias", "exclude_unset" if subject == "none" else "none"}
        if keep:
            assert x["action"] == "partial" and subjects(x) == positive | {"preserve"}
            gap = next(p for p in x["parts"] if p["subject"] == "preserve")
            assert retain in gap["statement"] and gap["status"] == "incomplete"
        else:
            assert x["complete"] and subjects(x) == positive | {subject}
            assert all(p["sources"] for p in x["parts"])


@pytest.mark.parametrize(
    "phrase",
    [
        "keep unset fields and omit None",
        "omit None without dropping fields not explicitly set",
        "exclude None but do not exclude unset fields",
        "retain unset values while excluding None",
        "exclude None and preserve unset fields",
    ],
)
def test_english_selection_not_direction(phrase):
    q = f"In V2 how can I include only id and sku, {phrase} and use aliases in model_dump()?"
    assert {t.subject for t in plan(q, route(q))} == {"include", "none", "preserve", "export_alias"}


@pytest.mark.parametrize(
    "tail",
    [
        "排除 None 但默认值必须保留",
        "不要过滤默认值，排除 None",
        "去掉 None 并保留默认值",
        "保留默认值，None 需要排除",
        "保留默认值 5；排除 None",
        "排除 None 但不排除等于默认值的项",
    ],
)
def test_postposed_and_negated_verb(tail):
    q = "V2 model_dump " + tail
    assert {t.subject for t in plan(q, route(q))} == {"none", "preserve"}


@pytest.mark.parametrize(
    "question",
    [
        "V2 model_dump 如何排除 None 和 session_Key 字段？",
        "V2 model_dump 可以排除 None 以及 session_Key 字段吗？",
        "V2 model_dump 过滤字段 session_Key 和 None",
        "V2 model_dump 按别名排除 None 和 'session_Key' 字段",
        "In V2 how can I exclude the session_Key field and omit None using model_dump()?",
        "In V2 how can I drop None and the field `session_Key` using model_dump()?",
    ],
)
def test_field_identity_and_authentic_binding(app, question):
    x = app.answer(question)
    assert x["complete"] and not x["called"]
    assert "none" in subjects(x)
    field = next(p for p in x["parts"] if p["subject"] == "exclude_fields")
    assert "exclude={'session_Key'}" in field["statement"]
    assert {s["start"] for s in field["sources"]} == {59, 666}
    assert field["statement"] in x["visible"]


@pytest.mark.parametrize("first,second", [("allow", "forbid"), ("forbid", "allow")])
@pytest.mark.parametrize(
    "q",
    [
        "V2 普通模型 extra='{0}' 与 extra='{1}' 对多余字段有何不同？",
        "In V2 how do extra='{0}' and extra='{1}' differ for unknown inputs?",
        "V2 extra={0} vs {1} 对额外字段的区别？",
    ],
)
def test_policy_pair(app, q, first, second):
    x = app.answer(q.format(first, second))
    assert x["complete"] and len(x["parts"]) == 2
    for name, p in zip([first, second], x["parts"], strict=True):
        assert (
            name in p["statement"]
            and p["sources"][0]["start"] == {"allow": 1762, "forbid": 1738}[name]
        )


def test_class_and_field_collision_guard(app):
    x = app.answer("V2 model_dump 过滤 None 以及 raw_id 和 memo 两个字段")
    assert x["complete"]
    assert "exclude={'raw_id', 'memo'}" in x["visible"]
    assert "exclude_none=True" in x["visible"]
    x = app.answer("V2 model_dump 过滤 None 和 order.memo")
    assert not x["complete"] and "none" in subjects(x)
    assert any("order.memo" in p["statement"] for p in x["parts"] if p["status"] == "incomplete")


def test_allow_as_a_verb_does_not_add_a_policy():
    q = "V2 Does extra='forbid' allow unknown fields?"
    assert [t.subject for t in plan(q, route(q))] == ["extra_forbid"]


def test_overlap(app):
    x = app.answer("V2 model_dump 保留 None 且过滤等于默认值的字段？")
    assert subjects(x) == {"preserve", "exclude_defaults"}
    assert "冲突" in x["visible"] and x["action"] == "partial"


def test_no_opposite_rule_can_be_added():
    q = "V2 model_dump 保留默认值并排除 None"
    tasks = plan(q, route(q))
    t = next(t for t in tasks if t.subject == "none")
    bad = replace(t, subject="exclude_defaults")
    paired = replace(t, subject="exclude_pair")
    assert policy.reconcile(inventory(q), tasks + [bad, paired]) == tasks


def test_no_missing_side_or_spurious_claim(app):
    q = "V2 extra='allow' 和 extra='forbid' 有什么区别？"
    tasks = plan(q, route(q))
    parts = app.answer(q)["parts"]
    assert not policy.summarize(inventory(q), tasks[:1], parts[:1])[1]
    assert not policy.summarize(inventory(q), tasks, parts + [dict(parts[0], subject="none")])[1]
    lost = policy.reconcile(inventory(q), tasks[1:])
    assert lost[-1].kind == "gap" and "allow" in lost[-1].aspect


def test_field_substitution_cannot_authorize(app):
    q = "V2 model_dump 如何排除 None 及字段 API_Key？"
    tasks = plan(q, route(q))
    item = next(t for t in tasks if t.subject == "exclude_fields")
    p = next(p for p in app.answer(q)["parts"] if p["subject"] == item.subject)
    assert policy.supports(item, p)
    assert not policy.supports(item, dict(p, operands=("key",)))
    assert not policy.supports(item, dict(p, statement=p["statement"].replace("API_Key", "key")))
    assert not policy.supports(item, dict(p, sources=p["sources"][1:]))
    assert not policy.requested(inventory(q)[0], replace(item, operands=("key",)))
