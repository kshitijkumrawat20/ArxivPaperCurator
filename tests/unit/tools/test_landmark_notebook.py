"""Run the self-contained Colab cells without a GPU, model download, or live arXiv traffic."""

import gzip
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest
from tqdm.auto import tqdm

from tools.bulk_import_embeddings import validate_pair


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def notebook():
    torch = pytest.importorskip("torch")
    pytest.importorskip("pypdfium2")
    scope = dict(MODE="test", torch=torch, np=np, gzip=gzip, tqdm=tqdm)
    notebook = json.loads((ROOT / "notebooks/colab.ipynb").read_text(encoding="utf-8"))
    for cell in notebook["cells"]:
        source = "".join(cell["source"])
        if cell["cell_type"] == "code" and cell["id"] != "packages":
            compile(source, cell["id"], "exec")
        if cell["id"] in {"ids", "selection", "schema", "chunker", "documents", "fetch", "prepare",
                          "inference", "bundle"}:
            exec(source, scope)
    scope["fetch"] = lambda *args, **kwargs: pytest.fail("unexpected network access")
    return scope


def test_remote_snapshot_and_local_override(notebook, tmp_path):
    ids = notebook["read_targets"](None)
    assert len(ids) == 1016
    assert ids[0] == "1802.08797"
    local = tmp_path / "landmark_not_done.json"
    local.write_text(json.dumps([{"arxiv_id": ids[1]}, ids[1]+"v2", "arXiv:" + ids[2]]))
    assert notebook["read_targets"](local) == ids[1:3]
    assert notebook["read_targets"](local, 1) == ids[1:2]
    local.write_text('["../bad"]')
    with pytest.raises(ValueError, match="Invalid arXiv ID"):
        notebook["read_targets"](local)


def test_atom_version_and_requested_ids_only(notebook):
    xml = b"""<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><id>https://arxiv.org/abs/1802.08797v2</id><title>Real title</title>
      <author><name>A. Researcher</name></author><summary>Paper abstract</summary>
      <category term="cs.CV"/><published>2018-02-01T00:00:00Z</published></entry>
      <entry><id>https://arxiv.org/abs/1703.00564v3</id></entry></feed>"""
    notebook["fetch"] = lambda *args, **kwargs: SimpleNamespace(content=xml)
    result = notebook["arxiv_metadata"](["1802.08797"])
    assert list(result) == ["1802.08797"]
    assert result["1802.08797"]["arxiv_id"] == "1802.08797v2"
    assert result["1802.08797"]["categories"] == ["cs.CV"]
    assert result["1802.08797"]["authors"] == ["A. Researcher"]


def test_landmark_checkpoints_and_bulk_pair(notebook, tmp_path):
    a, b, c = notebook["SNAPSHOT_IDS"][:3]

    def row(key, text):
        return dict(id=str(uuid4()), arxiv_id=key + "v2", title="Paper " + key,
                    raw_text=text, sections=[], abstract="Abstract", authors=["Ada", "Lin"],
                    categories=["cs.CV"], published_date="2018-01-01T00:00:00Z",
                    chunking={"chunk_size": 600, "overlap_size": 100, "min_chunk_size": 100})

    existing = row(b, "existing " * 1300)
    source = tmp_path / "missing_papers.jsonl.gz"
    with gzip.open(source, "wt") as stream:
        for paper in (row("2201.00001", "unrelated"), existing):
            stream.write(json.dumps(paper) + "\n")

    requested = []

    def metadata(ids):
        requested.extend(ids)
        return {key: row(key, "fresh " * 400 if key == a else "") for key in ids}

    def encode(texts, **kwargs):
        assert kwargs["task"] == "retrieval.passage"
        return np.array([[len(text)] * 1024 for text in texts], dtype=np.float32)

    notebook.update(arxiv_metadata=metadata, fill_text=lambda paper: paper, model=SimpleNamespace(encode=encode))
    papers, errors = notebook["prepare"]([a, b, c], source, tmp_path)
    assert requested == [a, c]
    assert list(errors) == [c]  # Do not silently embed just the abstract or title.
    output = tmp_path / "landmark_embeddings.zip"
    notebook["write_landmarks"](papers, errors, tmp_path, output)
    with zipfile.ZipFile(output) as bundle:
        bundle.extractall(tmp_path)
        assert list(json.loads(bundle.read("report.json"))["failed"]) == [c]
    chunks = tmp_path / "embedded_chunks.jsonl.gz"
    ids, count = validate_pair(tmp_path / "papers.jsonl.gz", chunks)
    assert list(ids) == [a + "v2", b + "v2"]
    assert ids[b + "v2"] == existing["id"] and count == 4
    for doc in notebook["read_export"](chunks):
        assert doc["embedding"][0] == len(doc["chunk_text"])
        assert doc["authors"] == "Ada, Lin"

    # Resume without the export or a live model. Both completed shards must be reused.
    requested.clear()
    cached, errors = notebook["prepare"]([a, b], None, tmp_path)
    assert not requested and not errors
    notebook["model"] = None
    notebook["write_landmarks"](cached, errors, tmp_path, output)
    with zipfile.ZipFile(output) as bundle:
        assert bundle.read("embedded_chunks.jsonl.gz") == chunks.read_bytes()


def test_docling_worker_uses_heading_and_table_order(monkeypatch):
    import sys
    from unittest.mock import MagicMock
    path = ROOT / "notebooks/colab_parse_and_embed.ipynb"
    cells = {c["id"]: "".join(c["source"]) for c in json.loads(path.read_text(encoding="utf-8"))["cells"]}
    scope = {}
    exec(cells["parse"], scope)
    exec(scope["WORKER_SOURCE"], scope)
    modules = {}
    for name in ("datamodel.base_models", "datamodel.accelerator_options", "datamodel.pipeline_options",
                 "document_converter"):
        modules[name] = MagicMock()
        monkeypatch.setitem(sys.modules, "docling." + name, modules[name])
    converter = modules["document_converter"].DocumentConverter.return_value
    result = converter.convert.return_value
    result.status.value = "success"
    doc = result.document
    doc.export_to_text.return_value = "word " * 40
    table = MagicMock()
    table.label.value = "table"
    table.export_to_markdown.return_value = "| Heading |"
    heading = SimpleNamespace(text="Results", label=SimpleNamespace(value="section_header"))
    doc.iterate_items.return_value = [(heading, 1), (table, 2)]
    conn = MagicMock()
    conn.recv.side_effect = ["paper.pdf", EOFError()]
    scope["convert_pdfs"](conn, "cuda", 300, 80, 50 * 1024**2)
    converter.convert.assert_called_once_with("paper.pdf", page_range=(1, 80), max_file_size=50 * 1024**2)
    status, payload = conn.send.call_args.args[0]
    assert status == "ok"
    assert scope["structured_pdf"](*payload)["section"] == [{"title": "Results", "content": "| Heading |"}]
