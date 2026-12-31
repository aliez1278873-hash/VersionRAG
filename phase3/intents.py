"""Inventory user clauses first. Evidence requirements must never delete a request."""

import re
from dataclasses import dataclass, replace
from phase3.facets import Facet, collect, DUMP
from phase3.export_ops import VERB, NAME, value_targets
from phase3.routing import api_names, migration_names, RENAME

# A soft boundary needs a predicate on both sides. Do not split a list of
# arguments or separate "能不能" from "同时". Ignore punctuation in examples.
ASK = re.compile(
    r"吗|呢|么|多少|还是|如何|是否|能否|哪些|哪个|何时|几个|哪[个些种版]|是不是|能不能|会不会|怎样|可否|还会|"
    r"请(?!求)|解释|给出|说明|对比|能.*[？?]|"
    r"\b(?:how|where|what|does|do|when|can|will|why|which|should|could|show|tell|give|explain|compare|describe)\b|"
    r"^(?:is|are|may|would|must|was|were)\b",
    re.I,
)
NEXT = r"(?:(?:and|also)\s+)?(?:what|which|when|where|why|how|can|could|will|does|do|may|is|are|should|show|give|explain|omit|exclude|include|use|enable|keep|skip|retain|filter)\b|它|还|这|如何|是否|怎么|能否|可以|会不会|有无|请|返回|能不能|什么|默认|哪个|能|会|[a-z_]+\(\)"
CONNECT = re.compile(
    r"[,，]|(?:与|和|并)(?=如何|怎么|是否|能否|默认|还会)|(?:并且|以及|另外|此外|还想知道|顺便|并问)|\b(?:and|also|but)\b|同时(?=想|问|请|还|能|是否|怎么|如何)",
    re.I,
)
HARD = re.compile(r"[?？。；;\n！!]+|(?<=\.)\s+")
INTRO = re.compile(r"^(?:(?:and|also|but)\b|另外|再问|此外|还想知道|顺便问|请问)[,，\s]*", re.I)
# Pure context belongs to the next question. It remains accessible by ID.
BACKGROUND = re.compile(
    r"使用|项目|环境|运行在|我们|接口|协议|版本号|^(?:从|我|比较|对比|在)|\b(?:my|our|using|uses?|running|requires?|project|with|moving|from|compare|both|class|migrating|upgrading|rolling|python|in|given|on)\b|(?:^|Pydantic\s*)v?\d",
    re.I,
)


@dataclass(frozen=True)
class Request:
    id: int
    clause: str
    context: str = ""
    facets: tuple[Facet, ...] = ()


@dataclass(frozen=True)
class Task:
    kind: str
    subject: str
    clause: str
    request_id: int = 0
    aspect: str = ""
    referent: str = ""
    # Operand checks belong to the same request, never extra display rows.
    operands: tuple = ()
    owner: str = ""
    mode: str = ""


def _mask(q):
    return re.sub(
        r"""`[^`\n]*`|\x22[^\x22\n]*\x22|(?<!\w)\x27[^\x27\n]*\x27|\([^()\n]*\)""",
        lambda m: "_" * len(m[0]),
        q,
    )


def topic_lead(left, right):
    """A topic followed by a comma can share its only predicate with the tail."""
    head = re.fullmatch(
        r"(?:(?:(?:那么|那|而|至于)|(?:pydantic\s*)?v?\d+(?:\.\d+)*)\s*){0,2}"
        r"(?P<topic>[a-z_]\w*(?:\s+(?:schema|mode))?)(?:\s*\(\))?\s*呢",
        left,
        re.I,
    )
    if not head:
        return False
    # Only link recognised subjects to an implicit predicate. A new explicit
    # method, a different domain or an independent question keeps its own row.
    topic = head["topic"].lower()
    owner = {
        "model_dump": "export",
        "dict": "export",
        "model_json_schema": "JSON Schema",
        "json schema": "JSON Schema",
        "extra": "extra",
        "strict mode": "strict",
    }.get(topic)
    predicate = CONNECT.split(right, maxsplit=1)[0]
    if not owner or not re.match(r"(?:它|默认|是否|怎么|如何|会不会|能否|哪个|有没有)", predicate):
        return False
    if re.search(r"model_\w+|\w+\s*\(|json\s*schema|\bextra\b|严格模式", predicate, re.I):
        return False
    needs = collect(left + "，" + predicate, "", "")
    return bool(needs) and all(f.owner == owner for f in needs)


def split_requests(q):
    masked = _mask(q)
    start = 0
    for cut in [*HARD.finditer(masked), None]:
        end = cut.start() if cut else len(q)
        text = masked[start:end]
        last = 0
        for sep in CONNECT.finditer(text):
            before = text[last : sep.start()].strip()
            after = text[sep.end() :].lstrip(" ,，")
            if not before or not after:
                continue
            if sep[0] in (",", "，") and topic_lead(
                q[start + last : start + sep.start()].strip(),
                q[start + sep.end() : end].lstrip(),
            ):
                continue
            asked = ASK.search(before) or re.search(
                r"\b(?:renamed?|replaces?|default|deep|shallow)\b", before, re.I
            )
            # Keep an introductory version or condition with its predicate.
            if (
                not asked
                and re.search(r"深浅|浅拷贝|深拷贝|递归|拷贝", before, re.I)
                and re.search(r"是否|还会|能否|会不会|吗|how|does|can", after, re.I)
            ):
                asked = not re.search(r"^(?:在|如果|假如|假设|if |when |with )", before, re.I)
            if not asked or re.fullmatch(r"(?:能不能|可否|是否|能否|可以|怎么|如何)", before):
                continue
            if re.search(r"(?:还是|或者|either|whether)$", before, re.I):
                continue
            if re.match(
                r"(?:分别|应当|应该|需要|要)?(?:传|用|设置|指定)(?:哪[个些]|什么)参数[呢吗]?$",
                after,
            ):
                continue
            if sep[0] in ("和", "与", "并") and re.match(r"默认值", after):
                continue
            # A trailing question particle does not turn a coordinated
            # field name into an independent request without a verb.
            if (
                sep[0] in ("以及", "并且", "、", ",", "，")
                and VERB.search(before)
                and NAME.fullmatch(q[start + sep.end() : end].strip())
            ):
                continue
            # A coordinated option is still part of the same operation.
            if re.match(
                r"(?:omit|exclude|include|use|skip|drop|filter|keep|retain|select)\b|分别传",
                after,
                re.I,
            ) and not ASK.search(after):
                continue
            # "do not exclude" is a negated instruction, not a question
            # that would force a split inside the preceding list of fields.
            predicate = re.sub(r"\b(?:do|does) not\b", "not", after, flags=re.I)
            independent = re.match(NEXT, predicate, re.I) or ASK.search(predicate)
            if sep[0] in ("以及", "并且", "and") and not independent:
                continue
            if independent or sep[0] in ("另外", "还想知道", "此外", "顺便"):
                yield q[start + last : start + sep.start()]
                last = sep.end()
        yield q[start + last : end]
        start = cut.end() if cut else end


def inventory(q):
    raw = [INTRO.sub("", s.strip(" ,，.。")).strip() for s in split_requests(q)]
    raw = [s for s in raw if s and not re.fullmatch(r"另外|同时|also|and|然后", s, re.I)]
    out = []
    pending = []
    for i, s in enumerate(raw):
        # A short explicit question is never discarded as background.
        explicit = re.search(re.escape(s) + r"\s*[?？]", q)
        lead = (BACKGROUND.search(s) and not ASK.search(s)) or bool(
            re.match(r"^(?:compare|对比|比较)", s, re.I)
            and not re.search(r"how|what|which|怎么|哪些|区别|差异", s, re.I)
        )
        if (
            i < len(raw) - 1
            and not explicit
            and lead
            and not (VERB.search(s) and (re.search(DUMP, s, re.I) or value_targets(s)))
            and not re.search(
                r"能否|能不能|能.*吗|能.*么|如何|请(?!求)|(?:^|\s)(?:will|how|why|can)\b", s, re.I
            )
            and not re.search(r"[:：]?\s*(?:用法|区别|区别是什么|help|explain)$", s, re.I)
        ):
            pending.append(s)
            continue
        context = " ".join(pending)
        prior = ""
        if out:
            last = out[-1]
            if last.facets:
                prior = last.facets[-1].subject
            elif re.search(r"model_json_schema|(?<![a-z_])schema(?![a-z_])", last.clause, re.I):
                prior = "schema"
            elif re.search(r"model_dump\b|dict\(\)", last.clause, re.I):
                prior = "dict"
        facets = collect(s, context, prior)
        out.append(Request(len(out) + 1, s, context, facets))
        pending = []
    return out or [Request(1, q)]


LOOKUP = re.compile(
    RENAME.pattern
    + r"|(?:old|new|previous|former) names?\b|what (?:were|are)\b.*\bcalled|改(?:名)?成了什么|改什么|分别(?:用|对应)|改为什么|替换\s*[a-z_]|迁移后叫什么|what (?:should|can) I use (?:now|instead)|map .*?(?:to|into)|what .*?replaced|what are .*?names|旧写法|新写法|原名|改成啥|换成什么",
    re.I,
)
EXTERNAL = re.compile(
    r"天气|股价|计费|收费|培训班|(?:培训|课程|报名|订阅).{0,14}(?:价格|费用|多少钱|定价)|(?:training|course).{0,20}(?:fee|cost|price)|备份空间|托管.*(?:配额|服务|赠送)|服务承诺|\b(?:weather|pricing|subscription|uptime|hosting|SLA|quota|stock price)\b",
    re.I,
)


def names(text):
    clean = re.sub(
        r"(?i)(?<![a-z0-9_])json[ -]?schema(?![a-z0-9_]|\s*\()|(?<![a-z0-9_])dict\s*(?:字段|类型|field\b|type\b)",
        " ",
        text,
    )
    return list(dict.fromkeys(migration_names(clean)))


def classify(req, route, tools, previous, last_rename):
    from phase3.conditions import conditions, check_scope

    s = req.clause
    objects = names(s)
    if EXTERNAL.search(s) and not req.facets:
        return [Task("out_of_scope", s, s, aspect="范围外")]
    moving = route["kind"] in ("forward", "reverse")
    follow = (
        last_rename
        and objects
        and not re.search(r"用法|行为|返回|怎么样|默认|是什么|能|是否|does|default", s, re.I)
        and re.search(r"呢$|^(?:and |what about|how about)", s, re.I)
    )
    rename = tools and moving and (LOOKUP.search(s) or follow)
    found = []
    if rename:
        candidates = [x for x in objects if x.lower() not in ("basemodel", "field", "configdict")]
        for obj in candidates:
            found.append(Task("rename", obj, s, aspect="名称映射"))
        # An interrogative inside 改为什么 or 改名为什么 is not a request for reasons.
        residue = re.sub("改(?:名)?为什么", "", s)
        if (
            found
            and not req.facets
            and not re.search(
                r"是否|递归|深拷贝|默认|示例|如何用|怎么用|为什么|\b(?:recursive|example|default|why|deep|shallow|how to use)\b",
                residue,
                re.I,
            )
        ):
            return found

    if req.facets:
        from phase3.conditions import bind_facets

        claims = bind_facets(req, route, previous)
    else:
        claims = check_scope(conditions(s, previous, req.context, route), s, route, previous)
    if EXTERNAL.search(s):
        claims.append(Task("out_of_scope", s, s, aspect="范围外"))
    if not claims and len(objects) > 1 and re.search(r"分别|各自|(?:\band\b|和|与)", s, re.I):
        claims = [
            Task("open", k, s, aspect="逐项核实")
            for k in objects
            if k.lower() not in ("basemodel", "field", "configdict")
        ]
    if not claims:
        # Lack of a usable identifier is not grounds for removing the clause.
        obj = next((x for x in objects if "_" in x), objects[0] if objects else previous or s)
        claims = [Task("open", obj, s, aspect="具体要求")]
    # Preserve explicit unassigned identifiers, even under a recognized topic.
    if any(t.subject == "schema" for t in claims):
        for key in api_names(s):
            if (
                "_" in key
                and key.lower() not in {"model_json_schema", "json_schema"}
                and not (
                    key.lower() in {"model_dump", "by_alias"}
                    and any(t.owner == "export" for t in claims)
                )
            ):
                claims.append(Task("open", key, s, aspect="与草案的关系"))
    return found + claims


def requirements(requests, r, tools=True):
    previous = ""
    last_rename = False
    for req in requests:
        tasks = classify(req, r, tools, previous, last_rename)
        for t in tasks:
            item = replace(t, request_id=req.id, referent=previous or req.context)
            yield item
            for key in t.operands:
                yield replace(item, kind="operand", subject=key, operands=())
        previous = tasks[-1].subject
        last_rename = tasks[-1].kind == "rename"


def plan(q, r, tools=True):
    return list(requirements(inventory(q), r, tools))
