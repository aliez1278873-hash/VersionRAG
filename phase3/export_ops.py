"""Local binding of export verbs to their objects, before rule selection."""

from dataclasses import dataclass, replace
import re

DROP = (
    r"排除|丢弃|删除|过滤(?:掉)?|去掉|剔除|跳过|不(?:导出|包含|输出|保留)|忽略|去除|省略|移除|删掉"
    r"|(?<![a-z0-9_])(?:exclud(?:e[ds]?|ing)|omit(?:s|ted|ting)?|skip(?:s|ped|ping)?|drop(?:s|ped|ping)?|filter(?:s|ed|ing)?|remov(?:e[ds]?|ing)|leav\w* out|without)(?![a-z])"
)
KEEP = r"保留|留下|(?<![a-z_])(?:keep|retain|preserve|keeping|retaining|preserving)(?![a-z_])"
# A negative marker by itself never authorizes an exclusion. "not set" and
# "never supplied" describe the object, not a prohibition on the predicate.
NEG = (
    r"(?!(?<=能)不能|(?<=可)不可以)不(?!导出|包含|输出|保留)(?:要|想|希望|应当?|能|该|可(?:以)?|得|需(?:要)?|用|必|再)?"
    r"|(?<![分区类特])别(?!名)|勿|禁止|避免"
    r"|(?<![a-z_])(?:(?:do |does )?not|don't|never)(?![a-z_])"
    r"(?!\s+(?:been\s+)?(?:explicitly\s+)?(?:set|provided|supplied|passed|given)\b)"
    r"|\bwithout(?=\s+(?:exclud|dropp?|filter|remov|omit|skipp?))"
)
# FILTER detects the topic only. Lexical actions use DROP instead.
FILTER = rf"{DROP}|不要|(?:别(?!名)|勿|禁止|避免|不能)\s*(?:把|将)"
SCOPE = re.compile(rf"(?P<negative>{NEG})|(?P<front>把|将)", re.I)
BOUNDARY = re.compile(
    r"(?P<weak>[，,、]|以及|\b(?:and|plus)\b)|[但且]|而是|并且?|同时|然后|还要|\b(?:but|while)\b",
    re.I,
)
# Selection and alias verbs end the previous span. They cannot change polarity.
VERB = re.compile(
    rf"(?P<keep>{KEEP})|(?P<drop>{DROP})"
    r"|(?P<other>只(?:导出|输出|选|返回)|\b(?:select|include|use aliases)\b|(?:按|用)(?:字段)?别名)",
    re.I,
)
FILTERS = {
    "exclude_unset": (
        r"(?<![a-z])unset(?![a-z_])|未(?:显式|明确|手动)?(?:设置|赋值|提供|传入|传递|指定)|没(?:有)?.{0,5}(?:设置|传入)"
        r"|(?:never|not|n't) (?:been )?(?:explicitly )?(?:set|provided|supplied|passed|given)",
        "排除未设置字段",
    ),
    "exclude_defaults": (
        r"exclude_defaults|默认值|\bdefaults\b|default values?|(?:equal|match|at|their|the).{0,12}\bdefaults?\b",
        "排除等于默认值的字段",
    ),
    "none": (r"(?<![a-z0-9])(?:none|null)(?![a-z0-9_])|空值", "排除 None"),
}
LIST = re.compile(
    r"以及|并且|同时|还有|[，,、和与及且并但]|\b(?:and|as well as|but|plus|while)\b", re.I
)
# A bare identifier must occupy the object position, not merely occur somewhere
# in a sentence. A qualified path is not a top-level field.
NAME = re.compile(
    r"(?:(?:名为|指定的?|字段名?(?:为)?|the |fields? |named |called )\s*)*"
    r"[`'“\x22]?(?P<name>[a-z_][a-z0-9_]*)[`'”\x22]?"
    r"(?:\s*(?:这个|这两个|两个|的)?(?:字段|属性|fields?|keys?))?(?:吗|呢)?",
    re.I,
)


@dataclass(frozen=True)
class Operation:
    direction: str
    target: str
    text: str
    fragment: str = ""
    action: str = ""
    negation: str = ""


def value_targets(text):
    text = re.sub(r"non[- ]none|非\s*None", "", text, flags=re.I)
    return [k for k, (p, _) in FILTERS.items() if re.search(p, text, re.I)]


def ordinary_spans(clause):
    """Move the boundary left for an explicit postposed verb (默认值要保留)."""
    verbs = list(VERB.finditer(clause))
    start = 0
    pending = None
    for idx, verb in enumerate(verbs):
        next_start = verbs[idx + 1].start() if idx + 1 < len(verbs) else len(clause)
        before = clause[start : verb.start()]
        tail = clause[verb.end() : next_start].strip()
        last = LIST.split(before)[-1].strip()
        # Do not attach the object of one verb to the next just because
        # the next verb has no complement.
        post = (
            verb.lastgroup != "other"
            and value_targets(last)
            and (not pending or LIST.search(before))
            and (
                re.search(r"(?:要|应当|必须|需要|仍然|不要|怎么|怎样|应该)$", last)
                or re.fullmatch(r"(?:吗|呢|下来)?[，,、和与且并但]*", tail)
            )
        )
        if post:
            if pending:
                yield pending, before[: before.rfind(last)]
            yield verb, last
            pending = None
        else:
            if pending:
                yield pending, before
            pending = verb
        start = verb.end()
    if pending:
        yield pending, clause[start:]


def verb_spans(clause):
    """Reserve a fronted object or a prohibition before resolving ordinary verbs.

    Keep adjacent ordinary pieces together: commas may separate objects of
    one verb. No pending exclusion may cross into a reserved phrase.
    """
    cursor = start = 0
    cuts = list(BOUNDARY.finditer(clause))
    for i, cut in enumerate([*cuts, None]):
        if cut and cut.lastgroup == "weak":
            following = clause[
                cut.end() : cuts[i + 1].start() if i + 1 < len(cuts) else len(clause)
            ]
            # Keep an object list under its unfinished predicate, even
            # when the verb follows the last object (把 A、B 排除).
            left = clause[start : cut.start()]
            pending = SCOPE.search(left) and not VERB.search(left)
            if following.strip() and not SCOPE.search(following):
                if not VERB.search(following):
                    continue
                if pending and not VERB.match(following.lstrip()):
                    continue
        end = cut.start() if cut else len(clause)
        region = clause[start:end]
        marker = SCOPE.search(region)
        if marker:
            # A second operation may follow without an explicit conjunction.
            # Keep the preceding positive object with its verb.
            if VERB.search(region[: marker.start()]):
                start += marker.start()
                region = clause[start:end]
                marker = SCOPE.search(region)
            yield from ordinary_spans(clause[cursor:start])
            yield marker, region.strip()
            cursor = cut.end() if cut else end
        start = cut.end() if cut else end
    yield from ordinary_spans(clause[cursor:])


# Only a whole noun phrase licenses 不要 as "omit X". Searching for a value
# anywhere after 不要 would confuse that with "do not [verb] X".
NOUN = re.compile(
    r"(?:(?:值为\s*)?(?:none|null|空值)|未(?:显式|明确|手动)?(?:设置|赋值|提供|传入|传递|指定)"
    r"|(?:等于|匹配)?默认值(?:\s*-?\d+(?:\.\d+)?)?)(?:的)?(?:字段|项|值)?",
    re.I,
)


def bare_objects(text):
    result = []
    for item in LIST.split(text):
        item = item.strip()
        if not item or re.fullmatch(r"(?:怎么|如何)做", item):
            continue
        if not (NOUN.fullmatch(item) or NAME.fullmatch(item)):
            return []
        ops = list(objects("drop", item))
        if not ops or any(o.direction != "drop" for o in ops):
            return []
        result.extend(ops)
    return result


def scoped_operations(fragment):
    """Only a single unambiguously bound predicate can license a direction."""
    markers = list(SCOPE.finditer(fragment))
    neg = [m for m in markers if m.lastgroup == "negative"]
    neg_spans = {m.span() for m in neg}
    predicates = [v for v in VERB.finditer(fragment) if v.span() not in neg_spans]
    actions = [v[0] for v in predicates]
    negative = " ".join(m[0] for m in neg)
    unknown = Operation("unknown", "scope", fragment, fragment, " ".join(actions), negative)
    if not predicates and len(markers) == 1 and negative == "不要":
        bare = bare_objects(fragment[neg[0].end() :])
        if bare:
            for op in bare:
                yield replace(op, fragment=fragment, action=negative, negation=negative)
            return
    if len(neg) > 1 or len(predicates) != 1 or predicates[0].lastgroup == "other":
        yield unknown
        return
    verb = predicates[0]
    if neg and (neg[0].start() > verb.start() or verb.lastgroup != "drop"):
        yield unknown
        return

    # Prefix (不要排除 X), fronting (不要将 X 排除) and passive
    # (X 不要被排除) have different word order, but the same local target.
    head = fragment[: verb.start()]
    tail = fragment[verb.end() :].strip()
    front = next((m for m in markers if m.lastgroup == "front"), None)
    if front:
        head = head[front.end() :]
    head = SCOPE.sub("", head).strip()
    head = re.sub(r"(?:也|直接|再|给|被|自动|一起|一并)+$", "", head).strip()
    if re.fullmatch(r"(?:掉|了|吗|呢|出去|在外|出来)*", tail):
        tail = ""
    if head and tail and (front or value_targets(head)):
        yield unknown
        return
    body = tail or head
    direction = "keep" if neg else verb.lastgroup
    parsed = list(objects(direction, body))
    if not parsed or any(o.direction == "unknown" for o in parsed):
        yield unknown
        return
    for op in parsed:
        yield replace(op, fragment=fragment, action=verb[0], negation=negative)


def operations(clause):
    for verb, body in verb_spans(clause):
        if verb.lastgroup in ("negative", "front"):
            yield from scoped_operations(body)
            continue
        for op in ordinary_operations(verb, body):
            yield replace(
                op,
                fragment=(
                    verb[0] + body if verb.string.startswith(body, verb.end()) else body + verb[0]
                ).strip(),
                action=verb[0],
            )


def ordinary_operations(verb, body):
    clause = verb.string
    direction = verb.lastgroup
    if direction == "other":
        return
    body = body.strip()
    # The parameter spelling contains its own target.
    if verb[0].lower() == "exclude" and body.startswith("_"):
        body = "exclude" + body
        if re.match(r"exclude_(?:none|defaults|unset)\s*=\s*false", body, re.I):
            direction = "keep"
    if direction == "keep" and re.match(
        r"(?:the |字段|field )?(?:alias(?:es)?|别名)(?![a-z_])", body, re.I
    ):
        return
    if (
        direction == "keep"
        and re.search(r"只\s*$|only\s+$", clause[: verb.start()], re.I)
        and not value_targets(body)
    ):
        return

    yield from objects(direction, body)


def objects(direction, body):
    if re.match(r"(?:=\s*)?\{", body):
        body = body.lstrip("= ").strip("{} ")
    for obj in LIST.split(body):
        obj = re.split(
            r"\s+(?:with|in|via|using|when|from|by alias|on|during)\s+|时该|该用|怎么做|如何设置|按别名",
            obj,
            1,
            flags=re.I,
        )[0].strip()
        if not obj or re.match(
            r"^(?:分别|应该|该|需要)?(?:传|用|设置|指定)哪|怎么|如何|能否|可以|保证|with |when |(?:a |the )?guarantee",
            obj,
            re.I,
        ):
            continue
        values = value_targets(obj)
        named = NAME.fullmatch(obj)
        if named and (
            not values
            or obj[0] in "`'“\x22"
            or re.match(r"字段名?\s*[a-z]|(?:the )?field ", obj, re.I)
        ):
            name = named["name"]
            if name.lower() not in {
                "fields",
                "field",
                "values",
                "out",
                "only",
                "also",
                "then",
                "model_dump",
                "by_alias",
                "them",
            }:
                yield Operation(direction, "field", name)
        elif values:
            for target in values:
                yield Operation(direction, target, obj)
        elif re.search(r"字段|field|[`'“\x22]|[a-z_]\w*\.|保留|默认", obj, re.I):
            yield Operation("unknown", "field", obj)


def scoped_field_names(clause):
    """A named field inside a gap isn't an API modifying adjacent settings."""
    for op in operations(clause):
        if op.direction == "keep" and op.target == "field":
            yield op.text
        elif op.target == "scope":
            # Only an explicit field noun licenses this exemption. Unrelated
            # snake_case options still go through the existing API scope check.
            for match in re.finditer(
                r"(?<![a-z0-9_.])([a-z_][a-z0-9_]*)\s*字段|字段\s*([a-z_][a-z0-9_]*)(?![a-z0-9_.])",
                op.fragment,
                re.I,
            ):
                yield match[1] or match[2]


def describe(op):
    if op.target == "field":
        return f"字段 {op.text}"
    label = FILTERS[op.target][1][2:]
    if op.target == "exclude_defaults":
        literal = re.search(
            r"(?:默认值|default(?: value)?)\s*(?:为|是|of|=)?\s*(-?\d+(?:\.\d+)?)", op.text, re.I
        )
        if literal:
            label = f"等于默认值 {literal[1]} 的字段"
    return label
