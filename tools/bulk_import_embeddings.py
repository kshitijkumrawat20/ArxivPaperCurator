"""Run python -m tools.bulk_import_embeddings [embedded_chunks.jsonl.gz] on EC2."""

import argparse
import gzip
import json
import math
import sys
from pathlib import Path

from opensearchpy.helpers import streaming_bulk

from src.services.opensearch.factory import make_opensearch_client_fresh


def actions(path, index):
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
            yield {"_op_type": "index", "_index": index, "_id": doc_id, "_source": doc}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=Path("embedded_chunks.jsonl.gz"))
    parser.add_argument("--dry-run", action="store_true", help="Validate locally without OpenSearch")
    args = parser.parse_args()
    if args.dry_run:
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
        for ok, result in streaming_bulk(
            client, actions(args.file, index), chunk_size=500, max_chunk_bytes=8 * 1024 * 1024,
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
