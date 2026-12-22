"""Rebuild the small corpus by default. --reuse reopens the last successful database."""

import argparse
from datetime import datetime
from importlib.metadata import version
import json
import math
from pathlib import Path
import platform
import re
import time

from local_runtime import BASELINE, COMMIT, ROOT, RANKER, check_source, configuration

QUESTION = "Which database replaced SQLite in RAGLite v1.0.0?"
FACT = "replace SQLite with DuckDB"
URL = f"https://github.com/superlinear-ai/raglite/blob/{COMMIT}/CHANGELOG.md"


def verify_rrf(vector, keyword, hybrid, count):
    expected = {}
    for ranking, weight in [(vector[0], 0.75), (keyword[0], 0.25)]:
        for index, identity in enumerate(ranking):
            expected[identity] = expected.get(identity, 0) + weight / (60 + index)
    assert hybrid[0] == sorted(expected, key=expected.get, reverse=True)[:count]
    assert all(math.isclose(expected[key], score) for key, score in zip(*hybrid, strict=True))


def run(question=QUESTION, reuse=False, stream=False):
    if not __debug__:
        raise RuntimeError("Run without -O to enable checks")
    import os

    os.chdir(ROOT)
    check_source()
    start = time.perf_counter()
    when = datetime.now().astimezone()
    directory = Path("reports") / when.strftime("%Y%m%d-%H%M%S-%f")
    directory.mkdir(parents=True)
    pointer = Path("reports/latest.json")
    database = (
        Path(json.loads(pointer.read_text())["database"]) if reuse else directory / "index.db"
    )
    if reuse and not database.is_file():
        raise FileNotFoundError(database)
    config = configuration(database)
    import raglite
    from raglite._database import create_database_engine
    from litellm import completion
    import numpy as np
    from sqlalchemy import text

    data = dict(
        started=when.isoformat(),
        commit=COMMIT,
        python=platform.python_version(),
        platform=platform.platform(),
        database=str(database.as_posix()),
        reuse=reuse,
        stream=stream,
        packages={
            name: version(name)
            for name in (
                "raglite",
                "duckdb",
                "duckdb-engine",
                "llama-cpp-python",
                "litellm",
                "flashrank",
                "wtpsplit-lite",
                "onnxruntime",
            )
        },
        embedder=config.embedder,
        llm=config.llm,
        reranker=RANKER,
        chunk_max_size=config.chunk_max_size,
        question=question,
    )
    output = directory / "result.json"

    def record(stage):
        data["stage"] = stage
        data["elapsed_seconds"] = round(time.perf_counter() - start, 3)
        output.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, default=float), encoding="utf8"
        )
        print(stage, data["elapsed_seconds"], flush=True)

    record("loaded")
    source = BASELINE / "CHANGELOG.md"
    document = raglite.Document.from_path(source, url=URL, config=config, collection="release")
    assert document.content == source.read_text(encoding="utf8")
    if not reuse:
        raglite.insert_documents([document], max_workers=1, config=config)
        raglite.insert_documents([document], max_workers=1, config=config)
    engine = create_database_engine(config)
    with engine.connect() as connection:

        def rows(sql):
            return connection.execute(text(sql)).all()

        data["documents"] = rows("select count(*) from document")[0][0]
        chunks = rows("select id, body from chunk order by index")
        data["chunks"] = {key: len(body) for key, body in chunks}
        assert data["documents"] == 1 and len(chunks) > 1
        assert "".join(body for _, body in chunks) == document.content
        embeddings = np.asarray([v for v, in rows("select embedding from chunk_embedding")])
        data["embedding_shape"] = embeddings.shape
        assert embeddings.shape[1] == 384 and np.isfinite(embeddings).all()
        norms = np.linalg.norm(embeddings, axis=1)
        data["norm_range"] = [norms.min(), norms.max()]
        assert np.allclose(norms, 1, atol=0.003)
        data["fts_docs"] = rows("select count(*) from fts_main_chunk.docs")[0][0]
        data["hnsw"] = rows(
            "select sql from duckdb_indexes() where index_name='vector_search_chunk_index'"
        )[0][0]
        assert "HNSW" in data["hnsw"].upper()
        assert data["fts_docs"] == len(chunks)
    record("indexed")
    count = 8
    for name, search in [
        ("bm25", raglite.keyword_search),
        ("vector", raglite.vector_search),
        ("hybrid", raglite.hybrid_search),
    ]:
        data[name] = search(
            question, num_results=count if name == "hybrid" else count * 2, config=config
        )
        print(name, data[name], flush=True)
    verify_rrf(data["vector"], data["bm25"], data["hybrid"], count)
    assert data["vector"][0] and data["hybrid"][0]
    if question == QUESTION:
        assert data["bm25"][0]
        for label in ["release", "missing"]:
            ids, _ = raglite.hybrid_search(
                question, metadata_filter={"collection": label}, config=config
            )
            data["filter_" + label] = ids
            assert bool(ids) == (label == "release")
    record("retrieved")
    reranked = raglite.rerank_chunks(question, data["hybrid"][0], config=config)
    data["reranked"] = [chunk.id for chunk in reranked]
    print("Reranked:", data["reranked"], flush=True)
    assert sorted(data["reranked"]) == sorted(data["hybrid"][0])
    context = raglite.retrieve_chunk_spans(data["reranked"][:1], config=config)
    assert len(context) == 1 and len(context[0].chunks) > 1
    span = context[0]
    assert span.document.id == document.id and span.document.url == URL
    data["reference"] = json.loads(span.to_json(index=1))
    data["context_ids"] = [chunk.id for chunk in span.chunks]
    message = raglite.add_context(
        question,
        context,
        config,
        rag_instruction_template="Read the release notes.\n{context}\nQuestion: {user_prompt}\n"
        "Answer in one short sentence using only the release notes. Append [1] for the source. "
        "If the answer is absent, say Unknown.",
    )
    data["prompt"] = message["content"]
    assert span.to_xml(index=1) in data["prompt"]
    record("context")
    if stream:
        answer = "".join(raglite.rag([message], config=config)).strip()
    else:
        response = completion(
            model=config.llm, messages=[message], temperature=0, seed=42, max_tokens=96
        )
        answer = response.choices[0].message.content.strip()
    data["raw_answer"] = answer
    data["citation_numbers"] = re.findall(r"\[(\d+)\]", answer)
    print(answer, URL, flush=True)
    record("generated")
    assert answer
    if question == QUESTION:
        evidence = next(chunk for chunk in span.chunks if FACT in chunk.body)
        line = next(i for i, s in enumerate(document.content.splitlines(), 1) if FACT in s)
        data["evidence"] = dict(
            chunk=evidence.id,
            line=line,
            url=URL + f"#L{line}",
            text=document.content.splitlines()[line - 1],
        )
        print("Evidence:", data["evidence"], flush=True)
        assert "duckdb" in answer.lower() and set(data["citation_numbers"]) == {"1"}
    engine.dispose()
    record("passed" if question == QUESTION else "ungraded")
    if question == QUESTION and not reuse:
        pointer.write_bytes(output.read_bytes())
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--question", default=QUESTION)
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("--stream", action="store_true")
    args = parser.parse_args()
    run(args.question, args.reuse, args.stream)
