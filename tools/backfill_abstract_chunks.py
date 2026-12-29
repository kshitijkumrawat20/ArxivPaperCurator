"""Seed BM25 evidence for catalog papers that have zero search chunks."""
from sqlalchemy import select

from src.db.factory import make_database
from src.models.paper import Paper
from src.services.opensearch.factory import make_opensearch_client_fresh


def main():
    db = make_database()
    search = make_opensearch_client_fresh()
    cursor = ""
    created = 0
    try:
        while True:
            with db.get_session() as session:
                rows = session.execute(select(Paper.arxiv_id, Paper.title, Paper.abstract, Paper.authors,
                    Paper.categories, Paper.published_date).where(Paper.arxiv_id > cursor)
                    .order_by(Paper.arxiv_id).limit(100)).mappings().all()
            if not rows:
                break
            created += search.ensure_abstract_chunks([dict(row) for row in rows])
            cursor = rows[-1]["arxiv_id"]
        print(f"Created {created} abstract chunks")
    finally:
        db.teardown()


if __name__ == "__main__":
    main()
