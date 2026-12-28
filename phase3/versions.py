"""Bind numbers to owners before asking the existing release/direction parser.

Only the routing copy is modified. The retriever and user always see the
original text, including API names, examples and constraints.
"""

import re
from functools import cache


# Owners are a vocabulary, independent of the version and relation grammar.
# A label like "version" does not by itself change the subject of "API version".
OTHER_OWNERS = {
    "interface": r"接口|客户端|服务端|协议|端点|路由|(?:web|rest|public)?\s*api|sdk|endpoint|protocol",
    "standard": r"(?:json[ -]?)?schema|openapi|swagger|asgi|wsgi|draft|草案|标准|规范|specification|spec",
    "data": r"别名|字段|属性|参数|默认|业务|消息|请求体|载荷|文档|文件|产品|数据|alias|payload|field|header",
    "dependency": (
        r"(?:依赖(?:库)?|第三方库|dependency|package|library|runtime)"
        r"(?:\s+(?!pydantic\b|versions?\b|v\d)[a-z][a-z0-9_.-]*)?"
    ),
}
NUMBER = r"\d+(?:\.(?:\d+|x|\*))*"
LABEL = r"(?:版本号?|versions?|releases?|draft|草案)"
VALUE = rf"(?:[vV]\s*)?{NUMBER}(?:-\d+)?(?![a-zA-Z0-9_])"
LINK = r"(?:(?:是|为|叫|等于|变成|改成|设为|is|of|to|as)\s*)?(?:[:：=~<>!-]+\s*)?"
CHANGE = r"(?:迁移|切换|升级|更新|降级|回退|upgrad\w*|migrat\w*|downgrad\w*|switch\w*|bump\w*)"
EDGE = rf"(?:{CHANGE}\s*)?(?:到|至|为|→|->|to|vs\.?|versus)"
QUOTE = r"""["'“”‘’「」`]?"""
MENTION = rf"{QUOTE}\s*{VALUE}\s*{QUOTE}"
POSTFIX = re.compile(
    rf"(?<![a-z0-9_])(?:{LABEL}\s*)?{MENTION}of\s+(?:the\s+)?"
    r"(?:" + "|".join(OTHER_OWNERS[k] for k in ("interface", "standard")) + r")(?![a-z_])",
    re.I,
)
LITERAL = re.compile(rf"""["'“‘「`]\s*(?:{LABEL}\s*)?(?P<number>{VALUE})\s*["'”’」`]""", re.I)
LIBRARY = re.compile(rf"pydantic\s*(?:的?\s*{LABEL}\s*)?{LINK}$", re.I)
SELECTOR = re.compile(r"(?:pydantic\s*)?v?\s*(\d+(?:\.\d+){0,2})", re.I)


@cache
def foreign_mentions():
    from phase3.routing import DEPENDENCY

    def compile_owner(names, relation):
        return re.compile(
            rf"(?:(?:{CHANGE}|from|从)\s*)?(?<![a-z0-9_])(?:{names})"
            rf"\s*(?:的\s*)?(?:(?:is\s+)?at\s+(?=versions?\b))?(?:{CHANGE}\s*)?(?:要?从|from|到|至)?\s*"
            rf"(?:{LABEL}\s*)?{LINK}{MENTION}"
            rf"(?:(?:{relation})\s*(?:{LABEL}\s*)?{MENTION})?",
            re.I,
        )

    # Python 3.12 and V2 can name two distinct libraries. Only carry over
    # dependency ownership when there is a direction or comparison marker.
    packages = (
        DEPENDENCY
        + "|"
        + OTHER_OWNERS["dependency"]
        + r"|pydantic[-_][a-z_-]+|sqlmodel|starlette|uvloop"
    )
    nouns = "|".join(OTHER_OWNERS[k] for k in ("interface", "standard", "data"))
    return compile_owner(packages, EDGE), compile_owner(nouns, EDGE + "|和|与|and")


def scoped_text(q):
    """Ignore foreign releases as a unit, including local upgrade verbs.

    Keep a separator when masking so a value cannot join the ends of two
    neighboring clauses. Treat quoted numbers as data unless a library owns
    them.
    """

    def postfix(m):
        if LIBRARY.search(m.string[: m.start()]):
            return m[0]
        return " ; "

    def literal(m):
        if LIBRARY.search(m.string[: m.start()]):
            return m["number"]
        return " ; "

    text = " ".join(q.split())
    for pattern in foreign_mentions():
        text = pattern.sub(" ; ", text)
    text = POSTFIX.sub(postfix, text)
    text = LITERAL.sub(literal, text)
    # Feed equivalent direction particles to the same edge resolver.
    return re.sub(r"(?<!回)(?:回到|退到|切到)(?=\s*(?:Pydantic\s*)?v?\d)", "到", text, flags=re.I)


def resolve(q, target_version, legacy):
    """A selection constrains the *destination*, never rewrites the question."""
    q = q.strip()
    if not q or len(q) > 600:
        raise ValueError("问题长度应为 1 至 600 字符")
    text = scoped_text(q)
    # Do not accept an RC, local build or fourth component as the tagged release.
    suffix = re.search(
        r"(?i)(?:pydantic\s*(?:==)?\s*v?|(?<![a-z0-9_])v|版本\s*[:：]?\s*)"
        r"\d+(?:\.\d+){1,2}+(?:\.\d+|[+-][a-z0-9.]+|(?:rc|alpha|beta|a|b)\d*)",
        text,
    )
    if suffix:
        from phase3.routing import NOTICE, SNAP

        return dict(
            kind="unsupported",
            requested=[suffix[0]],
            snapshots=SNAP,
            versions=[],
            notice=NOTICE + "请求的具体发行版本未收录，请确认是否接受已有快照。",
        )
    route = legacy(text if text.strip() else ";")
    if target_version is None:
        return route

    # Use the same prefix/snapshot checks for UI selection and prose. Wildcards,
    # ranges and extra text cannot be injected as a second natural-language query.
    from phase3.routing import NOTICE

    def clarify(reason):
        return dict(
            kind="clarify",
            versions=[],
            requested=route["requested"],
            snapshots=route["snapshots"],
            notice=NOTICE + reason,
        )

    selection = SELECTOR.fullmatch(str(target_version).strip())
    if not selection:
        return clarify("请选择一个明确的 Pydantic 主版本或已收录快照。")
    selected = legacy("Pydantic " + selection[1])
    if selected["kind"] == "unsupported":
        return selected
    if route["kind"] == "unsupported":
        return route
    if route["kind"] == "clarify":
        # Only the ordinary missing-version case can be filled automatically.
        # Ambiguous migration directions and release ranges need clarification.
        if route == legacy(";"):
            return selected
        return route
    if route.get("target") != selected["target"]:
        return clarify(
            f"所选目标版本 {selection[1]} 与问题中的版本范围或迁移方向冲突。"
            "请核对目标版本，若要比较两版请取消单选。"
        )
    return route
