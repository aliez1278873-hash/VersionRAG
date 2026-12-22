"""Source-linked windows. No benchmark imports or target lines."""

from phase3.resources import tokens
from phase3.search import rewrite
from phase3.routing import api_names
from functools import lru_cache
import re

count = lru_cache(10000)(tokens)
STOP = set(
    "the how where from did does which what that pydantic with have when into should your this for and are can get its use why these will used you after before who has was who about".split()
)


def terms(s):
    return {
        t.rstrip("s")
        for t in re.findall("[a-z][a-z0-9]+", s.lower())
        if t not in STOP and len(t) > 2
    }


def atomic(body):
    """Return half-open character offsets. Each fenced block is indivisible."""
    boundaries = [0]
    offset = 0
    fence = ""
    for line in body.splitlines(True):
        s = line.strip()
        if fence:
            if s.startswith(fence):
                fence = ""
        elif s.startswith((chr(96) * 3, "~~~")):
            boundaries.append(offset)
            fence = s[:3]
        elif not s or line.startswith(("* ", "- ", "#", "|", "**")):
            boundaries.append(offset)
        offset += len(line)
        if not fence and s.startswith((chr(96) * 3, "~~~")):
            boundaries.append(offset)
    boundaries = sorted(set(boundaries + [len(body)]))
    return [(a, b) for a, b in zip(boundaries, boundaries[1:]) if body[a:b].strip()]


def piece(c, a, b):
    body = c["body"]
    start = c["start"] + body[:a].count("\n")
    end = c["start"] + body[: max(a, b - 1)].count("\n")
    return dict(
        id=c["chunk_id"],
        path=c["path"],
        tag=c["tag"],
        version=c["version"],
        heading=c["heading_path"],
        url=c["source_url"].split("#")[0] + f"#L{start}-L{end}",
        start=start,
        end=end,
        a=a,
        b=b,
        text=body[a:b],
    )


def render(items):
    return "\n".join(
        f"[{j}] {x['tag']} {x['heading'][-85:]}\n{x['text'].strip()}"
        for j, x in enumerate(items, 1)
    )


def windows(trace, catalog, strategy="window", budget=640):
    chunks = [catalog[k] for k in trace["final"]]
    if strategy != "window":
        size = {"320": 320, "800": 800, "full": 10**8}[strategy]
        return [piece(c, 0, min(size, len(c["body"]))) for c in chunks]
    q = trace["query"]
    words = terms(rewrite(q))
    names = [n.lower() for n in api_names(q)]
    primary = set(trace["final"])
    candidates = []
    adjacent = {
        c["chunk_id"]: c
        for c in catalog.values()
        if c["chunk_id"] not in primary
        and any(
            t["document_id"] == c["document_id"]
            and 0 <= max(t["start"] - c["end"], c["start"] - t["end"]) <= 3
            for t in chunks
        )
    }
    for rank, c in enumerate(chunks + list(adjacent.values())):
        body = c["body"]
        spans = atomic(body)
        if not spans:
            continue

        def affinity(span):
            s = body[slice(*span)]
            return (
                sum(
                    4
                    for n in names
                    if re.search(r"(?<![a-z_])" + re.escape(n) + r"(?![a-z_])", s.lower())
                )
                + sum(
                    (
                        0.45
                        if w
                        in {
                            "field",
                            "model",
                            "data",
                            "validate",
                            "validation",
                            "value",
                            "class",
                            "method",
                            "type",
                        }
                        else 1
                    )
                    for w in words & terms(s)
                )
                + 0.5 * len(words & terms(s.splitlines()[0]))
            )

        center = max(range(len(spans)), key=lambda i: affinity(spans[i]))
        strength = affinity(spans[center])
        neighbor = c["chunk_id"] not in primary
        if neighbor and strength < 3:
            continue
        a, b = spans[center]
        if count(body[a:b]) > budget - 45:
            continue
        # Keep paragraphs close to the matching line, incl. preceding headings or definition key.
        lo = hi = center
        while lo > 0 or hi < len(spans) - 1:
            choices = [j for j in (lo - 1, hi + 1) if 0 <= j < len(spans)]
            choices.sort(key=lambda j: (-affinity(spans[j]), abs(center - j)))
            for j in choices:
                start = min(a, spans[j][0])
                end = max(b, spans[j][1])
                if count(body[start:end]) <= max(
                    64, int(budget * (0.31 if rank < 2 else 0.17)) - 20
                ):
                    a, b = start, end
                    lo = min(lo, j)
                    hi = max(hi, j)
                    break
            else:
                break
        hit = piece(c, a, b)
        utility = strength + 2 / (rank + 1) - (3 if neighbor else 0)
        candidates.append((utility, hit, piece(c, *spans[center])))
    candidates.sort(key=lambda t: -t[0])
    # Reserve a first turn for each requested version.
    if trace["route"]["kind"] == "compare":
        first = [next((t for t in candidates if t[1]["version"] == v), None) for v in ("1", "2")]
        candidates = [t for t in first if t] + [t for t in candidates if t not in first]
    chosen = []
    seen = set()
    for score, hit, small in candidates:
        for option in (hit, small):
            key = option["version"], re.sub(r"\s+", " ", option["text"]).strip()
            if key in seen:
                break
            if count(render(chosen + [option])) <= budget:
                chosen.append(option)
                seen.add(key)
                break
        if len(chosen) >= 6:
            break
    return chosen
