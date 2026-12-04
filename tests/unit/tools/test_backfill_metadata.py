import asyncio
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tools.backfill_metadata import _parse_args, run_metadata_backfill


class FakeDatabase:
    def get_session(self):
        return nullcontext(object())


def _paper(arxiv_id: str):
    return SimpleNamespace(
        id=f"db-{arxiv_id}",
        arxiv_id=arxiv_id,
        title=f"Title {arxiv_id}",
        authors=["A. Author"],
        abstract=f"Abstract for {arxiv_id}",
        categories=["cs.AI"],
        published_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        pdf_url=f"https://arxiv.org/pdf/{arxiv_id}",
        raw_text=None,
        sections=None,
    )


def test_backfill_checkpoints_batches_and_resumes_from_saved_offset(tmp_path: Path):
    checkpoint = tmp_path / "checkpoint.json"
    first_fetcher = MagicMock()
    first_fetcher.fetch_and_process_papers = AsyncMock(
        return_value={
            "papers_fetched": 1,
            "papers_stored": 1,
            "arxiv_ids": ["2501.00001"],
            "errors": [],
        }
    )
    metadata_indexer = MagicMock()
    metadata_indexer.index_batch.side_effect = lambda records: {"success": len(records), "failed": 0}
    hybrid_indexer = MagicMock()
    hybrid_indexer.index_papers_batch = AsyncMock(
        return_value={"papers_processed": 1, "total_chunks_created": 1, "total_chunks_indexed": 1, "total_errors": 0}
    )

    def make_repository(_session):
        return SimpleNamespace(get_by_arxiv_ids=lambda ids: [_paper(arxiv_id) for arxiv_id in ids])

    with patch("tools.backfill_metadata.PaperRepository", side_effect=make_repository):
        first = asyncio.run(
            run_metadata_backfill(
                metadata_fetcher=first_fetcher,
                database=FakeDatabase(),
                metadata_indexer=metadata_indexer,
                hybrid_indexer=hybrid_indexer,
                categories=["cs.AI", "cs.LG"],
                from_date="20250101",
                to_date="20250131",
                max_papers=1,
                batch_size=1,
                checkpoint_file=checkpoint,
            )
        )

        resumed_fetcher = MagicMock()
        resumed_fetcher.fetch_and_process_papers = AsyncMock(
            side_effect=[
                {
                    "papers_fetched": 1,
                    "papers_stored": 1,
                    "arxiv_ids": ["2501.00002"],
                    "errors": [],
                },
                {"papers_fetched": 0, "papers_stored": 0, "arxiv_ids": [], "errors": []},
            ]
        )
        resumed = asyncio.run(
            run_metadata_backfill(
                metadata_fetcher=resumed_fetcher,
                database=FakeDatabase(),
                metadata_indexer=metadata_indexer,
                hybrid_indexer=hybrid_indexer,
                categories=["cs.AI", "cs.LG"],
                from_date="20250101",
                to_date="20250131",
                max_papers=3,
                batch_size=1,
                checkpoint_file=checkpoint,
            )
        )

    assert first["status"] == "limit_reached"
    assert resumed["status"] == "complete"
    assert resumed["papers_processed"] == 2
    assert resumed["next_start"] == 2
    assert [call.kwargs["start"] for call in resumed_fetcher.fetch_and_process_papers.call_args_list] == [1, 2]
    for fetch_call in [
        first_fetcher.fetch_and_process_papers.call_args,
        *resumed_fetcher.fetch_and_process_papers.call_args_list,
    ]:
        assert fetch_call.kwargs["process_pdfs"] is False
        assert fetch_call.kwargs["store_to_db"] is True
        assert fetch_call.kwargs["categories"] == ["cs.AI", "cs.LG"]


def test_backfill_cli_parses_category_list_and_batch_size():
    args = _parse_args(["--categories", "cs.AI, cs.LG", "--batch-size", "20"])

    assert args.categories == ["cs.AI", "cs.LG"]
    assert args.batch_size == 20


def test_backfill_rejects_checkpoint_with_different_search_configuration(tmp_path: Path):
    checkpoint = tmp_path / "checkpoint.json"
    checkpoint.write_text(
        '{"version": 1, "categories": ["cs.AI"], "from_date": null, "to_date": null, '
        '"next_start": 3, "papers_processed": 3, "status": "running"}',
        encoding="utf-8",
    )
    fetcher = MagicMock()
    metadata_indexer = MagicMock()
    hybrid_indexer = MagicMock()

    with pytest.raises(ValueError, match="categories or date range differ"):
        asyncio.run(
            run_metadata_backfill(
                metadata_fetcher=fetcher,
                database=FakeDatabase(),
                metadata_indexer=metadata_indexer,
                hybrid_indexer=hybrid_indexer,
                categories=["cs.LG"],
                from_date=None,
                to_date=None,
                batch_size=1,
                checkpoint_file=checkpoint,
            )
        )
