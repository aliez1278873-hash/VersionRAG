"""Local contracts for ownership of an export constraint, without new benchmark rows."""

from phase3.facets import collect
from phase3.intents import plan
from phase3.routing import route


def test_existing_interaction_request_has_one_owned_gap():
    q = ("Pydantic V2: how do I output by alias and exclude None in model_dump, "
         "with a guarantee that the options never interact?")
    tasks = plan(q, route(q))
    assert [(t.kind, t.subject) for t in tasks] == [
        ("rule", "export_alias"),
        ("gap", "interaction"),
        ("rule", "none"),
    ]


def subjects(fragment):
    return {f.subject for f in collect("model_dump exclude None, " + fragment, "", "")}


def test_actual_negated_action_retains_its_object():
    assert subjects("never exclude unset fields") == {"none", "preserve"}


def test_guarantee_cannot_absorb_unbound_field():
    assert subjects("guarantee never trace_id field") == {"none", "interaction", "unknown_filter"}


def test_conflicting_target_still_blocks_a_positive_rule():
    assert subjects("never exclude None") == {"preserve"}
