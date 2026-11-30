# backend/app/api/search.py

from functools import lru_cache

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.indexing.repository_indexer import RepositoryIndexer


router = APIRouter(
    prefix="/api/repositories",
    tags=["Repository Embeddings and Search"]
)


@lru_cache(maxsize=1)
def get_indexer() -> RepositoryIndexer:
    # Initialize the model and Qdrant client only when needed.
    return RepositoryIndexer()


class SearchRequest(BaseModel):

    query: str = Field(
        min_length=3,
        max_length=2000
    )

    limit: int = Field(
        default=5,
        ge=1,
        le=100
    )

    language: str | None = None

    file_path: str | None = None


@router.post("/{repository_id}/index")
def index_repository(repository_id: str):

    try:
        indexer = get_indexer()

        result = indexer.index_repository(
            repository_id
        )

        return {
            "success": True,
            "message": "Repository embedding generation completed.",
            "result": result
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except FileNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        )

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Indexing failed: {error}"
        )


@router.post("/{repository_id}/search")
def search_repository(
    repository_id: str,
    request: SearchRequest
):

    try:
        indexer = get_indexer()

        # Verify repository exists.
        indexer.get_repository_path(repository_id)

        # Convert natural-language query into a vector.
        query_vector = (
            indexer.embedding_service.generate_embedding(
                request.query
            )
        )

        # Search Qdrant.
        results = indexer.vector_store.search(
            query_vector=query_vector,
            repository_id=repository_id,
            limit=request.limit,
            language=request.language,
            file_path=request.file_path
        )

        return {
            "success": True,
            "query": request.query,
            "repository_id": repository_id,
            "total_results": len(results),
            "results": results
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except FileNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        )

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Search failed: {error}"
        )