"""Static OpenAI function-call definitions for the three internal (request-scoped) tools.

These tools need live DB/pipeline handles that depend on the current request,
so they are NOT registered in the MCP ToolRegistry.  Instead they are injected
into the LLM's ``tools`` parameter alongside the registry's MCP tools.
"""

from __future__ import annotations

INTERNAL_TOOL_NAMES: set[str] = {"rag_search", "graph_query", "fusion_search"}

RAG_SEARCH_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "rag_search",
        "description": (
            "Search ingested documents using semantic + hybrid RAG retrieval. "
            "Use for questions about uploaded documents, research papers, or any stored knowledge."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query to run against ingested documents",
                },
                "doc_id": {
                    "type": "string",
                    "description": "Optional — scope search to a single document ID",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of top results to retrieve (default 5)",
                    "default": 5,
                },
            },
            "required": ["query"],
        },
    },
}

GRAPH_QUERY_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "graph_query",
        "description": (
            "Query the Neo4j knowledge graph using natural language. "
            "Use for entity relationships, connections between concepts, or structured knowledge traversal."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural-language question about entities and relationships",
                },
                "entity_name": {
                    "type": "string",
                    "description": "Optional — seed entity for traversal",
                },
                "include_viz": {
                    "type": "boolean",
                    "description": "Whether to include visualization data (default false)",
                    "default": False,
                },
            },
            "required": ["query"],
        },
    },
}

FUSION_SEARCH_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "fusion_search",
        "description": (
            "Run RAG and graph search concurrently then fuse results. "
            "Use when a question needs both document context AND entity relationship context for a complete answer."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The question that needs both document and graph context",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of top results to retrieve (default 5)",
                    "default": 5,
                },
            },
            "required": ["query"],
        },
    },
}

ALL_INTERNAL_TOOLS: list[dict] = [RAG_SEARCH_TOOL, GRAPH_QUERY_TOOL, FUSION_SEARCH_TOOL]


def get_internal_tool_descriptions() -> list[dict[str, str]]:
    """Return name + description pairs for every internal tool (for the /agent/tools endpoint)."""
    return [
        {"name": t["function"]["name"], "description": t["function"]["description"]}
        for t in ALL_INTERNAL_TOOLS
    ]
