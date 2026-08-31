import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

class ResponseAggregator:
    """
    Standardizes responses from domain agents into the certified ChatResponse schema.
    
    Guarantees:
    - Never invents or hallucinates sources.
    - Strictly deduplicates source paths with deterministic alphabetical ordering.
    - Preserves retrieved_chunks count and confidence_score.
    - Preserves exact factual answer text with zero modification.
    - Embeds rich agent metadata without breaking existing frontend contracts.
    """

    @staticmethod
    def aggregate(
        question: str,
        answer: str,
        sources: Optional[List[str]] = None,
        confidence_score: float = 10.0,
        retrieved_chunks: int = 1,
        agent_name: str = "MasterAgentCoordinator",
        metadata: Optional[Dict[str, Any]] = None,
        state: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Builds standardized response dictionary.
        """
        # Deterministically clean, filter and deduplicate sources
        cleaned_sources = sorted(list({
            s.strip() for s in (sources or [])
            if s and isinstance(s, str) and s.strip()
        }))

        agent_meta = {
            "agent_name": agent_name
        }
        if metadata and isinstance(metadata, dict):
            agent_meta.update(metadata)

        if state is not None:
            if hasattr(state, "request_id") and state.request_id:
                agent_meta["request_id"] = state.request_id
            if hasattr(state, "session_id") and state.session_id:
                agent_meta["session_id"] = state.session_id
            if hasattr(state, "execution_trace") and state.execution_trace:
                agent_meta["execution_trace"] = [
                    s.to_dict() if hasattr(s, "to_dict") else s for s in state.execution_trace
                ]
            if hasattr(state, "total_latency_ms") and state.total_latency_ms > 0:
                agent_meta["total_latency_ms"] = round(state.total_latency_ms, 2)

        return {
            "question": question.strip(),
            "answer": answer.strip(),
            "retrieved_chunks": max(0, int(retrieved_chunks)),
            "sources": cleaned_sources,
            "confidence_score": float(confidence_score),
            "agent_metadata": agent_meta
        }
