"""Run python -m tools.export_missing_papers inside the EC2 API container."""

import argparse
import json
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.config import get_settings
from src.models.paper import Paper
from src.services.opensearch.factory import make_opensearch_client_fresh


def export(session, search, chunking, output, full_text_only=False):
    if not search.client.indices.exists(index=search.index_name):
        raise RuntimeError(f"Missing chunk index {search.index_name}")
    ids = list(session.scalars(select(Paper.arxiv_id).order_by(Paper.arxiv_id)))
    written = metadata_only = 0
    temp = output.with_suffix(".jsonl.part")
    with temp.open("w", encoding="utf-8") as stream:
        for start in range(0, len(ids), 200):
            batch = ids[start:start + 200]
            counts = search.get_chunk_counts_by_arxiv_ids(batch, raise_errors=True)
            missing = [key for key in batch if counts[key] == 0]
            if not missing:
                continue
            query = select(Paper).where(Paper.arxiv_id.in_(missing)).order_by(Paper.arxiv_id)
            for paper in session.scalars(query.execution_options(yield_per=16)):
                if not (paper.raw_text or "").strip() and not paper.sections:
                    if full_text_only:
                        continue
                    metadata_only += 1
                row = dict(id=str(paper.id), arxiv_id=paper.arxiv_id, title=paper.title,
                           abstract=paper.abstract, authors=paper.authors, categories=paper.categories,
                           published_date=paper.published_date.isoformat(), raw_text=paper.raw_text,
                           sections=paper.sections, chunking=chunking)
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                written += 1
    temp.replace(output)
    print(f"{len(ids)} papers checked against {search.index_name}, {written} exported "
          f"({metadata_only} metadata only) to {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("missing_papers.jsonl"))
    parser.add_argument("--full-text-only", action="store_true", help="Skip papers without text or sections")
    args = parser.parse_args()
    settings = get_settings()
    engine = create_engine(settings.postgres_database_url)
    search = make_opensearch_client_fresh(settings)
    try:
        with Session(engine) as session:
            options = settings.chunking.model_dump(include={"chunk_size", "overlap_size", "min_chunk_size"})
            export(session, search, options, args.output, args.full_text_only)
    finally:
        engine.dispose()
        search.client.close()


if __name__ == "__main__":
    main()
