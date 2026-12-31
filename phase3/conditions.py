"""Classify requested behavior before looking up documentation.
Conditions can veto a general definition. No condition match means an open
request, never implicit permission to answer just from the API spelling.
"""

import re
from phase3.intents import Task, names
from phase3.facets import OPTIONS as OUTPUT_OPTIONS


def bind_facets(req, route, previous):
    from dataclasses import replace

    s = req.clause
    tasks = []
    # One capability covers both filters when the premise is already given.
    pair = (
        {f.subject for f in req.facets} == {"exclude_defaults", "none"}
        and all(f.mode == "setting" for f in req.facets)
        and route.get("target") == "2"
        and re.search(r"同时|together|both", s, re.I)
    )
    if pair:
        paired = check_scope(
            [
                Task(
                    "rule",
                    "exclude_pair",
                    s,
                    aspect="同时排除 None 和默认值",
                    owner="export",
                    mode="setting",
                )
            ],
            s,
            route,
            previous,
        )
        if paired[0].kind == "rule":
            return paired
    fields = next(
        (tuple(f.cue.split(",")) for f in req.facets if f.subject == "exclude_fields"), ()
    )
    allowed_fields = fields
    if any(f.subject in ("unknown_filter", "preserve") for f in req.facets):
        from phase3.export_ops import scoped_field_names

        allowed_fields += tuple(scoped_field_names(s))
    for f in req.facets:
        key = f.subject
        mode = f.mode
        aspect = f.aspect
        reason = None
        if mode == "gap":
            reason = aspect
        elif key == "schema_alias" and route.get("target") == "2":
            reason = "V2 JSON Schema 的默认键名是否使用别名，不能用 model_dump 的行为证明"
        elif (
            key in {"exclude_defaults", "none", "exclude_unset"}
            and mode == "default"
            and route.get("target") == "2"
        ):
            reason = f"V2 未传参数时是否{aspect}，显式设置示例不足以确认默认行为"
        elif key == "extra_code" and route.get("target") == "1":
            reason = "V1 的额外输入错误码，不能套用 V2 的错误类型"
        elif key == "alias_roles" and route.get("target") == "1":
            reason = "V1 别名在校验和序列化中的适用范围"
        t = Task(
            "gap" if reason else "rule",
            key,
            s,
            aspect=reason or aspect,
            owner=f.owner,
            mode=mode,
            operands=fields if key == "exclude_fields" else (),
        )
        scoped = check_scope([t], s, route, previous, allowed_fields)[0]
        if scoped != t:
            scoped = replace(scoped, aspect=aspect + "，" + scoped.aspect, owner=f.owner, mode=mode)
        tasks.append(scoped)
    return tasks


def conditions(s, prior, context, route):
    def has(pattern):
        return re.search(pattern, s, re.I)

    def task(key, intent, kind="rule", operands=()):
        return Task(kind, key, s, aspect=intent, operands=tuple(operands))

    def gap(obj, reason):
        return [task(obj, reason, "gap")]

    keys = names(s)
    obj = next((k for k in keys if "_" in k), keys[0] if keys else prior or s)
    moving = route["kind"] in ("forward", "reverse")
    compare = route["kind"] == "compare"
    if has(r"失败|报错原因|为什么.*报错|why .*fail|debug|troubleshoot") and not has(
        r"\w+Error|Traceback|error code|错误码"
    ):
        return [task("input", "缺少输入、声明和报错", "diagnose")]
    if has(
        r"异步|并发|线程|性能|加密|安全性|timeout|\b(?:async|concurren\w*|thread.safe|performance|security)\b"
    ):
        return [task(obj, "特殊运行条件", "open", keys or [obj])]
    if has(r"SDK|怎么选|which version should|handle a value"):
        return [task("requirements", "请补充目标类型、校验模式或依赖与项目要求。", "clarification")]
    if has(r"代码示例|举例|sample code|example|traceback|自定义(?!根模型)|customi[sz]"):
        return [task(obj, "额外条件或示例", "open")]
    matched = specific(s, prior, context, task, gap)
    if matched:
        return matched
    if has(r"dict\s*(字段|类型|field|type)|字典字段"):
        if has(r"列表|迭代|元组|键值|pair|list|iterable|tuple"):
            return [task("dict_input", "键值对迭代输入")]
        if has(r"报错|error"):
            return [task("input", "缺少输入、声明和报错", "diagnose")]
    if has(r"__post_init__"):
        return [task("post", "数据类校验顺序")]
    if has(r"__pydantic_model__|dataclass.*(?:schema|TypeAdapter)"):
        return [task("dataclass", "数据类替代")]
    if has("TypeError") and has("校验器|验证器|validator"):
        return [task("type_error", "异常包装")]
    if has("allow_reuse"):
        return [task("reuse", "复用参数迁移")]
    if has("arbitrary_types_allowed") and ("root" in prior.lower() or has("root|根模型")):
        return [task("root_config", "根模型配置支持")]
    if has("__root__") and moving:
        return [task("root_type", "根模型替代类型")]
    if prior == "from_orm" and has("enable|setting|配置|开启"):
        return [task("attr_setting", "对象读取开关")]
    if has(r"numbers?.*strings?|数值.*字符串") and has("coerc|转换"):
        return [task("coercion", "数字转字符串")]
    if re.search(r"typedDict|__pydantic_config__", context + " " + s, re.I) and has("config|配置"):
        return [task("typed_config", "配置属性")]
    if has("ValidationError") and has(r"文本|日志|readable|str\("):
        return [task("exception_text", "异常文本")]
    if has("immutable|reassign|禁止赋值|重新赋值|不可变") and has("frozen|allow_mutation|model|模型"):
        return [task("immutable", "模型赋值开关")]
    if (
        re.search("model_config", context + " " + s, re.I)
        and has("wins|继承|冲突|override")
        and re.search("parent|inherit|父类|基类", s + context, re.I)
    ):
        return [task("parents", "多基类配置优先级")]
    if compare and re.search(r"\bAny\b", s + context) and has("默认|None|default"):
        return [task("any", "隐式默认值")]

    # Technical spelling is preserved for migrations. Normalize topic mentions
    # only here, after the independent list of requests exists.
    if has(r"always\s*=\s*true") or (
        has(
            r"单[个一]|某个字段|单独|(?:single|one|specific|individual|per)[ -]field|just (?:a|this) field"
        )
        and (
            prior in ("validate_all", "validate_default", "defaults")
            or has(r"validate_(?:default|all)|默认值|default value")
        )
    ):
        return [task("field_default", "单字段默认值校验")]
    if has(
        r"validate_(?:all|default)|默认值.*(?:校验|验证)|(?:校验|验证).*默认值|validat\w* (?:the )?default"
    ):
        return [task("defaults", "默认值校验")]
    if has(r"default_factory"):
        return [task("factory", "默认工厂的输入")]
    if not has("alias|别名|factory") and has(
        r"(?:default|默认值).{0,15}['\"“]|string .*field default"
    ):
        return [task("string_default", "普通字符串默认值")]
    if has(r"必填|required field"):
        return [task("required", "字段必填")]
    if has("version") and has("校验字段") and has("['\"]"):
        return [task("string_input", "校验字符串字段")]
    if has(r"(?:error code|错误码|异常码|exception type)"):
        return [task("le" if has(r"\ble\s*=") else obj, "异常条件", "open")]
    if (has("报错|error|提示|错误") and has(r"含义|意思|表示|mean|what is|what does")) or (
        "_" in obj and has(r"表示什么|mean\b")
    ):
        return [task(obj, "异常定义", "error_definition")]

    if has(r"(?:json[ _-]?)?schema(?!_)|草案|draft"):
        if has("optional") and has("null"):
            return [task("schema_optional", "可空表示")]
        if has(r"by_alias|别名|alias"):
            return [task("schema_alias", "Schema 键名")]
        if has(r"^.*(?:约束|constraint)") and prior in ("le", "lt", "gt", "ge"):
            return [task(prior, "约束在 Schema 中的属性", "definition")]
        if has("默认|标准|版本|draft|standard|default|2020-12|草案"):
            return [task("schema", "默认草案")]
        if has("生成|导出|获取|generate|export"):
            return [task("schema_export", "生成方法")]
        return []

    if has(r"alias|别名"):
        facets = aliases(s, prior, has, task, gap)
        if has(r"递归|子模型|recursive|sub.?models?") and has("model_dump|dict|导出|export|dump"):
            return [task("export", "嵌套导出"), task("export_alias", "导出时的别名开关")]
        if facets and has("exclude_none|omit None|排除空值|排除 None"):
            return facets + [task("none", "排除 None")]
        return facets
    if has(r"update\b|更新数据|更新值|更新参数") and (has("copy|拷贝|复制") or "copy" in prior):
        depth = (
            [task("copy", "复制深度")] if has("深拷贝|浅拷贝|深复制|浅复制|shallow|deep") else []
        )
        if has(r"validat|校验|验证|检查"):
            return depth + gap("model_copy", "update 示例未说明传入数据是否经过校验")
        return depth + [task("model_copy", "更新参数", "open")]
    if has(r"\bdict\s*\(\s*\w+"):
        return [task("iteration", "内置 dict 转换")]

    if has(r"dict\(\)|model_dump\b|递归|嵌套|recursive|nested") and not has("copy|复制|拷贝"):
        if has(r"递归|嵌套|子模型|recursive|nested|sub.?models?|rootmodel"):
            return [task("export", "嵌套导出")]
        if has("参数|argument|json|默认|default|能|是否|can|why|how"):
            return []
        if has("what does|作用|做什么"):
            return [task("export", "模型字典导出")]
    if has(r"deep|shallow|深拷贝|浅拷贝|深复制|浅复制|深浅") or (
        has(r"(?:model_)?copy\b|拷贝|复制") and has("by default|默认|what does|深|浅")
    ):
        if has("whether.*valid|验证|校验|custom|自定义|耗时|速度|thread|hash|frozen"):
            return []
        return [task("copy", "复制深度")]
    if compare:
        if has(r"serializ|导出|序列化|区别|差异") and not has("None|键|keys?|字段|嵌套"):
            return [task("serialization", "版本间导出入口")]
        if has("for validation|校验入口"):
            return [task("validation", "版本间校验入口")]
        return []
    if has("限制.*字段|字段.*限制"):
        return [task("limits", "字段限制")]
    if has(r"校验请求|请求.*如何校验|如何校验$|怎么校验字段") and not has(
        r"自定义|严格|额外|报错|失败"
    ):
        return [task("validation", "校验入口")]
    if has("Optional") and has("none|required|省略|空|默认"):
        return [task("optional", "可空与必填")]
    if has(r"max_digits|decimal_places") and has("count|zero|计入|计算|位数|零"):
        return [
            task("max_digits" if has("max_digits") else "decimal_places", "计数规则", "definition")
        ]
    if has("frozen") and has("hash|哈希"):
        return [task("frozen", "可哈希条件", "definition")]
    if has("model_post_init") and has("after|before|前|后|执行"):
        return [task("model_post_init", "执行时间", "definition")]
    if (
        has(r"^(?:what is|define|解释|什么是)")
        and len(keys) == 1
        and not has("when|if |under| with |在|能否")
    ):
        return [task(keys[0], "原文释义", "definition")]
    return []


def aliases(s, prior, has, task, gap):
    if (
        has("alias_generator|别名生成")
        and has("父|parent|inherit|base model|基类")
        and has("覆盖|优先|override|preced|win|priority")
    ):
        return [task("parent_alias", "父字段显式别名与子类生成器")]
    if has("优先|覆盖|preced|priority|wins"):
        operands = re.findall(
            r"(?<!\w)(?:validation_alias|serialization_alias|alias)(?![a-z_])", s, re.I
        )
        if "alias" in operands and len(set(operands)) > 1:
            return [task("alias_priority", "别名优先级", operands=operands)]
        return []
    if has(
        r"""(?:\balias\b|别名).{0,22}["'“‘][^"'”’\n]+["'”’]|["'“‘][^"'”’\n]+["'”’].{0,20}(?:alias|别名)"""
    ):
        if has(r"(?:字段)?别名为.+如何处理") and not has("能否|可以|允许"):
            return [task("alias", "已指定别名的使用")]
        return gap("alias", "示例中的其他别名不足以确认所问字面量是否合法")
    if has(r"validation_alias") and has(r"导出|序列化|dump|serializ|export"):
        return [task("validation_only", "校验别名与导出")]
    if has(
        "alias_generator|alias_priority|嵌套|nested|recur|冲突|duplicate|别名为空|collision|integer|数字"
    ):
        return []
    if has("force|enable|如何.*(?:启用|开启|使用)|怎么.*(?:启用|开启|使用)") and not has(
        "default|默认"
    ):
        return [task("enable_alias", "启用序列化别名")]
    if has(r"by_alias|保留别名|导出|默认|序列化|model_dump|default|serializ|dump|export|force"):
        return [task("export_alias", "导出时的别名开关")]
    if has(r"validation_alias|serialization_alias|什么是|作用|what is|区别"):
        return [task("alias", "别名作用域")]
    return []


# A predicate may be valid for one callable and inapplicable for another.
# A mentioned argument outside its evidence contract must remain visible.
EXPORT = OUTPUT_OPTIONS | {"validation_only"}

OPTIONS = {
    "model_dump",
    "by_alias",
    "validation_alias",
    "serialization_alias",
    "exclude_defaults",
    "exclude_none",
    "exclude_unset",
    "model_copy",
}


def check_scope(tasks, s, r, previous, fields=()):
    def gap(name, reason):
        return Task("gap", name, s, aspect=reason)

    results = []
    obj = set(re.findall(r"(?<![a-z_])(?:model_[a-z_]+|copy|dict|json|schema)(?![a-z_])", s, re.I))
    obj = {x.lower() for x in obj}
    explicit = set(k.lower() for k in names(s) if "_" in k)
    for t in tasks:
        key = t.subject
        if t.kind != "rule":
            results.append(t)
            continue
        candidate = t
        if key in EXPORT or key == "copy":
            allowed = {"model_copy", "copy"} if key == "copy" else {"model_dump", "dict"}
            if (
                (obj and obj.isdisjoint(allowed))
                or explicit - OPTIONS - {name.lower() for name in fields}
                or (not obj and previous in {"copy", "model_copy"} and key in EXPORT)
            ):
                candidate = gap(key, "相关规则不覆盖所问方法或参数")
            if r["kind"] == "single" and (
                r["target"] == "1"
                and obj & {"model_dump", "model_copy"}
                or r["target"] == "2"
                and obj & {"copy", "dict"}
                and re.search(r"(?<![a-z_])(?:copy|dict)\s*\(", s)
            ):
                candidate = gap(key, "未确认所选快照支持这一旧名或新名的行为")
        results.append(candidate)
    return results


def specific(s, prior, context, task, gap):
    """Check interacting settings and inherit only predicates licensed by the antecedent."""
    local = s.lower()
    scope = " ".join([context, prior, s]).lower()

    def has(p):
        return re.search(p, local)

    def mentions(p):
        return re.search(p, scope)

    priority = has("优先|冲突|覆盖|wins?|preced|priority|override")
    if mentions(r"field\s*\([^)]*exclude\s*=\s*true") and has("include|包含|导出|排除|exclude"):
        return [task("field_exclude", "字段级排除优先级")]
    if has(r"include\b") and has(r"优先|冲突|priority|precedence|wins?|override"):
        return gap("include", "普通字段选择示例不能证明两种选择条件冲突时的优先级")
    if mentions("model_construct") or prior == "construct":
        if has("extra|多余|额外"):
            if mentions("forbid"):
                return [task("constructed_extra", "免校验构造与额外字段")]
            return [task("model_construct", "免校验构造与额外字段", "open")]
        if has("跳过|绕过|执行|验证|校验|validat"):
            return [task("model_construct", "构造时的校验", "definition")]
    if priority and has("别名|alias|input|output|输入|导出"):
        if (
            mentions(r"config\.fields")
            and mentions("field")
            and not mentions("子类|父类|inherit|parent")
        ):
            return [task("alias_order", "同级别名优先级")]
        if mentions("validation_alias") and has(r"input|输入") and not has("output|输出"):
            return [task("input_alias", "输入优先级")]
        if (
            mentions("serialization_alias|input_alias")
            and has("output|输出")
            and not has("input|输入")
        ):
            return [task("output_alias", "输出优先级")]
    if has("copy_on_model_validation") and has("none|shallow|deep"):
        return [task("copy_validation", "校验时模型复用")]
    if has("default_factory") and has(r"\bdefault\b|同时|互斥|together|both"):
        return [task("factory_choice", "默认值来源互斥")]
    if mentions("factory") and has(
        "顺序|先后|排在|后面|前面|later|earlier|already|order|before|after"
    ):
        return [task("factory_order", "可访问的数据范围")]
    if mentions("copy|复制|拷贝"):
        if has("副本|独立|independent|new reference") and has("内层|嵌套|对象|nested|submodel"):
            return [task("copy_nested", "嵌套对象独立性")]
        if has(r"更改|改掉|更新|update\b|replace|change") and not has(
            r"校验|验证|validat|deep|浅|深|拒绝|拒收|类型|unknown|error"
        ):
            return [task("copy_update", "复制时修改字段")]
    if prior == "iteration" and has("model_dump") and has("what about|how about|呢"):
        return [task("export", "嵌套导出")]
    if has("schema_extra") and has("callable|函数|dict|字典"):
        return [task("schema_extra", "可接受的配置类型", "definition")]
    if has("schema|模式") and has(r"max_length|min_length|multiple_of|\b(?:lt|le|gt|ge)\b"):
        return [
            task(k, "约束的模式属性", "definition")
            for k in dict.fromkeys(
                re.findall(r"max_length|min_length|multiple_of|\b(?:lt|le|gt|ge)\b", local)
            )
        ]
    if has("model_json_schema") and has("返回|return") and not has("upload|扩展|设置|custom|hook"):
        return [task("model_json_schema", "方法返回值", "definition")]
    if mentions(r"optional\[str\]\s*=\s*none|optional_omit"):
        opts = []
        if has("省略|omit|leave .*out|required"):
            opts.append(task("optional_omit", "省略字段"))
        if has("显式|explicit|pass none"):
            opts.append(task("optional_null", "显式空值"))
        if opts:
            return opts
    return []
