from vr.corpus import read, save, digest, Path
from collections import Counter
import re


def main():
    docs = read("corpus/manifest.json")
    sources = []
    for d in docs:
        b = Path(d["path"]).read_bytes()
        assert digest(b) == d["content_hash"]
        sources.append(b.decode().splitlines())
    historical = read("bench/test.json") + read("bench/dev.json")
    known = {q["question"].lower() for q in historical}
    out = []
    numbers = Counter()
    for line in Path("acceptance/source.tsv").read_text(encoding="utf8").splitlines():
        if not line:
            continue
        kind, target, *queries, answer, ref = line.split("|")
        numbers[kind] += 1
        intent = kind[0].upper() + str(numbers[kind]).zfill(2)
        evidence = []
        if kind != "negative":
            for item in ref.split(","):
                doc, span = item.split(":")
                i = int(doc)
                d = docs[i]
                a, *rest = map(int, span.split("-"))
                b = rest[0] if rest else a
                quote = "\n".join(sources[i][a - 1 : b])
                assert quote and not quote.isspace()
                evidence.append(
                    dict(
                        path=d["path"],
                        start=a,
                        end=b,
                        quote=quote,
                        version=d["version"],
                        url=d["source_url"] + f"#L{a}-L{b}",
                    )
                )
        elif ref != "-":
            assert not any(ref.lower() in "\n".join(lines).lower() for lines in sources)
        for q in queries:
            assert q.lower() not in known
            known.add(q.lower())
            lang = "zh" if re.search("[一-龥]", q) else "en"
            out.append(
                dict(
                    id=intent + lang,
                    intent=intent,
                    lang=lang,
                    kind=kind,
                    query=q,
                    target=target,
                    answer=answer,
                    evidence=evidence,
                    basis=ref,
                    review="AI authored and checked against pinned sources, no human review",
                )
            )
    assert len(out) == 70 and len(set(q["id"] for q in out)) == 70
    save("acceptance/new.json", out)
    dev = read("bench/dev.json")
    translations = Path("acceptance/dev-zh.txt").read_text(encoding="utf8").splitlines()
    adapted = []
    for d, zh in zip(dev, translations, strict=True):
        for label, query in [("orig", d["question"]), ("other", zh)]:
            adapted.append(
                dict(
                    id=d["question_id"] + label,
                    intent=d["question_id"],
                    lang="zh" if re.search("[一-龥]", query) else "en",
                    query=query,
                    target=d["target_version"],
                    kind="dev",
                    answer=d["expected_answer"],
                    evidence=d["relevant_evidence"],
                )
            )
    save("acceptance/dev.json", adapted)
    save(
        "acceptance/lock.json",
        {
            p: digest(Path(p).read_bytes())
            for p in [
                "acceptance/new.json",
                "acceptance/dev.json",
                "bench/dev.json",
                "bench/test.json",
                "corpus/manifest.json",
                "results/main-chunks.json",
            ]
        },
    )
    print(numbers)


if __name__ == "__main__":
    main()
