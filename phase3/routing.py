"""Interpret only explicit versions. Migration pages are V2 documents, even on downgrades."""

import re

SNAP = {"1": "1.10.15", "2": "2.10.6"}
NOTICE = "已收录 Pydantic 1.10.15 和 2.10.6。"
VERSION = re.compile(
    r"(?i)(?:(?<![a-z])v\s*|pydantic\s*|版本\s*|(?<![\w.])(?=\d+\.)|(?<=[到至从])(?=\d+\.))(\d+(?:\.\d+){0,2})(?![a-z\d]|\.\d)"
)


def route(q):
    q = q.strip()
    if not q or len(q) > 600:
        raise ValueError("问题长度应为 1 至 600 字符")
    q = q.replace("旧版", "V1").replace("新版", "V2")
    explicit = [m[1] for m in VERSION.finditer(q)]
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
    normalized = VERSION.sub(lambda m: " v" + m[1].split(".")[0] + " ", q).lower()
    edge = r"(?:\bto\b|→|->|到|至|切换到|迁移到)"
    edges = re.findall(r"v([12])\s*" + edge + r"\s*v([12])", normalized)
    up = bool(re.search(r"升级|upgrad", normalized))
    down = bool(re.search(r"降级|downgrad|back to|回退", normalized))
    moving = up or down or edges or re.search(r"迁移|migrat|切换", normalized)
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


def mapping(q, r, catalog):
    """Read mappings from verified migration text, keeping a record per requested name."""
    if r["kind"] not in ("forward", "reverse"):
        return None
    names = migration_names(q)
    if not names:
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
    return dict(
        action="abstain" if not found else "partial" if missing else "mapping",
        found=found,
        missing=missing,
        message="仅核对名称对应关系，不能保证语义或行为完全等价。",
    )
