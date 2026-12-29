from unittest.mock import MagicMock

import pytest

from src.services.citations import cited_sources
from src.services.pdf_parser.tex_artifacts import sanitize_reader_text
from src.services.opensearch.client import OpenSearchClient
from src.services.opensearch.query_builder import QueryBuilder


def test_citations_intersect_retrieved_sources():
    first, second, unrelated = [f"https://arxiv.org/pdf/{key}.pdf" for key in (
        "1706.03762", "2405.14093v8", "2612.32047")]
    sources = [first, second, unrelated]
    assert cited_sources("See [arXiv:1706.03762v7] and arXiv:2405.14093.", sources) == sources[:2]
    assert cited_sources("I cannot find arXiv:2699.99999 in these excerpts.", sources) == []
    assert cited_sources("No relevant information found.", sources) == []
    assert cited_sources("Insufficient evidence for arXiv:1706.03762.", sources) == []


@pytest.mark.parametrize(("text", "expected"), [
    (r"\colorred Result", " Result"), ("[scale=0.6]Figures/ModalNet-21", ""),
    (r"\authorYueen Ma", "Yueen Ma"), (r"\scalebox0.75 \tikzset", " "),
    (r"Use $\color{blue}x$ here.", r"Use $\color{blue}x$ here."),
    (r"Figure \includegraphics[scale=1]{Figures/demo} shows this.", "Figure  shows this."),
])
def test_reader_artifacts(text, expected):
    assert sanitize_reader_text(text) == expected


def test_abstract_only_fills_empty_paper_without_overwriting_full_chunk(monkeypatch):
    client = OpenSearchClient.__new__(OpenSearchClient)
    client.index_name = "chunks"
    client.client = MagicMock()
    client.get_chunk_counts_by_arxiv_ids = MagicMock(return_value={"new": 0, "full": 2})
    bulk = MagicMock(return_value=(1, []))
    monkeypatch.setattr("opensearchpy.helpers.bulk", bulk)
    assert client.ensure_abstract_chunks([
        {"arxiv_id": "new", "title": "Title", "authors": ["Author"], "abstract": "Summary"},
        {"arxiv_id": "full"},
    ]) == 1
    action, = bulk.call_args.args[1]
    assert (action["_op_type"], action["_id"]) == ("create", "new:0")
    assert action["_source"]["section_title"] == "Abstract"
    assert action["_source"]["chunk_index"] == -1
    assert all(value in action["_source"]["chunk_text"] for value in ("new", "Title", "Author", "Summary"))


def test_title_and_id_are_lexical_candidates():
    builder = QueryBuilder(query="Explain WAM Beats VLA arXiv:2612.12345", search_chunks=True)
    clauses = builder.build()["query"]["bool"]["must"][0]["bool"]["should"]
    assert any("match_phrase" in clause for clause in clauses)
    assert {"prefix": {"arxiv_id": {"value": "2612.12345v", "boost": 30}}} in clauses
