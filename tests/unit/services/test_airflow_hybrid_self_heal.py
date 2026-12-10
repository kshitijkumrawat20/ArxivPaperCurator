from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from airflow.dags.arxiv_ingestion import indexing


def test_hybrid_index_task_runs_recent_missing_chunk_sweep_without_new_fetches():
    recent_paper = SimpleNamespace(arxiv_id="2501.00001")
    database = MagicMock()
    session = MagicMock()
    database.get_session.return_value.__enter__.return_value = session
    ti = MagicMock()
    ti.xcom_pull.return_value = {"arxiv_ids": []}
    stats = {
        "papers_processed": 1,
        "total_chunks_created": 2,
        "total_chunks_indexed": 2,
        "total_embeddings_generated": 2,
        "total_errors": 0,
    }

    with (
        patch.object(indexing, "make_database", return_value=database),
        patch(
            "src.respositories.paper.PaperRepository.get_recent_papers",
            return_value=[recent_paper],
        ),
        patch.object(
            indexing,
            "_index_papers_with_chunks",
            new=AsyncMock(return_value=stats),
        ) as index_batch,
    ):
        result = indexing.index_papers_hybrid(ti=ti)

    assert result == stats
    index_batch.assert_awaited_once_with([], [recent_paper])
    ti.xcom_push.assert_called_once_with(key="hybrid_index_stats", value=stats)
