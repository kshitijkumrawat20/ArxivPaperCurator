"""Exercise the metadata-first CLI against SQLite and offline Atom responses."""

import gzip
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, call
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.config import ArxivSettings, ChunkingSettings
from src.models.paper import Paper
from tools import seed_landmark_metadata_and_export as seed


ATOM = """<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2303.18223v4</id>
    <title>Real Title</title><summary>Real abstract</summary>
    <published>2023-03-31T05:00:00Z</published>
    <author><name>Ada</name></author><author><name>Grace</name></author>
    <category term="cs.CL"/>
    <link type="application/pdf" href="http://arxiv.org/pdf/2303.18223v4"/>
  </entry>
</feed>"""


def response(status, text=""):
    return httpx.Response(status, text=text, headers={"Retry-After": "1"}, request=httpx.Request("GET", "https://test/"))


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    settings = SimpleNamespace(
        postgres_database_url=f"sqlite:///{tmp_path / 'papers.sqlite'}",
        arxiv=ArxivSettings(rate_limit_delay=0, api_max_retries=3),
        chunking=ChunkingSettings(chunk_size=301, overlap_size=40, min_chunk_size=44, section_based=False),
    )
    monkeypatch.setattr(seed, "get_settings", lambda: settings)
    get, sleep = AsyncMock(), AsyncMock()
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.setattr("asyncio.sleep", sleep)
    engine = create_engine(settings.postgres_database_url)
    Paper.__table__.create(engine)
    with Session(engine) as session:
        for key, processed in [("2110.13900v5", False), ("1806.01261v3", True)]:
            session.add(Paper(arxiv_id=key, pdf_processed=processed, title="Existing", authors="Surname, A.",
                              abstract="Text", categories=["cs.CV"], published_date=datetime(2021, 10, 1),
                              pdf_url=f"https://arxiv.org/pdf/{key}"))
        session.commit()
    source = tmp_path / "manifest.json"
    source.write_text(json.dumps(["2110.13900", "1806.01261v1", "2303.18223", "2303.18223v1",
                                  dict(arxiv_id="1802.08797", title="Hint\x00", category_hint="cs.\x00AI", year=2026)]))
    yield SimpleNamespace(engine=engine, source=str(source), get=get, sleep=sleep,
                          chunking=settings.chunking.model_dump(), journal=tmp_path / "ids.txt")
    engine.dispose()


def test_dry_run_reports_legacy_authors_without_writes(catalog, capsys):
    seed.main(["--file", catalog.source, "--dry-run", "--seed-only", str(catalog.journal)])
    log = capsys.readouterr().out
    assert "string_authors=2" in log
    assert "Curated=4 existing=2 missing=2 projected_export=3" in log
    catalog.get.assert_not_awaited()
    assert not catalog.journal.exists()
    with Session(catalog.engine) as session:
        assert list(session.scalars(select(Paper.authors))) == ["Surname, A."] * 2


def test_staged_seed_retries_preserves_ids_and_exports_all_pending(catalog, tmp_path, caplog):
    catalog.get.side_effect = [response(429), response(599), response(200, ATOM)]
    args = ["--file", catalog.source, "--seed-only", str(catalog.journal)]
    seed.main(args)
    journal = catalog.journal.read_text()
    seed.main(args)  # restarting must not refetch metadata or lose origin
    assert catalog.journal.read_text() == journal
    assert catalog.get.await_count == 3
    url = urlparse(catalog.get.await_args.args[0])
    assert url.netloc == "export.arxiv.org" and url.path == "/api/query"
    assert parse_qs(url.query) == {"id_list": ["2303.18223,1802.08797"], "max_results": ["2"]}
    assert catalog.sleep.await_args_list == [call(3.0), call(1.0), call(3.0), call(1.0), call(3.0)]
    assert "Manifest fallback for arXiv IDs: 1802.08797" in caplog.text
    output = tmp_path / "pending.gz"
    seed.main(["--export-only", str(catalog.journal), "--output", str(output)])
    with gzip.open(output, "rt", encoding="utf-8") as stream:
        rows = {row["arxiv_id"]: row for row in map(json.loads, stream)}
    assert set(rows) == {"2303.18223v4", "1802.08797", "2110.13900v5"}
    assert {row["id"] for row in rows.values() if row["origin"] == "new"} == set(journal.splitlines())
    assert rows["2110.13900v5"]["origin"] == "existing_meta_only"
    assert rows["2110.13900v5"]["authors"] == ["Surname, A."]
    assert rows["1802.08797"]["title"] == "Hint"
    assert rows["1802.08797"]["categories"] == ["cs.AI"]
    assert rows["1802.08797"]["authors"] == []
    assert rows["1802.08797"]["published_date"] == "2018-02-01T00:00:00+00:00"
    with Session(catalog.engine) as session:
        papers = {p.arxiv_id: p for p in session.scalars(select(Paper))}
        assert len(papers) == 4 and papers["2110.13900v5"].authors == "Surname, A."
        for key, row in rows.items():
            assert papers[key].id == UUID(row["id"]) and not papers[key].pdf_processed
        assert rows["2303.18223v4"] == dict(
            id=str(papers["2303.18223v4"].id), arxiv_id="2303.18223v4", title="Real Title", abstract="Real abstract",
            authors=["Ada", "Grace"], categories=["cs.CL"], pdf_url="https://arxiv.org/pdf/2303.18223v4",
            published_date="2023-03-31T05:00:00+00:00", chunking=catalog.chunking, origin="new",
        )


def test_combined_command_handles_exhausted_retries(catalog, tmp_path, caplog):
    catalog.get.return_value = response(503)
    output = tmp_path / "papers.gz"
    seed.main(["--file", catalog.source, "--output", str(output)])
    assert catalog.get.await_count == 3
    assert "Manifest fallback for arXiv IDs: 2303.18223, 1802.08797" in caplog.text
    with gzip.open(output, "rt", encoding="utf-8") as stream:
        assert sum(row["origin"] == "new" for row in map(json.loads, stream)) == 2


def test_fallback_string_authors_and_timestamp_contract():
    row = seed.metadata_row(dict(arxiv_id="2303.18223", authors="Ada\x00", abstract="Hi\x00"), None)
    assert row["authors"] == ["Ada"] and row["abstract"] == "Hi"
    assert row["published_date"] == datetime(2023, 3, 1, tzinfo=timezone.utc)
    assert row["created_at"] == row["updated_at"] and row["created_at"].tzinfo is None
    assert row["pdf_processed"] is False and isinstance(row["id"], UUID)


def test_seed_rechecks_version_families_after_network_wait(catalog, tmp_path):
    def other_import(url):
        with Session(catalog.engine) as db:
            db.add(Paper(**seed.metadata_row(dict(arxiv_id="2303.18223v2", title="Other version"), None)))
            db.commit()
        return response(200, ATOM)

    catalog.get.side_effect = other_import
    output = tmp_path / "pending.gz"
    seed.main(["--file", catalog.source, "--output", str(output)])
    with gzip.open(output, "rt", encoding="utf-8") as stream:
        rows = {row["arxiv_id"]: row for row in map(json.loads, stream)}
    assert "2303.18223v4" not in rows
    assert rows["2303.18223v2"]["origin"] == "existing_meta_only"
    assert rows["1802.08797"]["origin"] == "new"
