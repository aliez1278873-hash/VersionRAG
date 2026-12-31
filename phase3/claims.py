"""Direct answers limited to the snapshot, owner and question type."""

from phase3.proofs import fact, FIELDS, MODELS, CONFIG, SERIAL, EXPORT


CLAIMS = {
    "2:exclude_fields": fact(
        "若这些名称是模型的顶层字段名，可以用 model_dump(exclude={fields}) 排除。这里按名称选择，不按字段值判断。",
        (SERIAL, "methods support `include` and `exclude` arguments", 2),
        (SERIAL, "print(m.model_dump(exclude={'foo', 'bar'}))", 2),
    ),
    "1:exclude_fields": fact(
        "若这些名称是模型的顶层字段名，可以用 dict(exclude={fields}) 排除。",
        (EXPORT, "## `model.dict(...)`::* `exclude`: fields to exclude", 1),
    ),
    "2:extra_policy": fact(
        "V2 默认忽略未识别的额外字段。", (MODELS, "By default, Pydantic models won't error", 1)
    ),
    "1:extra_policy": fact("V1 默认忽略额外属性。", (CONFIG, "**`extra`**", 5)),
    "1:extra_forbid": fact("V1 采用 forbid 时，额外属性会导致校验失败。", (CONFIG, "**`extra`**", 5)),
    "2:extra_code": fact(
        "V2 常规模型校验时，extra='forbid' 遇到多余输入会产生 extra_forbidden。可从捕获的 ValidationError 的 errors()[0]['type'] 查看示例中的错误码。",
        ("2/validation_errors", "## `extra_forbidden`", 3),
        ("2/validation_errors", "## `extra_forbidden`::    Model(x='test', y='test')", 4),
    ),
    "2:extra_forbid": fact(
        "常规模型设置 extra='forbid' 后，多余字段不被允许，会引发校验错误。",
        (MODELS, "If you want this to raise an error", 2),
    ),
    "2:extra_setting": fact(
        "要保留额外输入，在模型配置设置 extra='allow'。",
        (MODELS, "To instead preserve any extra data", 1),
    ),
    "2:extra_storage": fact(
        "配置 extra='allow' 时，额外字段保存在模型的 __pydantic_extra__ 属性中。",
        (MODELS, "To instead preserve any extra data", 2),
    ),
    "2:strict_inputs": fact(
        "V2 严格模式下两种输入的转换规则并不完全相同。对多数类型，Python 输入要求对应类型的实例。JSON 有较宽松的情形，例如 UUID 字段可以接受 JSON 中合法的 UUID 字符串，而直接传入 Python 字符串不行。",
        ("2/strict_mode", "For most types, when validating data from python", 3),
        ("2/strict_mode", "Note that we are looser when validating data", 2),
    ),
    "2:alias_roles": fact(
        "普通 Field(alias=...) 同时作用于校验与序列化。validation_alias 和 serialization_alias 分别只作用于相应环节。是否实际以别名导出还取决于导出开关。",
        (FIELDS, "The `alias` parameter is used for both", 3),
        (FIELDS, "Note that the `by_alias` keyword", 4),
    ),
    "1:extra_setting": fact(
        "在 V1 设置 extra='allow' 会将额外属性赋给模型。", (CONFIG, "**`extra`**", 5)
    ),
    "1:extra_storage": fact(
        "V1 的 allow 将额外属性赋给模型，按额外属性名访问。", (CONFIG, "**`extra`**", 5)
    ),
}
