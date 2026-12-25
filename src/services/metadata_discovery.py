"""BM25 query construction and paper metadata discovery."""

import re
from datetime import date, timedelta
from typing import Any, Optional


ARXIV_ID = re.compile(r"(?:arxiv:\s*)?(\d{4}\.\d{4,5})(v\d+)?", re.IGNORECASE)


def build_metadata_search_query(
    query: str = "",
    size: int = 10,
    from_: int = 0,
    categories: Optional[list[str]] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    match_any: bool = False,
) -> dict[str, Any]:
    query = query.strip()
    sort = [{"published_date": {"order": "desc"}}, {"arxiv_id": {"order": "asc"}}]
    should = []
    match = ARXIV_ID.fullmatch(query)
    if match:
        base, version = match.groups()
        if version:
            clause = {"term": {"arxiv_id": base + version.lower()}}
        else:
            clause = {"bool": {"minimum_should_match": 1, "should": [
                {"term": {"arxiv_id": {"value": base, "boost": 100.0}}},
                {"prefix": {"arxiv_id": {"value": base + "v", "boost": 90.0}}},
            ]}}
    elif query:
        clause = {"multi_match": {"query": query, "fields": ["title^4", "abstract^2", "authors"],
                                  "type": "best_fields", "operator": "or" if match_any else "and"}}
        should = [
            {"match_phrase": {"title": {"query": query, "boost": 20.0}}},
            {"multi_match": {"query": query, "fields": ["title^8", "abstract^3"], "type": "phrase"}},
        ]
    else:
        clause = {"match_all": {}}
    if query:
        sort.insert(0, {"_score": {"order": "desc"}})
    filters = []
    if categories:
        filters.append({"terms": {"categories": categories}})
    published_range = {}
    if date_from:
        published_range["gte"] = date_from.isoformat()
    if date_to:
        # Use an exclusive next-day bound so date_to includes the whole date even
        # though indexed publication values are timestamps.
        published_range["lt"] = (date_to + timedelta(days=1)).isoformat()
    if published_range:
        filters.append({"range": {"published_date": published_range}})
    bool_query: dict[str, Any] = {"must": [clause]}
    if should:
        bool_query["should"] = should
    if filters:
        bool_query["filter"] = filters
    return {
        "query": {"bool": bool_query},
        "size": size,
        "from": from_,
        "track_total_hits": True,
        "sort": sort,
        "_source": ["arxiv_id", "title", "abstract", "authors", "categories", "published_date", "pdf_url"],
    }


class MetadataDiscoveryService:
    def __init__(self, opensearch_client: Any):
        self.opensearch_client = opensearch_client

    def search(self, **filters: Any) -> dict[str, Any]:
        body = build_metadata_search_query(**filters)
        response = self.opensearch_client.search_paper_metadata(body)
        hits_response = response.get("hits", {})
        total_data = hits_response.get("total", 0)
        total = total_data.get("value", 0) if isinstance(total_data, dict) else total_data
        hits = []
        for hit in hits_response.get("hits", []):
            source = dict(hit.get("_source", {}))
            source["score"] = hit.get("_score")
            source["source_url"] = source.get("pdf_url")
            hits.append(source)
        return {"total": total, "hits": hits}
