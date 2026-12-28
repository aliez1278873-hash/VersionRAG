"""Scope checks for explicit and selected Pydantic releases."""

import pytest

from phase3.routing import route


@pytest.mark.parametrize(
    "other",
    [
        "接口从版本 3 升级到 5",
        "JSON Schema 的版本为 2019-09",
        "API v3 and v4",
        "version 3.1 of the OpenAPI spec",
        "the dependency starclient version 8.7",
        "SDK-v1.9.5",
        "升级 Python 到 3.11",
        "a version string 'version 2'",
        "Field(gt=2.5, alias='v3.0')",
        "a default of 3.2 in /orders/v2/health",
        "别名为「v2.x」",
        "OpenAPI 3.1 with JSON Schema draft 2020-12",
    ],
)
def test_same_external_entity_under_different_library_versions(other):
    for major in ("1", "2"):
        r = route(f"Pydantic V{major}, {other}?")
        assert (r["kind"], r["requested"], r["versions"]) == ("single", [major], [major])
    assert route(other)["kind"] == "clarify"


@pytest.mark.parametrize(
    "question,selection,kind,scope",
    [
        ("What is a model?", "V1", "single", ["1"]),
        ("如何验证 API v1 的输入？", "2.10.6", "single", ["2"]),
        ("JSON Schema 版本 2019-09 怎么指定？", "Pydantic 2.10", "single", ["2"]),
        ("In V1, how do I export JSON?", "1.10.15", "single", ["1"]),
        ("How do I switch from V2 to V1?", "1", "reverse", ["2"]),
        ("V1 切到 V2，原有参数是否有效？", "2.10.6", "forward", ["2"]),
        ("V1 如何限制长度？", "V2", "clarify", []),
        ("Downgrade from V2 to V1", "2", "clarify", []),
        ("Compare V1 to V2", "1", "clarify", []),
        ("V2.8 允许这样写吗？", "2", "unsupported", []),
        ("V2 允许这样写吗？", "2.10.1", "unsupported", []),
        ("Which methods?", "latest", "clarify", []),
        ("字段怎么写？", "1 to V2", "clarify", []),
        ("How do I migrate?", "2", "clarify", []),
        ("Pydantic>=2", "2", "clarify", []),
        ("V2 切回 V1 又升到 V2", "2", "clarify", []),
    ],
)
def test_selected_destination(question, selection, kind, scope):
    r = route(question, target_version=selection)
    assert (r["kind"], r["versions"]) == (kind, scope)
    assert "1.10.15" in r["notice"] and "2.10.6" in r["notice"]


def test_quoted_pin_and_quoted_payload_have_different_owners():
    assert route('Pydantic version "2.10.5"')['kind'] == "unsupported"
    assert route('V1, alias "v2.10.5"')['kind'] == "single"
