"""Extractive demo. A local model selects source numbers; quotes are rendered by code."""

from vr.search import Engine, Plan, route
from vr.corpus import read, Path, digest
import re, time


def terms(s):
    return set(re.findall(r"[a-z][a-z_]{2,}", s.lower())) - set(
        "how the for are can from with into using that does pydantic when what this you should which have will get why use migrating compare".split()
    )


def options(q, contexts):
    words = terms(q)
    anchors = set(re.findall(r"[a-zA-Z_]+_[a-zA-Z_]+", q.lower()))
    choices = []
    for rank, c in enumerate(contexts):
        lines = c["body"].splitlines(True)
        for i, line in enumerate(lines):
            if len(line.strip()) < 5 or line.strip().startswith(("```", "{!", "!!!", "???")):
                continue
            next_line = i + 1
            while (
                next_line < len(lines)
                and next_line < i + 3
                and lines[next_line].strip()
                and not lines[next_line].lstrip().startswith(("#", "|", "* ", "- ", "```", "{!"))
            ):
                if len("".join(lines[i : next_line + 1])) > 440:
                    break
                next_line += 1
            quote = "".join(lines[i:next_line]).strip()
            if len(quote) > 520:
                continue
            hits = words & terms(quote)
            exact = anchors & terms(quote)
            if not hits:
                continue
            score = len(hits) + 2 * len(exact) + len(words & terms(line)) * 0.3 - rank * 0.16
            a = c["start"] + i
            b = c["start"] + next_line - 1
            choices.append(
                dict(
                    score=score,
                    chunk=c["chunk_id"],
                    quote=quote,
                    start=a,
                    end=b,
                    section=c["heading_path"],
                    tag=c["tag"],
                    url=c["source_url"].split("#")[0] + f"#L{a}-L{b}",
                )
            )
    lines = []
    covered = set()
    for choice in sorted(choices, key=lambda r: -r["score"]):
        keys = {(choice["chunk"], i) for i in range(choice["start"], choice["end"] + 1)}
        if not covered.intersection(keys):
            lines.append(choice)
            covered.update(keys)
        if len(lines) == 5:
            break
    return lines


def validate(choice, contexts, version):
    c = next((r for r in contexts if r["chunk_id"] == choice["chunk"]), None)
    if not c or c["version"] != version or choice["tag"] != c["tag"]:
        return False
    a, b = choice["start"], choice["end"]
    if not c["start"] <= a <= b <= c["end"]:
        return False
    doc = next(d for d in read("corpus/manifest.json") if d["path"] == c["path"])
    raw = Path(c["path"]).read_bytes()
    return (
        doc["version"] == version
        and doc["tag"] == choice["tag"]
        and digest(raw) == doc["content_hash"]
        and choice["url"] == doc["source_url"] + f"#L{a}-L{b}"
        and choice["quote"] == "".join(raw.decode().splitlines(True)[a - 1 : b]).strip()
        and choice["quote"] in c["body"]
    )


def ask(engine, q):
    from litellm import completion
    from raglite._litellm import get_context_size

    if len(q) > 600:
        raise ValueError("请将问题精简至 600 字符内")
    kind, target = route(q)
    result = dict(question=q, version=target, steps=[], answers=[])
    if target == "none" or re.search(r"(?i)v2\s*(?:to|到|→)\s*v1|\bv[3-9]", q):
        return dict(
            result,
            action="clarify",
            message="请指定 Pydantic V1、V2、两版对比，或从 V1 升级到 V2。",
        )
    plan = Plan(**read("bench/plans.json")["PreMig"])
    x = engine.search(q, plan)
    result["trace"] = x
    for version in ["1", "2"] if target == "both" else [target]:
        contexts = [
            engine.catalog[i] for i in x["final"] if engine.catalog[i]["version"] == version
        ]
        items = options(q, contexts)
        step = dict(version=version, contexts=contexts, options=items)
        result["steps"].append(step)
        if not items:
            continue
        api = set(re.findall(r"[A-Za-z_]+_[A-Za-z_]+", q))
        if api and not any(a in c["body"] for a in api for c in contexts):
            continue
        prompt = f"Which single excerpt answers this question about Pydantic V{version}? {q}\n"
        prompt += "\n".join(f"{i}. {item['quote']}" for i, item in enumerate(items, 1))
        prompt += "\nReply with the excerpt number only. Reply 0 if none answers the question."
        get_context_size(engine.cfg)
        t = time.perf_counter()
        raw = (
            completion(
                model=engine.cfg.llm,
                messages=[dict(role="user", content=prompt)],
                temperature=0,
                seed=42,
                max_tokens=5,
            )
            .choices[0]
            .message.content.strip()
        )
        step.update(raw=raw, prompt=prompt, ms=1000 * (time.perf_counter() - t))
        match = re.fullmatch(r"\[?([1-5])\]?[.]?", raw)
        if not match or int(match[1]) > len(items):
            continue
        chosen = items[int(match[1]) - 1]
        if validate(chosen, contexts, version):
            result["answers"].append(chosen)
    complete = len(result["answers"]) == len(result["steps"])
    return dict(
        result,
        action="extract" if complete else "abstain",
        message="候选原文，语义需复核" if complete else "证据不足，暂不作答。",
    )


def main():
    """The phase-two Python helpers above are kept only for archived replay."""
    from phase3.__main__ import main as production_main

    production_main()


if __name__ == "__main__":
    main()
