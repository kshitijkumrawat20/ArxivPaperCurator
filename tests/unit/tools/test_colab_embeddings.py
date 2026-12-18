import gzip
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from tqdm.auto import tqdm

from src.models.paper import Paper
from src.services.indexing.hybrid_indexer import HybridIndexingService
from src.services.indexing.text_chunker import TextChunker
from tools.bulk_import_embeddings import actions
from tools.export_missing_papers import export


@pytest.mark.asyncio
async def test_colab_archive_matches_live_indexer(tmp_path):
    torch = pytest.importorskip("torch")
    engine = create_engine("sqlite://")
    Paper.__table__.create(engine)
    search = MagicMock(index_name="arxiv-papers-chunks")
    search.get_chunk_counts_by_arxiv_ids.return_value = {"a": 1, "b": 0, "c": 0, "d": 0}
    options = dict(chunk_size=250, overlap_size=25, min_chunk_size=50)
    source = tmp_path / "papers.jsonl"
    output = tmp_path / "chunks.jsonl.gz"
    with Session(engine) as session:
        for key in "abcd":
            session.add(Paper(arxiv_id=key, title=key, authors=["A", "B"], abstract="Summary",
                              categories=["cs.AI"], published_date=datetime.now(timezone.utc),
                              pdf_url="https://example.org", raw_text="hello " * 830 if key == "b" else None,
                              sections=[{"title": "Results", "content": "study " * 140}] if key == "c" else None))
        session.commit()
        export(session, search, options, source, True)
        assert [json.loads(s)["arxiv_id"] for s in source.read_text().splitlines()] == ["b", "c"]
        export(session, search, options, source)
    papers = [json.loads(s) for s in source.read_text().splitlines()]
    assert [p["arxiv_id"] for p in papers] == ["b", "c", "d"]

    def vectors(texts):
        return [[float(len(text))] * 1024 for text in texts]

    def encode(texts, **kwargs):
        assert kwargs["task"] == "retrieval.passage"
        if len(texts) > 2:
            raise torch.cuda.OutOfMemoryError()
        return vectors(texts)

    scope = dict(gzip=gzip, torch=torch, np=np, tqdm=tqdm, model=SimpleNamespace(encode=encode))
    notebook = Path(__file__).resolve().parents[3] / "notebooks/colab.ipynb"
    for cell in json.loads(notebook.read_text(encoding="utf-8"))["cells"]:
        if cell["id"] in {"schema", "chunker", "documents", "inference"}:
            exec("".join(cell["source"]), scope)
    scope["write_archive"](source, output)
    client = AsyncMock()
    client.embed_passages.side_effect = lambda texts, batch_size: vectors(texts)
    service = HybridIndexingService(TextChunker(**options), client, search)
    expected = {}
    for paper in papers:
        await service.index_paper(paper)
        for item in search.bulk_index_chunks.call_args.args[0]:
            doc = item["chunk_data"]
            expected[f"{doc['arxiv_id']}:{doc['chunk_index']}"] = dict(doc, embedding=item["embedding"])
    actual = {}
    for _ in range(2):
        for action in actions(output, search.index_name):
            assert action["_op_type"] == "index"
            actual[action["_id"]] = action["_source"]
        assert actual == expected
