# backend/app/embeddings/embedding_service.py

from sentence_transformers import SentenceTransformer
from typing import Sequence
import numpy as np

from app.config import EMBEDDING_MODEL


class EmbeddingService:
    """
    Loads a local Sentence Transformer model
    and generates embeddings for code and queries.
    """

    def __init__(self, model_name: str = EMBEDDING_MODEL):

        self.model_name = model_name

        # Load model once when the service is initialized.
        self.model = SentenceTransformer(model_name)

        self.embedding_dimension = (
            self.model.get_sentence_embedding_dimension()
        )

    def generate_embedding(self, text: str) -> list[float]:

        if not text or not text.strip():
            raise ValueError("Cannot generate embedding for empty text.")

        vector = self.model.encode(
            text,
            normalize_embeddings=True,
            convert_to_numpy=True
        )

        return vector.astype(np.float32).tolist()

    def generate_embeddings(
        self,
        texts: Sequence[str],
        batch_size: int = 32
    ) -> list[list[float]]:

        if not texts:
            return []

        if any(not text or not text.strip() for text in texts):
            raise ValueError("Input contains empty text.")

        vectors = self.model.encode(
            list(texts),
            batch_size=batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=True
        )

        return vectors.astype(np.float32).tolist()

    def get_dimension(self) -> int:
        return self.embedding_dimension