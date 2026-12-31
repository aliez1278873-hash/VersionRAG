"""Requirements taken from the utterance before capability lookup.

This is a small, closed vocabulary of questions, not a second document search.
Record what must be answered even when the snapshot has no such capability.
"""

from dataclasses import dataclass
import re
from phase3.export_ops import FILTER, FILTERS, KEEP, operations, describe, value_targets


@dataclass(frozen=True)
class Facet:
    owner: str
    subject: str
    aspect: str
    mode: str
    cue: str


SCHEMA = r"(?<![a-z_])(?:model_json_schema|(?:json[ _-]?)?schema)(?![a-z_])|草案|draft"
DUMP = r"(?<![a-z_])(?:model_dump(?:_json)?|dict\s*\(|json\s*\()(?![a-z_])"
ALIAS = r"别名|alias(?:es)?(?![a-z_])"
EXTRA = r"多余字段|额外字段|未声明字段|未知字段|多余输入|额外输入|(?:unknown|unexpected|extra|unrecognized) (?:fields|keys|inputs|attributes)|(?<![a-z_])extra(?![a-z_])|__pydantic_extra__"
STRICT = r"严格(?:模式|校验|验证|检查|下)|(?<![a-z_])strict(?: mode|\s*=\s*true|\b)"
ERROR = r"错误(?:码|编码|代码|类型|标识)|异常(?:码|类型)|报错(?:码|类型)|error[ _-]?(?:code|type|id|identifier)|(?:type|code|kind) of (?:validation )?error|errors\(\).*type|exception type|what error|什么(?:验证|校验)?错误"
SELECT = r"(?<![a-z_])include\b|(?:只|仅)(?:想|需要)?(?:导出|输出|保留|包含|返回|选|要)|指定字段|(?:only|just|specific|select|subset of)(?!\s+(?:exclude|omit|drop|skip)).{0,32}\bfields?\b|(?:only|just) (?:export|dump|keep|include)|(?:return|dump|export|keep|select|output|serialize) (?:only|just)\b"
OPTIONS = frozenset(
    {
        "export_alias",
        "enable_alias",
        "none",
        "exclude_unset",
        "exclude_defaults",
        "include",
        "exclude_pair",
        "exclude_fields",
        "export",
    }
)
SCHEMA_TOPICS = frozenset(
    {"schema", "schema_alias", "schema_export", "model_json_schema", "schema_optional"}
)
EXTRA_TOPICS = frozenset(
    {"extra", "extra_setting", "extra_storage", "extra_code", "constructed_extra", "extra_forbid"}
)


def has(p, s):
    return re.search(p, s, re.I)


def collect(clause, context, prior):
    """Read all applicable dimensions. Do not treat an earlier topic as a new explicit object."""
    s = clause.lower()
    context = context.lower()
    result = {}

    def need(owner, key, label, mode, pattern, *, cue=None):
        m = has(pattern, s)
        result.setdefault(key, Facet(owner, key, label, mode, cue or (m[0] if m else clause)))

    explicit_schema = has(SCHEMA, s)
    explicit_dump = has(DUMP, s)
    alias = has(ALIAS, s)
    extra = has(EXTRA, s)
    strict = has(STRICT, s)
    code = has(ERROR, s)
    explicit_other = has(
        r"model_copy|model_validate|model_construct|validation_alias|serialization_alias|字段别名优先级|alias_generator|(?:\bcopy|\bjson)\s*\(",
        s,
    )
    # Schema keys and model export keys have different defaults. Keep the referent
    # across a pronoun but let a new named method supersede it.
    schema = explicit_schema or (
        not explicit_dump and not explicit_other and (prior in SCHEMA_TOPICS or has(SCHEMA, context))
    )
    if (
        schema
        and (alias or has("字段名|属性名|field names?|property names?", s))
        and not has("schema_extra|alias_generator", s)
    ):
        if has(r"draft|草案|哪版|哪个标准|2020-12", s):
            need("JSON Schema", "schema", "默认草案", "default", SCHEMA)
        if not explicit_dump or has(
            r"schema.{0,8}(?:和|与|及|and|vs|versus)|(?:dump|dict).*?(?:和|与|及|and|vs|versus).*?schema|都用|各自|both",
            s,
        ):
            need("JSON Schema", "schema_alias", "Schema 的键名与别名默认行为", "default", ALIAS)
        if not explicit_dump:
            return tuple(result.values())
    if explicit_schema and not explicit_dump:
        if has("草案|draft|2020-12|默认标准|哪个版本", s) and not has(
            "optional|dataclass|失败|failure|fail|typeadapter|[a-z]+_schema_", s
        ):
            need("JSON Schema", "schema", "默认草案", "default", SCHEMA)
        return tuple(result.values())

    if extra or prior in EXTRA_TOPICS or has(EXTRA, context):
        extra_needs(s, context, prior, extra, code, need)
    if strict or prior in {"strict", "strict_inputs"} or has(STRICT, context):
        both = has("json", s) and has("python", s)
        comparison = has(
            r"比较|差异|区别|一样|相同|不同|一致|都接受|same|differ|versus|\bvs\b|identical|compare|both",
            s,
        )
        if has(r"strict\s*=\s*false|非严格|关闭严格|lax mode", s):
            need("strict", "strict_lax", "非严格模式下的具体比较条件", "gap", STRICT)
        elif both or (has("json|python", s) and (comparison or has("uuid", s))):
            need(
                "strict",
                "strict_inputs",
                "严格校验的 JSON 与 Python 输入差异",
                "compare",
                "json|python",
            )
            if has(
                r"日期|时间|整数|浮点|小数|decimal|\bdate|datetime|\bint\b|float|bytes|所有类型|all types|every type",
                s,
            ):
                need(
                    "strict",
                    "strict_type",
                    "所指定类型或全部类型的具体转换规则",
                    "gap",
                    "类型|date|int|float|type",
                )
        elif strict and (
            code or has(r"能否|允许|接受|拒绝|accept|reject|convert|coerc.*to|转换为|转换成", s)
        ):
            need("strict", "strict_case", "该输入在严格模式下的具体转换或错误类型", "gap", STRICT)
        elif strict and not extra:
            need("strict", "strict", "严格模式的作用与开关", "usage", STRICT)
        if both and has(r"如何开启|怎么启用|how (?:to|do i|can i) (?:enable|activate)", s):
            need("strict", "strict", "严格模式开关", "usage", STRICT)

    roles = (
        alias
        and has(r"校验|验证|输入|validat|input", s)
        and has(r"序列化|输出|导出|serializ|serialis|output|export", s)
    )
    if roles and not has(
        r"优先|priority|wins|preced|generator|validation_alias|serialization_alias|by_alias", s
    ):
        need("Field.alias", "alias_roles", "字段别名在校验和序列化中的作用", "roles", ALIAS)
        if not explicit_dump and not has("默认|default", s):
            return tuple(result.values())

    # Priority, literal validity and explicit exception handling use their own
    # scoped contracts. They must not be answered from ordinary option usage.
    specialized = has(
        r"validation_alias|serialization_alias|alias_priority|alias_generator|优先|冲突|priority|wins|preced|override|field\s*\([^)]*exclude|(?:别名|alias)(?:(?!排除|过滤|去掉|omit|drop|exclude).){0,10}['“\x22]",
        s,
    )
    if (
        not specialized
        and (not (extra or strict) or explicit_dump)
        and not has(r"optional|\bany\b|default_factory|copy_on_model_validation|model_construct", s)
    ):
        export_needs(clause, prior, explicit_dump, alias, need)
    if result and has(r"默认也|默认都|默认.*这样|also .*by default", s) and not has("默认值", s):
        for key, f in list(result.items()):
            if key in FILTERS:
                result[key] = Facet(f.owner, key, f.aspect, "default", f.cue)
    if result and has(
        r"异步|并发|安全性|耗时|性能|加密|签名验证|脱敏|encrypt|redact|security|concurren|thread.safe|performance|async|代码示例|sample code|举例|customi[sz]",
        s,
    ):
        need(
            "限制",
            "qualifier",
            "额外运行条件、示例或定制要求",
            "gap",
            r"异步|并发|性能|sample|代码|custom",
        )
    return tuple(result.values())


def extra_needs(s, context, prior, extra, code, need):
    inherited = prior in EXTRA_TOPICS or has(EXTRA, context)
    if not extra and not (
        inherited
        and (code or has("存|放在|属性|stored|attribute|hold|where|forbid|allow|model_construct", s))
    ):
        return
    if has(r"model_construct", s + " " + context) or prior in ("construct", "constructed_extra"):
        if has("forbid", s) or (
            not has(r"\b(?:allow|ignore)\b", s)
            and (
                has("forbid", context) or prior in ("constructed_extra", "extra_forbid", "extra_code")
            )
        ):
            need("model_construct", "constructed_extra", "免校验构造的额外输入处理", "effect", EXTRA)
        else:
            need("model_construct", "extra_construct", "免校验构造时指定配置的具体效果", "gap", EXTRA)
        return
    if has("dataclass|数据类|typed.?dict", s + context):
        need("extra", "extra_context", "该类型的额外输入规则", "gap", EXTRA)
        return
    if has(r"model_dump|导出|序列化|serializ|export", s) and not has(
        "alias|别名|exclude|排除|过滤|去掉", s
    ):
        need("extra", "extra_output", "额外输入在导出时的具体行为", "gap", EXTRA)
        return
    # A comparison asks for each policy, even when both occur in one clause.
    policies = list(dict.fromkeys(re.findall(r"(?<![a-z_])(?:forbid|allow|ignore)(?![a-z_])", s)))
    # In "does forbid allow unknown fields?" allow is a verb. Require
    # coordination or two explicit assignments before reading a comparison.
    paired = has(
        r"和|与|及|、|对比|比较|区别|分别|相比|[，,/]|\b(?:and|or|vs|versus|compare|between|differ\w*)\b",
        s,
    )
    assigned = re.findall(r"extra\s*=\s*['\x22]?(?:allow|forbid|ignore)", s)
    if len(policies) > 1 and (paired or len(assigned) > 1):
        for option in policies:
            if option == "allow":
                need("extra", "extra_storage", "allow 如何保留并存放额外字段", "location", "allow")
            elif option == "forbid":
                if code:
                    need("extra", "extra_code", "常规模型 forbid 的错误码", "code", ERROR)
                else:
                    need("extra", "extra_forbid", "forbid 如何处理额外字段", "effect", "forbid")
            else:
                need(
                    "extra",
                    "extra_ignore",
                    "常规校验显式设置 extra='ignore' 的行为",
                    "gap",
                    "ignore",
                )
        return
    if code:
        if has("forbid", s) or (
            not has(r"\b(?:allow|ignore)\b", s)
            and (has("forbid", context) or prior in ("extra_forbid", "extra_code"))
        ):
            need("extra", "extra_code", "常规模型 forbid 的错误码", "code", ERROR)
        else:
            need(
                "extra",
                "extra_unknown",
                "未确认所用 extra 配置下的错误码，需明确是否设置 forbid",
                "gap",
                ERROR,
            )
        if has("默认|default", s):
            need("extra", "extra_policy", "模型默认的额外输入策略", "default", EXTRA)
        if not has("哪里|哪[个种]属性|存放|存储|where|stored", s):
            return
    storage = has(
        "存放|存储|存到|存在(?:哪|什么)|保存在哪|保存到|哪[个种]属性|__pydantic_extra__|where|stored|which attribute|what attribute|access",
        s,
    )
    setting = has(
        "设成|设置|设为|配置|需要保留|保留下|怎么保留|如何保留|setting|retain|preserv|keep|how .*allow",
        s + " " + context,
    )
    if storage and has("forbid|ignore|禁止|忽略", s):
        need("extra", "extra", "拒绝或忽略额外输入时的行为", "effect", EXTRA)
        return
    if storage:
        need("extra", "extra_storage", "保留额外数据时的存放位置", "location", EXTRA)
    if not extra or code:
        return
    if has(r"forbid|拒绝|禁止|不允许|reject|disallow", s) and not has(
        "默认|default|ignore|allow.*and|取值", s
    ):
        need("extra", "extra_forbid", "禁止额外输入时的行为", "effect", "forbid")
    elif (
        setting
        and (not storage or has("设置|setting|设成|设为|how .*preserve", s))
        and not has("默认|default|取值|选项|ignore|忽略|forbid", s)
    ):
        need("extra", "extra_setting", "保留额外数据的配置", "setting", EXTRA)
    elif not storage:
        need("extra", "extra", "额外字段的默认行为和策略", "effect", EXTRA)


def interaction_only(op):
    """A negated relation between options has no field operation to resolve."""
    if op.target != "scope" or op.action or not op.negation or value_targets(op.fragment):
        return False
    if has(r"字段|属性|`|['\x22_]|\b(?:fields?|keys?)\b", op.fragment):
        return False
    subject = r"\b(?:options|settings|flags|parameters)"
    return bool(has(rf"{subject}\s+{re.escape(op.negation)}\s+interact\s*$", op.fragment))


def export_needs(clause, prior, explicit_dump, alias, need):
    s = clause.lower()
    filtering = has(FILTER, s)
    preserving = has(KEEP, s)
    selection = has(SELECT, s)
    export_context = (
        explicit_dump
        or has(
            r"输出|导出|序列化|dump|export|serializ|serialis|by_alias|按别名|by alias|alias keys|保留别名",
            s,
        )
        or (alias and filtering)
        or prior in OPTIONS
        or prior == "dict"
    )
    if preserving and any(has(p, s) for p, _ in FILTERS.values()):
        export_context = True
    if not (filtering or selection or ((preserving or alias) and export_context)):
        return
    if selection and not export_context and not has("include|导出|指定字段|字段集合", s):
        selection = False
        if not filtering:
            return
    if not export_context and not selection and not any(has(p, s) for p, _ in FILTERS.values()):
        return
    if has(
        r"\bdict\s*\(\s*\w+|dict\s*(字段|类型|field)|(?:schema|模型)生成失败|error code|错误码", s
    ):
        return
    # "include" and "exclude" can be verbs. A field subset and a value
    # filter are independent dimensions. Never infer a precedence question
    # just from co-occurrence. Bare selector pairs still require evidence.
    pair = selection and has(r"(?<![a-z_])exclude(?![a-z_])", s)
    if pair and not any(has(pattern, s) for pattern, _ in FILTERS.values()):
        need(
            "export",
            "selector_pair",
            "同时指定 include 和 exclude 的具体字段选择结果或优先级",
            "gap",
            r"exclude",
        )
        return
    default = has(
        r"默认(?!值|为值)|是否默认|(?:未传|不传)(?!入)(?:参|任何|选项|标志|开关| exclude)|by default|default behavio|default (?:to|value of)|without (?:any )?(?:flags|options|arguments)",
        s,
    )
    if alias and export_context:
        key = (
            "enable_alias" if has(r"force|enable|开启|启用", s) and not default else "export_alias"
        )
        need("export", key, "按别名导出的默认值和开关", "default" if default else "setting", ALIAS)
    if selection and not (selection[0] == "指定字段" and filtering):
        need("export", "include", "选择导出字段", "setting", SELECT)
    if has(r"递归|子模型|recursive|sub.?models?", s) and export_context:
        need("export", "export", "嵌套导出", "effect", "递归|子模型|recursive|sub")
    interaction = has("保证|相互作用|一起.*(?:冲突|保证)|guarantee|interact|precedence|which wins", s)
    if interaction:
        need("export", "interaction", "这些选项组合后的相互作用", "gap", FILTER)
    if has(r"顺序|sort order|key order|order of|排序|例外|除了|except for|unless|冲突|优先级", s):
        need(
            "export",
            "interaction",
            "所问的顺序、冲突或例外条件",
            "gap",
            r"顺序|order|排序|例外|除了|except|unless|冲突|优先级",
        )
    if (
        selection
        and alias
        and has(r"还是|or (?:the )?(?:alias|field)|which names?|哪些名|该传.*名", s)
    ):
        need("export", "selection_keys", "选择器接收原字段名还是别名", "gap", SELECT)
    if not filtering and not preserving:
        return
    if has(r"空字符串|空列表|空字典|零值|负数|空白|空数组|empty|zero|negative|blank", s):
        need("export", "unknown_filter", "额外的值过滤条件与 None 不等价", "gap", FILTER)
    ops = list(operations(clause))
    if interaction:
        # Only the dedicated interaction gap owns this fragment. Keep independent filters.
        ops = [op for op in ops if not interaction_only(op)]
    keep = {o.target for o in ops if o.direction == "keep" and o.target != "field"}
    drop = {o.target for o in ops if o.direction == "drop" and o.target != "field"}
    retained = [o for o in ops if o.direction == "keep"]
    if retained:
        labels = "、".join(dict.fromkeys(describe(o) for o in retained))
        message = f"如何在这些导出条件下保留{labels}"
        if "none" in keep and any(
            o.direction == "drop"
            and o.target == "exclude_defaults"
            and not re.search(r"默认值 -?\d", describe(o))
            for o in ops
        ):
            message += (
                "。当字段的默认值是 None 时，按默认值过滤会与保留 None 冲突，请先确认字段默认值"
            )
        elif "none" in drop and "exclude_unset" in keep:
            message += "。未设置的字段若取值为 None，也会被按值过滤"
        if keep & drop:
            message += "。同一对象同时要求保留与排除，请确认方向"
        need("export", "preserve", message, "gap", KEEP, cue=labels)

    excluded = list(
        dict.fromkeys(o.text for o in ops if o.target == "field" and o.direction == "drop")
    )
    unknown = [o.text for o in ops if o.direction == "unknown"]
    # An unbound phrase cannot justify even an otherwise recognized drop
    # on the same target. Other independent targets remain answerable.
    uncertain = [o.fragment for o in ops if o.target == "scope"]
    for fragment in uncertain:
        drop.difference_update(value_targets(fragment))
        excluded = [
            name for name in excluded
            if not re.search(rf"(?<![a-zA-Z0-9_]){re.escape(name)}(?![a-zA-Z0-9_])", fragment)
        ]
    if excluded:
        overlap = set(excluded).intersection(o.text for o in retained)
        if (
            overlap
            or (selection and selection[0] != "指定字段")
            or default
            or has(r"嵌套|nested|子模型", s)
        ):
            why = "保留与排除冲突" if overlap else "指定范围或默认行为下的排除效果"
            need(
                "export", "field_scope", "字段 " + "、".join(excluded) + " 的" + why, "gap", FILTER
            )
        else:
            need(
                "export",
                "exclude_fields",
                "按字段名排除 " + "、".join(excluded),
                "setting",
                FILTER,
                cue=",".join(excluded),
            )
    if unknown:
        prompt = (
            "未核实以下片段的操作方向或对象，请确认要保留还是排除："
            if uncertain else "未确定以下字段的操作或范围："
        )
        need(
            "export",
            "unknown_filter",
            prompt + "、".join(unknown),
            "gap",
            FILTER,
        )
    if filtering and not ops:
        need("export", "unknown_filter", "要过滤的字段或值的具体条件", "gap", FILTER)
    for key in FILTERS:
        if key in drop - keep:
            pattern, label = FILTERS[key]
            need("export", key, label, "default" if default else "setting", pattern)
