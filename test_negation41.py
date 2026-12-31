"""Paired parser and service contracts about scope. No new benchmark split."""

import pytest
from phase3.export_ops import operations
from phase3.qa import Service
from phase3.intents import inventory


@pytest.mark.parametrize(
    "obj,target",
    [
        ("未显式设置的字段", "exclude_unset"),
        ("默认值为 12 的字段", "exclude_defaults"),
        ("值为 None 的字段", "none"),
        ("trace_ID 字段", "field"),
    ],
)
@pytest.mark.parametrize("frame,action", [("把", "排除"), ("将", "过滤掉")])
def test_change_only_negation(obj, target, frame, action):
    phrase = frame + obj + action
    for prefix, direction in [("", "drop"), ("不要", "keep"), ("别", "keep")]:
        [op] = operations(prefix + phrase)
        assert (op.direction, op.target) == (direction, target)
        assert op.fragment == prefix + phrase
        assert op.negation == prefix and op.action == action


@pytest.mark.parametrize(
    "phrase",
    [
        "默认值相等的字段不要被过滤掉",
        "不能直接去掉等于默认值的字段",
        "不要把等于默认值的字段也删掉",
        "请勿将默认值相同的项剔除",
        "do not automatically exclude fields equal to their defaults",
    ],
)
def test_negation_stays_local(phrase):
    ops = list(operations("排除 None 但" + phrase + "，并跳过未设置的字段"))
    assert [(o.target, o.direction) for o in ops] == [
        ("none", "drop"),
        ("exclude_defaults", "keep"),
        ("exclude_unset", "drop"),
    ]


@pytest.mark.parametrize(
    "phrase", ["不要将默认值字段", "不要把默认值字段又保留又排除", "不能不排除默认值字段"]
)
def test_unbound_intent_is_not_an_exclusion(phrase):
    [req] = inventory("V2 model_dump 排除 None 但" + phrase)
    assert {f.subject for f in req.facets} == {"none", "unknown_filter"}
    assert any("默认值" in f.aspect and f.mode == "gap" for f in req.facets)


def test_object_negation_is_not_action_negation():
    assert [
        (o.target, o.direction) for o in operations("omit fields not explicitly supplied")
    ] == [("exclude_unset", "drop")]


@pytest.fixture(scope="module")
def app():
    svc = Service()
    yield svc
    svc.engine.db.close()


@pytest.mark.parametrize(
    "word,rule,cue",
    [
        ("默认值为 12 的字段", "exclude_defaults", "默认值 12"),
        ("从未设置的字段", "exclude_unset", "未设置"),
        ("memo 字段", "exclude_fields", "memo"),
    ],
)
def test_visible_polarity_pair(app, word, rule, cue):
    for prefix in ("", "不要"):
        q = "V2 model_dump 如何按别名输出并过滤 None 但" + prefix + "将" + word + "移除？"
        x = app.answer(q)
        parts = {p["subject"]: p for p in x["parts"]}
        assert not x["called"] and x["complete"] is (not prefix)
        assert set(parts) == {"none", "export_alias", "preserve" if prefix else rule}
        for subject, p in parts.items():
            assert p["statement"] in x["visible"]
            if subject == "preserve":
                assert p["status"] == "incomplete" and cue in p["statement"]
            else:
                assert p["status"] == "fact" and p["sources"]


def test_missing_predicate_does_not_erase_known_operations(app):
    x = app.answer("V2 model_dump 怎么排除 None 但不要把 trace_ID 字段，且按别名输出？")
    assert not x["complete"] and not x["called"]
    parts = {p["subject"]: p for p in x["parts"]}
    assert set(parts) == {"none", "export_alias", "unknown_filter"}
    assert "trace_ID" in parts["unknown_filter"]["statement"]
    assert all(parts[key]["status"] == "fact" for key in ("none", "export_alias"))


def test_preserved_names_can_never_become_exclude_operands(app):
    x = app.answer("V2 model_dump 排除 None 和 debug 但不要将 trace_ID 字段排除")
    parts = {p["subject"]: p for p in x["parts"]}
    assert x["action"] == "partial"
    assert parts["none"]["status"] == "fact"
    assert "trace_ID" in parts["preserve"]["statement"]
    assert parts["exclude_fields"]["operands"] == ("debug",)


@pytest.mark.parametrize("joiner", ["、", "以及", "和"])
def test_pending_drop_does_not_cross_a_negated_list(joiner):
    ops = list(operations("过滤 None 但不要把 memo" + joiner + "order_id 排除"))
    assert [(o.direction, o.text) for o in ops] == [
        ("drop", "None"),
        ("keep", "memo"),
        ("keep", "order_id"),
    ]


@pytest.mark.parametrize("noun", ["未显式赋值的字段", "None", "默认值", "memo 字段"])
def test_negative_determiner_vs_prohibited_action(noun):
    [omit] = operations("不要" + noun)
    [preserve] = operations("不要" + noun + "被过滤")
    assert (
        omit.target == preserve.target
        and omit.direction == "drop"
        and preserve.direction == "keep"
    )
    assert not any(op.direction == "drop" for op in operations("不要把" + noun))
