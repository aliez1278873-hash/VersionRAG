# VersionRAG

[中文](README.md) · [Retrieval results](runs/007-eval/metrics.json) · [Questions](acceptance/new.json)

What replaces `model_dump()` when you port a Pydantic V2 service **back to V1**? A search finds both names in the migration guide. The guide lists them in the opposite direction.

VersionRAG searches two Pydantic snapshots locally in English and Chinese. For explicit API migrations it determines the source and target, reads the mapping in that direction and links to the original line. For supported behavior questions it checks individual claims against pinned passages and flags missing evidence.

## Phase 4.1 · Experimental, independent review still open

[Version selection](phase3/versions.py), [request parsing](phase3/intents.py), [claim checks](phase3/answers.py) and [source verification](phase3/proofs.py) operate on the two pinned snapshots. A genuine quote can still answer the wrong question. The service sets `complete` against the requirements it detected.

- Known failures include treating a request to keep a field as an exclusion and missing a second setting or a named field while reporting completion. Check every requirement before applying advice to real data.
- After [setup](#try-a-downgrade), set `$py` as shown below and try the examples. The second query deliberately conflicts with the selected version and should ask for clarification.

~~~powershell
& $py -X utf8 -m phase3 "How can model_dump() use aliases and omit unset fields?" --target-version 2 --sources
& $py -X utf8 -m phase3 "Pydantic V2 serialization" --target-version 1
~~~

The first query should return `by_alias=True` and `exclude_unset=True`. The service can suggest passages for unsupported questions. Its generated prose stays out of verified answers.

[Service regressions](test_scope41.py) include 18 known questions and additional boundary checks. They exercise established behavior and do not estimate performance on new traffic. The next section records earlier work.

## Phase 3.1 · Routing and tool use

- The router distinguishes Pydantic releases from dependencies and values such as `0.5` in `Field(gt=0.5)`.
- A mapping row supports a name change. If the question also asks about behavior, the service checks that part separately. It filters empty answer templates and question echoes.
- [Public regressions](test_phase31.py) exercise these boundaries. The figures below describe historical phase-three runs. They do not predict accuracy on new questions. Model files and private traces are excluded.

## Try a downgrade

Use PowerShell 7 and [uv](https://docs.astral.sh/uv/) on Windows x64 with AVX2. Allow several GB for Python 3.12, RAGLite, model weights and DuckDB extensions. Setup downloads and checks the assets, then builds the database locally. Queries work offline after setup.

~~~powershell
.\setup.ps1
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m phase3 "Migrating from Pydantic V2 to V1, what replaces model_dump()?" --sources
& $py -X utf8 -m phase3 "Which two operations trigger frozen_field in V2?" --sources
~~~

The first example looks up **V2 model_dump → V1 dict** in [the migration table](https://github.com/pydantic/pydantic/blob/df05e69a8a3fb37628a0e3a33518ca0425334bc9/docs/migration.md#L142). Check signatures and behavior separately. The short phrase `Pydantic V2 to V1 migration: model_dump` can return reading suggestions because it does not explicitly ask for a new name. Try `--no-tools` to bypass the lookup. The `--sources` option also prints candidates that the model did not cite.

## Where to start reading

1. [Routing](phase3/routing.py) identifies a version, a direction or a comparison. [The corpus](corpus/manifest.json) contains 588 chunks from 17 files in 1.10.15 and 2.10.6. Other point releases have no dedicated index.
2. [Search](phase3/search.py) combines keyword and vector results within a version. One path keeps the Chinese query, the other uses a [technical glossary](phase3/glossary.json) while preserving identifiers. When several vectors map to one chunk, the [candidate pool](vr/search.py) can grow to compensate.
3. [Evidence windows](phase3/windows.py) keep matching text and nearby code together. [The answer service](phase3/qa.py) builds the prompt and checks references. A valid citation can still accompany a misread passage.

## Retrieval results

Of 70 questions, 60 had supporting passages, 30 per language. Recall@5 averages the fraction of each question’s target passages covered by the first five chunks. Questions without answers are scored separately.

| [Plan](runs/007-eval/plans.json) | Chinese | English | Overall |
| --- | ---: | ---: | ---: |
| A · original query + English BGE | 36.67% | 88.33% | 62.50% |
| C · glossary rewrite + BGE | 80.00% | 88.33% | 84.17% |
| E · rewritten and multilingual paths, default | 75.00% | 80.00% | 77.50% |

Plan E was chosen on development data. C did better here. Keeping the default fixed makes that trade-off visible. Both languages retrieved evidence for 17 of 20 paired questions with E, up from 7 with A. After a routing fix the original questions became regression data. A [separate routing test](acceptance/direction.json) scored [12/12](runs/013-direction/metrics.json).

In a [generation sample](runs/016-review/metrics.json), the preliminary AI review marked 8 of 19 answerable questions correct for Qwen3-1.7B. Read the excerpts before relying on a multi-part answer.

## Verify the records

~~~powershell
& $py -X utf8 -m pytest -q --disable-plugin-autoload --noconftest test_phase2.py test_phase3.py test_phase31.py test_versions41.py test_answers41.py test_repair41.py test_scope41.py
& $py -X utf8 -m phase3.verify 101-check
& $py -X utf8 -m phase3.route_audit 102-routes
~~~

The last two commands check archived runs without generating new answers. Use fresh run IDs each time. Optional `--trace` output includes your question and prompt. Keep private traces local.

## Sources

The installer downloads unmodified [RAGLite 1.1.1](https://github.com/superlinear-ai/raglite/tree/v1.1.1) under MPL-2.0 for model and database integration. The routing, candidate selection, evidence windows and evaluation code live in `vr/` and `phase3/`. The Pydantic snapshots retain their [V1](corpus/v1.10.15/LICENSE) and [V2](corpus/v2.10.6/LICENSE) licenses. See [assets.json](assets.json) and [setup.ps1](setup.ps1) for the model sources and checksums.
