import sys
from pathlib import Path
import pytest
from unittest.mock import patch, MagicMock

# Setup path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.agent_coordinator import MasterAgentCoordinator, get_master_agent_coordinator
from app.agents.router import AgentRouter
from app.agents.response_aggregator import ResponseAggregator
from app.agents.rag_tool import RAGTool

@pytest.fixture(scope="module")
def coordinator():
    return get_master_agent_coordinator()

def test_full_integration_temple_info(coordinator):
    """End-to-end routing and response aggregation for single-temple factual query."""
    res = coordinator.process("What are the timings at Basara?")
    assert "question" in res
    assert "answer" in res
    assert "sources" in res
    assert "confidence_score" in res
    assert "retrieved_chunks" in res
    assert "agent_metadata" in res
    assert res["agent_metadata"]["agent_name"] == "temple_information"
    assert len(res["sources"]) > 0

def test_full_integration_cross_temple_aggregation(coordinator):
    """End-to-end routing and response aggregation for cross-temple aggregation query."""
    res = coordinator.process("Which temples have a river bank?")
    assert res["agent_metadata"]["agent_name"] == "cross_temple_aggregation"
    assert "11 temples" in res["answer"]
    assert len(res["sources"]) == 11

def test_full_integration_comparison(coordinator):
    """End-to-end routing and response aggregation for multi-temple comparison query."""
    res = coordinator.process("Compare Basara and Vemulawada timings")
    assert res["agent_metadata"]["agent_name"] == "comparison"
    assert len(res["sources"]) > 0

def test_full_integration_itinerary(coordinator):
    """End-to-end routing and response aggregation for pilgrimage itinerary query."""
    res = coordinator.process("Plan a 2 day trip to Basara and Dharmapuri")
    assert res["agent_metadata"]["agent_name"] == "itinerary"
    assert len(res["sources"]) > 0

def test_full_integration_empty_query(coordinator):
    """End-to-end handling of empty input query."""
    res = coordinator.process("")
    assert "valid question" in res["answer"].lower()
    assert res["confidence_score"] == -999.0

def test_full_integration_safe_fallback(coordinator):
    """Verify MasterAgentCoordinator gracefully recovers to RAG fallback on simulated agent crash."""
    mock_failing_agent = MagicMock()
    mock_failing_agent.execute.side_effect = RuntimeError("Simulated agent fatal failure")

    test_coord = MasterAgentCoordinator(
        temple_info_agent=mock_failing_agent,
        rag_tool=coordinator.rag_tool
    )
    res = test_coord.process("What are the timings at Basara?")
    assert res["agent_metadata"]["agent_name"] == "PilgrimRAGServiceFallback"
    assert "answer" in res
    assert "timings" in res["answer"].lower() or "4:00" in res["answer"]
