"""Service regressions with single-turn test prompts. These are known examples."""

import pytest

from phase3 import answers as A
from phase3.claims import CLAIMS
from phase3.intents import inventory, plan
from phase3.proofs import documents
from phase3.qa import Service
from phase3.routing import route


def cases(group):
    return CASES[group]


CASES = {
    "novel": [
        {
            "id": "N01",
            "query": "Pydantic V2 里，如何让 model_dump() 同时按别名输出并排除未显式设置的字段？"
        },
        {
            "id": "N02",
            "query": "Pydantic V2 里，如何让 model_dump() 按别名输出？"
        },
        {
            "id": "N03",
            "query": "Pydantic V2 里，如何让 model_dump() 排除未显式设置的字段？"
        },
        {
            "id": "N04",
            "query": "Pydantic V2 中 extra=\"forbid\" 遇到多余字段会报什么错误码？"
        },
        {
            "id": "N05",
            "query": "Pydantic V2 中 extra=\"forbid\" 允许多余字段吗？"
        },
        {
            "id": "N06",
            "query": "In Pydantic V2, how can I export just two fields by alias with model_dump()?"
        },
        {
            "id": "N07",
            "query": "Pydantic V2 中 model_dump() 如何只导出 name 和 age 两个字段？"
        },
        {
            "id": "N08",
            "query": "Pydantic V2 中，model_copy() 的 update 内容会校验吗？默认会深拷贝吗？"
        },
        {
            "id": "N09",
            "query": "Pydantic V2 里怎么按别名导出并排除值为 None 的字段？"
        },
        {
            "id": "N10",
            "query": "What does Pydantic V2 model_copy() do by default, and does it validate data supplied via update?"
        },
        {
            "id": "N11",
            "query": "Pydantic V1 迁移到 V2 后，dict() 和 copy() 的新名字分别是什么？"
        },
        {
            "id": "N12",
            "query": "Pydantic V2 的 JSON Schema 用哪版草案？默认会用别名当键吗？"
        },
        {
            "id": "N13",
            "query": "Pydantic V2 开启严格模式后，验证 JSON 和验证 Python 对象的转换规则一样吗？"
        },
        {
            "id": "N14",
            "query": "Which error code do I get for an extra input when extra is set to forbid in Pydantic 2.10.6?"
        },
        {
            "id": "N15",
            "query": "Pydantic 2.10.4 的 model_copy() 如何使用？"
        },
        {
            "id": "N16",
            "query": "Pydantic V2 的 alias 既用于校验又用于序列化吗？"
        },
        {
            "id": "N17",
            "query": "In Pydantic V2, does model_dump() export by alias and exclude unset fields by default?"
        },
        {
            "id": "N18",
            "query": "Pydantic V2 怎么同时排除未设置字段和等于默认值的字段？"
        }
    ],
    "reserve": [
        {
            "id": "R05",
            "query": "我用 Pydantic V2 解析请求，想把多余字段保留下来。extra 应该设成什么？它们存在哪个属性里？"
        },
        {
            "id": "R06",
            "query": "Rolling back from PYDANTIC V2 to V1, what were the old names for model_dump_json() and str_max_length?"
        },
        {
            "id": "R13",
            "query": "Pydantic V1 对多余字段默认是忽略还是报错？另外，能给一下官方培训的报名价格吗？"
        }
    ]
}


@pytest.mark.parametrize("name", CLAIMS)
def test_claim_has_pinned_owner(name):
    p = CLAIMS[name].bind(documents())
    assert all(s["version"] == name[0] and s["text"].strip() for s in p["sources"])


@pytest.fixture(scope="module")
def app():
    svc = Service()
    yield svc
    svc.engine.db.close()


@pytest.mark.parametrize(
    "key,action,need",
    [
        ("N01", "answer", ["by_alias=True", "exclude_unset=True"]),
        ("N02", "answer", ["by_alias=True"]),
        ("N03", "answer", ["exclude_unset=True"]),
        ("N04", "answer", ["extra_forbidden"]),
        ("N05", "answer", ["不被允许"]),
        ("N06", "answer", ["by_alias=True", "include="]),
        ("N07", "answer", ["include="]),
        ("N08", "partial", ["未核实", "浅复制"]),
        ("N09", "answer", ["by_alias=True", "exclude_none=True"]),
        ("N10", "partial", ["浅复制", "未核实"]),
        ("N11", "mapping", ["model_dump", "model_copy"]),
        ("N12", "partial", ["2020-12", "Schema 的默认键名"]),
        ("N13", "answer", ["UUID"]),
        ("N14", "answer", ["extra_forbidden"]),
        ("N15", "unsupported", []),
        ("N16", "answer", ["同时作用于校验与序列化"]),
        ("N17", "partial", ["默认不按别名", "未传参数"]),
        ("N18", "answer", ["exclude_unset=True", "exclude_defaults=True"]),
    ],
)
def test_reviewer_default_entry(app, key, action, need):
    q = next(t for t in cases("novel") if t["id"] == key)
    x = app.answer(q["query"])
    assert x["action"] == action and not x["called"]
    assert x["complete"] == (action in ("answer", "mapping"))
    assert len(x["parts"]) == len(need)
    for p, token in zip(x["parts"], need, strict=True):
        assert token in p["statement"] and token in x["visible"]
        if p["status"] in A.DIRECT:
            assert p["sources"] and all(s["text"].strip() in x["visible"] for s in p["sources"])
    if key in ("N01", "N06", "N09", "N18"):
        assert "共同使用" in x["visible"]
    if key == "N12":
        assert not any(p.get("via") == "2:export_alias" for p in x["parts"])


@pytest.mark.parametrize(
    "q,keys",
    [
        (
            "V2 model_dump() 按别名并且只导出 name 字段，同时排除 None？",
            {"export_alias", "include", "none"},
        ),
        (
            "V2 model_dump() 去掉没设置过的值和等于默认值的字段，并按别名输出？",
            {"export_alias", "exclude_unset", "exclude_defaults"},
        ),
        ("V2 的 model_dump() 如何使用别名且过滤空值，应该传哪些参数？", {"export_alias", "none"}),
        ("V2 的 model_dump() 如何只选两项并过滤 None？", {"include", "none"}),
        ("V2 model_dump 能去掉 None 并保留默认值吗？", {"none", "preserve"}),
        (
            "In V2 can model_dump exclude defaults and use aliases?",
            {"exclude_defaults", "export_alias"},
        ),
        ("In V2, what if I use extra='forbid'? Which error type?", {"extra_forbid", "extra_code"}),
        ("V2 默认生成的 Schema 用什么版本，是否按别名？", {"schema", "schema_alias"}),
        ("V2 的 model_dump() 和 JSON Schema 都默认使用别名吗？", {"export_alias", "schema_alias"}),
        ("V2 如何同时排除 None 和默认值？", {"exclude_pair"}),
        ("V2 按别名输出，不要未传入的字段，怎么做？", {"export_alias", "exclude_unset"}),
        ("V2 拒绝额外字段怎么设置？错误编码是什么？", {"extra_forbid", "extra_code"}),
        (
            "In V2 can I return only id and title by alias using model_dump()?",
            {"include", "export_alias"},
        ),
        ("V2 严格校验时，JSON 能传 UUID 字符串吗？", {"strict_inputs"}),
        ("V2 的 JSON Schema 采用哪个草案？默认使用字段名吗？", {"schema", "schema_alias"}),
        ("V2 的 extra 配置如果想拒绝其他字段应该怎么设置？", {"extra_forbid"}),
        ("V2 model_construct() 遇到 extra='forbid' 的错误码？", {"constructed_extra"}),
        ("V2 如何在严格模式下比较 JSON 和 Python 对象的输入？", {"strict_inputs"}),
        (
            "In V2, can users validate JSON and Python dates identically in strict mode?",
            {"strict_inputs", "strict_type"},
        ),
        (
            "V2 的 JSON Schema 默认采用哪个草案？model_dump() 默认会按别名输出吗？",
            {"schema", "export_alias"},
        ),
    ],
)
def test_requirements(q, keys):
    assert {t.subject for t in plan(q, route(q))} == keys


def test_early_loss_and_true_unrelated_quote_cannot_authorize():
    q = "V2 的 model_dump 按别名且排除 None 怎么设置？"
    r = route(q)
    tasks = plan(q, r)
    parts = [A.resolve(t, r, documents(), {})[0] for t in tasks]
    assert len(tasks) == 2 and A.summarize(inventory(q), tasks, parts)[1]
    assert not A.summarize(inventory(q), tasks[:1], parts[:1])[1]
    missing = A.reconcile(inventory(q), tasks[:1])[-1]
    assert missing.kind == "gap" and missing.subject == "none"
    for k in ("sources", "statement", "subject", "mode", "via"):
        corrupt = dict(parts[1], **{k: parts[0][k] if k != "mode" else "default"})
        assert not A.supports(tasks[1], corrupt)
    assert not A.supports(tasks[1], dict(parts[1], owner="JSON Schema"))


@pytest.mark.parametrize(
    "q",
    [
        'V1 extra="forbid" 对应的错误码？',
        "V2 未传参数时 model_dump 是否排除 None？",
        "V2 如何排除 None 并保留默认值？",
        "V2 的 JSON Schema 和 model_dump 默认都用别名吗？",
        "V2 按别名导出并排除 None 能保证没有相互作用吗？",
        "V2 model_copy 怎么排除 None？",
        "V2 默认开启严格模式后 JSON 和 Python 的时间输入转换一样吗？",
        "V2 extra=ignore 的错误码？",
        "V2 extra=allow 后调用 model_dump 会把额外输入输出吗？",
        "V2 的 model_dump() 可以保留默认值但不保留 None 吗？",
    ],
)
def test_gaps(app, q):
    x = app.answer(q)
    assert not x["complete"] and x["action"] in ("incomplete", "partial")
    assert "未核实" in x["visible"]


@pytest.mark.parametrize("key", ["R05", "R06", "R13"])
def test_partition(app, key):
    q = next(t for t in cases("reserve") if t["id"] == key)
    x = app.answer(q["query"])
    assert len(x["parts"]) == 2
    a, b = x["parts"]
    if key == "R05":
        assert x["complete"] and x["visible"].count("设置 extra='allow'") == 1
        assert "__pydantic_extra__" in b["statement"] and "待查证" not in x["visible"]
        assert "解析请求" in x["requests"][0]["context"]
    elif key == "R06":
        assert (
            x["action"] == "mapping"
            and "→ V1 json" in a["statement"]
            and "max_anystr_length" in b["statement"]
        )
        assert all(f" · {k} · 名称" in x["visible"] for k in ("model_dump_json", "str_max_length"))
    else:
        assert b["status"] == "out_of_scope" and a["status"] == "fact" and not x["complete"]


def test_distinct_capabilities_share_sources_not_verdicts(app):
    x = app.answer("V2 model_dump() 如何按别名输出？model_dump() 如何按别名输出？")
    assert x["complete"] and len(x["requests"]) == 2
    assert x["visible"].count("默认不按别名导出") == 1 and "同第 1 项" in x["visible"]


def test_guard_restores_filtered_facet(app, monkeypatch):
    real = A.requirements

    def filtered(*args):
        yield from (t for t in real(*args) if t.subject != "exclude_unset")

    monkeypatch.setattr(A, "requirements", filtered)
    result = app.answer("V2 model_dump 按别名且排除未设置字段怎么办？")
    assert result["action"] == "partial" and not result["complete"]
    assert "by_alias=True" in result["visible"] and "未核实。排除未设置字段" in result["visible"]


@pytest.mark.parametrize(
    "q,needed,unproved",
    [
        ("V2 model_dump() 排除 None 同时也排除空字符串？", "exclude_none=True", "不等价"),
        (
            "V2 model_dump 只导出两个字段并按别名，传给 include 的是字段名还是 alias？",
            "include=",
            "选择器",
        ),
        ("V2 按别名导出并排除未设置字段还能自动加密吗？", "by_alias=True", "额外运行条件"),
    ],
)
def test_explicit_boundaries(app, q, needed, unproved):
    x = app.answer(q)
    assert x["action"] == "partial"
    assert needed in x["visible"] and unproved in x["visible"]


def test_change_owner_after_follow_up(app):
    x = app.answer("V2 模型 extra=forbid 会怎样？如果用 model_construct 呢？")
    assert [p["subject"] for p in x["parts"]] == ["extra_forbid", "constructed_extra"]
    assert x["complete"] and "忽略" in x["parts"][1]["statement"]


@pytest.mark.parametrize(
    "filter_phrase,subject",
    [
        ("exclude None", "none"),
        ("exclude fields that were never set", "exclude_unset"),
        ("exclude entries equal to their defaults", "exclude_defaults"),
    ],
)
@pytest.mark.parametrize("reverse", [False, True])
def test_verbs_are_not_a_precedence_request(filter_phrase, subject, reverse):
    phrases = ["include two fields", filter_phrase]
    if reverse:
        phrases.reverse()
    q = "In V2, how can I " + " and ".join(phrases) + " when using model_dump()?"
    ts = plan(q, route(q))
    assert {t.subject for t in ts} == {"include", subject}
    assert all(t.kind == "rule" for t in ts)


def test_combined_field_filters_via_service(app):
    q = "In V2 how do I include specific fields and exclude unset and default values in model_dump()?"
    x = app.answer(q)
    assert x["complete"] and len(x["parts"]) == 3
    assert {p["subject"] for p in x["parts"]} == {"include", "exclude_unset", "exclude_defaults"}
    assert "共同使用" in x["visible"]


@pytest.mark.parametrize(
    "q",
    [
        "V2 model_dump(include={'x'},exclude={'x'}) 的结果能确定吗？",
        "In V2, which wins when include and exclude conflict?",
        "V2 model_dump 同时设 include 和 exclude，哪个优先？",
    ],
)
def test_actual_selection_collision_is_not_solved_by_examples(q):
    ts = plan(q, route(q))
    assert any(t.kind == "gap" for t in ts)


@pytest.mark.parametrize(
    "lead,tail,subject",
    [
        ("那么 model_dump 呢", "默认按别名序列化吗", "export_alias"),
        ("model_dump() 呢", "如何排除未设置字段", "exclude_unset"),
        ("JSON Schema 呢", "默认用别名吗", "schema_alias"),
        ("extra 呢", "默认是什么策略", "extra"),
        ("strict mode 呢", "如何开启", "strict"),
    ],
)
def test_topic_needs_its_predicate(lead, tail, subject):
    q = f"V2 {lead}，{tail}？"
    assert len(inventory(q)) == 1 and plan(q, route(q))[0].subject == subject


@pytest.mark.parametrize(
    "q",
    [
        "model_dump() 呢？默认用别名吗？",
        "model_dump 呢，model_copy 默认深拷贝吗？",
        "model_dump 呢，如何使用 model_validate()？",
        "unknown_method 呢，默认用别名吗？",
        "model_dump 怎么用呢，默认启用别名吗？",
        "model_dump(exclude_none=True) 呢，默认用别名吗？",
    ],
)
def test_independent_questions_and_arguments_are_not_absorbed(q):
    assert len(inventory(q)) == 2


def test_topic_after_schema_does_not_add_orphan_reading(app):
    x = app.answer(
        "V2 JSON Schema 是哪一版草案？它以别名作键吗？那么 model_dump() 呢，默认使用别名吗？"
    )
    assert x["action"] == "partial" and not x["called"]
    assert [p["status"] for p in x["parts"]] == ["fact", "incomplete", "fact"]
    assert x["parts"][-1]["subject"] == "export_alias"
    assert "待查证" not in x["visible"]
