
import re
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi


class BM25Retriever:
    """Keyword-based retrieval over repository code chunks."""

    def __init__(self):
        self._cache: dict[str, dict[str, Any]] = {}

    @staticmethod
    def tokenize(text: str) -> list[str]:
        """
        Tokenize natural language and code identifiers.

        calculate_total becomes:
        calculate_total, calculate, total
        """
        if not text:
            return []

        # Preserve identifiers while also splitting snake_case.
        tokens = re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*|\d+", text.lower())

        expanded = []

        for token in tokens:
            expanded.append(token)

            # Split snake_case and camelCase identifiers.
            parts = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", token)
            parts = re.split(r"[_\W]+", parts.lower())

            expanded.extend(
                part for part in parts
                if part and part != token
            )

        return expanded

    @staticmethod
    def _matches_filters(
        chunk: dict,
        language: str | None,
        file_path: str | None,
        symbol_type: str | None,
    ) -> bool:
        if language and chunk.get("language") != language:
            return False

        if file_path and file_path.lower() not in (
            chunk.get("file_path") or ""
        ).lower():
            return False

        if symbol_type and chunk.get("chunk_type") != symbol_type:
            return False

        return True

    def _load_index(
        self,
        repository_id: str,
        manifest_path: Path,
    ) -> dict[str, Any]:

        cache_key = repository_id
        modified_time = manifest_path.stat().st_mtime

        cached = self._cache.get(cache_key)

        if cached and cached["modified_time"] == modified_time:
            return cached

        import json

        with manifest_path.open("r", encoding="utf-8") as file:
            manifest = json.load(file)

        chunks = manifest.get("chunks", [])

        valid_chunks = [
            chunk for chunk in chunks
            if chunk.get("chunk_id") and chunk.get("code")
        ]

        corpus = []

        for chunk in valid_chunks:
            searchable_text = " ".join([
                chunk.get("name", ""),
                chunk.get("qualified_name", ""),
                chunk.get("file_path", ""),
                chunk.get("language", ""),
                chunk.get("chunk_type", ""),
                chunk.get("code", ""),
            ])

            corpus.append(self.tokenize(searchable_text))

        bm25 = BM25Okapi(corpus) if corpus else None

        index = {
            "modified_time": modified_time,
            "chunks": valid_chunks,
            "bm25": bm25,
        }

        self._cache[cache_key] = index

        return index

    def search(
        self,
        repository_id: str,
        manifest_path: Path,
        query: str,
        limit: int = 10,
        language: str | None = None,
        file_path: str | None = None,
        symbol_type: str | None = None,
    ) -> list[dict]:

        index = self._load_index(repository_id, manifest_path)

        bm25 = index["bm25"]
        chunks = index["chunks"]

        if not bm25 or not chunks:
            return []

        query_tokens = self.tokenize(query)

        if not query_tokens:
            return []

        scores = bm25.get_scores(query_tokens)

        results = []

        for chunk, score in zip(chunks, scores):
            if score <= 0:
                continue

            if not self._matches_filters(
                chunk,
                language,
                file_path,
                symbol_type,
            ):
                continue

            results.append({
                "chunk_id": chunk["chunk_id"],
                "payload": chunk,
                "score": float(score),
                "source": "bm25",
            })

        results.sort(
            key=lambda item: item["score"],
            reverse=True,
        )

        return results[:limit]
