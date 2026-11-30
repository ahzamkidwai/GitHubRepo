
from functools import lru_cache
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.retrieval.hybrid_retriever import HybridRetriever


router = APIRouter(
    prefix="/api/repositories",
    tags=["Hybrid Retrieval"],
)


@lru_cache(maxsize=1)
def get_hybrid_retriever():
    """Load retrieval services once per application process."""
    return HybridRetriever()


class HybridSearchRequest(BaseModel):
    query: str = Field(
        min_length=3,
        max_length=2000,
    )

    limit: int = Field(
        default=10,
        ge=1,
        le=100,
    )

    language: str | None = None
    file_path: str | None = None
    symbol_type: str | None = None

    semantic_limit: int = Field(default=20, ge=1, le=100)
    keyword_limit: int = Field(default=20, ge=1, le=100)
    graph_limit: int = Field(default=20, ge=1, le=100)

    graph_depth: int = Field(default=2, ge=1, le=5)


@router.post("/{repository_id}/retrieve")
def hybrid_retrieve(
    repository_id: str,
    request: HybridSearchRequest,
):
    try:
        UUID(repository_id)

        retriever = get_hybrid_retriever()

        result = retriever.retrieve(
            repository_id=repository_id,
            query=request.query,
            limit=request.limit,
            language=request.language,
            file_path=request.file_path,
            symbol_type=request.symbol_type,
            semantic_limit=request.semantic_limit,
            keyword_limit=request.keyword_limit,
            graph_limit=request.graph_limit,
            graph_depth=request.graph_depth,
        )

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except HTTPException:
        raise

    except Exception as exc:
        # Replace print with structured logging in production.
        print(f"Hybrid retrieval error: {exc}")

        raise HTTPException(
            status_code=500,
            detail="An error occurred during hybrid retrieval.",
        ) from exc
