from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from dataclasses import dataclass

@dataclass
class AgentRouteDecision:
    """
    Data structure representing the deterministic routing decision for an agent.
    """
    agent_type: str        # "temple_info", "cross_temple_aggregation", "comparison", "itinerary", "unsupported"
    primary_temple: Optional[str]
    secondary_temples: list[str]
    categories: list[str]
    intent: str
    confidence: float
    raw_query: str
    execution_plan: list[str] = None

    def __post_init__(self):
        if self.execution_plan is None:
            self.execution_plan = [self.agent_type] if self.agent_type != "unsupported" else []

class BaseAgent(ABC):
    """
    Abstract base class for all domain agents in PilgrimAI.
    Ensures a standardized execution interface and uniform output formatting.
    """
    @property
    @abstractmethod
    def name(self) -> str:
        """Returns the canonical name of the agent."""
        pass

    @abstractmethod
    def execute(
        self,
        question: str,
        route_decision: Optional[AgentRouteDecision] = None,
        state: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Executes the agent's logic for the given question.
        Returns a dictionary compatible with ResponseAggregator:
        {
            "answer": str,
            "sources": list[str],
            "confidence_score": float,
            "retrieved_chunks": int,
            "metadata": Optional[dict]
        }
        """
        pass

