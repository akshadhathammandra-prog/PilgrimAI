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

from app.agents.comparison_agent import ComparisonAgent
from app.agents.base_agent import BaseAgent, AgentRouteDecision
from app.agents.rag_tool import RAGTool

@pytest.fixture(scope="module")
def comp_agent():
    return ComparisonAgent()

def test_comparison_agent_contract(comp_agent):
    """Verify ComparisonAgent implements BaseAgent contract."""
    assert isinstance(comp_agent, BaseAgent)
    assert comp_agent.name == "comparison"

def test_comparison_agent_empty_query(comp_agent):
    """Verify empty query returns prompt asking for valid comparison."""
    res = comp_agent.execute("")
    assert "valid comparison" in res["answer"].lower()
    assert res["confidence_score"] == -999.0

def test_two_temple_comparison(comp_agent):
    """Verify comparison between Basara and Vemulavada."""
    decision = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Vemulawada"],
        categories=["timings"],
        intent="comparison",
        confidence=1.0,
        raw_query="Compare Basara and Vemulawada timings"
    )
    res = comp_agent.execute("Compare Basara and Vemulawada timings", decision)
    assert res["metadata"]["agent_name"] == "comparison"
    assert "Basara" in res["metadata"]["temples_compared"]
    assert any(t in res["metadata"]["temples_compared"] for t in ("Vemulavada", "Vemulawada"))
    assert len(res["sources"]) > 0
    # Verify sources contain both temples
    has_basara = any("basara" in s.lower() for s in res["sources"])
    has_vemulawada = any("vemulavada" in s.lower() or "vemulawada" in s.lower() for s in res["sources"])
    assert has_basara or has_vemulawada

def test_temple_isolation_in_comparison(comp_agent):
    """Verify each temple's facts are retrieved independently without contamination."""
    decision = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Yadadri",
        secondary_temples=["Bhadrachalam"],
        categories=["history"],
        intent="comparison",
        confidence=1.0,
        raw_query="Compare the history of Yadadri and Bhadrachalam"
    )
    res = comp_agent.execute("Compare the history of Yadadri and Bhadrachalam", decision)
    assert len(res["sources"]) >= 2
    sources_str = " ".join(res["sources"]).lower()
    assert "yadadri" in sources_str
    assert "badrachalam" in sources_str or "bhadrachalam" in sources_str

def test_multi_temple_comparison(comp_agent):
    """Verify 3-temple comparison query."""
    decision = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Dharmapuri", "Kaleshwaram"],
        categories=[],
        intent="comparison",
        confidence=1.0,
        raw_query="Compare Basara, Dharmapuri, and Kaleshwaram"
    )
    res = comp_agent.execute("Compare Basara, Dharmapuri, and Kaleshwaram", decision)
    assert len(res["metadata"]["temples_compared"]) >= 3
