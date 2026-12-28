"""Interpret only explicit versions. Migration pages are V2 documents, even on downgrades."""

import re

SNAP = {"1": "1.10.15", "2": "2.10.6"}
NOTICE = "已收录 Pydantic 1.10.15 和 2.10.6。"
# Only explicit Pydantic markers and contextual release pairs are versions.
# A bare decimal in a constraint, default or comparison is a value.
NUMBER = r"(\d+(?:\.\d+){0,2})(?![a-zA-Z0-9_]|\.\d)"
LABEL = r"(?:版本号?|(?<![a-z_])(?:versions?|releases?)\b)"
LINK = r"\s*(?:(?:是|为|is\b)\s*)?(?:[:：=]\s*)?"
VERSION = re.compile(
    rf"(?:(?<![a-z0-9_])pydantic\s*(?:的?\s*{LABEL}|==)?{LINK}v?\s*"
    rf"|(?<![a-z0-9_])v\s*|{LABEL}{LINK}v?\s*)" + NUMBER,
    re.I,
)
BARE = re.compile(r"(?<![a-zA-Z0-9_.=])" + NUMBER)
DEPENDENCY = r"(?:python|cpython|pip|numpy|fastapi|pandas|sqlalchemy|django|uvicorn|starlette|torch|httpx|requests|flask|pydantic[-_]core|node(?:\.js)?)"
DEPENDENCY_VERSION = rf"\s*(?:的?\s*{LABEL})?{LINK}[=~<>!]*\s*v?\d+(?:\.(?:\d+|[x*]))*"
DEPENDENCY_CHANGE = r"(?:升级|降级|更新|切换|更换|切回|改|换|回滚|upgrad\w*|updat\w*|bump\w*|downgrad\w*|switch\w*)\s*(?:到|至|为|成|to)?"
DEPENDENCY_RANGE = re.compile(
    rf"(?<![a-z_])(?:{DEPENDENCY_CHANGE}\s*)?"
    + DEPENDENCY
    + rf"\s*(?:{DEPENDENCY_CHANGE}\s*)?(?:(?:from|从|to)\s*)?"
    + DEPENDENCY_VERSION
    + rf"(?:\s*(?:{DEPENDENCY_CHANGE}|到|至|→|->|\bto\b)"
    + DEPENDENCY_VERSION
    + r")?",
    re.I,
)
OTHER = re.compile(r"(?:[a-z][\w.-]*[=~<>!]+)\s*$")
MOVE = r"迁移|迁回|迁往|迁到|切换(?=\s*(?:到|至|回)\s*v\d)|退回|降回|回退|回滚|升级|降级|migrat|upgrad|downgrad|back to|revert|roll(?:ing)?\s*back|switch(?:ing|ed)?\s+(?:from|to)\s+v\d"
EDGE = r"(?:\bto\b|→|->|到|至|迁移?回|迁往|退回|降回|(?:升|降|迁)到|回退到?|回滚到?|切(?:换)?回|换回|(?:切)?换成|切换到|迁移到|降级到|升级到)"
JOIN = r"(?:vs\.?|versus|与|跟|和|及|对比|相比|以及|、|and\b|compared (?:with|to)|&|/)"
QUOTED_NUMBER = r"""["'“‘「\x60]\s*v?\d+(?:\.(?:\d+|[x*]))*\s*["'”’」\x60]"""


def mask_values(text):
    """Ignore code literals before interpreting even wildcard version requests."""
    # Mask version-like path components without swallowing a release pair such as V1/V2.
    text = re.sub(r"(?i)(?<![0-9])[/\\]+v\d+(?:\.(?:\d+|[x*]))*(?=$|[^a-z0-9_])", " ", text)
    text = re.sub(
        r"(?:默认(?:值)?|字符串|(?:string\s+)?default(?:s|ed)?(?:\s+value)?|literal|example)"
        r"\s*(?:设为|设置为|改为|换成|填|为|是|写成|用|is|of|to|as|[:：=])?\s*" + QUOTED_NUMBER,
        " ",
        text,
        flags=re.I,
    )
    text = re.sub(
        QUOTED_NUMBER
        + r"(?=\s*(?:作为|当作|用作|这个字符串|字符串|(?:valid\s+)?as (?:a |the )?default|a (?:valid )?default|string))",
        " ",
        text,
        flags=re.I,
    )
    # Do not let an assignment to a business field introduce a library version.
    text = re.sub(r"(?<!pydantic )\bversion\s*=(?!=)\s*[-+]?\d+(?:\.\d+)*", " ", text, flags=re.I)
    text = re.sub(
        r"""(?<![a-z_])(?!pydantic\b)[a-z_][a-z_0-9]*\s*=\s*(?:"[^"\n]*"|'[^'\n]*')|literal\s*\[[^]]*\]""",
        " ",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"(?:默认值|阈值|取值|上限|下限|数值|价格|default|threshold|price)\s*(?:从|from)\s*"
        r"[-+]?\d+(?:\.\d+)?\s*(?:迁移到|迁到|升级到|降级到|→|->)\s*[-+]?\d+(?:\.\d+)?(?![\d.])",
        " ",
        text,
        flags=re.I,
    )
    # A dependency's upgrade verb and its destination are both out of scope.
    return DEPENDENCY_RANGE.sub(" ", text)


def releases(text):
    text = text.lower()
    text = re.sub(
        r"""(?<!pydantic )\bversion\s+\d+(?:\.\d+)*(?=\s*(?:为默认值|as (?:a |the )?default))""",
        " ",
        text,
    )
    found = {}
    comparison = re.search(r"compar|versus|差异|比较|对比|两版|区别", text)
    for m in VERSION.finditer(text):
        if not m[0].startswith("pydantic") and OTHER.search(text[: m.start()]):
            continue
        found[m.span()] = m[1]
    # Unlabelled releases require a direction anchor or a release-like patch
    # at the start. Never promote a numeric literal following an operator.
    for m in BARE.finditer(text):
        if any(start <= m.start() < end for start, end in found):
            continue
        before = text[: m.start()]
        after = text[m.end() :]
        num = m[1]
        if (
            OTHER.search(before)
            or re.search(r"[=<>+\-*]\s*$", before)
            and not before.rstrip().endswith("->")
        ):
            continue
        # Packed major.minor.patch forms are release-like. Two-part and
        # integer forms need a local release anchor, not a migration word
        # somewhere else in the question.
        patch = num.count(".") == 2
        anchor = re.search(r"(?:\bfrom\b|从|" + EDGE + r")\s*$", before)
        local = re.search(
            r"(?:升级|降级|迁移|迁回|迁往|切换|回退|回滚|downgrad\w*|upgrad\w*|migrat\w*|version)\s*(?:to|from|到|回|至|从)?\s*$",
            before,
        )
        # Only a previously bound release can license a bare peer. 'and'
        # elsewhere (such as between two decimal limits) has no such effect.
        paired = joined = False
        for (_, end), previous in found.items():
            if end > m.start():
                continue
            link = text[end : m.start()].strip()
            if re.fullmatch(EDGE, link):
                paired = True
            if not re.fullmatch(JOIN, link) and not (link in (",", "，", "with") and comparison):
                continue
            literal = re.match(r"\s*(?:as (?:a |the )?default|作为默认|为默认|这个值)", after)
            if not literal and (
                patch
                or comparison
                or previous.count(".") == num.count(".") == 1
                or link in ("vs", "vs.", "versus", "对比", "相比", "/")
            ):
                joined = True
        post = re.match(r"\s*(?:迁移到|升级到|降级到|迁回|回退到|回滚到|→|->)\s*v?\d+", after)
        peer_start = patch and re.match(r"\s*" + JOIN + r"\s*v?\d+\.\d+\.\d+", after)
        if (
            joined
            or local
            or paired
            or peer_start
            or (patch and (anchor or not before.strip()))
            or (post and not found)
        ):
            found[m.span()] = num
    ordered = sorted(found.items())
    for (a, b), num in reversed(ordered):
        text = text[:a] + " v" + num.split(".")[0] + " " + text[b:]
    return [num for _, num in ordered], text


def route(q, target_version=None):
    from phase3.versions import resolve

    return resolve(q, target_version, _route)


def _route(q):
    q = q.strip()
    if not q or len(q) > 600:
        raise ValueError("问题长度应为 1 至 600 字符")
    q = mask_values(q)
    if re.search(
        r"最新版|最新版本|latest version|(?:pydantic\s*|(?<![a-z])v)\d+(?:\.\d+)?\.[x*]|pydantic\s*[~<>!^][=]?\s*v?\d",
        q,
        re.I,
    ):
        return dict(
            requested=[],
            snapshots=SNAP,
            notice=NOTICE + "请明确目标版本。",
            versions=[],
            kind="clarify",
        )
    q = q.replace("旧版", "V1").replace("新版", "V2")
    explicit, normalized = releases(q)
    majors = list(dict.fromkeys(x.split(".")[0] for x in explicit))
    r = dict(requested=explicit, snapshots=SNAP, notice=NOTICE, versions=[], kind="clarify")
    if any(
        x not in SNAP
        or (len(s.split(".")) > 1 and not (SNAP[x] == s or SNAP[x].startswith(s + ".")))
        for s in explicit
        for x in [s.split(".")[0]]
    ):
        return dict(
            r, kind="unsupported", notice=NOTICE + "请求的具体版本未收录，请明确是否接受已有快照。"
        )
    # Compare explicit destinations with source and directional verbs. A later
    # mention in a subordinate clause need not be the migration destination.
    edge = EDGE
    edges = re.findall(r"v([12])\s*" + edge + r"\s*v([12])", normalized)
    up = bool(re.search(r"升级|upgrad", normalized))
    down = bool(re.search(r"降级|downgrad|back to|回退|回滚|降回|退回", normalized))
    moving = (
        edges
        or re.search(MOVE, normalized)
        or re.search(r"(?:切换?回|换回|换成)\s*v[12]", normalized)
    )
    if (
        len(majors) == 2
        and re.search(r"\bcompare[d]?\b|\bcomparing\b|对比|比较", normalized)
        and not re.search(MOVE, normalized)
    ):
        return dict(r, kind="compare", versions=["1", "2"])
    if moving and not explicit:
        return dict(r, notice=NOTICE + "请指定迁移起点和终点。")
    if moving:
        destinations = {end for start, end in edges}
        if up:
            destinations.add("2")
        if down:
            destinations.add("1")
        destinations.update(re.findall(edge + r"\s*v([12])", normalized))
        sources = set(re.findall(r"(?:\bfrom\b|从)\s*v([12])", normalized))
        if (
            len(destinations) != 1
            or len(sources) > 1
            or sources & destinations
            or any(a == b for a, b in edges)
        ):
            return dict(r, notice=NOTICE + "请说明从哪个版本迁移到哪个版本。")
        target = destinations.pop()
        source = "2" if target == "1" else "1"
        return dict(
            r,
            kind="reverse" if target == "1" else "forward",
            source=source,
            target=target,
            versions=["2"],
            notice=NOTICE + f"方向为 V{source} → V{target}，依据 V2 官方迁移指南。",
        )
    if len(majors) == 2 or ("model_validate" in q and "parse_obj" in q and not majors):
        return dict(r, kind="compare", versions=["1", "2"])
    if not majors:
        return dict(r, notice=NOTICE + "请指定 V1、V2 或两版比较。")
    return dict(
        r,
        kind="single",
        versions=majors,
        target=majors[0],
        notice=NOTICE + "本次使用 " + SNAP[majors[0]] + "。",
    )


def api_names(q):
    return list(
        dict.fromkeys(
            re.findall(
                r"(?<![a-zA-Z0-9_])(?:[a-zA-Z_][a-zA-Z0-9]*_[a-zA-Z0-9_]+|[a-zA-Z_]\w*(?=\(\))|[A-Z][a-z]+[A-Z][a-zA-Z]+)(?![a-zA-Z0-9_])",
                q,
            )
        )
    )


def migration_names(q):
    base = set(api_names(q))
    base.update(
        re.findall(
            r"(?<![a-z_])(?:copy|dict|json|construct|schema|regex|pattern|frozen)(?![a-z_])", q
        )
    )
    return sorted(base, key=q.index)


RENAME = re.compile(
    r"改(?:叫|名|用哪个名)|(?:新|旧|老)(?:名|配置名)|叫(?:作|做)?什么|名称映射|"
    r"(?:对应|换成|改成|改为|恢复成|替换成)(?:的)?\s*(?:哪|什么|啥|新|旧|老|名字|名称|方法|配置|API)|"
    r"(?:怎么|如何)改(?:$|[？?，,。])|如何替换|用什么(?:来)?(?:替换|代替)|"
    r"\b(?:renam\w*|counterpart|equivalent|corresponds? to|old (?:name|setting)|new name|"
    r"what (?:method |api |setting )?replaces|replacement for|replaced (?:by|with)|"
    r"what (?:is|was|did)\b[^?]*\bcalled|use instead of)\b",
    re.I,
)
BEHAVIOR = re.compile(
    r"默认|行为|是否|会不会|会不|报错|异常|为什么|如何(?:使用|调用|排除|配置|设置)|怎么(?:用|调用|设置|传|配)|"
    r"输出|结果|参数值|用法|返回|示例|区别|差异|支持|能否|接收|接受|传入|生成|抛出|深拷贝|浅拷贝|"
    r"怎么使用|变化|改变|保留|还[能会]|能不|可以|传参|举例|兼容|影响|限制|报什么|"
    r"\band\s+(?:how|will|can|is|do|does|what|why|should)\b|"
    r"\b(?:why|how (?:do|can|is|to use)|what happens|default|still|accepts?|returns?|"
    r"raises?|errors?|exceptions?|example|usage|behaviou?r|deep|shallow|fails?|difference)\b",
    re.I,
)


def name_request(q):
    """Bind lookups only to the clauses asking for a renamed API."""
    names = []
    # A method and a field type may share a spelling. Keep qualified method
    # names, but don't turn a schema phrase or a dict field into a method.
    text = re.sub(r"(?i)\bBaseModel\.", "", q)
    text = re.sub(
        r"(?i)\bjson\s+schema\b|(?<![a-z_])dict\s*(?:字段|类型|field\b|type\b)", " ", text
    )
    for part in re.split(
        r"[?？。;；\n]|(?<=\s)and\s+(?=(?:is|does|can|how|what happens)\b)", text, flags=re.I
    ):
        if not part.strip():
            continue
        mentions = migration_names(part)
        if mentions and RENAME.search(part.strip()):
            names.extend(mentions)
    # Look for follow-up questions even when the next clause uses only a pronoun.
    return list(dict.fromkeys(names)), bool(BEHAVIOR.search(text))


def mapping(q, r, catalog, *, include_mixed=False):
    """By default expose only stand-alone renames. The service also handles mixed requests."""
    if r["kind"] not in ("forward", "reverse"):
        return None
    names, mixed = name_request(q)
    if mixed and not include_mixed:
        return None
    if not names:
        return None
    return lookup_names(names, r, catalog, mixed)


def lookup_names(names, r, catalog, mixed=False):
    """Use the same authenticated name table for per-clause and legacy lookup."""
    if r["kind"] not in ("forward", "reverse") or not names:
        return None
    pairs = {}
    for c in catalog.values():
        if c["content_type"] != "migration":
            continue
        for offset, line in enumerate(c["body"].splitlines()):
            line2 = line.replace(chr(96), "")
            m = (
                re.fullmatch(r"\|\s*(\w+)(?:\(\))?\s*\|\s*(\w+)(?:\(\))?\s*\|\s*", line2)
                if "BaseModel" in c["heading_path"]
                else None
            )
            m = m or re.fullmatch(r"\s*[*-]\s+@?(\w+)\s*→\s*@?(\w+)\s*", line2)
            if not m:
                continue
            old, new = m.groups()
            src, dst = (old, new) if r["kind"] == "forward" else (new, old)
            if src in names:
                n = c["start"] + offset
                pairs[src] = dict(
                    chunk=c["chunk_id"],
                    tag=c["tag"],
                    section=c["heading_path"],
                    quote=line.strip(),
                    start=n,
                    end=n,
                    url=c["source_url"].split("#")[0] + f"#L{n}-L{n}",
                    destination=dst,
                )
    if not pairs and len(names) < 2:
        return None
    from vr.ask import validate

    found = {n: item for n, item in pairs.items() if validate(item, [catalog[item["chunk"]]], "2")}
    missing = [n for n in names if n not in found]
    result = dict(
        action="abstain" if not found else "partial" if missing else "mapping",
        found=found,
        missing=missing,
        message="仅核对名称对应关系，不能保证语义或行为完全等价。",
    )
    if mixed:
        result["mixed"] = True
    return result
