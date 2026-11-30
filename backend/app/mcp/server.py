
import json
import logging
import sys
from typing import Optional, Any

from fastmcp import FastMCP

from app.retrieval.hybrid_retriever import HybridRetriever


# --------------------------------------------------
# Logging
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger("repomind.mcp")


# --------------------------------------------------
# MCP Server
# --------------------------------------------------

mcp = FastMCP(
    name="RepoMind",
    instructions="""
    RepoMind is an AI-powered repository intelligence server.

    It helps AI agents understand source code repositories
    through semantic search, keyword search, and dependency
    graph retrieval.

    Available capabilities:
    - Search source code.
    - Find functions and classes.
    - Explore related code.
    - Discover dependencies.
    - Retrieve context for code explanations.
    """
)


# --------------------------------------------------
# Hybrid Retriever Initialization
# --------------------------------------------------

_retriever = None


def get_retriever() -> HybridRetriever:
    """
    Initialize the hybrid retriever once and reuse it.
    """

    global _retriever

    if _retriever is None:
        logger.info("Initializing RepoMind Hybrid Retriever")
        _retriever = HybridRetriever()

    return _retriever


# --------------------------------------------------
# Response Serialization
# --------------------------------------------------

def serialize_result(data: Any) -> str:
    """
    Convert retrieval output into JSON-compatible text.
    """

    def normalize(value):

        if hasattr(value, "model_dump"):
            return normalize(value.model_dump())

        if hasattr(value, "dict") and callable(value.dict):
            return normalize(value.dict())

        if isinstance(value, dict):
            return {
                str(k): normalize(v)
                for k, v in value.items()
            }

        if isinstance(value, (list, tuple)):
            return [normalize(item) for item in value]

        if isinstance(value, set):
            return [normalize(item) for item in value]

        if isinstance(value, (str, int, float, bool)) or value is None:
            return value

        return str(value)

    return json.dumps(
        normalize(data),
        indent=2,
        ensure_ascii=False,
        default=str,
    )


def run_retrieval(
    repository_id: str,
    query: str,
    limit: int = 10,
    language: Optional[str] = None,
    file_path: Optional[str] = None,
    symbol_type: Optional[str] = None,
    graph_depth: int = 2,
):
    """
    Execute the existing Module 5 hybrid retrieval pipeline.
    """

    retriever = get_retriever()

    return retriever.retrieve(
        repository_id=repository_id,
        query=query,
        limit=limit,
        language=language,
        file_path=file_path,
        symbol_type=symbol_type,
        graph_depth=graph_depth,
    )


# ==================================================
# TOOL 1: SEARCH CODE
# ==================================================

@mcp.tool()
def search_code(
    repository_id: str,
    query: str,
    limit: int = 10,
    language: Optional[str] = None,
    file_path: Optional[str] = None,
) -> str:
    """
    Search source code using hybrid retrieval.

    Combines:
    - Semantic search through Qdrant.
    - Keyword search through BM25.
    - Dependency graph retrieval through NetworkX.

    Args:
        repository_id: ID of the indexed repository.
        query: Natural language or code search query.
        limit: Maximum number of final results.
        language: Optional programming language filter.
        file_path: Optional file path filter.

    Returns:
        Relevant code chunks with metadata and scores.
    """

    try:

        logger.info(
            "MCP search_code: repository=%s query=%s",
            repository_id,
            query,
        )

        result = run_retrieval(
            repository_id=repository_id,
            query=query,
            limit=limit,
            language=language,
            file_path=file_path,
        )

        return serialize_result(result)

    except Exception as exc:

        logger.exception("search_code failed")

        return serialize_result({
            "error": str(exc),
            "tool": "search_code",
        })


# ==================================================
# TOOL 2: GET SYMBOL
# ==================================================

@mcp.tool()
def get_symbol(
    repository_id: str,
    symbol_name: str,
    symbol_type: str = "function",
    limit: int = 5,
) -> str:
    """
    Find a particular function or class in a repository.

    Args:
        repository_id: Indexed repository ID.
        symbol_name: Function or class name.
        symbol_type: function, class, or another indexed symbol type.
        limit: Maximum results.

    Returns:
        Matching source code and metadata.
    """

    try:

        result = get_retriever().retrieve(
            repository_id=repository_id,
            query=symbol_name,
            limit=limit,
            symbol_type=symbol_type,
        )

        return serialize_result(result)

    except Exception as exc:

        logger.exception("get_symbol failed")

        return serialize_result({
            "error": str(exc),
            "tool": "get_symbol",
        })


# ==================================================
# TOOL 3: FIND DEPENDENCIES
# ==================================================

@mcp.tool()
def find_dependencies(
    repository_id: str,
    symbol_name: str,
    limit: int = 10,
    graph_depth: int = 2,
) -> str:
    """
    Find code related to a function or class.

    Uses the hybrid retrieval engine, including its
    NetworkX graph retrieval component.

    Args:
        repository_id: Indexed repository ID.
        symbol_name: Function or class to investigate.
        limit: Maximum results.
        graph_depth: Dependency traversal depth.

    Returns:
        Related code and dependency context.
    """

    try:

        result = get_retriever().retrieve(
            repository_id=repository_id,
            query=symbol_name,
            limit=limit,
            graph_depth=graph_depth,
        )

        return serialize_result(result)

    except Exception as exc:

        logger.exception("find_dependencies failed")

        return serialize_result({
            "error": str(exc),
            "tool": "find_dependencies",
        })


# ==================================================
# TOOL 4: EXPLAIN CODE
# ==================================================

@mcp.tool()
def explain_code(
    repository_id: str,
    query: str,
    limit: int = 8,
    language: Optional[str] = None,
) -> str:
    """
    Retrieve relevant source code context for explaining
    a function, class, module, or implementation.

    This tool retrieves context. The connected LLM
    generates the actual natural-language explanation.

    Args:
        repository_id: Indexed repository ID.
        query: What needs to be explained.
        limit: Maximum relevant code chunks.
        language: Optional language filter.

    Returns:
        Relevant source code and retrieval metadata.
    """

    try:

        result = run_retrieval(
            repository_id=repository_id,
            query=query,
            limit=limit,
            language=language,
        )

        return serialize_result({
            "task": "code_explanation",
            "query": query,
            "repository_id": repository_id,
            "retrieved_context": result,
            "instruction": (
                "Explain the requested implementation "
                "using the retrieved source code. "
                "Do not invent missing implementation details."
            ),
        })

    except Exception as exc:

        logger.exception("explain_code failed")

        return serialize_result({
            "error": str(exc),
            "tool": "explain_code",
        })


# ==================================================
# SERVER ENTRY POINT
# ==================================================

if __name__ == "__main__":

    logger.info("Starting RepoMind MCP Server")

    mcp.run(transport="stdio")
