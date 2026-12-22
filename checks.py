"""Local CPU-only checks including an isolated subset of upstream tests."""

import sys

import pytest

from local_runtime import BASELINE, activate, check_source, configuration


def test_baseline():
    check_source()


def test_pdf():
    activate()
    from raglite import Document
    from raglite._split_sentences import split_sentences
    from pathlib import Path

    config = configuration(Path(".cache/test.db"))
    document = Document.from_path(BASELINE / "tests/specrel.pdf", config=config)
    assert document.content.startswith("# ON THE ELECTRODYNAMICS OF MOVING  BODIES")
    sentences = split_sentences(document.content, max_len=config.chunk_max_size)
    assert len(sentences) > 10
    assert "".join(sentences) == document.content
    print("PDF characters and sentences:", len(document.content), len(sentences))


def test_rrf_rejects_bad_score():
    from phase1 import verify_rrf

    with pytest.raises(AssertionError):
        verify_rrf((["id"], [1]), (["id"], [1]), (["id"], [1 / 61]), 1)


def test_rrf_weighting():
    activate()
    from raglite._search import reciprocal_rank_fusion
    from phase1 import verify_rrf

    a, b = ["first", "second"], ["second", "third"]
    result = reciprocal_rank_fusion([a, b], weights=[0.75, 0.25])
    assert result[0][0] == "second"
    verify_rrf((a, []), (b, []), result, 3)


if __name__ == "__main__":
    activate()
    # Avoid upstream session hooks that reset PostgreSQL or select remote providers.
    sys.exit(
        pytest.main(
            [
                "--disable-plugin-autoload",
                "--noconftest",
                "-c",
                "pytest.ini",
                "-p",
                "no:cacheprovider",
                "-o",
                "addopts=",
                "-q",
                "-s",
                "--junitxml=reports/checks.xml",
                __file__,
                "raglite-1.1.1/tests/test_split_chunklets.py",
                "raglite-1.1.1/tests/test_split_chunks.py",
                "raglite-1.1.1/tests/test_split_sentences.py::test_split_sentences_edge_cases",
            ]
        )
    )

