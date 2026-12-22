"""Exercise the self-contained Colab notebook without a GPU, Drive, or network."""

import ast
import gzip
import json
import sys
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import numpy as np
import pytest
import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.models.paper import Paper
from src.services.indexing.hybrid_indexer import HybridIndexingService
from src.services.indexing.text_chunker import TextChunker
from src.services.opensearch.index_config_hybrid import ARXIV_PAPERS_CHUNKS_MAPPING
from tools.bulk_import_embeddings import actions
from tools.bulk_import_parsed_papers import import_updates
from tools.seed_landmark_metadata_and_export import export

NOTEBOOK = Path(__file__).resolve().parents[3] / "notebooks/colab_parse_and_embed.ipynb"
OPTIONS = dict(chunk_size=270, overlap_size=27, min_chunk_size=45, section_based=True)


def vectors(texts):
    return [[float(len(text))] * 1024 for text in texts]


@pytest.fixture
def nb(monkeypatch):
    torch = SimpleNamespace(
        inference_mode=lambda: lambda fn: fn, float16="fp16",
        amp=SimpleNamespace(autocast=MagicMock(return_value=nullcontext())),
        cuda=SimpleNamespace(OutOfMemoryError=MemoryError, empty_cache=MagicMock()),
    )
    scope = dict(torch=torch, np=np, model=MagicMock(encode=lambda texts, **kw: vectors(texts)),
                 MAX_PAGES=2, MAX_PDF_BYTES=1024, DELAY_SECONDS=3.5, PAPERS_PER_CHECKPOINT=2)
    for cell in json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]:
        if cell["cell_type"] != "code" or cell["id"] == "packages":
            continue
        source = "".join(cell["source"])
        ast.parse(source, feature_version=(3, 11))
        if cell["id"] in {"inputs", "resume", "download", "parse", "schema", "chunker",
                          "documents", "inference", "storage"}:
            exec(source, scope)
    scope["worker_type"] = scope["DoclingWorker"]
    scope["DoclingWorker"] = MagicMock()
    return scope


def fake_pdf(nb, pages):
    items = [(label, value) for content in pages[:2] for label, value in
             (("section_header", "Results"), ("text", content))]
    worker = nb["DoclingWorker"].return_value.__enter__.return_value
    worker.parse.side_effect = lambda _: nb["structured_pdf"](" ".join(pages[:2]), items)


def paper(key):
    return Paper(id=uuid4(), arxiv_id=key, title="Study", abstract="An overview of this work",
                 authors=["Ada", "Grace"], published_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
                 categories=["cs.AI"], pdf_url=f"https://arxiv.org/pdf/{key}")


@pytest.mark.asyncio
async def test_export_notebook_and_paired_import_match_live_indexer(nb, tmp_path, monkeypatch):
    engine = create_engine("sqlite://")
    Paper.__table__.create(engine)
    with Session(engine) as db:
        good, scanned = paper("2303.18223v4"), paper("2110.13900v5")
        db.add_all([good, scanned])
        db.commit()
        export(db, {good.id}, OPTIONS, tmp_path / nb["SOURCE"])
        papers = nb["load_export"](tmp_path)
        assert nb["pending"](papers, set(), False, None) == [papers[good.arxiv_id]]
        assert len(nb["pending"](papers, set(), True, 1)) == 1

        def download(self, key):
            if key == good.arxiv_id:
                fake_pdf(nb, ["large\x00 " * 980, "details " * 43, "unparsed page"])
            else:
                fake_pdf(nb, ["1", "2"])
            return b"%PDF-"

        monkeypatch.setattr(nb["PdfDownloader"], "fetch", download)
        nb["run"](tmp_path, False, None, 64)
        nb["run"](tmp_path, True, None, 64)
        nb["run"](tmp_path, True, None, 64)
        assert (tmp_path / nb["DONE"]).read_text().splitlines() == [good.arxiv_id, scanned.arxiv_id]
        assert json.loads((tmp_path / nb["FAILURES"]).read_text())["paper_id"] == str(scanned.id)
        chunks = tmp_path / nb["VECTORS"]
        stats = import_updates(db, tmp_path / nb["PARSED"], chunks=chunks)
        assert stats == dict(updated=1, skipped_mismatch=0, skipped_processed=0, skipped_fallback=1, failed=0)
        assert good.pdf_processed and not scanned.pdf_processed
        assert good.parser_used == "docling" and len(good.sections) == 2
        assert good.parser_metadata == {"source": "docling", "source_format": "pdf",
            "note": "Content extracted from PDF, metadata comes from arXiv API"}
        assert good.sections[0]["title"] == "Results"
        assert "\x00" not in good.raw_text and "unparsed" not in good.raw_text
        assert good.sections[1] == {"title": "Results (2)", "content": ("details " * 43).strip()}
        client, search = AsyncMock(), MagicMock()
        client.embed_passages.side_effect = lambda texts, batch_size: vectors(texts)
        indexer = HybridIndexingService(TextChunker(270, 27, 45), client, search)
        expected = {}
        for record in (good, scanned):
            await indexer.index_paper(dict(papers[record.arxiv_id], raw_text=record.raw_text, sections=record.sections))
            for item in search.bulk_index_chunks.call_args.args[0]:
                doc = item["chunk_data"]
                expected[f"{doc['arxiv_id']}:{doc['chunk_index']}"] = dict(doc, embedding=item["embedding"])
        actual = {a["_id"]: a["_source"] for a in actions(chunks, "arxiv-papers-chunks")}
        assert actual == expected
        assert all(doc.keys() <= ARXIV_PAPERS_CHUNKS_MAPPING["mappings"]["properties"].keys()
                   for doc in actual.values())
        assert actual["2110.13900v5:0"]["chunk_text"] == "Study Abstract: An overview of this work"
        assert actual["2303.18223v4:0"]["authors"] == "Ada, Grace"


def test_interrupted_group_resumes_and_changed_export_is_rejected(nb, tmp_path, monkeypatch):
    engine = create_engine("sqlite://")
    Paper.__table__.create(engine)
    with Session(engine) as db:
        db.add_all([paper(f"2401.0000{i}") for i in range(1, 4)])
        db.commit()
        export(db, set(), OPTIONS, tmp_path / nb["SOURCE"])
    fetch = MagicMock(side_effect=requests.ReadTimeout("offline"))
    monkeypatch.setattr(nb["PdfDownloader"], "fetch", fetch)
    nb["run"](tmp_path, True, 2, 64)
    first = (tmp_path / nb["VECTORS"]).read_bytes()
    checkpoint = nb["save_checkpoint"]
    nb["save_checkpoint"] = MagicMock(side_effect=OSError("worker disconnected"))
    with pytest.raises(OSError, match="disconnected"):
        nb["run"](tmp_path, True, None, 64)
    nb["save_checkpoint"] = checkpoint
    nb["run"](tmp_path, True, None, 64)
    assert fetch.call_count == 4
    assert (tmp_path / nb["VECTORS"]).read_bytes().startswith(first)
    assert len(list(actions(tmp_path / nb["VECTORS"], "chunks"))) == 3
    assert len((tmp_path / nb["FAILURES"]).read_text().splitlines()) == 3
    with gzip.open(tmp_path / nb["PARSED"], "rt") as rows:
        assert len(list(rows)) == 3
    with gzip.open(tmp_path / nb["SOURCE"], "wt") as stream:
        stream.write("")
    with pytest.raises(ValueError, match="Export"):
        nb["run"](tmp_path, True, None, 64)


def test_oom_backoff_mixed_precision_retry_and_invalid_vectors(nb):
    def encode(texts, **options):
        assert options["task"] == "retrieval.passage" and options["truncate_dim"] == 1024
        assert options["normalize_embeddings"] is True and max(map(len, texts)) <= 24000
        if len(texts) > 1:
            raise MemoryError()
        if nb["torch"].amp.autocast.call_args.kwargs["enabled"]:
            return [[np.nan, np.inf] * 512]
        return vectors(texts)

    nb["model"].encode = encode
    docs = [{"chunk_text": "word" * 7000}, {"chunk_text": "abc"}]
    assert nb["embed"](docs, 64) == 1
    assert [d["embedding"][0] for d in docs] == [24000, 3]
    nb["torch"].cuda.empty_cache.assert_called_once()
    nb["model"].encode = lambda *args, **kw: [[np.inf] * 1024]
    with pytest.raises(ValueError, match="FP32"):
        nb["embed"](docs, 1)


def test_download_limits_and_retry_after(nb):
    session = MagicMock()
    clock = nb["time"] = MagicMock()
    clock.monotonic.return_value = 0
    busy, ok = MagicMock(), MagicMock()
    busy.status_code = 429
    busy.raw.headers = {"Retry-After": "20"}
    busy.raise_for_status.side_effect = requests.HTTPError("rate limited")
    ok.status_code = 200
    ok.headers = {}
    ok.iter_content.return_value = [b"%PDF-", b"contents"]
    session.get.return_value.__enter__.side_effect = [busy, ok, ok]
    downloader = nb["PdfDownloader"](session)
    assert downloader.fetch("2110.13900v5") == b"%PDF-contents"
    clock.sleep.assert_called_once_with(20)
    ok.iter_content.return_value = [b"x" * 1025]
    with pytest.raises(ValueError, match="size cap"):
        downloader.fetch("2303.18223")
    clock.sleep.assert_called_with(3.5)

@pytest.mark.parametrize("error", [TimeoutError("300s"), ValueError("corrupt")])
def test_failed_conversion_keeps_metadata_and_releases_gpu(nb, tmp_path, error):
    engine = create_engine("sqlite://")
    Paper.__table__.create(engine)
    with Session(engine) as db:
        db.add(paper("2401.00001"))
        db.commit()
        export(db, set(), OPTIONS, tmp_path / nb["SOURCE"])
    events = []
    manager = nb["DoclingWorker"].return_value
    def fail(_):
        events.append("parse")
        raise error
    manager.__enter__.return_value.parse.side_effect = fail
    manager.__exit__.side_effect = lambda *_: events.append("worker exited")
    nb["model"].to.side_effect = lambda _: events.append("cuda")
    nb["model"].cpu.side_effect = lambda: events.append("cpu")
    nb["PdfDownloader"].fetch = lambda self, key: b"pdf"
    nb["run"](tmp_path, True, None, 64)
    assert events == ["parse", "worker exited", "cuda", "cpu"]
    assert str(error) in (tmp_path / nb["FAILURES"]).read_text()
    with gzip.open(tmp_path / nb["PARSED"]) as rows:
        row = json.load(rows)
    assert row["raw_text"] is None and row["section"] == [] and row["pdf_processed"] is False
    assert list(actions(tmp_path / nb["VECTORS"], "chunks"))[0]["_source"]["chunk_text"].startswith("Study Abstract:")

def test_stuck_worker_is_killed_before_next_phase(nb):
    nb.update(DOCLING_DEVICE="cpu", PARSE_TIMEOUT_SECONDS=1,
              WORKER_SOURCE="def convert_pdfs(*args):\n    import time\n    time.sleep(60)")
    with nb["worker_type"]() as worker:
        with pytest.raises(TimeoutError, match="exceeded"):
            worker.parse(b"%PDF-")
        assert worker.process is None
