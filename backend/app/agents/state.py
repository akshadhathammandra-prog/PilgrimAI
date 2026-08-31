import time
import uuid
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field, asdict

@dataclass
class AgentExecutionStep:
    """
    Represents a single discrete execution step by an agent or tool.
    Captures latency, status, retrieved counts, sources, and error messages.
    """
    agent_name: str
    action: str
    start_time: float = field(default_factory=time.time)
    latency_ms: float = 0.0
    status: str = "success"  # "success" | "fallback" | "error"
    error_message: Optional[str] = None
    retrieved_chunks: int = 0
    sources: List[str] = field(default_factory=list)

    def mark_completed(
        self,
        status: str = "success",
        error_message: Optional[str] = None,
        retrieved_chunks: int = 0,
        sources: Optional[List[str]] = None
    ) -> "AgentExecutionStep":
        """
        Marks this step as finished, calculating latency_ms from start_time.
        """
        self.latency_ms = max(0.0, (time.time() - self.start_time) * 1000.0)
        self.status = status
        self.error_message = error_message
        self.retrieved_chunks = retrieved_chunks
        if sources is not None:
            self.sources = sorted(list({s.strip() for s in sources if s and isinstance(s, str) and s.strip()}))
        return self

    def to_dict(self) -> Dict[str, Any]:
        """Serializes execution step to dictionary."""
        return {
            "agent_name": self.agent_name,
            "action": self.action,
            "start_time": self.start_time,
            "latency_ms": round(self.latency_ms, 2),
            "status": self.status,
            "error_message": self.error_message,
            "retrieved_chunks": self.retrieved_chunks,
            "sources": self.sources
        }

@dataclass
class AgentState:
    """
    Lightweight, request-scoped typed state container for PilgrimAI multi-agent execution.
    Maintains entity scope, execution plan, intermediate results, final response, and execution traces.
    """
    # 1. Request Identity & Session
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    session_id: Optional[str] = None
    timestamp: float = field(default_factory=time.time)

    # 2. Query Context
    raw_query: str = ""
    resolved_query: str = ""
    intent: str = "unknown"

    # 3. Entity Scope
    primary_temple: Optional[str] = None
    secondary_temples: List[str] = field(default_factory=list)
    categories: List[str] = field(default_factory=list)

    # 4. Routing & Execution Planning
    route: str = "unsupported"
    route_confidence: float = 0.0
    active_agent: Optional[str] = None
    execution_plan: List[str] = field(default_factory=list)

    # 5. Shared Context & Intermediate Results (for Phase 11B pipeline)
    retrieved_context: Dict[str, Any] = field(default_factory=dict)
    agent_intermediate_results: Dict[str, Any] = field(default_factory=dict)

    # 6. Final Response State
    final_answer: str = ""
    sources: List[str] = field(default_factory=list)
    confidence_score: float = 10.0
    retrieved_chunks: int = 0

    # 7. Execution Tracing
    execution_trace: List[AgentExecutionStep] = field(default_factory=list)
    total_latency_ms: float = 0.0

    def add_execution_step(self, step: AgentExecutionStep) -> None:
        """
        Appends an execution step and updates total latency.
        """
        self.execution_trace.append(step)
        self.total_latency_ms = sum(s.latency_ms for s in self.execution_trace)

    def add_sources(self, new_sources: List[str]) -> None:
        """
        Safely merges and deduplicates sources into state preserving alphabetical order.
        """
        existing_set = set(self.sources)
        for s in new_sources:
            if s and isinstance(s, str) and s.strip():
                existing_set.add(s.strip())
        self.sources = sorted(list(existing_set))

    def to_dict(self) -> Dict[str, Any]:
        """
        Serializes full state to dictionary for response payloads and logging.
        """
        return {
            "request_id": self.request_id,
            "session_id": self.session_id,
            "timestamp": self.timestamp,
            "raw_query": self.raw_query,
            "resolved_query": self.resolved_query,
            "intent": self.intent,
            "primary_temple": self.primary_temple,
            "secondary_temples": self.secondary_temples,
            "categories": self.categories,
            "route": self.route,
            "route_confidence": self.route_confidence,
            "active_agent": self.active_agent,
            "execution_plan": self.execution_plan,
            "retrieved_context": self.retrieved_context,
            "agent_intermediate_results": self.agent_intermediate_results,
            "final_answer": self.final_answer,
            "sources": self.sources,
            "confidence_score": self.confidence_score,
            "retrieved_chunks": self.retrieved_chunks,
            "execution_trace": [s.to_dict() for s in self.execution_trace],
            "total_latency_ms": round(self.total_latency_ms, 2)
        }
