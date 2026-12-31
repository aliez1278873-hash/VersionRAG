"""Extract typed relations from *already authenticated* documentation windows.

The model can nominate windows, never supply statement text. A match must
bind both the question and the documentation to the same relation. This
deliberately recognises a small subset of Markdown and request grammar.
"""

from dataclasses import dataclass, asdict
import re
from phase3.windows import render


@dataclass(frozen=True)
class Proof:
    relation: str
    statement: str
    window: int
    source: dict

    def part(self, task):
        return dict(
            **asdict(task),
            status="verified",
            statement=self.statement,
            sources=[self.source.copy()],
            via="window",
            scope=self.source["version"],
            relation=self.relation,
            window=self.window,
        )


def span(w, start, stop):
    """Take complete lines within the supplied window, keeping the original offsets."""
    text = w["text"]
    i = text.rfind("\n", 0, start) + 1
    j = text.find("\n", stop - 1)
    j = len(text) if j < 0 else j + 1
    a = w["start"] + text[:i].count("\n")
    b = a + len(text[i:j].splitlines()) - 1
    return dict(
        w,
        a=w["a"] + i,
        b=w["a"] + j,
        text=text[i:j],
        start=a,
        end=b,
        url=w["url"].split("#")[0] + f"#L{a}-L{b}",
    )


# Each extractor returns the relation, the governing identifier, its
# discriminator, a conclusion using captured values, and a source range.
def relations(w):
    s = w["text"]
    for m in re.finditer(
        r"(?m)^\*\*`(\w+)`\*\*\n: whether to ([^\n(]+) \(default: `(True|False)`\)\s*$", s
    ):
        key, behavior, value = m.groups()
        yield "default", key, behavior.replace("*", ""), value, m.span()

    for m in re.finditer(r"(?m)^By default, `(\w+)` is encoded as ([^.\n]+)\.", s):
        obj, value = m.groups()
        more = re.match(
            r" The `(\w+)` is provided\s+as an optional alternative which implements \[([^\]]+)\]\([^)]+\) ([^.\n]+)\.",
            s[m.end() :],
        )
        end = m.end() + more.end() if more else m.end()
        yield "encoding", obj, "json", value, (m.start(), end)
        if more:
            encoder, standard, behavior = more.groups()
            yield "alternative", obj, standard, encoder, (m.start(), end)

    # Bind a method, its keyword, the condition and its effect within one block.
    for m in re.finditer(
        r"(?m)^`(\w+)` can be passed as a keyword argument to the ([^.\n]+)\.([^\n]*)\n\n"
        r"If `\1` is set to `(True|False)`, the model will be serialized using ([\w -]+) behavior,\n"
        r"which means that [^.\n]+\.",
        s,
    ):
        key, methods, _, value, behavior = m.groups()
        intro = re.search(
            r"(?m)^The `" + re.escape(key) + r"` runtime setting [^\n]+\.\n\Z", s[: m.start()]
        )
        if not intro:
            continue
        effect = re.match(
            r"\nIn particular, this means that when model subclasses are serialized, "
            r"fields present in the subclass but not in\s+the original schema will be (included|excluded)\.",
            s[m.end() :],
        )
        for method in re.findall(r"`(\w+)(?:\(\))?`", methods.split(" methods of")[0]):
            setting = f"{method}({key}={value})"
            yield "switch", method, behavior, setting, (intro.start(), m.end())
            if effect:
                yield "effect", method, behavior, (setting, effect[1]), (
                    m.start(),
                    m.end() + effect.end(),
                )

    for m in re.finditer(
        r"(?m)^\* `(@\w+)` has been deprecated, and should be replaced with\s+\[`(@\w+)`\]\([^)]+\)(?:, [^.\n]+\s+[^.\n]+)?\.",
        s,
    ):
        old, new = m.groups()
        yield "replacement", old, "", new, m.span()
        detail = re.match(
            r"\n +\* The new `"
            + re.escape(new)
            + r"` decorator does not have the `(\w+)` keyword argument;"
            r"[^.\n]*\s+[^.\n]+\.\s+See\n[^\n]+",
            s[m.end() :],
        )
        if detail:
            yield "absent_keyword", old, detail[1], new, (m.start(), m.end() + detail.end())

    for m in re.finditer(
        r"(?m)^To ([^,\n]+), annotate the (\w+) with `(\w+)\((\w+)='(\w+)'\)`\.", s
    ):
        purpose, obj, api, name, value = m.groups()
        yield "setting", name, (obj, api, purpose), value, m.span()


NOISE = set(
    "a an the it its is are does do will can how what which i to of in by for there my and that on as pydantic".split()
)
UNSUPPORTED = re.compile(
    r"\b(?:unless|except|if|not|never|without|false|true|custom|always|only if)\b|[=;；]|"
    r"如果|若|显式|启用|关闭|不想|禁用|除外|自定义|而非|非默认|特殊|配置了",
    re.I,
)


def words(s):
    return set(re.findall(r"@?[a-z][a-z0-9_]*", s.lower()))


def unqualified(q, allowed):
    """Reject residual Chinese constraints rather than silently dropping them."""
    return not re.search("[一-龥]", re.sub(allowed, "", q))


def default_value(t, key, behavior, value, ask):
    q = t.clause
    if key != t.subject or key not in q or not re.search("默认|default", q, re.I):
        return
    if ask - {
        key.lower(),
        "default",
        "value",
        "validate",
        "assignment",
        "attributes",
        "after",
        "creation",
        "model",
        "revalidate",
    }:
        return
    if not unqualified(
        q, "模型|创建后|再|给|属性|赋值|默认值?|会|重新|校验|验证|吗|是否|在|的|中|是|什么|多少"
    ):
        return
    if re.search("赋值|assignment|revalidate", q, re.I):
        if behavior == "perform validation on assignment to attributes":
            polarity = "会" if value == "True" else "不会"
            return f"{key} 默认是 {value}。模型创建后，给属性赋值默认{polarity}触发校验。"
    elif ask <= {key.lower(), "default", "value"} and unqualified(q, "默认值?|的|中|是|什么|多少"):
        return f"{key} 的默认值是 {value}。"


def setting(t, key, qualifier, value, ask):
    obj, api, purpose = qualifier
    q = t.clause
    if key != t.subject or key not in q or api not in q or obj.lower() not in ask:
        return
    order = value.replace("_", "-")
    directions = {"从左到右": "left-to-right", "从右到左": "right-to-left"}
    requested = {d for phrase, d in directions.items() if phrase in q or d in q.lower()}
    if requested != {order} or order not in purpose or not re.search("设置|应设|set|use", q, re.I):
        return
    if not unqualified(
        q, "中|想|让|按|从左到右|从右到左|的|顺序|尝试|校验|验证|应|设置|设为|什么|怎么|如何"
    ):
        return
    # Type arguments do not affect the requested validation order.
    types = re.search(r"\b" + re.escape(obj) + r"\[([\w, ]+)\]", q, re.I)
    names = words(types[1]) if types else set()
    if ask - names <= {
        key.lower(),
        obj.lower(),
        api.lower(),
        "left",
        "right",
        "set",
        "use",
        "mode",
        "validation",
    }:
        return f"要让 {obj} 按{next(p for p,d in directions.items() if d==order)}的顺序尝试校验，使用 {api}({key}='{value}')。"


def statement(t, parent, route, w, fact):
    """Match the relation's subject and predicate, or continue its verified parent."""
    relation, key, qualifier, value, _ = fact
    q = t.clause
    k = key.lower()
    ask = words(re.sub(r"(?i)\bv\d+(?:\.\d+){0,2}\b", "", q)) - NOISE
    if UNSUPPORTED.search(q):
        return
    if relation in ("replacement", "absent_keyword"):
        if (route["kind"], route.get("source"), route["target"]) != ("forward", "1", "2"):
            return
    elif route["kind"] != "single":
        return

    if relation == "default":
        return default_value(t, key, qualifier, value, ask)
    if relation == "setting":
        return setting(t, key, qualifier, value, ask)
    if re.search("[一-龥]", q):
        return
    if relation == "encoding" and "json" in w["heading"].lower():
        verbs = {"encode", "encoded", "encoding", "serialize", "serialized"}
        if (
            {k, "json", "default"} <= ask
            and ask & verbs
            and ask <= verbs | {k, "default", "json", "model"}
        ):
            if t.subject in (q, key):
                return f"By default, JSON encodes {key} as {value}."
    if relation == "alternative" and parent == ("encoding", key):
        if (
            qualifier.lower() in q.lower()
            and "alternative" in ask
            and ask <= words(qualifier) | {"built", "alternative", "encoder", "encoding"}
        ):
            return f"For {key}, {value} is an optional {qualifier} encoder."
    if relation == "switch" and t.subject == key and k in ask:
        topic = words(qualifier.replace("typed", "typing"))
        options = {"flag", "option", "setting"}
        if (
            "runtime" in ask
            and ask & options
            and ask & {"enable", "enables"}
            and topic - {"serialization"} <= ask
        ):
            if ask <= topic | options | {k, "runtime", "enable", "enables"} and value.endswith(
                "=True)"
            ):
                return f"Use {value} to enable {qualifier}."
    if relation == "effect" and parent == ("switch", key) and t.subject == key:
        flag, effect = value
        actions = {"expose", "include", "show"}
        if (
            {"fields", "subclass", "only"} <= ask
            and ask & actions
            and ask <= actions | {"fields", "declared", "subclass", "only", "defined"}
        ):
            return f"With {flag}, fields present only on the subclass are {effect}."
    if relation == "replacement" and key in q and t.subject in (q, key):
        if "replaces" in ask and ask <= {k, "moving", "from", "replaces", "migrating", "upgrading"}:
            return f"{key} is deprecated. Replace it with {value} in V{route['target']}."
    if relation == "absent_keyword" and parent == ("replacement", key):
        if (
            qualifier == t.subject
            and qualifier in q
            and "accept" in ask
            and ask <= {qualifier, "still", "accept", "list", "keyword", "argument"}
        ):
            return (
                f"No. The new {value} decorator does not accept the {qualifier} keyword argument."
            )


def derive(tasks, items, numbers, route):
    """A conflict in any window vetoes the relation, including uncited windows."""
    target = route.get("target")
    if route.get("kind") not in ("single", "forward") or route["versions"] != [target]:
        return {}
    candidates = []
    values = {}
    for i, w in enumerate(items, 1):
        if w["version"] != target or w["tag"] != "v" + route["snapshots"][target]:
            return {}
        for fact in relations(w):
            candidates.append((i, w, fact))
            values.setdefault(fact[:2], set()).add(fact[2:4])
    proofs = {}
    bindings = {}
    for t in tasks:
        if t.kind != "open" or t.owner or t.operands or t.aspect != "具体要求":
            continue
        if (
            t.request_id == 1
            and t.referent
            and not re.fullmatch(
                r"(?i)(?:(?:i am|we are|using|on|in|项目|还|在|用|使用)\s*)*Pydantic\s*v?[\d.]+",
                t.referent,
            )
        ):
            continue
        parents = [u for u in tasks if u.request_id == t.request_id - 1]
        matches = []
        for i, w, f in candidates:
            if i not in numbers or len(values[f[:2]]) != 1:
                continue
            parent = None
            if len(parents) == 1 and parents[0] in proofs:
                u = parents[0]
                if proofs[u].window == i and t.referent in (u.subject, u.clause):
                    parent = bindings[u]
            text = statement(t, parent, route, w, f)
            if text:
                matches.append((Proof(f[0], text, i, span(w, *f[-1])), f[:2]))
        if len({p.statement for p, _ in matches}) == 1:
            proofs[t], bindings[t] = matches[0]
    return proofs


def verify(tasks, trace, items, proposal, catalog):
    """Recheck the actual nomination and membership. Ignore all model prose."""
    from phase3.qa import check

    if not proposal or proposal.get("action") != "answer" or not proposal.get("called"):
        return {}
    if (
        proposal.get("mode") != "A"
        or proposal.get("finish") != "stop"
        or proposal.get("context") != "window"
    ):
        return {}
    if proposal["items"] != items or render(items) not in proposal["prompt"]:
        return {}
    allowed = {w["id"] for w in items}
    if set(proposal["context_ids"]) != allowed:
        return {}
    review = check(trace["query"], proposal["raw"], items, catalog, trace, allowed, "A")
    if not review["passed"] or review != proposal["check"]:
        return {}
    return derive(tasks, items, review["numbers"], trace["route"])
