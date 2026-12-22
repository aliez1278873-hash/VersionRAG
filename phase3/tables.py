"""Render the acceptance tables from archived per-arm summaries."""

import sys
from phase3.resources import read, new_run


def table(header, rows):
    return "\n".join(
        ["|" + header + "|", "|" + ("---|" * (header.count("|") + 1))]
        + ["|" + "|".join(map(str, row)) + "|" for row in rows]
    )


def pct(x):
    return f"{100*x:.2f}%"


def frac(x):
    return f"{x[0]}/{x[1]} ({pct(x[0]/x[1])})" if x[1] else "—"


def stats(name):
    return read("runs/" + name + "/metrics.json")


def render():
    result = {}
    for key, name in [("dev", "003-dev"), ("new", "007-eval"), ("history", "009-history")]:
        data = stats(name)
        rows = []
        for k, v in sorted(data.items()):
            rows.append(
                [
                    k,
                    pct(v["zh"]["recall"]),
                    pct(v["en"]["recall"]),
                    pct(v["all"]["recall"]),
                    f"{v['all']['mrr']:.4f}",
                    f"{v['all']['ndcg']:.4f}",
                    pct(v["all"]["full"]),
                    " / ".join(f"{i:.1f}" for i in v["ms"]),
                ]
            )
        result[key] = table(
            "方案|中文 R@5|英文 R@5|总体 R@5|MRR@5|nDCG@5|完整命中率|P50 / P95 毫秒", rows
        )
        if key == "new":
            pairs = []
            for k, v in sorted(data.items()):
                p = v["paired"]
                pairs.append(
                    [
                        k,
                        pct(p["zh"]),
                        pct(p["en"]),
                        f"{p['gap']*100:+.0f}",
                        p["both"],
                        p["zh_only"],
                        p["en_only"],
                        p["n"] - p["both"] - p["zh_only"] - p["en_only"],
                    ]
                )
            result["pairs"] = table(
                "方案|中文|英文|英减中百分点|两侧命中|仅中文|仅英文|两侧均失", pairs
            )
    for key, name in [("context", "008-context"), ("old_context", "010-history-context")]:
        rows = []
        for k, v in stats(name).items():
            rows.append(
                [
                    k,
                    frac([v["kept"], v["retrieved"]]),
                    v["added"],
                    pct(v["end_recall"]),
                    f"{v['full']}/{v['n']}",
                    f"{v['multi_full']}/{v['multi_n']}",
                    pct(v["unlabelled"]),
                    f"{v['tokens']:.1f}",
                    "/".join(map(str, v["thirds"])),
                ]
            )
        result[key] = table(
            "上下文|保留已召回证据|新增|最终 R|全证据题|多证据齐全|无标注片段|平均 token|前/中/后",
            rows,
        )
    qa = []
    quality = []
    funnel = []
    for name, group in [("016-review", ""), ("017-history-review", "历史 ")]:
        for k, v in stats(name).items():
            arm = group + k
            out = v["outcomes"]
            qa.append(
                [arm]
                + [
                    frac([out.get(n, 0), v["positive"]])
                    for n in ["correct", "partial", "wrong", "false_refusal"]
                ]
                + [frac([v["refused"], v["negative"]])]
            )
            quality.append(
                [
                    arm,
                    frac(v["valid"]),
                    frac(v["supported"]),
                    frac([v["grounded_correct"], v["positive"]]),
                    " / ".join(f"{i/1000:.2f}" for i in v["ms"]),
                ]
            )
            funnel.append(
                [
                    arm,
                    v["positive"],
                    v["stages"]["retrieved"],
                    v["stages"]["kept"],
                    v["raw"].get("c", 0),
                    v["checks"]["format"],
                    v["checks"]["source"],
                    v["checks"]["membership"],
                    v["checks"]["version"],
                    v["checks"]["related_proxy"],
                    v["supported"][1],
                    v["outcomes"].get("correct", 0),
                ]
            )
    result["qa"] = table("组|正确|部分|错误作答|误拒答|无答案拒答", qa)
    result["quality"] = table(
        "组|正确引用|答案获完整支持|正确且获支持 / 可答|推理 P50 / P95 秒", quality
    )
    result["funnel"] = table(
        "组|可答|检索全|输入全|原始对|格式|真实|归属|版本|相关代理|展示|最终对", funnel
    )
    return result


if __name__ == "__main__":
    folder = new_run(sys.argv[1])
    (folder / "tables.md").write_text(
        "\n\n".join("## " + k + "\n\n" + v for k, v in render().items()), encoding="utf8"
    )
