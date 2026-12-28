"""Self-contained regressions for routing, migration intent and visible answers."""

import pytest

from phase3.qa import content_status
from phase3.resources import read
from phase3.routing import mapping, route

CAT = read("results/main-chunks.json")


@pytest.mark.parametrize(
    "q,expected",
    [
        ("Pydantic V2 中如何限制浮点数大于 0.5？", "single"),
        ("How do I enforce a minimum of 1.5 with Field in V2?", "single"),
        ("V2，如何给 Decimal 设置 ge=1.10？", "single"),
        ("V2 迁回 V1 时 model_dump 应该改成什么？", "reverse"),
        ("Pydantic V2 中如何限制浮点数大于 5？", "single"),
        ("V2 降级到 V1 时 model_dump 应该改成什么？", "reverse"),
        ("V2 取值范围从 0.01 到 2.10", "single"),
        ("Pydantic V2 里 default='v1' 会自动转换吗？", "single"),
        ("V2: price: float = Field(default=2.7, ge=-1.75, lt=3.0)", "single"),
        ("With Pydantic V2 and numpy v1.26.3, is le=1.98 legal?", "single"),
        ("Using Python version 3.9 and FastAPI 0.119.0, which validator?", "clarify"),
        ("Python版本3.9，Pydantic V2 用法", "single"),
        ("V2 下范围 0.25 to 1.50", "single"),
        ("Pydantic==2.10.6", "single"),
        ("我的项目只要求 Pydantic>=2", "clarify"),
        ("Pydantic V2.x supported?", "clarify"),
        ("V2.8.9 rules", "unsupported"),
        ("Pydantic 3.1.0 vs 2.10.6", "unsupported"),
        ("Pydantic 1.10.15 → 2.10.6", "forward"),
        ("Moving back to V1 from V2", "reverse"),
        ("Compare V1 vs V2 under Python 3.11", "compare"),
        ("Pydantic V2 迁回 V1，默认值是 1.25", "reverse"),
        ("V1 迁往 V2 时设置 gt=0.1", "forward"),
        ("V2 和 V1 比较 x > 3.14", "compare"),
        ("V2 migration to V1 with timeout=2.0", "reverse"),
        ("模型没有版本号，默认值写成 1.10 可以吗？", "clarify"),
    ],
)
def test_route(q, expected):
    r = route(q)
    assert r["kind"] == expected, r
    if expected == "single":
        assert r["versions"] == ["2"]
    if expected == "reverse":
        assert (r["source"], r["target"]) == ("2", "1")


def test_switch_noun():
    assert route("Where is the V1 switch for enums?")["kind"] == "single"


@pytest.mark.parametrize(
    "q,kind",
    [
        ("Pydantic V2, Python 3.10 升级到 3.11 后报错", "single"),
        ("Upgrading Python from 3.10 to 3.12 with Pydantic V2", "single"),
        ("Pydantic V2: Literal['v1', 'v2']", "single"),
        ("V2 里写 if v>0.5 再返回，报错如何看？", "single"),
        ("Pydantic 1.10 与 2.10 的差异", "compare"),
        ("Compare Pydantic 2.10 vs 1.10", "compare"),
        ("Compare V1 to V2", "compare"),
        ("Pydantic 2.8 vs 1.10", "unsupported"),
        ("Pydantic 最新版本怎么用", "clarify"),
        ("Pydantic v2.7.x", "clarify"),
        ("V2 把数值从 3.5 降到 2.5", "single"),
        ("Pydantic V2 迁移到 V1，将价格从 1.5 降到 0.5", "reverse"),
        ("V2 如何设置 version 1.5 为默认值", "single"),
        ("从 2.10.6 迁回 1.10.15", "reverse"),
        ("Pydantic 2.10.6, timeout=1.10, gt=0.25", "single"),
        ("V1切换开关怎么用", "single"),
        ("What is the default when using Pydantic 1.10.14?", "unsupported"),
        ("On Python 3.12 with Pandas v2.0, give advice", "clarify"),
    ],
)
def test_boundaries(q, kind):
    assert route(q)["kind"] == kind


def test_behavior_is_not_rename():
    from phase3.routing import mapping
    from phase3.resources import read

    catalog = read("results/main-chunks.json")
    for q in (
        "V1 升级到 V2，dict 类型是否支持元组？",
        "Migrating V1 to V2, what happens to dict fields?",
    ):
        assert mapping(q, route(q), catalog) is None
    q = "V1 to V2, what replaces dict()?"
    assert mapping(q, route(q), catalog)["found"]["dict"]["destination"] == "model_dump"


@pytest.mark.parametrize(
    "query,expected,versions",
    [
        ('V2: Field(example="version 1.0")', "single", ["2"]),
        ("Using V1 with default='v2.x' and ge=1.5", "single", ["1"]),
        ("V2，默认值从 0.5 迁移到 1.5", "single", ["2"]),
        ("V2 与 requests v2.31.0 一起用", "single", ["2"]),
        ("V2 回滚到 V1，哪些字段要改？", "reverse", ["2", "1"]),
        ("回滚到 V1，现用 V2", "reverse", ["1", "2"]),
        ("Migrate from 2.10 to 1.10", "reverse", ["2.10", "1.10"]),
        ("Migrate from 1.10 to 2.9", "unsupported", ["1.10", "2.9"]),
        ("From 1.10 to 2.8, change the price bounds in V2", "single", ["2"]),
        ("Pydantic==2.10.6 with version='v1.8'", "single", ["2.10.6"]),
        ('Pydantic V2 and Python 3.12.1: Literal["v1.x"]', "single", ["2"]),
        ("V2 rollback to V1", "reverse", ["2", "1"]),
    ],
)
def test_contextual_versions(query, expected, versions):
    result = route(query)
    assert (result["kind"], result["requested"]) == (expected, versions)


@pytest.mark.parametrize(
    "q,k",
    [
        ("V2 下代码里的 obj.version = 1.10", "single"),
        ("Pydantic V2 里 version=1.10 是默认值", "single"),
        ('In V2, is "v1" valid as a default?', "single"),
        ("V2 里把默认值换成 'v1'", "single"),
        ("Pydantic: 1.10.15, 2.7.6 两版对比", "unsupported"),
        ("Pydantic 1.10.15 and 0.5 as default", "single"),
        ("V1 升到 V2", "forward"),
        ("V2 切回 V1 又迁往 V2", "clarify"),
        ("Pydantic 2.10.6/1.10.15 有何区别？", "compare"),
        ("Pydantic V1 与 FastAPI 从 0.99 升级到 v0.112.0 后的兼容性", "single"),
    ],
)
def test_more_boundaries(q, k):
    assert route(q)["kind"] == k


@pytest.mark.parametrize(
    "text,kind",
    [
        ("[1] 答案。[2] 解释。", "empty"),
        ("[1] question: What is shown?\n[1] Answer: [2] explanation.", "echo"),
        ("[1] The question asks about the time. The answer is: [1] answer.", "echo"),
        ("[1] Yes, [2] no.", "content"),
        ("[1] x = 0", "content"),
        ("[1] Answer: False", "content"),
        ("[1] Before validation. [2] After validation.", "content"),
        ("[1] What is shown? The value is zero.", "content"),
    ],
)
def test_additional_content(text, kind):
    assert content_status("What is shown?", text) == kind


@pytest.mark.parametrize(
    "q,k",
    [
        ("Pydantic 1.10.15 compared with 2.10.6", "compare"),
        ("Compare Pydantic 1.10.15 with 2.7.6", "unsupported"),
        ("Pydantic V2 换回 V1 怎么做？", "reverse"),
        ("Pydantic V2 想迁移回 V1", "reverse"),
        ('Pydantic v2, is "v1" a valid default?', "single"),
        ("Pydantic V2，依赖 FastAPI 从 v0.1.1 更新到 v0.2.2 如何使用?", "single"),
        ("Pydantic v2 — FastAPI bumped to v0.115.0", "single"),
    ],
)
def test_related_connectors(q, k):
    assert route(q)["kind"] == k


@pytest.mark.parametrize(
    "text,expected",
    [
        ("[1] answer()", "content"),
        ("[1] Q: What is shown? A:", "echo"),
        ("[1] Answer. Cite both for a comparison. Use only the supplied facts.", "empty"),
        ("[1] [V2] Answer.", "empty"),
        ("[1] 问：What is shown？ 答：", "echo"),
    ],
)
def test_scaffolding(text, expected):
    assert content_status("What is shown?", text) == expected


def test_mixed_cannot_claim_behavior_from_a_name_table():
    from phase3.qa import behavior_gap

    q = "From V1 to V2, what replaces copy() and is it deep by default?"
    info = mapping(q, route(q), CAT, include_mixed=True)
    assert info["mixed"]
    candidate = dict(
        action="answer",
        raw="[1] model_copy() is shallow by default.",
        check={"numbers": [1]},
        items=[{"text": "| copy | model_copy |"}],
    )
    assert behavior_gap(q, info, candidate)
    candidate["items"][0][
        "text"
    ] = "By default the copy is shallow. Pass deep=True for a deep copy."
    assert behavior_gap(q, info, candidate) is None
    candidate["raw"] = "[1] The replacement for copy() is something_else()."
    assert behavior_gap(q, info, candidate)
    assert behavior_gap(q, info, dict(candidate, action="abstain"))
