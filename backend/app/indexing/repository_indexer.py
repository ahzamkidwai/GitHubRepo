# backend/app/indexing/repository_indexer.py

import json
import uuid

from pathlib import Path

from app.config import REPOSITORY_STORAGE_PATH
from app.embeddings.embedding_service import EmbeddingService
from app.vectorstore.qdrant_store import QdrantVectorStore


class RepositoryIndexer:

    def __init__(self):

        self.embedding_service = EmbeddingService()

        self.vector_store = QdrantVectorStore(
            vector_size=self.embedding_service.get_dimension()
        )

    @staticmethod
    def validate_repository_id(repository_id: str):

        try:
            uuid.UUID(repository_id)
        except ValueError as error:
            raise ValueError("Invalid repository ID.") from error

    def get_repository_path(self, repository_id: str) -> Path:

        self.validate_repository_id(repository_id)

        storage_root = Path(
            REPOSITORY_STORAGE_PATH
        ).resolve()

        repository_path = (
            storage_root / repository_id
        ).resolve()

        try:
            repository_path.relative_to(storage_root)
        except ValueError as error:
            raise ValueError(
                "Invalid repository storage path."
            ) from error

        if not repository_path.is_dir():
            raise FileNotFoundError("Repository not found.")

        return repository_path

    def load_chunks(self, repository_path: Path) -> dict:

        manifest_path = (
            repository_path / "chunks_manifest.json"
        )

        if not manifest_path.exists():
            raise FileNotFoundError(
                "Chunk manifest not found. "
                "Run Module 3 before indexing."
            )

        with manifest_path.open("r", encoding="utf-8") as file:
            return json.load(file)

    @staticmethod
    def prepare_embedding_text(chunk: dict) -> str:
        """
        Combine code with useful metadata to give the
        embedding model additional semantic context.
        """

        return f"""
        Programming Language: {chunk.get('language', '')}

        File: {chunk.get('file_path', '')}

        Symbol Type: {chunk.get('chunk_type', '')}

        Function or Class Name: {chunk.get('qualified_name', '')}

        Parent Symbol: {chunk.get('parent_symbol', '')}

        Parameters: {', '.join(chunk.get('parameters', []))}

        Source Code:
        {chunk.get('code', '')}
        """.strip()

    def index_repository(
        self,
        repository_id: str
    ) -> dict:

        repository_path = self.get_repository_path(
            repository_id
        )

        manifest = self.load_chunks(repository_path)

        chunks = manifest.get("chunks", [])

        if not chunks:
            return {
                "repository_id": repository_id,
                "total_chunks": 0,
                "indexed_vectors": 0,
                "message": "No code chunks available for indexing."
            }

        # Attach repository ID to every payload.
        for chunk in chunks:
            chunk["repository_id"] = repository_id

        # Prepare text for embedding.
        texts = [
            self.prepare_embedding_text(chunk)
            for chunk in chunks
        ]

        # Generate vectors in batches.
        embeddings = self.embedding_service.generate_embeddings(
            texts,
            batch_size=32
        )

        # Store vectors and metadata.
        indexed_count = self.vector_store.upsert_vectors(
            chunks=chunks,
            embeddings=embeddings,
            batch_size=64
        )

        return {
            "repository_id": repository_id,
            "repository_name": manifest.get("repository_name"),
            "total_chunks": len(chunks),
            "indexed_vectors": indexed_count,
            "embedding_model": self.embedding_service.model_name,
            "embedding_dimension": self.embedding_service.get_dimension(),
            "vector_database": "Qdrant",
            "collection": self.vector_store.collection_name
        }