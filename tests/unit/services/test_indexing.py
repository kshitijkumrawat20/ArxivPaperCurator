import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from src.services.indexing.hybrid_indexer import HybridIndexingService
from src.services.indexing.text_chunker import TextChunker
from src.services.opensearch.client import OpenSearchClient


def test_index_paper_bulk_indexes_all_chunks_once():
    chunks = [
        SimpleNamespace(
            text=f"chunk {index}",
            metadata=SimpleNamespace(
                chunk_index=index,
                word_count=2,
                start_char=index * 10,
                end_char=index * 10 + 8,
                section_title=None,
            ),
        )
        for index in range(3)
    ]
    chunker = MagicMock()
    chunker.chunk_paper.return_value = chunks
    embeddings = AsyncMock()
    embeddings.embed_passages.return_value = [[index] for index in range(3)]
    opensearch = MagicMock()
    opensearch.bulk_index_chunks.return_value = {"success": 3, "failed": 0}

    service = HybridIndexingService(chunker, embeddings, opensearch)

    result = asyncio.run(
        service.index_paper(
            {
                "id": "db-paper-1",
                "arxiv_id": "2501.00001",
                "title": "A test paper",
                "abstract": "A short abstract",
                "authors": ["A. Author"],
                "categories": ["cs.AI"],
            }
        )
    )

    assert result == {
        "chunks_created": 3,
        "chunks_indexed": 3,
        "embeddings_generated": 3,
        "error": 0,
    }
    opensearch.bulk_index_chunks.assert_called_once()
    indexed_chunks = opensearch.bulk_index_chunks.call_args.args[0]
    assert [item["chunk_data"]["chunk_text"] for item in indexed_chunks] == ["chunk 0", "chunk 1", "chunk 2"]
    assert [item["embedding"] for item in indexed_chunks] == [[0], [1], [2]]


def test_short_text_chunk_uses_reconstructed_words():
    chunker = TextChunker(chunk_size=20, overlap_size=5, min_chunk_size=10)

    chunks = chunker.chunk_text("  a short   abstract text  ", "2501.00001", "db-paper-1")

    assert len(chunks) == 1
    assert chunks[0].text == "a short abstract text"
    assert chunks[0].metadata.word_count == 4


def test_chunk_paper_includes_title_and_abstract_when_full_text_is_missing():
    chunker = TextChunker(chunk_size=20, overlap_size=5, min_chunk_size=10)

    chunks = chunker.chunk_paper(
        title="Abstract-only paper",
        abstract="This abstract describes a useful research method.",
        full_text="",
        arxiv_id="2501.00001",
        paper_id="db-paper-1",
    )

    assert len(chunks) == 1
    assert chunks[0].text == "Abstract-only paper Abstract: This abstract describes a useful research method."
    assert chunks[0].metadata.word_count == 10


def test_metadata_only_paper_is_indexed_from_title_and_abstract():
    abstract = "This abstract describes a useful research method."
    embeddings = AsyncMock()
    embeddings.embed_passages.return_value = [[0.1, 0.2]]
    opensearch = MagicMock()
    opensearch.bulk_index_chunks.return_value = {"success": 1, "failed": 0}
    service = HybridIndexingService(
        TextChunker(chunk_size=20, overlap_size=5, min_chunk_size=10), embeddings, opensearch
    )

    result = asyncio.run(
        service.index_paper(
            {
                "id": "db-paper-metadata-only",
                "arxiv_id": "2501.00002",
                "title": "Metadata-only paper",
                "abstract": abstract,
                "raw_text": None,
                "sections": None,
                "authors": ["A. Author"],
                "categories": ["cs.AI"],
            }
        )
    )

    assert result["chunks_indexed"] == 1
    title_abstract = f"Metadata-only paper Abstract: {abstract}"
    embeddings.embed_passages.assert_awaited_once_with(texts=[title_abstract], batch_size=50)
    assert opensearch.bulk_index_chunks.call_args.args[0][0]["chunk_data"]["chunk_text"] == title_abstract


def test_bulk_chunk_indexing_uses_stable_ids_for_retry_safety():
    client = OpenSearchClient.__new__(OpenSearchClient)
    client.index_name = "arxiv-papers-chunks"
    client.client = MagicMock()
    chunks = [
        {
            "chunk_data": {"arxiv_id": "2501.00001v1", "chunk_index": index},
            "embedding": [float(index)],
        }
        for index in range(2)
    ]

    with patch("opensearchpy.helpers.bulk", return_value=(2, [])) as bulk:
        result = client.bulk_index_chunks(chunks)

    actions = bulk.call_args.args[1]
    assert result == {"success": 2, "failed": 0}
    assert [action["_id"] for action in actions] == ["2501.00001v1:0", "2501.00001v1:1"]


def test_missing_chunk_sweep_indexes_only_recent_papers_with_zero_chunks():
    chunk = SimpleNamespace(
        text="missing paper chunk",
        metadata=SimpleNamespace(
            chunk_index=0,
            word_count=3,
            start_char=0,
            end_char=20,
            section_title=None,
        ),
    )
    chunker = MagicMock()
    chunker.chunk_paper.return_value = [chunk]
    embeddings = AsyncMock()
    embeddings.embed_passages.return_value = [[0.1, 0.2]]
    opensearch = MagicMock()
    opensearch.get_chunk_counts_by_arxiv_ids.return_value = {
        "2501.00001": 2,
        "2501.00002": 0,
    }
    opensearch.bulk_index_chunks.return_value = {"success": 1, "failed": 0}
    service = HybridIndexingService(chunker, embeddings, opensearch)
    recent_papers = [
        {"arxiv_id": "2501.00001", "title": "Already indexed"},
        {"arxiv_id": "2501.00002", "title": "Missing chunks"},
    ]

    result = asyncio.run(service.index_missing_papers(recent_papers))

    assert result["papers_processed"] == 1
    opensearch.get_chunk_counts_by_arxiv_ids.assert_called_once_with(
        ["2501.00001", "2501.00002"], raise_errors=True
    )
    indexed = opensearch.bulk_index_chunks.call_args.args[0]
    assert indexed[0]["chunk_data"]["arxiv_id"] == "2501.00002"
    opensearch.delete_paper_chunks.assert_not_called()
