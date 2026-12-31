"""User-facing evidence policy. Model output never authorizes a new claim."""

import re
from dataclasses import asdict

from phase3.intents import Task, plan, inventory, requirements
from phase3.scoped import SCOPED
from phase3.claims import CLAIMS
from phase3.proofs import locate, SERIAL, FIELDS
from phase3.proofs import FACTS, MIG, definition, documents, excerpt, source, InvalidSource
from phase3.routing import lookup_names
from phase3.windows import windows, terms
from phase3.search import rewrite

# Facts about a change may use a V2 migration source to compare the two
# releases. Never use that source alone for a V1-only question.
CHANGE = {"type_error", "post", "optional"}


def entry(task, status, statement, sources=(), **extra):
    return dict(**asdict(task), status=status, statement=statement, sources=list(sources), **extra)


def bind_rule(rule, task, docs):
    proof = rule.bind(docs)
    if task.subject == "exclude_fields":
        if not task.operands or not all(
            re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", k) for k in task.operands
        ):
            raise InvalidSource("field name")
        fields = "{" + ", ".join(map(repr, task.operands)) + "}"
        proof["statement"] = proof["statement"].replace("{fields}", fields)
    return proof


def resolve(task, r, docs, table):
    key = task.subject
    if task.kind == "unassigned":
        return [entry(task, "incomplete", f"未能单独核对 {key} 的具体用法，请补充说明。")]
    if task.kind == "out_of_scope":
        return [entry(task, "out_of_scope", "超出这两份 Pydantic 文档的范围，无法核实。")]
    if task.kind == "diagnose":
        return [
            entry(task, "clarify", "请补充脱敏后的输入、字段声明和报错信息，暂不能确定触发条件。")
        ]
    if task.kind == "rename":
        row = table.get(key)
        if not row:
            # Non-bijective API migrations can be documented in prose instead of a table.
            if (
                r["kind"] == "forward"
                and key in FACTS
                and key in ("from_orm", "parse_raw", "validator", "root_validator")
            ):
                return [entry(task, "fact", **FACTS[key].bind(docs), via=key)]
            return [entry(task, "no_evidence", f"未查到 {key} 的名称映射，未确认其替代方式。")]
        doc = docs[MIG]
        proof = excerpt(doc, source(doc), row["start"], row["end"])
        if proof["text"].strip() != row["quote"] or proof["url"] != row["url"]:
            raise InvalidSource(key)
        text = f"V{r['source']} {key} → V{r['target']} {row['destination']}（仅核对名称）。"
        return [entry(task, "mapping", text, [proof], via="table")]

    if task.kind == "gap":
        refs = []
        if r.get("target") == "2":
            if key == "model_copy" and "update" in task.aspect:
                refs = [locate(docs[SERIAL], "print(m.model_copy(update=", 2)]
            elif key == "alias" and "字面量" in task.aspect:
                refs = [locate(docs[FIELDS], "Here is an example of using the `alias` parameter:", 8)]
        return [entry(task, "incomplete", f"未核实。{task.aspect}。", refs)]
    if task.kind == "clarification":
        return [entry(task, "clarify", task.aspect)]
    if task.kind == "open":
        return [None]
    if task.kind == "error_definition":
        if r.get("target") == "2":
            d = docs["2/validation_errors"]
            rows = source(d)
            ix = [i for i, row in enumerate(rows) if row.strip() == f"## `{key}`"]
            if len(ix) == 1:
                i = ix[0]
                end = i + 2
                while (
                    end < len(rows) and rows[end].strip() and not rows[end].startswith(("#", "```"))
                ):
                    end += 1
                if i + 2 < end <= i + 8 and "error is raised" in rows[i + 2].lower():
                    return [
                        entry(
                            task,
                            "definition",
                            f"V2 · {key} 的触发条件见原文。",
                            [excerpt(d, rows, i + 1, end)],
                            via="error_definition",
                            scope="2",
                        )
                    ]
        return [None]
    if task.kind not in ("rule", "definition"):
        return [None]
    versions = r["versions"] if r["kind"] == "compare" else [r["target"]]
    if key in CHANGE and ("2" in versions or r["kind"] == "reverse"):
        return [entry(task, "fact", **FACTS[key].bind(docs), via=key)]
    if r["kind"] == "compare" and "change:" + key in SCOPED:
        return [entry(task, "fact", **SCOPED["change:" + key].bind(docs), via="change:" + key)]
    out = []
    for v in versions:
        name = "alias" if key in ("export_alias", "enable_alias") and v == "1" else key
        fid = f"{v}:{name}"
        if v == "2" and name in FACTS and fid not in FACTS:
            fid = name
        rule = CLAIMS.get(fid) or SCOPED.get(fid) or FACTS.get(fid)
        if task.kind == "rule" and rule:
            proof = bind_rule(rule, task, docs)
            if key == "export" and r["kind"] == "forward" and not task.referent and not task.owner:
                proof["sources"].insert(0, locate(docs[MIG], "| `dict()` |"))
                proof["statement"] = "原 dict() 对应 model_dump()。" + proof["statement"]
            if key == "alias" and "别名为" in task.clause:
                literal = re.search(r"""别名为\s*["'“]([\w.-]+)""", task.clause)
                if literal:
                    proof["statement"] = (
                        f"按题设已存在别名 {literal[1]}，普通 alias 字段启用 by_alias 后以 {literal[1]} 为键。"
                        + proof["statement"]
                    )
            if key == "parents":
                classes = re.search(
                    r"class [a-zA-Z_]\w*\(\s*\w+\s*,\s*([a-zA-Z_]\w*)\s*\)",
                    task.clause + " " + task.referent,
                )
                if classes:
                    proof["statement"] += "按题中的继承顺序，冲突项取 " + classes[1] + " 的设置。"
            if key == "string_default":
                proof["statement"] = (
                    "在没有额外约束的 str 字段上，题中的字符串可以作为默认值。" + proof["statement"]
                )
            out.append(entry(task, "fact", **proof, via=fid, scope=v))
        elif task.kind == "definition" and (d := definition(docs, v, key)):
            out.append(entry(task, "definition", **d, via="definition", scope=v))
        elif len(versions) > 1:
            out.append(entry(task, "incomplete", f"V{v} 暂无足够依据核对{task.aspect}。", scope=v))
        else:
            out.append(None)
    return out


def model_hint(q, catalog, trace, items, model, mode):
    """Use a real model only to prioritize reading. Its prose stays in the trace."""
    from phase3.qa import infer, finalize, facts

    prompt_items = facts(q, items, catalog) if mode in ("B", "C") else items
    raw = infer(model, q, prompt_items, mode)
    from types import SimpleNamespace

    return finalize(
        SimpleNamespace(catalog=catalog),
        trace,
        model,
        "window",
        mode,
        prompt_items,
        {x["id"] for x in items},
        raw,
    )


def reference(task, items, proposal):
    """Surface explicitly unconfirmed reading candidates, never as supported facts."""
    selected = []
    if proposal and proposal["action"] == "answer":
        selected = [proposal["items"][i - 1] for i in proposal["check"]["numbers"]]
    keywords = terms(rewrite(task.clause)) - {
        "model",
        "field",
        "type",
        "validation",
        "version",
        "method",
    }
    seen = set()
    passages = []
    for x in selected + items:
        if x["id"] in seen:
            continue
        if task.kind == "api" or ("_" in task.subject and " " not in task.subject):
            if not re.search(
                r"(?<![a-z0-9_])" + re.escape(task.subject) + r"(?![a-z0-9_])", x["text"], re.I
            ):
                continue
        elif not keywords.intersection(terms(x["text"])):
            continue
        seen.add(x["id"])
        passages.append(x)
        if len(passages) == 2:
            break
    if not passages:
        return entry(task, "no_evidence", "本次窗口未找到可核对的证据。请检查名称或补充上下文。")
    suggested = any(p in selected for p in passages)
    why = (
        "模型建议阅读以下片段，解释尚未核实。" if suggested else "仅找到相关片段，无法确认完整结论。"
    )
    return entry(task, "reference", why, passages, via="model" if suggested else "window")


STATUS = {
    "mapping": "名称",
    "fact": "文档规则",
    "definition": "原文定义",
    "verified": "窗口原文核实",
    "reference": "待查证",
    "incomplete": "证据不完整",
    "out_of_scope": "范围外",
    "clarify": "需要补充",
    "no_evidence": "未找到证据",
    "error": "系统异常",
}


def display(r, parts):
    lines = [r["notice"]]
    if any(p["status"] in ("fact", "definition") for p in parts):
        lines.append("下列文档规则仅覆盖所列条件。其他用法和例外尚未核实。")
    if r.get("target") and r["kind"] != "single":
        lines.append("目标快照 " + r["snapshots"][r["target"]])
    refs = {}
    rendered = {}
    for i, p in enumerate(parts, 1):
        key = p["clause"]
        if p["kind"] == "rename" or p["aspect"] == "逐项核实":
            key += f" · {p['subject']}"
        elif p.get("owner"):
            if p["kind"] != "gap":
                key += " · " + p["aspect"]
        if p.get("scope") and r["kind"] == "compare":
            key += f" · V{p['scope']}"
        lines.append(f"\n{i}. {key} · {STATUS[p['status']]}")
        cites = []
        for x in p["sources"]:
            if x["url"] not in refs:
                refs[x["url"]] = x
            cites.append(f"[{list(refs).index(x['url'])+1}]")
        text = p["statement"]
        if p["status"] in DIRECT:
            # Keep the second question visible, but avoid repeating the same claim.
            signature = (p["subject"], p.get("scope"), text, tuple(cites))
            if signature in rendered:
                text = f"同第 {rendered[signature]} 项。"
            else:
                rendered[signature] = i
        lines.append(text + " " + " ".join(cites))
    if (
        len(
            {
                p["subject"]
                for p in parts
                if p.get("owner") == "export" and p.get("mode") == "setting" and p["status"] == "fact"
            }
        )
        > 1
    ):
        lines.append("\n以上分别核对了导出选项。引文没有演示这组参数共同使用的结果。")
    for i, x in enumerate(refs.values(), 1):
        lines.extend(
            [
                f"\n[{i}] {x['tag']} · {x['path'].split('/')[-1]} · L{x['start']}–{x['end']}",
                x["text"].strip(),
                x["url"],
            ]
        )
    return "\n".join(lines).strip()


DIRECT = {"fact", "mapping", "definition"}


def supports(task, part, proofs=None):
    """Only the capability selected for this facet can discharge it."""
    if not part.get("sources") or part.get("clause") != task.clause:
        return False
    if any(
        part.get(k) != getattr(task, k)
        for k in ("subject", "aspect", "kind", "request_id", "mode", "owner")
    ):
        return False
    if part["status"] == "verified":
        proof = (proofs or {}).get(task)
        return proof is not None and proof.part(task) == part
    via = part.get("via", "")
    if task.owner:
        # A genuine but unrelated quote is insufficient even if the tag was copied.
        rule = CLAIMS.get(via) or SCOPED.get(via) or FACTS.get(via)
        if not rule:
            return False
        if tuple(part.get("operands", ())) != task.operands:
            return False
        proof = bind_rule(rule, task, documents())
        if proof["statement"] != part.get("statement") or proof["sources"] != part["sources"]:
            return False
    if task.kind == "rename":
        return (part["status"] == "mapping" and via == "table") or (
            part["status"] == "fact" and via == task.subject
        )
    if task.kind in ("definition", "error_definition"):
        return part["status"] == "definition" and via == task.kind
    if task.kind != "rule" or part["status"] != "fact":
        return False
    key = task.subject
    if part.get("scope") == "1" and key in ("enable_alias", "export_alias"):
        key = "alias"
    return via in {key, "change:" + key, str(part.get("scope")) + ":" + key}


def covers(f, task):
    if f.owner != task.owner or f.mode != task.mode:
        return False
    if f.subject == "exclude_fields" and task.kind == "rule":
        return task.subject == f.subject and task.operands == tuple(f.cue.split(","))
    if task.subject == "exclude_pair":
        return f.subject in ("exclude_defaults", "none")
    return task.subject == f.subject


def requested(req, task):
    if task.owner not in {"extra", "export"}:
        return True
    if task.subject == "exclude_pair":
        required = {f.subject for f in req.facets if covers(f, task)}
        return required == {"exclude_defaults", "none"}
    return any(covers(f, task) for f in req.facets)


def reconcile(requests, tasks):
    """Make lost conditions visible even if a capability resolver filters them out."""
    # A resolver may narrow a claim, never invent an opposite operation.
    by_id = {r.id: r for r in requests}
    checked = [t for t in tasks if t.kind != "rule" or requested(by_id[t.request_id], t)]
    for req in requests:
        goals = [t for t in checked if t.request_id == req.id and t.kind != "operand"]
        for f in req.facets:
            if not any(covers(f, t) for t in goals):
                checked.append(
                    Task("gap", f.subject, req.clause, req.id, f.aspect, owner=f.owner, mode=f.mode)
                )
    return checked


def summarize(requests, tasks, parts, proofs=None):
    """Require coverage of the pre-filter inventory and every requested facet."""
    results = []
    for req in requests:
        goals = [t for t in tasks if t.request_id == req.id and t.kind != "operand"]
        indices = [i for i, p in enumerate(parts, 1) if p["request_id"] == req.id]
        # Reconcile against the pre-classification inventory, not just surviving tasks.
        solved = all(any(covers(f, t) for t in goals) for f in req.facets)
        # Extra unsupported statements are unsafe even if all answers are present.
        solved &= all(
            any(
                parts[i - 1]["subject"] == t.subject and parts[i - 1]["aspect"] == t.aspect
                for t in goals
            )
            for i in indices
        )
        for t in goals:
            solved &= requested(req, t)
            matches = [
                parts[i - 1]
                for i in indices
                if parts[i - 1]["subject"] == t.subject and parts[i - 1]["aspect"] == t.aspect
            ]
            solved &= bool(matches) and all(supports(t, p, proofs) for p in matches)
        if not goals or not indices:
            raise RuntimeError("Request not represented")
        results.append(dict(**asdict(req), parts=indices, complete=solved))
    states = {p["status"] for p in parts}
    complete = bool(results) and all(r["complete"] for r in results)
    if complete:
        action = "mapping" if states == {"mapping"} else "answer"
    elif states & (DIRECT | {"verified"}) or len(states) > 1:
        action = "partial"
    else:
        action = parts[0]["status"]
    return results, complete, action


def answer(engine, q, model, mode, tools, target_version, config):
    from phase3.qa import authentic

    trace = engine.search(q, config["plan"], target_version=target_version)
    r = trace["route"]
    base = dict(
        trace=trace,
        called=False,
        items=[],
        parts=[],
        target_version=target_version,
        complete=False,
        requests=[],
    )
    if not r["versions"]:
        return dict(base, action=r["kind"], visible=r["notice"])
    docs = documents()
    requests = inventory(q)
    tasks = reconcile(requests, list(requirements(requests, r, tools)))
    keys = [t.subject for t in tasks if t.kind == "rename"]
    table = lookup_names(keys, r, engine.catalog) or {}
    found = table.get("found", {})
    # Keep the original Top 5 and the 640-token windows separate from direct lookups.
    items = windows(trace, engine.catalog, "window", config["budget"])
    if not all(x["version"] in r["versions"] and authentic(x, engine.catalog) for x in items):
        raise InvalidSource("window")
    pairs = []
    for t in tasks:
        if t.kind == "operand":
            continue
        operands = [
            a.subject
            for a in tasks
            if a.kind == "operand" and a.request_id == t.request_id and a.aspect == t.aspect
        ]
        if tuple(operands) != t.operands:
            raise RuntimeError("Missing condition")
        pairs.extend((t, p) for p in resolve(t, r, docs, found))
    proposal = None
    if items and any(p is None for _, p in pairs):
        try:
            proposal = model_hint(q, engine.catalog, trace, items, model, mode)
            base.update(proposal=proposal, called=proposal["called"])
        except (OSError, RuntimeError, ValueError) as exc:
            base.update(model_error=type(exc).__name__)
    from phase3.evidence import verify

    proofs = verify(tasks, trace, items, proposal, engine.catalog)
    parts = []
    for t, p in pairs:
        if p is None and t in proofs:
            p = proofs[t].part(t)
        if p and p["status"] in DIRECT and not supports(t, p):
            p = entry(t, "incomplete", f"来源或适用条件与{t.aspect}不符，未核实。")
        parts.append(p or reference(t, items, proposal))
    for part in parts:
        if part["kind"] == "rename" and part["status"] == "fact":
            # A migration guide can establish replacement behavior, not a
            # one-to-one table entry. Keep it out of the mapping counters.
            keys = [key for key in keys if key != part["subject"]]
    if "model_error" in base:
        for p in parts:
            if p["status"] == "no_evidence" and p["kind"] != "rename":
                p.update(status="error", statement="模型运行失败，未完成核查。")
    requests, complete, action = summarize(requests, tasks, parts, proofs)
    note = display(r, parts)
    if "model_error" in base:
        note += "\n模型运行异常。请稍后重试，原文核查结果仍可使用。"
    return dict(
        base,
        items=items,
        parts=parts,
        requests=requests,
        complete=complete,
        visible=note,
        action=action,
        found=found,
        missing=[n for n in keys if n not in found],
        lookup=table,
    )
