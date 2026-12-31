# VersionRAG

[English](README.en.md) · [本地工作台](desk43) · [证据核对](phase3/evidence.py) · [回归用例](test_window42.py)

把 Pydantic V2 的 `model_dump()` 改回 V1，该用什么？迁移表能证明方法名的对应关系。要确认参数行为，还得回到相应版本的 API 说明。VersionRAG 把问题拆成可查证的分项，在本地展示结论、缺少的证据和原文行。

**4.4 首轮 · 本地单人演示。** 仅覆盖 Pydantic 1.10.15 和 2.10.6 两份快照中的部分官方文档。支持中英文问法。尚未验证第二台设备和真实用户。仓库提供源码、文档快照、部分索引及测试。数据库由本地构建，权重、离线安装包和反馈均不随源码分发。

## 启动与试用

Windows x64、AVX2、PowerShell 7 和 [uv](https://docs.astral.sh/uv/)。在全新仓库目录中选择一种方式安装，预留至少 10 GB 空间。联网安装会下载 Python 3.12、固定依赖、模型和 DuckDB 扩展。

~~~powershell
.\setup.ps1
.\start-versionrag.cmd --check
.\start-versionrag.cmd
~~~

已有可信离线资源时，第一行改用 `.\setup.ps1 -OfflineAssets ..\assets`。目录结构必须符合[离线清单](delivery44/manifest.json)，包含完整的 python/（CPython 3.12.15 x64）、wheels/（137 个固定包）与 models/（8 项资源，含建库用重排模型压缩包）。安装后保留基础解释器目录。**当前安装入口只比对基础发行版的 python.exe，其他解释器文件需在运行前单独核验。** 同版本的其他 wheel 也可能无法通过摘要校验。若以前设置过 `VR_RECALL_MODELS` 或 `VERSIONRAG_PYTHON`，请先检查是否指向正确资源。

1. 打开 [127.0.0.1:8765](http://127.0.0.1:8765/)，输入「Pydantic V2 迁移到 V1，model_dump 怎么改？」核对方向和 `dict`，点击引文查看本地原文。
2. 试用「多条件查证」，逐项区分有据结论和未核实的要求。核对版本和原文后再修改代码。首次加载和模型生成可能需要几十秒。
3. 反馈保存在本机 `feedback-local/`，勿填写私人内容。若保存响应丢失，保留原弹窗，按原端口和目录重启再试。已保存的同号同内容请求会返回原结果，内容冲突会被拒绝。刷新页面会失去原编号。Ctrl+C 停服并等推理结束，换端口用 `--port 8766`。

## 本次累计更新与边界

| 范围 | 观察点 |
| --- | --- |
| 4.1 收尾 | [版本选择](phase3/versions.py)、[问题拆分](phase3/intents.py)和[证据核对](phase3/answers.py)处理否定与多条件问题。 |
| 4.2 | [证据窗口](phase3/evidence.py)核对结论、限定条件和引用。命中文档仍可能无法回答。 |
| 4.3 | [工作台](desk43/web)支持版本选择、分项显示、原文定位和[反馈重试](desk43/feedback.py)。 |
| 4.4 首轮 | [安装](setup.ps1)和[启动检查](delivery44/checks.py)支持独立本地目录。公开版自己建库并保存本机校验记录。 |

**开发版固定评测。** 255 问中 175 问完整完成，包括 156 个回答和 19 个仅名称映射。按包含合理澄清、拒答等在内的处置口径为 247/255，仍有 8 问未妥善处理。4.4 首轮复算了存档，没有对 255 问重新推理。16 个界面案例中的 28 次引文点击匹配磁盘原文，只验证定位。公开仓不包含全部开发档案。

**已知边界。** 在固定候选与证据窗口回放中，[R11](test_window42.py) 的问题以「Pydantic V2 中」开头时能核实 `union_mode`，加一个「在」就可能仅给参考。这是限定条件识别的局限。需复核重要结论，不能用 `complete` 代替人工判断。

## 公开测试

在安装后的仓库根目录指定公开测试文件。部分检查重放合成输入，完整开发测评单独保留。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$tests = (Get-ChildItem -File -Filter 'test_*.py').Name
& $py -B -X utf8 -m pytest -q --disable-plugin-autoload --noconftest @tests
~~~

## 早期实验和命令行

以下检索、问答数据来自早期版本，与上面的分项核验使用不同任务和判据。

## 阶段 3.1 · 版本识别与工具调用

- `V2 中 Field(gt=0.5) 如何使用？` 里的 0.5 是字段约束。路由会区分库版本、依赖版本和参数值，对没有快照的版本保留提示。
- 单问方法改名可以查迁移表。再问默认行为时，表格只能证明名称对应关系。此时单独检查生成结果，空模板、照抄问题和只有改名表的行为解释不能直接当作完整答案。
- [公开回归样例](test_phase31.py)覆盖上述边界。下文的检索与问答数据来自阶段三的历史实验，不能推断新问题的成功率。仅收录可复现的公开测试，不附个人运行记录和模型。

## 试一次反向迁移

完成安装后在仓库根目录执行。

~~~powershell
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
