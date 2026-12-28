"""Closed set of source-backed propositions, independent of LLM output.

Only a rule can choose a proposition. Pinned documents supply the exact
passage, link and edition. An incomplete or non-unique anchor fails closed.
"""

from dataclasses import dataclass
from pathlib import Path
import re

from phase3.resources import digest, read

MANIFEST = Path("corpus/manifest.json")
PIN = "110a8974f464ee74ee82a4976d346ac88525cded5d2a612bfae84e8cffbb9e45"
MIG = "2/migration"
FIELDS = "2/fields"
MODELS = "2/models"
EXPORT = "1/exporting_models"
SERIAL = "2/serialization"
CONFIG = "1/model_config"


class InvalidSource(RuntimeError):
    pass


def documents():
    if digest(MANIFEST.read_bytes()) != PIN:
        raise InvalidSource("Unexpected snapshot manifest")
    return {d["version"] + "/" + Path(d["path"]).stem: d for d in read(MANIFEST)}


def source(doc):
    raw = Path(doc["path"]).read_bytes()
    if digest(raw) != doc["content_hash"]:
        raise InvalidSource(doc["path"])
    return raw.decode().splitlines(True)


def excerpt(doc, rows, a, b):
    if not 1 <= a <= b <= len(rows):
        raise InvalidSource(doc["path"])
    return dict(
        path=doc["path"],
        tag=doc["tag"],
        version=doc["version"],
        start=a,
        end=b,
        text="".join(rows[a - 1 : b]),
        url=f"{doc['source_url']}#L{a}-L{b}",
    )


def locate(doc, anchor, size=1):
    rows = source(doc)
    section, _, literal = anchor.rpartition("::")
    active = not section
    hits = []
    for i, row in enumerate(rows, 1):
        if section and row.startswith("## "):
            active = section == row.strip()
        if active and literal in row:
            hits.append(i)
    if len(hits) != 1:
        raise InvalidSource(anchor)
    return excerpt(doc, rows, hits[0], hits[0] + size - 1)


@dataclass(frozen=True)
class Fact:
    text: str
    # document, unique literal in first line, number of lines
    anchors: tuple

    def bind(self, docs):
        return dict(
            statement=self.text, sources=[locate(docs[d], a, n) for d, a, n in self.anchors]
        )


def fact(text, *spans):
    return Fact(text, spans)


# These are scoped documentation summaries. A new snapshot requires review.
FACTS = {
    "1:required": fact(
        "V1 可仅声明字段的类型注解，或把省略号 ... 作为值来要求传入。可空字段需注意 Optional 的独立规则。",
        ("1/models", "To declare a field as required", 2),
        ("1/models", "If you want to specify a field that can take", 2),
    ),
    "2:required": fact(
        "V2 的必填字段不提供默认值。例如只声明类型注解。用 ... 强调必填并不推荐。",
        (MODELS, "To declare a field as required", 2),
        (MODELS, "Here `a`, `b` and `c` are all required", 3),
    ),
    "dict_input": fact(
        "V2 的 dict 类型字段不再接受键值对的可迭代对象，空列表也不能通过该校验。",
        (MIG, "Iterables of pairs (which include empty iterables)", 1),
    ),
    "schema": fact(
        "V2 默认生成的 JSON Schema 采用 Draft 2020-12，带有一些 OpenAPI 扩展。",
        (MIG, "The JSON schema we generate by default now targets", 1),
    ),
    "reuse": fact(
        "迁移至 V2 时，绝大多数情况下可以直接删除 allow_reuse=True 这个关键字参数。",
        (MIG, "In nearly all cases, if you were using", 2),
    ),
    "dataclass": fact(
        "V2 的 Pydantic dataclass 移除了 __pydantic_model__。需要验证或生成 JSON Schema 时用 TypeAdapter 包装，再调用其方法。",
        (MIG, "Pydantic dataclasses no longer have an attribute", 6),
    ),
    "post": fact(
        "Pydantic dataclass 的 __post_init__ 在 V1 于校验前调用，在 V2 改为校验后调用。",
        (MIG, "The `__post_init__` in Pydantic dataclasses", 1),
    ),
    "type_error": fact(
        "校验器中抛出的 TypeError 以前会被包装成 ValidationError，V2 不再做这种转换。",
        (MIG, "Previously, when raising a `TypeError`", 7),
    ),
    "union": fact(
        "V2 的 Union 会尽可能保留输入类型。可用 Field(union_mode='left_to_right') 恢复 V1 的从左到右、无此短路的行为。",
        (MIG, "While union types will still attempt", 2),
        (MIG, "To revert to the non-short-circuiting", 1),
    ),
    "optional": fact(
        "V1 的 Optional 注解本身会带来隐式 None 默认值。V2 中只注解 Optional[T] 而不设默认值时仍须传入，可以传 None。显式设为 = None 后才可省略该示例字段。",
        (MODELS, "In Pydantic V1, fields annotated", 3),
        (MIG, "A field annotated as `typing.Optional[T]`", 5),
        (MIG, "`f4: Optional[str] = None`", 1),
    ),
    "validator": fact(
        "V2 弃用了 @validator，建议改用 @field_validator。后者没有 each_item，容器元素校验要标注在类型参数上。",
        (MIG, "* `@validator` has been deprecated", 6),
    ),
    "root_validator": fact(
        "V2 弃用了 @root_validator，建议改用 @model_validator。某些情形会收到模型实例而非字典。",
        (MIG, "* `@root_validator` has been deprecated", 5),
    ),
    "from_orm": fact(
        "V2 弃用 from_orm。可以设置 from_attributes=True 后使用 model_validate。",
        (MIG, "* The `from_orm` method has been deprecated", 2),
    ),
    "1:optional": fact(
        "V1 用 Optional 并以 ... 标注可表示允许 None 但必须提供的字段。",
        ("1/models", "If you want to specify a field that can take", 2),
    ),
    "parse_raw": fact(
        "V2 弃用了 parse_raw 和 parse_file。JSON 可用 model_validate_json，其他格式自行加载后传给 model_validate。",
        (MIG, "* Some of the built-in data-loading functionality", 2),
    ),
    "2:export": fact(
        "V2 的 model_dump() 通常递归地把子模型转为字典。RootModel 及其子类直接导出 root 值，不包一层字典。",
        (SERIAL, "## `model.model_dump(...)`", 11),
    ),
    "1:export": fact(
        "V1 的 model.dict() 会递归地把子模型转为字典。", (EXPORT, "## `model.dict(...)`", 3)
    ),
    "1:iteration": fact(
        "V1 用 dict(model) 或直接迭代时得到原始字段值，子模型不会转换成字典。",
        (EXPORT, "*pydantic* models can also be converted", 3),
    ),
    "2:iteration": fact(
        "V2 用 dict(model) 或直接迭代时得到原始字段值，子模型不会转换成字典。",
        (SERIAL, "Pydantic models can also be converted to dictionaries using", 3),
    ),
    "1:copy": fact(
        "V1 的 copy() 默认 deep=False，要深复制就传 deep=True。",
        (EXPORT, "## `model.copy(...)`", 1),
        (EXPORT, "* `deep`: whether to make a deep copy", 1),
    ),
    "2:copy": fact(
        "V2 的 model_copy() 默认为浅复制。需要深复制时传 deep=True。",
        (MODELS, "Returns a copy (by default, shallow copy)", 1),
        (SERIAL, "print(id(m.bar) == id(m.model_copy().bar))", 6),
    ),
    "1:alias": fact(
        "V1 导出字典时 by_alias 默认为 False。设为 True 才使用字段别名作为键。",
        (EXPORT, "## `model.dict(...)`", 1),
        (EXPORT, "## `model.dict(...)`::* `by_alias`:", 1),
    ),
    "1:exclude_unset": fact(
        "V1 在 dict() 中使用 exclude_unset=True 排除创建时没有显式设置的字段，默认为 False。",
        (EXPORT, "## `model.dict(...)`", 1),
        (EXPORT, "## `model.dict(...)`::* `exclude_unset`:", 2),
    ),
    "1:exclude_defaults": fact(
        "V1 的 dict(exclude_defaults=True) 排除与默认值相等的字段，即使显式设置了该值。",
        (EXPORT, "## `model.dict(...)`", 1),
        (EXPORT, "## `model.dict(...)`::* `exclude_defaults`:", 2),
    ),
    "2:exclude_unset": fact(
        "V2 示例使用 model_dump(exclude_unset=True) 排除未在构造时设置的字段。",
        (SERIAL, "print(person.model_dump(exclude_unset=True))", 1),
        (SERIAL, "`age` excluded from the output because `exclude_unset`", 1),
    ),
    "2:exclude_defaults": fact(
        "V2 示例使用 model_dump(exclude_defaults=True) 排除取值等于默认值的字段。",
        (SERIAL, "print(person.model_dump(exclude_defaults=True))", 1),
        (SERIAL, "`age` excluded from the output because `exclude_defaults`", 1),
    ),
    "1:none": fact(
        "V1 用 model.dict(exclude_none=True) 排除值为 None 的字段，默认不排除。",
        (EXPORT, "## `model.dict(...)`", 1),
        (EXPORT, "## `model.dict(...)`::* `exclude_none`: whether fields which are equal", 2),
    ),
    "2:none": fact(
        "V2 的 model_dump(exclude_none=True) 会排除值为 None 的字段。",
        (SERIAL, "print(person.model_dump(exclude_none=True))", 1),
        (SERIAL, "`age` excluded from the output because `exclude_none`", 1),
    ),
    "1:defaults": fact(
        "V1 的 validate_all 控制字段默认值校验，默认 False。", (CONFIG, "**`validate_all`**", 2)
    ),
    "2:defaults": fact(
        "V2 默认不校验默认值，可设置字段参数 validate_default=True 或启用同名配置。",
        (FIELDS, "By default, Pydantic will *not* validate", 3),
        (FIELDS, "Field(default='twelve', validate_default=True)", 1),
    ),
    "1:extra": fact(
        "V1 的 extra 默认 ignore。forbid 拒绝额外属性，allow 将其赋给模型。",
        (CONFIG, "**`extra`**", 5),
    ),
    "2:extra": fact(
        "V2 默认忽略未识别字段。设置 extra='forbid' 可报错，extra='allow' 可将多余数据保留在 __pydantic_extra__。",
        (MODELS, "By default, Pydantic models won't error", 1),
        (MODELS, "If you want this to raise an error", 2),
        (MODELS, "To instead preserve any extra data", 2),
    ),
    "2:strict": fact(
        "V2 严格模式减少类型强制转换。可在校验方法上传 strict=True，或用 Field(strict=True) 或 ConfigDict(strict=True)。",
        ("2/strict_mode", "To better support this use case", 3),
        ("2/strict_mode", "* [Passing `strict=True`", 6),
    ),
    "2:alias": fact(
        "V2 的 alias 同时用于校验与序列化。要区分两者，可分别用 validation_alias 和 serialization_alias。model_dump 的 by_alias 默认 False，按别名导出时显式设为 True。",
        (FIELDS, "The `alias` parameter is used for both", 3),
        (FIELDS, "Note that the `by_alias` keyword", 4),
    ),
    "1:factory": fact(
        "V1 的 default_factory 使用零参数可调用对象生成动态默认值，不能与 default 同时设置。",
        ("1/schema", "* `default_factory`: a zero-argument", 3),
    ),
    "2:factory": fact(
        "V2 的 default_factory 与 default 互斥。工厂也可以接收单个必需参数，它只包含依字段顺序已校验的数据。",
        (FIELDS, "The `default` parameter is used", 1),
        (FIELDS, "You can also use `default_factory`", 1),
        (FIELDS, "The default factory can also take a single", 1),
        (FIELDS, "The `data` argument will *only*", 2),
    ),
}


def definition(docs, version, name):
    """Generic lookup of documented method, option and constraint definitions."""
    if not re.fullmatch(r"[a-z_][a-z_0-9]+", name):
        return
    specs = [
        (MODELS, r"^\* \[`([a-z_0-9]+)(?:\(\))?`\]\[[^]]+\]: (.+)"),
        (FIELDS, r"^\* `([a-z_0-9]+)` (?:- )(.+)"),
        (FIELDS, r"^\* `([a-z_0-9]+)`: (.+)"),
        (CONFIG, r"^\*\*`([a-z_0-9]+)`\*\*"),
        ("1/schema", r"^\* `([a-z_0-9]+)`: (.+)"),
    ]
    for d, pattern in specs:
        if d[0] != version:
            continue
        doc = docs[d]
        rows = source(doc)
        indices = [i for i, s in enumerate(rows) if (m := re.match(pattern, s)) and m[1] == name]
        if len(indices) != 1:
            continue
        a = indices[0]
        b = a + 1
        if d == CONFIG:
            # The documentation may put an admonition between the key and
            # its definition. Never cross a second key or section.
            while (
                b < len(rows)
                and b - a <= 6
                and (not rows[b].strip() or rows[b].startswith(("!!!", "    ")))
            ):
                b += 1
            if b >= len(rows) or not rows[b].startswith(": "):
                continue
        while b < len(rows) and rows[b].startswith(("  ", ": ")) and rows[b].strip():
            b += 1
        if b - a > 8 or (d == CONFIG and b == a + 1):
            continue
        sources = [excerpt(doc, rows, a + 1, b)]
        if d == FIELDS and name in ("lt", "gt", "ge", "le", "multiple_of"):
            anchor = {
                "lt": "exclusiveMinimum",
                "gt": "exclusiveMinimum",
                "ge": "translated to `minimum`",
                "le": "translated to `minimum`",
                "multiple_of": "translated to `multipleOf`",
            }[name]
            sources.append(
                locate(
                    doc, anchor if name not in ("lt", "gt") else "translated to `exclusiveMinimum`"
                )
            )
        return dict(statement=f"V{version} · {name} 的官方定义", sources=sources)
