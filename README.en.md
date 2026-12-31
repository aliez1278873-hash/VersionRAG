# VersionRAG

[中文](README.md) · [Local workspace](desk43) · [Evidence checks](phase3/evidence.py) · [Regression cases](test_window42.py)

How do you port Pydantic V2's `model_dump()` back to V1? A migration table supports a name mapping. A claim about arguments needs evidence from the relevant API documentation. VersionRAG separates the requirements and shows supporting lines alongside unresolved parts.

**4.4, round one.** Local Windows demo for one operator. Chinese and English questions over selected documentation from Pydantic 1.10.15 and 2.10.6. Testing is limited to one machine and controlled tasks. The repository provides source, documentation snapshots, selected indexes and tests. The main database is built locally. Weights, binary kits and private feedback stay outside Git.

## Start the workspace

Use PowerShell 7 on Windows x64 with AVX2 and [uv](https://docs.astral.sh/uv/). Allow at least 10 GB of free space and start in a fresh checkout. The online installer downloads Python 3.12, pinned dependencies, models and DuckDB extensions.

~~~powershell
.\setup.ps1
.\start-versionrag.cmd --check
.\start-versionrag.cmd
~~~

For an existing trusted kit, replace the first line with `.\setup.ps1 -OfflineAssets ..\assets`. Follow the [inventory](delivery44/manifest.json). Supply python/ with the full CPython 3.12.15 x64 distribution, wheels/ with 137 matching wheels and models/ with eight assets including the ranker archive for indexing. Keep the base Python directory in place. **The initial interpreter check covers python.exe only. Independently verify the rest of the distribution before use.** Check any existing `VR_RECALL_MODELS` or `VERSIONRAG_PYTHON` overrides.

1. Open [127.0.0.1:8765](http://127.0.0.1:8765/). Try “Pydantic V2 迁移到 V1，model_dump 怎么改？” Check the direction, `dict` and the cited lines.
2. Select the multi-condition example. Inspect each claim, any gaps and the selected version before applying a change. A cold start or model call may take tens of seconds.
3. Feedback stays in `feedback-local/`. Keep sensitive data out. If the response is lost after a save, keep the dialog open and retry with the same port, folder and content. Conflicting retries are rejected. Reloading the page loses the original ID. Stop with Ctrl+C and wait for inference to finish. Use `--port 8766` for an alternate port.

## Changes and limits

| Scope | What to inspect |
| --- | --- |
| 4.1 follow-up | [Version selection](phase3/versions.py), [request splitting](phase3/intents.py) and [claim checks](phase3/answers.py) for negation and multiple requirements. |
| 4.2 | [Evidence checks](phase3/evidence.py) for qualifiers, text and citations. A retrieved passage may still leave a gap. |
| 4.3 | [Local UI](desk43/web) for selecting a version, checking each item, opening sources and [retrying feedback](desk43/feedback.py). |
| 4.4 round one | [Setup](setup.ps1) and [preflight](delivery44/checks.py) support isolated local installs. The public version creates a local database and records its fingerprint. |

In a fixed development evaluation, 175/255 questions were fully resolved, including 156 answers and 19 name-only mappings. The broader handling criterion included appropriate clarification and refusal, yielding 247/255 with eight unresolved cases. Round one rescored the archive without rerunning all 255 inferences. A separate UI check matched 28 citation clicks to disk across 16 cases. That checks navigation only. Full internal archives are excluded.

**Known limitation.** With identical candidate text and evidence windows, adding “在” before “Pydantic V2 中” in [R11](test_window42.py) can downgrade the verified `union_mode` result to reference only. Check important claims manually even when the app reports `complete`.

## Public tests

Run the root-level test files after installation. Some tests replay synthetic fixtures. The original development evaluation had wider coverage.

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$tests = (Get-ChildItem -File -Filter 'test_*.py').Name
& $py -B -X utf8 -m pytest -q --disable-plugin-autoload --noconftest @tests
~~~

## Earlier experiments and CLI

The following retrieval and QA numbers used different tasks and scoring criteria.

## Phase 3.1 · Routing and tool use

- The router distinguishes Pydantic releases from dependencies and values such as `0.5` in `Field(gt=0.5)`.
- A mapping row supports a name change. If the question also asks about behavior, the service checks that part separately. It filters empty answer templates and question echoes.
- [Public regressions](test_phase31.py) exercise these boundaries. The figures below describe historical phase-three runs. They do not predict accuracy on new questions. Model files and private traces are excluded.

## Try a downgrade

After setup, run these commands from the repository root.

~~~powershell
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
