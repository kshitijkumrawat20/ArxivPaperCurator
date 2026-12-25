from src.main import app


def test_paper_list_and_detail_routes_are_registered():
    registered_routes = set(app.openapi()["paths"])

    assert "/api/v1/papers/" in registered_routes
    assert "/api/v1/papers/discover" in registered_routes
    assert "/api/v1/papers/radar" in registered_routes
    assert "/api/v1/papers/match-project" in registered_routes
    assert "/api/v1/papers/{arxiv_id}/ask" in registered_routes
    assert "/api/v1/papers/{arxiv_id}" in registered_routes
    assert "/api/v1/me" in registered_routes
    assert "/api/v1/me/saved-papers" in registered_routes
    assert "/api/v1/me/saved-papers/{arxiv_id}" in registered_routes
    assert "/api/v1/me/projects" in registered_routes
    assert "/api/v1/me/projects/{project_id}" in registered_routes
    assert "/api/v1/billing/packs" in registered_routes
    assert "/api/v1/billing/checkout" in registered_routes
    assert "/api/v1/billing/history" in registered_routes
    assert "/api/v1/billing/webhooks/dodo" in registered_routes
