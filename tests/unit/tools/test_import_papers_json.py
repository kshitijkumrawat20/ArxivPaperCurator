import json

from tools.import_papers_json import (
    build_parser,
    filter_existing_records,
    normalize_arxiv_id,
    parse_landmark_papers,
    select_records,
)


def test_parse_object_and_string_json_formats(tmp_path):
    path = tmp_path / "landmarks.json"
    path.write_text(
        json.dumps([
            {"arxiv_id": "arxiv:1706.03762v7", "title": "Attention", "year": 2017, "signal_score": 99},
            "2303.18223",
        ]),
        encoding="utf-8",
    )

    records = parse_landmark_papers(path)

    assert [record["arxiv_id"] for record in records] == ["1706.03762", "2303.18223"]
    assert records[0]["title"] == "Attention"
    assert records[0]["year"] == 2017
    assert records[1]["year"] == 2023


def test_year_balanced_order_round_robins_from_2026_and_sorts_score():
    records = [
        {"arxiv_id": "2601.00001", "year": 2026, "signal_score": 10},
        {"arxiv_id": "2601.00002", "year": 2026, "signal_score": 20},
        {"arxiv_id": "2501.00001", "year": 2025, "signal_score": 15},
        {"arxiv_id": "2501.00002", "year": 2025, "signal_score": 5},
        {"arxiv_id": "1706.03762", "year": 2017, "signal_score": 100},
    ]

    ordered = select_records(records, limit=5, year_balanced=True)

    assert [record["year"] for record in ordered[:5]] == [2026, 2025, 2017, 2026, 2025]
    assert ordered[0]["arxiv_id"] == "2601.00002"
    assert ordered[3]["arxiv_id"] == "2601.00001"


def test_limit_and_existing_id_filtering():
    records = [
        {"arxiv_id": "1706.03762", "year": 2017},
        {"arxiv_id": "1810.04805", "year": 2018},
        {"arxiv_id": "2005.14165", "year": 2020},
    ]

    limited = select_records(records, limit=2, year_balanced=False)
    missing, skipped = filter_existing_records(
        limited,
        existing_ids=["1706.03762v7"],
    )

    assert [record["arxiv_id"] for record in limited] == ["1706.03762", "1810.04805"]
    assert [record["arxiv_id"] for record in missing] == ["1810.04805"]
    assert [record["arxiv_id"] for record in skipped] == ["1706.03762"]


def test_normalize_arxiv_id_strips_prefix_and_version():
    assert normalize_arxiv_id("  arXiv:1706.03762v7  ") == "1706.03762"


def test_skip_insights_flag_defaults_off_and_can_be_enabled():
    parser = build_parser()

    assert parser.parse_args(["--file", "papers.json"]).skip_insights is False
    assert parser.parse_args(["--file", "papers.json", "--skip-insights"]).skip_insights is True


def test_batch_delay_cli_default_and_override():
    parser = build_parser()
    assert parser.parse_args(["--file", "papers.json"]).batch_delay == 4.0
    assert parser.parse_args(["--file", "papers.json", "--batch-delay", "9"]).batch_delay == 9.0
