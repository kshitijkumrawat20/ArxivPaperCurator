from unittest.mock import MagicMock

from src.services.opensearch.client import OpenSearchClient


def client_with_index(response):
    client = OpenSearchClient.__new__(OpenSearchClient)
    client.index_name = "arxiv-papers-chunks"
    client.metadata_index_name = "arxiv-papers-metadata"
    client.client = MagicMock()
    client.client.indices.exists.return_value = True
    client.client.search.return_value = response
    return client


def test_chunk_counts_return_zero_for_papers_missing_from_index():
    client = client_with_index(
        {
            "aggregations": {
                "chunks_by_paper": {
                    "buckets": [{"key": "2501.00001", "doc_count": 3}]
                }
            }
        },
    )

    counts = client.get_chunk_counts_by_arxiv_ids(
        ["2501.00001", "2501.00002"], raise_errors=True
    )

    assert counts == {"2501.00001": 3, "2501.00002": 0}
    request = client.client.search.call_args.kwargs
    assert request["index"] == "arxiv-papers-chunks"
    assert request["body"]["query"]["bool"]["filter"][0]["terms"]["arxiv_id"] == [
        "2501.00001",
        "2501.00002",
    ]


def test_metadata_coverage_returns_only_indexed_requested_ids():
    client = client_with_index(
        {
            "aggregations": {
                "indexed_papers": {
                    "buckets": [{"key": "2501.00002", "doc_count": 1}]
                }
            }
        },
    )

    indexed_ids = client.get_indexed_metadata_arxiv_ids(
        ["2501.00001", "2501.00002"], raise_errors=True
    )

    assert indexed_ids == {"2501.00002"}
    request = client.client.search.call_args.kwargs
    assert request["index"] == "arxiv-papers-metadata"
