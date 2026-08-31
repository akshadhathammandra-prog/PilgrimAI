import sys
from pathlib import Path
import pytest
from unittest.mock import MagicMock, patch

root_dir = Path(__file__).resolve().parent.parent
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.agent_coordinator import MasterAgentCoordinator, get_master_agent_coordinator
from app.agents.router import AgentRouter, AgentRouteDecision
from app.agents.rag_tool import RAGTool
from app.rag.chat import PilgrimRAGService

@pytest.fixture
def coordinator():
    return get_master_agent_coordinator()

def test_coordinator_processes_temple_info_query(coordinator):
    """Test coordinator handles single-temple factual inquiry."""
    res = coordinator.process("What are the timings at Basara?")
    assert "question" in res
    assert "answer" in res
    assert "sources" in res
    assert "confidence_score" in res
    agent_id = res["agent_metadata"].get("active_agent") or res["agent_metadata"].get("agent_name") or res["agent_metadata"].get("route")
    assert agent_id in ("temple_information", "TempleInformationAgent", "list_retrieval", "temple_info")

def test_coordinator_processes_cross_temple_aggregation(coordinator):
    """Test coordinator handles cross-temple aggregation inquiry."""
    res = coordinator.process("Which temples have a river bank?")
    agent_id = res["agent_metadata"].get("active_agent") or res["agent_metadata"].get("agent_name") or res["agent_metadata"].get("route")
    assert agent_id in ("cross_temple_aggregation", "CrossTempleAggregationAgent")
    assert "11 temples" in res["answer"]
    assert len(res["sources"]) > 0

def test_coordinator_processes_comparison_query(coordinator):
    """Test coordinator handles multi-temple comparison."""
    res = coordinator.process("Compare Basara and Vemulavada timings")
    agent_id = res["agent_metadata"].get("active_agent") or res["agent_metadata"].get("agent_name") or res["agent_metadata"].get("route")
    assert agent_id in ("comparison", "ComparisonAgent")
    assert "question" in res
    assert "answer" in res

def test_coordinator_processes_itinerary_query(coordinator):
    """Test coordinator handles itinerary inquiry."""
    res = coordinator.process("Plan a 2 day trip to Basara and Dharmapuri")
    agent_id = res["agent_metadata"].get("active_agent") or res["agent_metadata"].get("agent_name") or res["agent_metadata"].get("route")
    assert agent_id in ("itinerary", "ItineraryAgent", "ItineraryPlanningAgent")
    assert "question" in res
    assert "answer" in res

def test_coordinator_handles_empty_query(coordinator):
    """Test coordinator returns clean response on empty input."""
    res = coordinator.process("   ")
    assert "Please provide a valid question." in res["answer"]
    assert res["confidence_score"] == -999.0

def test_coordinator_fallback_on_agent_exception():
    """Test safe fallback to PilgrimRAGService when an agent raises an exception."""
    mock_router = MagicMock(spec=AgentRouter)
    mock_router.route.side_effect = Exception("Simulated unexpected router error")

    mock_rag_tool = MagicMock(spec=RAGTool)
    mock_rag_tool.query.return_value = {
        "question": "What are the timings at Basara?",
        "answer": "Grounded fallback answer: Basara timings are 4:00 AM to 8:30 PM.",
        "sources": ["basara/timings.json"],
        "confidence_score": 10.0,
        "retrieved_chunks": 1
    }

    coordinator = MasterAgentCoordinator(
        router=mock_router,
        rag_tool=mock_rag_tool
    )

    res = coordinator.process("What are the timings at Basara?")
    assert "Grounded fallback answer" in res["answer"]
    assert res["agent_metadata"]["agent_name"] == "PilgrimRAGServiceFallback"
    assert res["agent_metadata"]["fallback_reason"] == "Simulated unexpected router error"
    mock_rag_tool.query.assert_called_once_with("What are the timings at Basara?")
