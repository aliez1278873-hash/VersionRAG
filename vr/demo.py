"""Trusted lookup for documented renames. Other questions return version-labelled evidence."""

import re
from vr.ask import validate
from vr.search import Engine, Plan, route
from vr.corpus import read


def renames(contexts, q):
    # Accept literal identifiers, not substring matches such as "dict" in "model_dict".
    names = set(re.findall(r"[a-zA-Z_][a-zA-Z_0-9]*", q))
    pairs = []
    for c in contexts:
        if c["version"] != "2" or c["content_type"] != "migration":
            continue
        inside = False
        for n, line in enumerate(c["body"].splitlines(), c["start"]):
            if not line.startswith("|"):
                inside = False
                continue
            if re.fullmatch(r"\|\s*Pydantic V1\s*\|\s*Pydantic V2\s*\|", line):
                inside = True
            m = re.fullmatch(r"\|\s*`([\w()]+)`\s*\|\s*`([\w()]+)`\s*\|", line)
            if not inside or not m:
                continue
            old, new = m.groups()
            if not names.intersection([old.removesuffix("()"), new.removesuffix("()")]):
                continue
            item = dict(
                chunk=c["chunk_id"],
                quote=line.strip(),
                tag=c["tag"],
                section=c["heading_path"],
                start=n,
                end=n,
                url=c["source_url"].split("#")[0] + f"#L{n}-L{n}",
                old=old,
                new=new,
            )
            if validate(item, contexts, "2"):
                pairs.append(item)
    return pairs


def lookup(e, q):
    if not q.strip() or len(q) > 600:
        raise ValueError("问题长度须为 1 至 600 字符")
    kind, version = route(q)
    if version == "none" or re.search(r"(?i)v2\s*(?:to|到|→)\s*v1|(?<!\w)v(?:[3-9]|\d{2,})\b", q):
        return dict(
            action="clarify", text="请指定 V1、V2、两版对比，或 V1 到 V2 迁移。仅支持两个文档快照。"
        )
    trace = e.search(q, Plan(**read("bench/plans.json")["PreMig"]))
    contexts = [e.catalog[i] for i in trace["final"]]
    result = dict(trace=trace, contexts=contexts)
    if version in ("1", "2") and kind != "migration":
        from vr.definitions import definitions

        names = set(re.findall(r"[A-Za-z_]+_[A-Za-z_]+", q))
        if names:
            refs = definitions(contexts, version, names)
            if not refs:
                # Look up the literal API name in the selected version only.
                extra = [
                    e.catalog[i]
                    for i, in e.db.execute(
                        "select id from chunk where json_extract_string(metadata, '$.version[0]')=? order by id",
                        [version],
                    ).fetchall()
                    if any(n in e.catalog[i]["body"] for n in names)
                ]
                result["extra_ids"] = [c["chunk_id"] for c in extra]
                refs = definitions(extra, version, names)
            if refs:
                text = "官方定义摘录（仅解释名称，不推断额外行为）\n"
                text += "\n".join(
                    f"[{i}] {a['tag']} · {a['section']}\n{a['quote']}\n{a['url']}"
                    for i, a in enumerate(refs, 1)
                )
                return dict(result, action="definition", text=text, citations=refs)
    if kind in ("migration", "compare"):
        # Supplement the five semantic hits by exact lookup of the official two-column table.
        tables = [
            e.catalog[i]
            for i, in e.db.execute(
                "select id from chunk where contains(body, '| Pydantic V1 |') order by id"
            ).fetchall()
        ]
        result["extra_ids"] = [c["chunk_id"] for c in tables]
        pairs = renames(tables, q)
        if pairs:
            text = "官方迁移表中的名称对应关系（不保证行为完全等价）\n"
            text += "\n".join(
                f"[{i}] V1 {a['old']} → V2 {a['new']}\n{a['tag']} · {a['section']}\n{a['quote']}\n{a['url']}"
                for i, a in enumerate(pairs, 1)
            )
            return dict(result, action="mapping", text=text, citations=pairs)
    return dict(
        result,
        action="evidence",
        text="缺少可直接核验的定义或名称映射。以下仅列检索片段，无法据此自动确认答案。",
    )


def main():
    """The phase-two Python helpers above are kept only for archived replay."""
    from phase3.__main__ import main as production_main

    production_main()


if __name__ == "__main__":
    main()
