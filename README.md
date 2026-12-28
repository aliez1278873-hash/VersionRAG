# VersionRAG

[English](README.en.md) · [检索结果](runs/007-eval/metrics.json) · [评测题](acceptance/new.json)

把 Pydantic V2 代码改回 V1，`model_dump()` 应该换成什么？搜一下迁移指南就能找到 `dict()` 和 `model_dump()`，难点在于这张表是从 V1 写到 V2 的。用户在问反方向。

VersionRAG 在本机查两份文档快照，支持中英文问题。遇到明确的 API 迁移请求，程序先判断起点和终点，再按正确方向读表，附上原文行链接。部分行为问题会逐项核对原文，证据不足的部分标记为未核实。可展开候选原文复查。

## 阶段 4.1 · 实验版，独立验收仍有阻塞

在两个文档快照上，新增[目标版本选择](phase3/versions.py)、[问题拆分](phase3/intents.py)与[逐项证据核验](phase3/answers.py)。[引用检查](phase3/proofs.py)按固定文档与原文位置校验。规则覆盖有限，引用真实也可能答非所问。`complete` 只表示程序认为已覆盖所识别的要求。

- 已知问题包括把“保留”理解为“排除”，以及漏掉并列配置或指定字段仍报告完成。修改真实项目之前请逐项核对原文并运行自己的测试。
- 完成[下方安装](#试一次反向迁移)并设置 `$py` 后，运行以下示例。`--target-version` 允许显式指定文档版本。若它与问题中的明确版本冲突，系统会要求澄清。

~~~powershell
& $py -X utf8 -m phase3 "model_dump() 如何按别名输出并排除未设置的字段？" --target-version 2 --sources
& $py -X utf8 -m phase3 "V2 的序列化方式？" --target-version 1
~~~

这些示例不会更改索引。第二问应要求澄清，第一问应提到 `by_alias=True` 和 `exclude_unset=True`。

[服务回归样例](test_scope41.py)包含 18 个已知问题和部分拆分边界，适合检查行为变化。它们不代表全新用户问题的效果。下节保留上一阶段的背景。

## 阶段 3.1 · 版本识别与工具调用

- `V2 中 Field(gt=0.5) 如何使用？` 里的 0.5 是字段约束。路由会区分库版本、依赖版本和参数值，对没有快照的版本保留提示。
- 单问方法改名可以查迁移表。再问默认行为时，表格只能证明名称对应关系。此时单独检查生成结果，空模板、照抄问题和只有改名表的行为解释不能直接当作完整答案。
- [公开回归样例](test_phase31.py)覆盖上述边界。下文的检索与问答数据来自阶段三的历史实验，不能推断新问题的成功率。仅收录可复现的公开测试，不附个人运行记录和模型。

## 试一次反向迁移

在 Windows x64 上使用 PowerShell 7、[uv](https://docs.astral.sh/uv/) 和支持 AVX2 的 CPU。首次安装会下载 Python 3.12、RAGLite、模型权重和 DuckDB 扩展，请预留数 GB 空间。脚本会校验文件并在本地构建索引。之后可以离线问答，无需云端密钥。

~~~powershell
.\setup.ps1
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m phase3 "Pydantic V2 迁移到 V1，model_dump 怎么改？" --sources
& $py -X utf8 -m phase3 "Which two operations trigger frozen_field in V2?" --sources
~~~

第一问应该得到 **V2 model_dump → V1 dict**，并指向[迁移表原文](https://github.com/pydantic/pydantic/blob/df05e69a8a3fb37628a0e3a33518ca0425334bc9/docs/migration.md#L142)。这里核对的是方法名，参数和行为要另查。加 `--no-tools` 可以禁用名称映射。模型只能推荐阅读片段，自由生成的解释不会作为核实结论展示。`--sources` 会展示全部候选，其中可能有未被引用的段落。

## 一条查询怎么走

1. [版本路由](phase3/routing.py) 识别明确的版本、迁移方向和对比请求。文档取自 [1.10.15 与 2.10.6](corpus/manifest.json) 的 17 个文件，共 588 个文本块。其他小版本没有独立索引。
2. [检索](phase3/search.py) 在对应版本中查关键词和向量。中文问题既保留原问，也用[术语表](phase3/glossary.json)改写，尽量保住 API 名称。多个向量可能来自同一段，去重后候选不足时[继续取数](vr/search.py)。
3. [取证据窗口](phase3/windows.py) 时尽量保留命中位置和附近的代码。[问答入口](phase3/qa.py) 组织提示、检查引用。找得到原文，模型也可能读反结论。

## 中文检索改善了，英文呢？

在 70 道题里，60 道有答案，中英文各 30 道。下表的 Recall@5 先计算每题前五块覆盖了多少目标证据，再按题平均。无答案题另测。

| [方案](runs/007-eval/plans.json) | 中文 | 英文 | 总体 |
| --- | ---: | ---: | ---: |
| A　原问 + 英文 BGE | 36.67% | 88.33% | 62.50% |
| C　术语改写 + BGE | 80.00% | 88.33% | 84.17% |
| E　改写路与多语言路融合，默认 | 75.00% | 80.00% | 77.50% |

默认配置在开发集上选定。C 在这批题上表现更好，保留原配置可以继续比较两者。同义中英文问题共 20 对，两种问法都命中的从 A 的 7 对增至 E 的 17 对。后来修过迁移方向，原题现用于回归，[新增 12 道题](acceptance/direction.json)只测路由，结果为 [12/12](runs/013-direction/metrics.json)。

[问答抽测](runs/016-review/metrics.json)中，默认 Qwen3-1.7B 对 19 道可答题答对 8 道，语义判分由 AI 初审。使用时请核对引用，尤其是跨段问题。

## 复核

~~~powershell
& $py -X utf8 -m pytest -q --disable-plugin-autoload --noconftest test_phase2.py test_phase3.py test_phase31.py test_versions41.py test_answers41.py test_repair41.py test_scope41.py
& $py -X utf8 -m phase3.verify 101-check
& $py -X utf8 -m phase3.route_audit 102-routes
~~~

后两条命令复算已归档的检索、上下文和路由记录，无需再次生成。运行编号不能重复。`--trace` 会将问题和提示写入本地目录，请勿分享含敏感信息的记录。

## 来源

基于 [RAGLite 1.1.1](https://github.com/superlinear-ai/raglite/tree/v1.1.1) 的数据层与模型接口开发。版本路由、候选补充、证据截取和评测见 `vr/` 与 `phase3/`。RAGLite 在安装时按原版下载，遵循上游 MPL-2.0。Pydantic 文档保留 [V1](corpus/v1.10.15/LICENSE) 和 [V2](corpus/v2.10.6/LICENSE) 的许可。模型来源和校验值见 [assets.json](assets.json) 与 [setup.ps1](setup.ps1)。
