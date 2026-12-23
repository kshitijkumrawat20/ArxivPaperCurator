import asyncio
import logging
from datetime import datetime, timedelta, timezone

from src.db.factory import make_database
from src.services.indexing.factory import make_hybrid_indexing_service
from src.services.metadata_indexing import MetadataIndexingService
from src.services.opensearch.factory import make_opensearch_client_fresh

logger = logging.getLogger(__name__)


async def _index_papers_with_chunks(papers, recent_papers=None, indexing_service=None):
    """Async helper to index papers with chunking and embeddings."""
    indexing_service = indexing_service or make_hybrid_indexing_service()

    def serialize(paper):
        if not hasattr(paper, "__dict__"):
            return paper
        return {
            "id": str(paper.id),
            "arxiv_id": paper.arxiv_id,
            "title": paper.title,
            "authors": paper.authors,
            "abstract": paper.abstract,
            "categories": paper.categories,
            "published_date": paper.published_date,
            "raw_text": paper.raw_text,
            "sections": paper.sections,
        }

    papers_data = [serialize(paper) for paper in papers]
    recent_data = [serialize(paper) for paper in (recent_papers or [])]
    stats = await indexing_service.index_papers_batch(
        papers=papers_data, replace_existing=True
    )
    healing_stats = await indexing_service.index_missing_papers(recent_data, limit=30)
    for key in (
        "papers_processed",
        "total_chunks_created",
        "total_chunks_indexed",
        "total_embeddings_generated",
        "total_errors",
    ):
        stats[key] += healing_stats[key]
    stats["self_heal_papers_processed"] = healing_stats["papers_processed"]

    return stats


def index_papers_hybrid(**context):
    """Index papers with chunking and vector embeddings for hybrid search.

    This task:
    1. Fetches recently processed papers from PostgreSQL
    2. Chunks them into overlapping segments (600 words, 100 overlap)
    3. Generates embeddings using Jina AI
    4. Indexes chunks with embeddings into OpenSearch
    """
    try:
        database = make_database()

        ti = context.get("ti")

        fetch_results = None
        if ti:
            fetch_results = ti.xcom_pull(task_ids="fetch_daily_papers", key="fetch_results")

        with database.get_session() as session:
            from src.models.paper import Paper
            from src.respositories.paper import PaperRepository

            if (fetch_results or {}).get("curated"):
                async def index_selected():
                    service = make_hybrid_indexing_service()
                    totals = dict(papers_processed=0, total_chunks_created=0, total_chunks_indexed=0,
                                  total_embeddings_generated=0, total_errors=0, self_heal_papers_processed=0)
                    repository = PaperRepository(session)
                    for key in fetch_results["arxiv_ids"]:
                        paper = repository.get_by_arxiv_id(key)
                        if paper is None:
                            raise RuntimeError(f"Selected paper missing from database: {key}")
                        counts = await _index_papers_with_chunks([paper], indexing_service=service)
                        if counts["total_errors"] or not counts["total_chunks_indexed"]:
                            raise RuntimeError(f"Chunk indexing incomplete for {key}")
                        for name in totals:
                            totals[name] += counts[name]
                    return totals
                stats = asyncio.run(index_selected())
                ti.xcom_push(key="hybrid_index_stats", value=stats)
                return stats

            if fetch_results is not None and "arxiv_ids" in fetch_results:
                arxiv_ids = fetch_results.get("arxiv_ids", [])
                papers = session.query(Paper).filter(Paper.arxiv_id.in_(arxiv_ids)).all() if arxiv_ids else []
            elif fetch_results and fetch_results.get("papers_stored", 0) > 0:
                from sqlalchemy import desc

                papers = session.query(Paper).order_by(desc(Paper.created_at)).limit(fetch_results["papers_stored"]).all()
            else:
                cutoff_date = datetime.now(timezone.utc) - timedelta(days=1)
                papers = session.query(Paper).filter(Paper.created_at >= cutoff_date).all()

            recent_papers = PaperRepository(session).get_recent_papers(limit=30)

            logger.info(
                "Indexing %s new papers and checking %s recent papers for missing chunks",
                len(papers),
                len(recent_papers),
            )

            stats = asyncio.run(_index_papers_with_chunks(papers, recent_papers))

            logger.info(
                f"Hybrid indexing complete: {stats['papers_processed']} papers, "
                f"{stats['total_chunks_created']} chunks created, "
                f"{stats['total_chunks_indexed']} chunks indexed"
            )

            if ti:
                ti.xcom_push(key="hybrid_index_stats", value=stats)

            return stats

    except Exception as e:
        logger.error(f"Failed to index papers for hybrid search: {e}")
        raise


def index_papers_metadata(**context):
    """Independently upsert fetched paper metadata into the BM25 discovery index."""
    database = make_database()
    ti = context.get("ti")
    fetch_results = ti.xcom_pull(task_ids="fetch_daily_papers", key="fetch_results") if ti else None
    arxiv_ids = (fetch_results or {}).get("arxiv_ids", [])
    try:
        with database.get_session() as session:
            from src.respositories.paper import PaperRepository

            repository = PaperRepository(session)
            if (fetch_results or {}).get("curated"):
                from sqlalchemy import select
                from sqlalchemy.orm import load_only
                from src.models.paper import Paper

                query = select(Paper).where(Paper.arxiv_id.in_(arxiv_ids)).options(load_only(
                    Paper.arxiv_id, Paper.title, Paper.abstract, Paper.authors, Paper.categories,
                    Paper.published_date, Paper.pdf_url, Paper.updated_at,
                ))
                fetched_papers = list(session.scalars(query))
            else:
                fetched_papers = repository.get_by_arxiv_ids(arxiv_ids)
            opensearch_client = make_opensearch_client_fresh()
            indexing = MetadataIndexingService(opensearch_client)

            def index_batches(papers):
                succeeded = failed = 0
                for start in range(0, len(papers), indexing.batch_size):
                    batch = papers[start : start + indexing.batch_size]
                    result = indexing.index_batch(batch)
                    succeeded += result["success"]
                    failed += result["failed"]
                    if result["failed"]:
                        logger.error(
                            "Metadata indexing partially failed: %s succeeded, %s failed; retry or run bounded DB sync",
                            succeeded,
                            failed,
                        )
                        raise RuntimeError(
                            f"Metadata indexing batch had {result['failed']} failed document(s)"
                        )
                return succeeded, failed

            succeeded, failed = index_batches(fetched_papers)

            # Scan PostgreSQL in stable keyset pages and only write IDs missing
            # from OpenSearch, so old partial-ingestion gaps also self-heal.
            last_arxiv_id = None
            while not (fetch_results or {}).get("curated"):
                page = repository.get_metadata_batch_after(last_arxiv_id, limit=500)
                if not page:
                    break
                indexed_ids = opensearch_client.get_indexed_metadata_arxiv_ids(
                    [paper.arxiv_id for paper in page],
                    raise_errors=True,
                )
                missing_papers = [
                    paper for paper in page if paper.arxiv_id not in indexed_ids
                ]
                page_success, page_failed = index_batches(missing_papers)
                succeeded += page_success
                failed += page_failed
                last_arxiv_id = page[-1].arxiv_id

            stats = {"papers_indexed": succeeded, "papers_failed": failed}
            if ti:
                ti.xcom_push(key="metadata_index_stats", value=stats)
            return stats
    finally:
        database.teardown()


def verify_hybrid_index(**context):
    """Verify hybrid index health and get statistics."""
    try:
        opensearch_client = make_opensearch_client_fresh()

        stats = opensearch_client.client.indices.stats(index=opensearch_client.index_name)

        count = opensearch_client.client.count(index=opensearch_client.index_name)

        paper_count_query = {"aggs": {"unique_papers": {"cardinality": {"field": "arxiv_id"}}}, "size": 0}

        paper_count_response = opensearch_client.client.search(index=opensearch_client.index_name, body=paper_count_query)

        unique_papers = paper_count_response["aggregations"]["unique_papers"]["value"]

        result = {
            "index_name": opensearch_client.index_name,
            "total_chunks": count["count"],
            "unique_papers": unique_papers,
            "avg_chunks_per_paper": (count["count"] / unique_papers if unique_papers > 0 else 0),
            "index_size_mb": stats["indices"][opensearch_client.index_name]["total"]["store"]["size_in_bytes"] / (1024 * 1024),
        }

        logger.info(
            f"Hybrid index stats: {result['total_chunks']} chunks, "
            f"{result['unique_papers']} papers, "
            f"{result['avg_chunks_per_paper']:.1f} chunks/paper"
        )

        return result

    except Exception as e:
        logger.error(f"Failed to verify hybrid index: {e}")
        raise
