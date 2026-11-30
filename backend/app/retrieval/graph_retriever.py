
import json
import re
from pathlib import Path
from collections import defaultdict
from typing import Any

import networkx as nx


class GraphRetriever:
    """Retrieve related code chunks through AST-derived relationships."""

    def __init__(self):
        self._cache: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _symbol_key(symbol: dict, file_path: str) -> str:
        return (
            symbol.get("symbol_id")
            or f"{file_path}::{symbol.get('qualified_name') or symbol.get('name')}"
        )

    @staticmethod
    def _normalise_name(name: str | None) -> str:
        if not name:
            return ""

        return name.strip().split("(")[0].split(".")[-1]

    def _resolve_symbol(
        self,
        name: str,
        file_path: str,
        symbols_by_file: dict,
        symbols_by_name: dict,
    ) -> str | None:

        name = self._normalise_name(name)

        if not name:
            return None

        # Prefer a match in the same source file.
        local_matches = symbols_by_file.get(file_path, [])

        for symbol in local_matches:
            if (
                symbol["name"] == name
                or symbol["qualified_name"] == name
                or symbol["qualified_name"].endswith(f".{name}")
            ):
                return symbol["node_id"]

        # Resolve globally only when the name is unambiguous.
        matches = symbols_by_name.get(name, [])

        if len(matches) == 1:
            return matches[0]["node_id"]

        return None

    def _build_graph(
        self,
        ast_manifest_path: Path,
    ) -> dict[str, Any]:

        modified_time = ast_manifest_path.stat().st_mtime
        cache_key = str(ast_manifest_path.resolve())

        cached = self._cache.get(cache_key)

        if cached and cached["modified_time"] == modified_time:
            return cached

        with ast_manifest_path.open("r", encoding="utf-8") as file:
            manifest = json.load(file)

        graph = nx.DiGraph()

        symbols_by_file = defaultdict(list)
        symbols_by_name = defaultdict(list)
        all_symbols = []

        # Create graph nodes from AST symbols.
        for file_data in manifest.get("files", []):
            file_path = file_data.get("file_path", "")

            for symbol in file_data.get("symbols", []):
                name = symbol.get("name", "")
                qualified_name = (
                    symbol.get("qualified_name") or name
                )

                if not name:
                    continue

                node_id = self._symbol_key(symbol, file_path)

                node = {
                    **symbol,
                    "node_id": node_id,
                    "file_path": file_path,
                }

                graph.add_node(node_id, **node)

                symbols_by_file[file_path].append(node)
                lookup_names = {
                    name,
                    self._normalise_name(qualified_name),
                }
                
                for lookup_name in lookup_names:
                    if lookup_name:
                        symbols_by_name[lookup_name].append(node)

                all_symbols.append(node)

        # Build CALLS relationships.
        for file_data in manifest.get("files", []):
            file_path = file_data.get("file_path", "")

            for call in file_data.get("calls", []):
                caller = call.get("caller")
                callee = call.get("callee")

                caller_id = self._resolve_symbol(
                    caller,
                    file_path,
                    symbols_by_file,
                    symbols_by_name,
                )

                callee_id = self._resolve_symbol(
                    callee,
                    file_path,
                    symbols_by_file,
                    symbols_by_name,
                )

                if caller_id and callee_id:
                    graph.add_edge(
                        caller_id,
                        callee_id,
                        relation="CALLS",
                    )

        # Build INHERITS relationships when base class names are available.
        for symbol in all_symbols:
            for base_class in symbol.get("base_classes", []):
                base_id = self._resolve_symbol(
                    base_class,
                    symbol["file_path"],
                    symbols_by_file,
                    symbols_by_name,
                )

                if base_id:
                    graph.add_edge(
                        symbol["node_id"],
                        base_id,
                        relation="INHERITS",
                    )

        result = {
            "modified_time": modified_time,
            "graph": graph,
            "symbols": all_symbols,
        }

        self._cache[cache_key] = result

        return result

    def search(
        self,
        ast_manifest_path: Path,
        query: str,
        chunks: list[dict],
        seed_results: list[dict] | None = None,
        limit: int = 10,
        max_depth: int = 2,
    ) -> list[dict]:

        data = self._build_graph(ast_manifest_path)

        graph = data["graph"]
        symbols = data["symbols"]

        # Map AST symbols to their corresponding code chunks.
        chunks_by_symbol = defaultdict(list)

        for chunk in chunks:
            symbol_id = chunk.get("symbol_id")

            if symbol_id:
                chunks_by_symbol[symbol_id].append(chunk)

        seeds = set()

        # Seed graph search with symbols mentioned in the query.
        query_terms = set(re.findall(
            r"[a-zA-Z_][a-zA-Z0-9_]*",
            query.lower(),
        ))

        for symbol in symbols:
            names = {
                symbol.get("name", "").lower(),
                symbol.get("qualified_name", "").lower(),
            }

            if query_terms.intersection(names):
                seeds.add(symbol["node_id"])

        # Also use symbols found by semantic and BM25 retrieval.
        for result in seed_results or []:
            payload = result.get("payload", {})

            symbol_id = payload.get("symbol_id")

            if symbol_id and graph.has_node(symbol_id):
                seeds.add(symbol_id)

        if not seeds:
            return []

        # Use an undirected projection to find both callers and callees.
        undirected_graph = graph.to_undirected()

        related_nodes = {}

        for seed in seeds:
            distances = nx.single_source_shortest_path_length(
                undirected_graph,
                seed,
                cutoff=max_depth,
            )

            for node_id, distance in distances.items():
                if distance == 0:
                    continue

                if node_id not in related_nodes:
                    related_nodes[node_id] = distance
                else:
                    related_nodes[node_id] = min(
                        related_nodes[node_id],
                        distance,
                    )

        results = []

        for node_id, distance in related_nodes.items():
            symbol_chunks = chunks_by_symbol.get(node_id, [])

            for chunk in symbol_chunks:
                results.append({
                    "chunk_id": chunk["chunk_id"],
                    "payload": chunk,
                    "score": 1.0 / distance,
                    "source": "graph",
                    "graph_distance": distance,
                })

        results.sort(
            key=lambda item: item["score"],
            reverse=True,
        )

        return results[:limit]
