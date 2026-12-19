"""Offline checks for the optional Colab landmark paper manifest."""

import gzip
import json
import sys
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest

from tools import bulk_import_embeddings as importer


def archive(path, *rows):
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")
    return path


@pytest.fixture
def pair():
    paper = dict(id=str(uuid4()), arxiv_id="1802.08797v2", title="Title", authors=["Ada"], abstract="Summary",
                 categories=["cs.AI"], published_date="2018-02-24T00:00:00Z", pdf_url="https://arxiv.org/pdf/1802.08797v2",
                 raw_text="Research text", sections=None, parser_used="pdfium",
                 chunking=dict(chunk_size=600, overlap_size=100, min_chunk_size=100))
    chunk = dict(arxiv_id=paper["arxiv_id"], paper_id=paper["id"], chunk_index=0, chunk_text=paper["raw_text"],
                 embedding_model="jina-embeddings-v3", embedding=[0.1] * 1024)
    return paper, chunk


@pytest.mark.parametrize("with_manifest", [True, False])
def test_dry_run_never_connects(tmp_path, pair, monkeypatch, capsys, with_manifest):
    paper, chunk = pair
    argv = ["import", str(archive(tmp_path / "chunks.gz", chunk)), "--dry-run"]
    if with_manifest:
        argv += ["--papers", str(archive(tmp_path / "papers.gz", paper))]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(importer, "create_engine", lambda *_: pytest.fail("unexpected database connection"))
    monkeypatch.setattr(importer, "make_opensearch_client_fresh", lambda: pytest.fail("unexpected search connection"))
    importer.main()
    assert "1 valid chunks" in capsys.readouterr().out


def test_manifest_must_match_both_directions(tmp_path, pair):
    paper, chunk = pair
    papers = archive(tmp_path / "papers.gz", paper)
    for bad in (dict(chunk, arxiv_id="1802.08797v1"), dict(chunk, paper_id=str(uuid4()))):
        with pytest.raises(ValueError, match="does not match"):
            importer.validate_pair(papers, archive(tmp_path / "chunks.gz", bad))
    with pytest.raises(ValueError, match="Missing chunks"):
        importer.validate_pair(papers, archive(tmp_path / "chunks.gz"))
    with pytest.raises(ValueError, match="Duplicate"):
        importer.validate_pair(archive(papers, paper, dict(paper, arxiv_id="1802.08797v1", id=str(uuid4()))), None)
    with pytest.raises(ValueError, match="incomplete"):
        importer.validate_pair(archive(papers, dict(paper, raw_text=None)), None)


def test_reuses_exact_database_ids_and_registers_only_new_papers(tmp_path, pair):
    paper, chunk = pair
    new = dict(paper, id=str(uuid4()), arxiv_id="1703.00564v1")
    papers = archive(tmp_path / "papers.gz", paper, new)
    chunks = archive(tmp_path / "chunks.gz", chunk, dict(chunk, arxiv_id=new["arxiv_id"], paper_id=new["id"]))
    ids, count = importer.validate_pair(papers, chunks)
    assert count == 2
    db_id = uuid4()
    session, search = MagicMock(), MagicMock()
    session.execute.return_value = [(paper["arxiv_id"], db_id)]
    stored = [dict(paper, id=str(db_id), title="Authoritative title"), new]
    session.scalars.return_value = stored
    search.bulk_index_paper_metadata.return_value = {"success": 2, "failed": 0}

    resolved = importer.register_papers(session, search, papers, ids)
    session.add.assert_called_once()
    inserted = session.add.call_args.args[0]
    assert inserted.id == UUID(new["id"]) and inserted.pdf_processed
    assert inserted.raw_text == new["raw_text"]
    session.commit.assert_called_once()
    search.bulk_index_paper_metadata.assert_called_once_with(stored)
    actions = list(importer.actions(chunks, "index", resolved))
    assert [a["_source"]["paper_id"] for a in actions] == [str(db_id), new["id"]]
    assert [a["_id"] for a in actions] == ["1802.08797v2:0", "1703.00564v1:0"]


def test_version_conflict_precedes_writes(tmp_path, pair):
    paper, _ = pair
    session, search = MagicMock(), MagicMock()
    session.execute.return_value = [("1802.08797v1", uuid4())]
    with pytest.raises(ValueError, match="Version conflict"):
        importer.register_papers(session, search, archive(tmp_path / "papers.gz", paper),
                                 {paper["arxiv_id"]: paper["id"]})
    session.add.assert_not_called()
    session.commit.assert_not_called()
    search.bulk_index_paper_metadata.assert_not_called()
