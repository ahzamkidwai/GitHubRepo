# backend/app/vectorstore/qdrant_store.py

import uuid

from qdrant_client import QdrantClient, models

from app.config import (
    QDRANT_STORAGE_PATH,
    QDRANT_COLLECTION
)


class QdrantVectorStore:

    def __init__(
        self,
        collection_name: str = QDRANT_COLLECTION,
        vector_size: int = 384
    ):

        self.collection_name = collection_name
        self.vector_size = vector_size

        # Persistent local Qdrant database.
        self.client = QdrantClient(
            path=str(QDRANT_STORAGE_PATH)
        )

        self.create_collection()

    def create_collection(self):

        if not self.client.collection_exists(
            collection_name=self.collection_name
        ):

            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=self.vector_size,
                    distance=models.Distance.COSINE
                )
            )

        else:
            # Prevent accidentally indexing vectors with a
            # different dimensionality into an existing collection.
            collection_info = self.client.get_collection(
                collection_name=self.collection_name
            )

            actual_size = collection_info.config.params.vectors.size

            if actual_size != self.vector_size:
                raise ValueError(
                    f"Collection dimension is {actual_size}, "
                    f"but embedding dimension is {self.vector_size}. "
                    "Use a separate collection for the new model."
                )

    @staticmethod
    def make_point_id(chunk_id: str) -> str:
        """
        Convert the SHA-256 chunk ID into a deterministic UUID.
        Re-indexing the same chunk will update the same point.
        """

        return str(
            uuid.uuid5(uuid.NAMESPACE_URL, chunk_id)
        )

    def upsert_vectors(
        self,
        chunks: list[dict],
        embeddings: list[list[float]],
        batch_size: int = 64
    ) -> int:

        if len(chunks) != len(embeddings):
            raise ValueError(
                "Number of chunks and embeddings must match."
            )

        if not chunks:
            return 0

        total_upserted = 0

        for start in range(0, len(chunks), batch_size):

            batch_chunks = chunks[start:start + batch_size]
            batch_embeddings = embeddings[start:start + batch_size]

            points = []

            for chunk, vector in zip(
                batch_chunks,
                batch_embeddings
            ):

                if len(vector) != self.vector_size:
                    raise ValueError(
                        "Embedding dimension does not match "
                        "the Qdrant collection."
                    )

                payload = {
                    key: value
                    for key, value in chunk.items()
                    if value is not None
                }

                point = models.PointStruct(
                    id=self.make_point_id(chunk["chunk_id"]),
                    vector=vector,
                    payload=payload
                )

                points.append(point)

            self.client.upsert(
                collection_name=self.collection_name,
                points=points,
                wait=True
            )

            total_upserted += len(points)

        return total_upserted

    def search(
        self,
        query_vector: list[float],
        repository_id: str,
        limit: int = 5,
        language: str | None = None,
        file_path: str | None = None
    ) -> list[dict]:

        if len(query_vector) != self.vector_size:
            raise ValueError("Invalid query embedding dimension.")

        if limit < 1 or limit > 100:
            raise ValueError("limit must be between 1 and 100.")

        conditions = [
            models.FieldCondition(
                key="repository_id",
                match=models.MatchValue(value=repository_id)
            )
        ]

        if language:
            conditions.append(
                models.FieldCondition(
                    key="language",
                    match=models.MatchValue(value=language)
                )
            )

        if file_path:
            conditions.append(
                models.FieldCondition(
                    key="file_path",
                    match=models.MatchValue(value=file_path)
                )
            )

        results = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            query_filter=models.Filter(
                must=conditions
            ),
            limit=limit,
            with_payload=True
        )

        matches = []

        for point in results.points:

            matches.append({
                "score": point.score,
                "payload": point.payload
            })

        return matches

    def close(self):
        self.client.close()