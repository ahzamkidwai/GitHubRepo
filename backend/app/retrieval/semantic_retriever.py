from typing import Any


class SemanticRetriever:
    """Reuse Module 4 embedding and Qdrant services."""

    def __init__(self):
        from app.api.search import get_indexer

        self.indexer = get_indexer()

        # These are the service attributes used by the Module 4 indexer.
        self.embedding_service = getattr(
            self.indexer, "embedding_service", None
        )

        self.vector_store = (
            getattr(self.indexer, "vector_store", None)
            or getattr(self.indexer, "qdrant_store", None)
        )

        if self.embedding_service is None or self.vector_store is None:
            raise RuntimeError(
                "Could not access the embedding or Qdrant service "
                "from the Module 4 RepositoryIndexer. Check its "
                "attribute names in repository_indexer.py."
            )

    def search(
        self,
        repository_id: str,
        query: str,
        limit: int = 10,
        language: str | None = None,
        file_path: str | None = None,
    ) -> list[dict[str, Any]]:

        query_vector = self.embedding_service.generate_embedding(query)

        raw_results = self.vector_store.search(
            query_vector=query_vector,
            repository_id=repository_id,
            limit=limit,
            language=language,
            file_path=file_path,
        )

        results = []

        for item in raw_results:
            # Module 4's Qdrant store returns score and payload.
            payload = item.get("payload", {})

            if not payload.get("chunk_id"):
                continue

            results.append({
                "chunk_id": payload["chunk_id"],
                "payload": payload,
                "score": float(item.get("score", 0.0)),
                "source": "semantic",
            })

        return results