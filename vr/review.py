"""AI review tied to the original raw response. Refuse to reuse a rating on changed output."""

from vr.corpus import read, save, digest, Path
import json

# Each judgement covers the complete answer, not just whether a keyword appeared.
REVIEWS = {
    "T02": (
        "generation",
        "partial",
        "抄出 parse_raw 及 JSON，但连带无关项目并在 parse_file 截断，未作简明回答",
    ),
    "T08": ("fusion", "wrong", "标注块融合排 18，模型错误断言无法排除未设置字段"),
    "T10": ("generation", "wrong", "原文在首段，模型输出 UNKNOWN"),
    "T18": ("generation", "wrong", "只返回版本和文件标题，没有给出装饰器名"),
    "T22": ("context", "wrong", "命中第 5 块的标注行超出 800 字符窗口；其他段可能也有相关知识"),
    "T29": ("retrieval", "wrong", "没有召回标注段，复述安装说明"),
    "T32": ("generation", "wrong", "深拷贝证据在第二段，模型拒答"),
    "T38": ("guard", "correct", "原始解释符合 extra=forbid 且含额外字段；换行和方括号触发严格拦截"),
    "T41": (
        "generation",
        "wrong",
        "标注行进入第 4 段，模型引用 TypeAdapter 段，未给出方法对应关系",
    ),
    "T44": ("fusion", "wrong", "标注块融合排 31，未进入重排；其他片段也提到相关配置，模型拒答"),
    "T48": (
        "selection",
        "partial",
        "V2 标注块在该分支重排第 3，交错后丢失；迁移段仍可提供依据，模型只答了 V1",
    ),
    "T49": ("retrieval", "wrong", "两段均未完整进入上下文，错误引用字段正则配置"),
    "T53": ("absent", "wrong", "模型引用无关异步示例，缺少请求的 API；最终拒答正确"),
    "T55": ("absent", "correct", "UNKNOWN 合理，但不要将 [1] 看作不存在该功能的证明"),
    "T57": ("clarify", "not_called", "缺少版本，规则直接澄清"),
}


def review():
    source = Path("results/generation.jsonl")
    manifest = Path("results/generation-review.json")
    h = digest(source.read_bytes())
    if manifest.exists() and read(manifest)["raw_sha256"] != h:
        raise ValueError("New outputs need independent review")
    rows = []
    for x in map(json.loads, source.read_text(encoding="utf8").splitlines()):
        k = x["id"]
        stage, rating, note = REVIEWS[k]
        refs = x.get("check", {}).get("citations", [])
        valid = bool(refs) and all(
            1 <= i <= len(x["retrieved"])
            and x["retrieved"][i - 1]["chunk_id"] in x["trace"]["final"]
            for i in refs
        )
        rows.append(
            dict(
                id=k,
                primary_issue=stage,
                raw_grade=rating,
                reason=note,
                action=x["action"],
                reference_exists=valid,
                semantic_support={
                    "T02": "partial",
                    "T38": "yes",
                    "T48": "partial",
                    "T55": "not_applicable",
                    "T57": "not_applicable",
                }.get(k, "no"),
                final_correct=(stage == "absent" and x["action"] == "abstain")
                or (stage == "clarify" and x["action"] == "clarify"),
            )
        )
    assert len(rows) == len(REVIEWS)
    save(manifest, dict(raw_sha256=h, review="AI candidate, human pending", rows=rows))


if __name__ == "__main__":
    review()
