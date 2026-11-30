
from pathlib import Path
from collections import defaultdict
from typing import Any
import json
import uuid

from app.config import REPOSITORY_STORAGE_PATH

from app.retrieval.semantic_retriever import SemanticRetriever
from app.retrieval.bm25_retriever import BM25Retriever
from app.retrieval.graph_retriever import GraphRetriever


class HybridRetriever:
    """Combine semantic, keyword and graph-based retrieval."""

    def __init__(self):
        self.semantic_retriever = SemanticRetriever()
        self.bm25_retriever = BM25Retriever()
        self.graph_retriever = GraphRetriever()

        self.rrf_k = 60

    def _get_repository_paths(
        self,
        repository_id: str,
    ) -> tuple[Path, Path]:

        try:
            repository_uuid = uuid.UUID(repository_id)
        except ValueError as exc:
            raise ValueError("Invalid repository ID.") from exc

        repository_path = (
            REPOSITORY_STORAGE_PATH / str(repository_uuid)
        ).resolve()

        storage_root = REPOSITORY_STORAGE_PATH.resolve()

        if not repository_path.is_relative_to(storage_root):
            raise ValueError("Invalid repository path.")

        chunks_manifest = repository_path / "chunks_manifest.json"
        ast_manifest = repository_path / "ast_manifest.json"

        if not chunks_manifest.exists():
            raise FileNotFoundError(
                "Chunk manifest not found. Run the chunking module first."
            )

        if not ast_manifest.exists():
            raise FileNotFoundError(
                "AST manifest not found. Run the parsing module first."
            )

        return chunks_manifest, ast_manifest

    @staticmethod
    def _load_chunks(manifest_path: Path) -> list[dict]:
        with manifest_path.open("r", encoding="utf-8") as file:
            manifest = json.load(file)

        return manifest.get("chunks", [])

    @staticmethod
    def _apply_filters(
        results: list[dict],
        language: str | None,
        file_path: str | None,
        symbol_type: str | None,
    ) -> list[dict]:

        filtered = []

        for result in results:
            payload = result.get("payload", {})

            if language and payload.get("language") != language:
                continue

            if file_path and file_path.lower() not in (
                payload.get("file_path") or ""
            ).lower():
                continue

            if symbol_type and payload.get("chunk_type") != symbol_type:
                continue

            filtered.append(result)

        return filtered

    def _reciprocal_rank_fusion(
        self,
        result_lists: dict[str, list[dict]],
    ) -> list[dict]:

        fused = {}

        for source, results in result_lists.items():
            for rank, result in enumerate(results, start=1):

                chunk_id = result["chunk_id"]

                if chunk_id not in fused:
                    fused[chunk_id] = {
                        "chunk_id": chunk_id,
                        "payload": result["payload"],
                        "rrf_score": 0.0,
                        "sources": [],
                        "component_scores": {},
                    }

                entry = fused[chunk_id]

                entry["rrf_score"] += (
                    1.0 / (self.rrf_k + rank)
                )

                if source not in entry["sources"]:
                    entry["sources"].append(source)

                entry["component_scores"][source] = result.get(
                    "score", 0.0
                )

        ranked_results = sorted(
            fused.values(),
            key=lambda item: item["rrf_score"],
            reverse=True,
        )

        return ranked_results

    def retrieve(
        self,
        repository_id: str,
        query: str,
        limit: int = 10,
        language: str | None = None,
        file_path: str | None = None,
        symbol_type: str | None = None,
        semantic_limit: int = 20,
        keyword_limit: int = 20,
        graph_limit: int = 20,
        graph_depth: int = 2,
    ) -> dict[str, Any]:

        chunks_manifest, ast_manifest = (
            self._get_repository_paths(repository_id)
        )

        chunks = self._load_chunks(chunks_manifest)

        # 1. Semantic retrieval using Module 4.
        semantic_results = self.semantic_retriever.search(
            repository_id=repository_id,
            query=query,
            limit=semantic_limit,
            language=language,
            file_path=file_path,
        )

        # 2. Keyword retrieval using BM25.
        keyword_results = self.bm25_retriever.search(
            repository_id=repository_id,
            manifest_path=chunks_manifest,
            query=query,
            limit=keyword_limit,
            language=language,
            file_path=file_path,
            symbol_type=symbol_type,
        )

        # Apply any additional filters to semantic results.
        semantic_results = self._apply_filters(
            semantic_results,
            language,
            file_path,
            symbol_type,
        )

        # 3. Graph retrieval seeded by semantic and keyword results.
        seed_results = semantic_results + keyword_results

        graph_results = self.graph_retriever.search(
            ast_manifest_path=ast_manifest,
            query=query,
            chunks=chunks,
            seed_results=seed_results,
            limit=graph_limit,
            max_depth=graph_depth,
        )

        graph_results = self._apply_filters(
            graph_results,
            language,
            file_path,
            symbol_type,
        )

        # 4. Combine rankings using RRF.
        result_lists = {
            "semantic": semantic_results,
            "bm25": keyword_results,
            "graph": graph_results,
        }

        final_results = self._reciprocal_rank_fusion(
            result_lists
        )

        final_results = final_results[:limit]

        return {
            "repository_id": repository_id,
            "query": query,
            "retrieval_methods": [
                "semantic",
                "bm25",
                "graph",
            ],
            "total_results": len(final_results),
            "results": final_results,
        }
