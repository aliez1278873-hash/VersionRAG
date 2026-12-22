"""Materialize evidence from immutable source lines, independent of index layout."""

from vr.corpus import *


def freeze():
    manifest = read("corpus/manifest.json")
    hashes = {}
    seen = set()
    for split in ["dev", "test"]:
        out = []
        for line in Path("bench/" + split + ".txt").read_text(encoding="utf8").splitlines():
            if not line.strip():
                continue
            kind, version, q, answer, refs = line.split("|")
            assert q not in seen
            seen.add(q)
            evidence = []
            sources = []
            if kind == "absent":
                assert not any(
                    refs.casefold() in Path(d["path"]).read_text(encoding="utf8").casefold()
                    for d in manifest
                )
                reason = "17 篇快照中未出现关键实体 " + refs + "，仅评估库内证据缺失"
            elif kind == "clarify":
                reason = "未指定版本且接口不同，产品策略要求澄清"
            else:
                reason = "按指定提交的原文行段核对，跨段问题需覆盖所有列出的事实"
                for ref in refs.split(","):
                    i, span = ref.split(":")
                    doc = manifest[int(i)]
                    a, *rest = map(int, span.split("-"))
                    b = rest[0] if rest else a
                    quote = "\n".join(
                        Path(doc["path"]).read_text(encoding="utf8").splitlines()[a - 1 : b]
                    )
                    assert quote and (version == "both" or doc["version"] == version)
                    sources.append(doc["source_url"] + f"#L{a}-L{b}")
                    evidence.append(
                        dict(path=doc["path"], version=doc["version"], start=a, end=b, quote=quote)
                    )
            out.append(
                dict(
                    question_id=split[0].upper() + str(len(out) + 1).zfill(2),
                    question=q,
                    query_type=kind,
                    target_version=version,
                    expected_answer=answer,
                    acceptable="允许中英同义表达，保留 API、方向、默认值及全部条件：" + answer,
                    relevant_source=sources,
                    relevant_evidence=evidence,
                    basis=reason,
                    origin="AI",
                    review="AI source check, human pending",
                )
            )
        file = "bench/" + split + ".json"
        save(file, out)
        hashes[file] = digest(Path(file).read_bytes())
        print(file, len(out))
    save("bench/frozen.json", hashes)


if __name__ == "__main__":
    freeze()
