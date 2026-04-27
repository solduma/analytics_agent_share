from __future__ import annotations

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.knowledge.retrieval.dense import (
    get_sql_reference_dense_retriever,
)


def build_sql_retrieval_query(state: GraphState) -> str:
    """Extract the best available retrieval query from analysis state."""
    requirement_segments = state.get("requirement_segments") or []
    if requirement_segments:
        texts = [segment.get("text", "") for segment in requirement_segments if segment.get("text")]
        if texts:
            return "\n".join(texts)

    if state.get("semantic_extraction"):
        return str(state["semantic_extraction"])

    messages = state.get("messages") or []
    for message in reversed(messages):
        content = getattr(message, "content", None)
        msg_type = getattr(message, "type", None)
        if msg_type == "human" and content:
            return str(content)
        if isinstance(message, dict) and message.get("role") == "user" and message.get("content"):
            return str(message["content"])

    return ""


def retrieve_sql_reference_context(state: GraphState) -> str:
    """Retrieve SQL reference chunks and format them for prompt injection."""
    query = build_sql_retrieval_query(state).strip()
    if not query:
        return ""

    retriever = get_sql_reference_dense_retriever()
    docs = retriever.invoke(query)
    if not docs:
        return ""

    lines: list[str] = []
    for index, doc in enumerate(docs, start=1):
        metadata = doc.metadata or {}
        lines.append(f"[SQL_REFERENCE_{index}]")
        lines.append(f"source={metadata.get('source', '-')}")
        lines.append(f"chunk_index={metadata.get('chunk_index', '-')}")
        lines.append(doc.page_content.strip())
        lines.append("")

    return "\n".join(lines).strip()
