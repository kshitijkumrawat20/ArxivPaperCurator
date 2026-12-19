"""Import Colab chunks on EC2, optionally registering new papers from a companion manifest."""

import argparse
import gzip
import json
import math
import re
import sys
from pathlib import Path
from uuid import UUID

from opensearchpy.helpers import streaming_bulk
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, defer

from src.config import get_settings
from src.models.paper import Paper
from src.schema.arxiv.paper import PaperCreate
from src.services.metadata_indexing import MetadataIndexingService
from src.services.opensearch.factory import make_opensearch_client_fresh


def actions(path, index, paper_ids=None):
    seen = set()
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line, raw in enumerate(stream, 1):
            doc = json.loads(raw)
            key, number, vector = doc["arxiv_id"], doc["chunk_index"], doc["embedding"]
            if not (isinstance(key, str) and key.strip() and type(number) is int and number >= 0
                    and doc["paper_id"] and doc["chunk_text"].strip()
                    and doc["embedding_model"] == "jina-embeddings-v3"
                    and isinstance(vector, list) and len(vector) == 1024
                    and all(type(v) in (float, int) and math.isfinite(v) for v in vector)):
                raise ValueError(f"Invalid chunk or embedding at line {line}")
            doc_id = f"{key}:{number}"
            if doc_id in seen:
                raise ValueError(f"Duplicate chunk {doc_id} at line {line}")
            seen.add(doc_id)
            if paper_ids is not None:
                doc["paper_id"] = paper_ids[key]
            yield {"_op_type": "index", "_index": index, "_id": doc_id, "_source": doc}


def paper_rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line, raw in enumerate(stream, 1):
            row = json.loads(raw)
            paper = PaperCreate.model_validate(row)
            if not (re.fullmatch(r"\d{4}\.\d{4,5}v[1-9]\d*", paper.arxiv_id)
                    and paper.title.strip() and paper.abstract.strip() and paper.pdf_url.strip()
                    and ((paper.raw_text or "").strip() or paper.sections)):
                raise ValueError(f"Invalid or incomplete paper at manifest line {line}: {paper.arxiv_id}")
            yield Paper(id=UUID(row["id"]), **paper.model_dump(exclude={"pdf_processed"}), pdf_processed=True)


def validate_pair(papers, chunks):
    """Preflight both gzip streams before any writes. Keep only identities in memory."""
    ids, bases, uuids = {}, set(), set()
    for paper in paper_rows(papers):
        base = paper.arxiv_id.split("v")[0]
        if base in bases or paper.id in uuids:
            raise ValueError(f"Duplicate arXiv family or UUID: {paper.arxiv_id}")
        ids[paper.arxiv_id] = str(paper.id)
        bases.add(base)
        uuids.add(paper.id)
    if not ids:
        raise ValueError("Empty paper manifest")
    unmatched = set(ids)
    count = 0
    for item in actions(chunks, ""):
        doc = item["_source"]
        key = doc["arxiv_id"]
        if ids.get(key) != doc["paper_id"]:
            raise ValueError(f"Chunk {item['_id']} does not match the paper manifest")
        unmatched.discard(key)
        count += 1
    if unmatched:
        raise ValueError(f"Missing chunks for {len(unmatched)} papers, including {min(unmatched)}")
    return ids, count


def register_papers(session, search, path, ids):
    """Keep existing DB rows authoritative. A retry also repairs failed metadata writes."""
    requested = {key.split("v")[0]: key for key in ids}
    query = select(Paper.arxiv_id, Paper.id).execution_options(yield_per=1000)
    existing = {key: str(uid) for key, uid in session.execute(query) if key.split("v")[0] in requested}
    for key in existing:
        wanted = requested[key.split("v")[0]]
        if wanted not in existing:
            raise ValueError(f"Version conflict: database contains {key}, archive contains {wanted}")

    for i, paper in enumerate(paper_rows(path), 1):
        if paper.arxiv_id not in existing:
            session.add(paper)
        if i % 50 == 0:
            session.flush()
    session.commit()

    metadata = MetadataIndexingService(search)
    keys = list(ids)
    for start in range(0, len(keys), metadata.batch_size):
        batch = keys[start:start + metadata.batch_size]
        query = select(Paper).options(defer(Paper.raw_text), defer(Paper.sections)).where(Paper.arxiv_id.in_(batch))
        result = metadata.index_batch(session.scalars(query))
        if result["failed"] or result["success"] != len(batch):
            raise RuntimeError(f"Metadata indexing failed near {batch[0]}. Retry the same archives.")
    return {key: existing.get(key, uid) for key, uid in ids.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=Path("embedded_chunks.jsonl.gz"))
    parser.add_argument("--papers", type=Path, help="Companion papers.jsonl.gz to register in PostgreSQL and discovery")
    parser.add_argument("--dry-run", action="store_true", help="Validate locally without PostgreSQL or OpenSearch")
    args = parser.parse_args()
    paper_ids = None
    if args.papers:
        paper_ids, count = validate_pair(args.papers, args.file)
        print(f"{len(paper_ids)} papers matched to {count} valid chunks")
    if args.dry_run:
        if args.papers is None:
            print(sum(1 for _ in actions(args.file, "")), "valid chunks")
        return
    search = make_opensearch_client_fresh()
    client, index = search.client, search.index_name
    success = failed = 0
    try:
        mapping = client.indices.get_mapping(index=index)
        vector = mapping[index]["mappings"]["properties"]["embedding"]
        if vector.get("type") != "knn_vector" or vector.get("dimension") != 1024:
            raise RuntimeError(f"Incompatible embedding mapping on {index}")
        if args.papers:
            engine = create_engine(get_settings().postgres_database_url)
            try:
                with Session(engine) as session:
                    paper_ids = register_papers(session, search, args.papers, paper_ids)
            finally:
                engine.dispose()
        for ok, result in streaming_bulk(
            client, actions(args.file, index, paper_ids), chunk_size=500, max_chunk_bytes=8 * 1024 * 1024,
            max_retries=4, request_timeout=120, raise_on_error=False,
        ):
            if ok:
                success += 1
            else:
                failed += 1
                item = result["index"]
                print(item["_id"], item.get("status"), item.get("error"), file=sys.stderr)
        if success:
            client.indices.refresh(index=index)
        print(f"{index} indexed {success} chunks, {failed} failed")
        if failed:
            raise SystemExit(1)
    finally:
        client.close()


if __name__ == "__main__":
    main()
