"""Reconstruct known regression inputs from the pinned public document spans.

The model candidates below are untrusted test inputs. They include deliberate
counterexamples, do not use them as documentation or as new evaluation scores.
"""

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace
import pytest

from phase3 import answers, qa
from phase3.intents import plan
from phase3.windows import piece, render
from phase3.resources import read
from phase3.routing import route

CAT = read("results/main-chunks.json")


def fingerprint(parts):
    data = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(data.encode()).hexdigest()


def fixture(query, final, spans, raw, finish, expected=None):
    items = [piece(CAT[key], start, end) for key, start, end in spans]
    trace = dict(query=query, route=route(query), final=final)
    proposal = qa.finalize(
        SimpleNamespace(catalog=CAT), trace, "q3", "window", "A", items,
        {w["id"] for w in items},
        dict(prompt=render(items), raw=raw, finish=finish, usage={}, ms=0),
    )
    return {"result": dict(trace=trace, items=items, proposal=proposal,
                           target_version=None, expected=expected)}


SAMPLES = {
    "H08": fixture(
        "I am using Pydantic 1.10.15. How does it encode a timedelta in JSON by default? Is there a built-in alternative for ISO 8601?",
        ["ad2059d6091015a0", "68bfee9c97bbda2f", "0107288a1562fbb7", "664b68b1665331ea", "a7222f99d4e544d8"],
        [
            ("ad2059d6091015a0", 0, 729),
            ("a7222f99d4e544d8", 763, 1053),
            ("68bfee9c97bbda2f", 0, 595),
            ("0107288a1562fbb7", 0, 208),
            ("664b68b1665331ea", 0, 200),
        ],
        "By default, `timedelta` is encoded as a simple float of total seconds [1]. There is a built-in alternative called `timedelta_isoformat` that implements ISO 8601 time diff encoding [1].",
        "stop",
    ),
    "H16": fixture(
        "In Pydantic V2, which runtime flag enables duck typing in model_dump(), and will that expose fields declared only on the subclass?",
        ["cb59b21bc5b22ab2", "94e8bb2e5d7973cc", "88d5ee05c26ee6ac", "d4dccd74a0d10261", "1a512494e966ed66"],
        [
            ("cb59b21bc5b22ab2", 0, 325),
            ("94e8bb2e5d7973cc", 0, 793),
            ("88d5ee05c26ee6ac", 0, 651),
            ("d4dccd74a0d10261", 0, 287),
        ],
        "The runtime flag that enables duck typing in `model_dump()` is `serialize_as_any` [2]. This flag, when set to `True`, exposes fields declared only on the subclass [2].",
        "stop",
    ),
    "R01": fixture(
        "项目还在用 Pydantic 1.10.15。模型创建后再给属性赋值，validate_assignment 默认会重新校验吗？",
        ["e03119a16309ab9b", "750a14255fc9e89e", "24c754275b191b20", "4fbf7f798ab7b843", "5960ba252834cde2"],
        [
            ("e03119a16309ab9b", 2527, 3297),
            ("4fbf7f798ab7b843", 725, 832),
            ("5960ba252834cde2", 59, 523),
            ("24c754275b191b20", 0, 198),
            ("750a14255fc9e89e", 0, 596),
        ],
        "The validate_assignment default is `False`, so it will not re-validate the model [2].",
        "stop",
    ),
    "R04": fixture(
        "Moving from Pydantic V1 to V2, what replaces @validator? Does it still accept each_item for a list?",
        ["3da01057fa63f20b", "d379591505885693", "7d8d2bcf0f6a9488", "db175ea838f5e510", "cba1229dd4566835"],
        [
            ("3da01057fa63f20b", 0, 1238),
            ("cba1229dd4566835", 0, 247),
            ("d379591505885693", 0, 24),
            ("7d8d2bcf0f6a9488", 0, 39),
            ("db175ea838f5e510", 0, 237),
        ],
        "The replacement for `@validator` in Pydantic V2 is `@field_validator` [1] answer. It does not accept the `each_item` keyword argument [1] answer.",
        "stop",
    ),
    "R11": fixture(
        "Pydantic V2 中，想让 Union[int, str] 按从左到右的顺序尝试校验，Field 的 union_mode 应设为什么？",
        ["2b091dfb2bb0983d", "06afe9a23cf7434e", "807405d042392e52", "e2e23187fcc9b738", "69eb5913c22f4a84"],
        [
            ("807405d042392e52", 0, 198),
            ("2b091dfb2bb0983d", 0, 689),
            ("e2e23187fcc9b738", 262, 496),
            ("06afe9a23cf7434e", 0, 578),
            ("69eb5913c22f4a84", 0, 120),
        ],
        "The `Field` class's `union_mode` should be set to `'left_to_right'` to achieve the left-to-right validation behavior for unions. This is supported by [2] and [1].",
        "stop",
    ),
    "R03": fixture(
        "Pydantic V2 的 Field(gt=0) 生成 JSON Schema 时用哪个关键字？若业务允许 0，改用 ge=0 后又对应哪个？",
        ["e4b75647ef45c615", "4322ca888320d5ee", "6d352211c77f6c0b", "6d13483995e7baaa", "94259d00b2c957bd"],
        [
            ("4322ca888320d5ee", 0, 810),
            ("e4b75647ef45c615", 0, 601),
            ("6d352211c77f6c0b", 0, 253),
            ("6d13483995e7baaa", 0, 267),
            ("94259d00b2c957bd", 0, 257),
            ("ff9ba7bf6b47f7b1", 0, 63),
        ],
        "The `Field(gt=0)` in Pydantic V2 generates the JSON schema using the `json_schema_extra` keyword argument [5]. If business allows 0, `ge=0` is used, and it corresponds to the `json_schema_extra` keyword argument [5].",
        "stop",
        expected="b51d664f06bdaf21a7315c78b20f5ef5c8f890ede91b7569eaf61c924d759692",
    ),
    "R08": fixture(
        "Our API version is 3. In Pydantic V2, is a Decimal exposed as a number or a string in JSON Schema?",
        ["4322ca888320d5ee", "e90463ca7562e052", "336ee79b0b72c538", "6d352211c77f6c0b", "577f2020bd00eab9"],
        [
            ("4322ca888320d5ee", 0, 810),
            ("6d352211c77f6c0b", 253, 753),
            ("e90463ca7562e052", 0, 414),
            ("336ee79b0b72c538", 0, 353),
            ("577f2020bd00eab9", 0, 102),
        ],
        "[2] answer: In Pydantic V2, a `Decimal` is exposed as a string in JSON schema.",
        "stop",
        expected="91c730f99df0ae7b8e3d5441e98e4c234cc7cdc251f5812d158cf7a23771ec1f",
    ),
    "R10": fixture(
        "In Pydantic 2.10.6, what triggers the missing error? Can I set report_to_sentry in ConfigDict to send just those errors to Sentry?",
        ["ee53aed026c123b5", "b1781efe55223d91", "6f16ef2912194775", "5533fc66be4367c2", "723eb525277ff6b9"],
        [
            ("6f16ef2912194775", 126, 427),
            ("723eb525277ff6b9", 148, 605),
            ("ee53aed026c123b5", 0, 304),
            ("82bd395254cd661f", 105, 430),
            ("b1781efe55223d91", 0, 400),
            ("5533fc66be4367c2", 0, 308),
        ],
        "In Pydantic 2.10.6, the `missing` error is triggered when required fields are missing from the input value [3].  \nTo send only `missing` errors to Sentry, you can set `report_to_sentry=True` in `ConfigDict`, but this does not change the error type [3].",
        "stop",
        expected="83099164f0bc5e48afd19ae684fea1223602858249eba51a4f00755cfda28db5",
    ),
    "R12": fixture(
        "My model is immutable. In Pydantic V1, how can I replace a value while calling copy()? Is the copy deep by default?",
        ["c32dbd9467a2f670", "6ccc47eb7ce2e408", "55dc06d4612ccca9", "b036e3dcb4fab4fa", "657b5cac39b188b1"],
        [
            ("c32dbd9467a2f670", 0, 535),
            ("657b5cac39b188b1", 0, 170),
            ("6ccc47eb7ce2e408", 0, 594),
            ("b036e3dcb4fab4fa", 411, 589),
            ("55dc06d4612ccca9", 21, 403),
            ("9abcd313b3bd00b7", 0, 260),
        ],
        "The copy() method in Pydantic V1 defaults to shallow copying, not deep copying [2]. To replace a value while calling copy(), you would need to use the update argument [2].",
        "stop",
        expected="e1538e14a7037d7bcf8cbb55d2fb0252bbd30936863c5cc5a62d9b85d9616347",
    ),
    "R14": fixture(
        "A validator raised TypeError after I upgraded from Pydantic V1 to V2. Will it still be wrapped in ValidationError?",
        ["9fb44edd55272b74", "9b594b1c9aa27b6d", "5533fc66be4367c2", "7f2dbdfbae0672dc", "487eda601f7745ac"],
        [
            ("9fb44edd55272b74", 0, 567),
            ("5533fc66be4367c2", 0, 308),
            ("9b594b1c9aa27b6d", 0, 334),
            ("7f2dbdfbae0672dc", 89, 422),
            ("487eda601f7745ac", 0, 440),
            ("6471f0b5408cdc09", 96, 357),
        ],
        "[3] answer: No, after upgrading from Pydantic V1 to V2, a validator raised TypeError will not be wrapped in ValidationError.",
        "stop",
        expected="bf2aa8cd81d5b5160f2149e699fa62d64aabef035cc1fe689f18e10d5412218c",
    ),
}


def replay(monkeypatch, key, modify=None):
    x = deepcopy(SAMPLES[key]["result"])
    if modify:
        modify(x)
        # Rebuild the actual proposal after mutating the evidence. A saved
        # check (including overlap terms) is only valid for the old window.
        p = x["proposal"]
        x["proposal"] = qa.finalize(
            SimpleNamespace(catalog=CAT),
            x["trace"],
            p["model"],
            p["context"],
            p["mode"],
            p["items"],
            set(p["context_ids"]),
            {k: p[k] for k in ("prompt", "raw", "finish", "usage", "ms")},
        )
    engine = SimpleNamespace(catalog=CAT, search=lambda *a, **kw: x["trace"])
    monkeypatch.setattr(answers, "windows", lambda *a: x["items"])
    monkeypatch.setattr(answers, "model_hint", lambda *a: x["proposal"])
    return answers.answer(
        engine, x["trace"]["query"], "q3", "A", True, x["target_version"], qa.CONFIG
    )


@pytest.mark.parametrize("key", ["H08", "H16", "R01", "R04", "R11"])
def test_real_window_provides_verifiable_conclusions(monkeypatch, key):
    x = replay(monkeypatch, key)
    assert x["called"] and x["complete"] and x["action"] == "answer"
    for p in x["parts"]:
        assert p["status"] == "verified" and p["statement"] in x["visible"]
        assert p["statement"] != x["proposal"]["raw"]
        [ref] = p["sources"]
        n = p["window"]
        assert n in x["proposal"]["check"]["numbers"]
        w = x["items"][n - 1]
        assert ref["text"] in w["text"] and ref["id"] == w["id"]
        assert ref["url"] in x["visible"] and qa.authentic(ref, CAT)
        assert ref["version"] == x["trace"]["route"]["target"]


@pytest.mark.parametrize("key", ["R03", "R08", "R10", "R12", "R14"])
def test_wrong_object_bad_citation_or_invention_cannot_promote(monkeypatch, key):
    x = replay(monkeypatch, key)
    assert not x["complete"] and fingerprint(x["parts"]) == SAMPLES[key]["result"]["expected"]


def test_swapped_reference_cannot_use_uncited_window(monkeypatch):
    def swap(x):
        p = x["proposal"]
        p["raw"] = p["raw"].replace("[1]", "[2]")
        p["check"]["numbers"] = [2]

    x = replay(monkeypatch, "H08", swap)
    assert not x["complete"] and all(p["status"] != "verified" for p in x["parts"])


def test_truncated_condition_preserves_only_supported_subtask(monkeypatch):
    def trim(x):
        p = x["proposal"]
        w = x["items"][1]
        end = w["a"] + w["text"].index("In particular")
        clipped = piece(CAT[w["id"]], w["a"], end)
        p["prompt"] = p["prompt"].replace(w["text"].strip(), clipped["text"].strip())
        x["items"][1] = p["items"][1] = clipped

    x = replay(monkeypatch, "H16", trim)
    assert [p["status"] for p in x["parts"]] == ["verified", "reference"]
    assert x["action"] == "partial" and not x["complete"]
    assert [r["complete"] for r in x["requests"]] == [True, False]


def test_absent_runtime_precondition(monkeypatch):
    def trim(x):
        w = x["items"][1]
        p = x["proposal"]
        clipped = piece(CAT[w["id"]], w["a"], w["a"] + w["text"].index("If `"))
        p["prompt"] = p["prompt"].replace(w["text"].strip(), clipped["text"].strip())
        x["items"][1] = p["items"][1] = clipped

    assert not replay(monkeypatch, "H16", trim)["complete"]


def test_unchecked_free_text_never_reaches_user(monkeypatch):
    def fake(x):
        x["proposal"]["raw"] = "This allows every unsafe setting by default [2]."

    x = replay(monkeypatch, "R01", fake)
    assert "unsafe" not in x["visible"]
    assert not x["complete"] or "False" in x["parts"][0]["statement"]


def test_verified_label_alone_cannot_grant_completion(monkeypatch):
    x = replay(monkeypatch, "R01")
    t = plan(x["trace"]["query"], x["trace"]["route"])[0]
    assert not answers.supports(t, dict(x["parts"][0], status="verified", statement="Always true."))


@pytest.mark.parametrize("change", ["version", "subject", "condition", "conflict", "direction"])
def test_relation_binding_rejects_mismatch(change):
    from phase3.evidence import derive

    x = deepcopy(SAMPLES["R01"]["result"])
    route = x["trace"]["route"]
    t = plan(x["trace"]["query"], route)[0]
    w = x["items"][1]
    if change == "version":
        route.update(versions=["2"], target="2")
    if change == "subject":
        t = replace(t, subject="validate_all")
    if change == "condition":
        t = replace(t, clause="如果显式开启 validate_assignment，赋值默认会校验吗")
    if change == "conflict":
        x["items"].append(dict(w, text=w["text"].replace("False", "True")))
    if change == "direction":
        route.update(kind="reverse")
    assert not derive([t], x["items"], [2], route)


def test_relation_uses_actual_subject_and_value():
    from phase3.evidence import derive

    x = deepcopy(SAMPLES["R01"]["result"])
    route = x["trace"]["route"]
    t = plan(x["trace"]["query"], route)[0]
    name = "verify_on_write"
    t = replace(t, subject=name, clause=t.clause.replace("validate_assignment", name))
    w = x["items"][1]
    w["text"] = w["text"].replace("validate_assignment", name).replace("False", "True")
    proof = derive([t], [w], [1], route)[t]
    assert name in proof.statement and "True" in proof.statement and "False" not in proof.statement


def test_unrelated_but_valid_reference_still_fails(monkeypatch):
    def swap(x):
        x["proposal"]["raw"] = "The model_dump method supports many options [1]."

    x = replay(monkeypatch, "H16", swap)
    assert x["proposal"]["check"]["passed"] and x["proposal"]["action"] == "answer"
    assert not x["complete"] and all(p["status"] != "verified" for p in x["parts"])


def test_proof_binds_rendered_value_and_origin(monkeypatch):
    from phase3.evidence import verify

    x = replay(monkeypatch, "R01")
    tasks = plan(x["trace"]["query"], x["trace"]["route"])
    proofs = verify(tasks, x["trace"], x["items"], x["proposal"], CAT)
    p = x["parts"][0]
    assert answers.supports(tasks[0], p, proofs)
    for corrupt in (
        dict(p, statement="always true"),
        dict(p, sources=[x["items"][0]]),
        dict(p, window=1),
    ):
        assert not answers.supports(tasks[0], corrupt, proofs)


def test_replacement_requires_same_predecessor_and_keyword():
    from phase3.evidence import derive

    x = deepcopy(SAMPLES["R04"]["result"])
    route = x["trace"]["route"]
    old, follow = plan(x["trace"]["query"], route)
    w = x["items"][0]
    w["text"] = (
        w["text"].replace("@field_validator", "@validate_one").replace("each_item", "many_items")
    )
    pair = [
        old,
        replace(
            follow, subject="many_items", clause=follow.clause.replace("each_item", "many_items")
        ),
    ]
    proofs = derive(pair, [w], [1], route)
    assert all("@validate_one" in proofs[t].statement for t in pair)
    assert "many_items" in proofs[pair[1]].statement
    assert len(derive([old, follow], [w], [1], route)) == 1
    assert not derive([follow], [w], [1], route)
