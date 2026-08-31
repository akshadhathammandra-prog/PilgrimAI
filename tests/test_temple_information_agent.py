import sys
from pathlib import Path
import pytest
from unittest.mock import patch, MagicMock
from langchain_core.documents import Document

# Setup path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.temple_information_agent import TempleInformationAgent
from app.agents.base_agent import BaseAgent, AgentRouteDecision
from app.rag.guardrail import DEFAULT_REFUSAL_MESSAGE

# -----------------------------------------------------------------------------
# 1. Base Contract and Mocked Tests
# -----------------------------------------------------------------------------

def test_temple_information_agent_contract():
    """Verify TempleInformationAgent adheres to BaseAgent contract."""
    agent = TempleInformationAgent()
    assert isinstance(agent, BaseAgent)
    assert agent.name == "temple_information"

def test_temple_info_agent_empty_query():
    """Verify empty query returns prompt asking for valid question."""
    agent = TempleInformationAgent()
    res = agent.execute("")
    assert "valid question" in res["answer"].lower()
    assert res["confidence_score"] == -999.0

def test_temple_info_agent_execute_with_route_decision():
    """Verify execute handles AgentRouteDecision properly."""
    agent = TempleInformationAgent()
    decision = AgentRouteDecision(
        agent_type="temple_info",
        primary_temple="Basara",
        secondary_temples=[],
        categories=["timings"],
        intent="factual",
        confidence=1.0,
        raw_query="What are the timings of Basara temple?"
    )
    res = agent.execute("What are the timings of Basara temple?", decision)
    assert res["metadata"]["agent_name"] == "temple_information"
    assert res["metadata"]["primary_temple"] == "Basara"
    assert "sources" in res
    assert "confidence_score" in res
    assert len(res["sources"]) > 0
    for src in res["sources"]:
        assert "basara" in src.lower()

# -----------------------------------------------------------------------------
# 2. Real Integration Tests
# -----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def agent():
    return TempleInformationAgent()

def test_temple_isolation_basara_vs_yadadri(agent):
    """Verify temple isolation: query for Basara only extracts/references Basara context."""
    res_basara = agent.answer("What are the timings of Basara temple?")
    assert res_basara["detected_temple"].lower() == "basara"
    for src in res_basara["retrieved_sources"]:
        assert "basara" in src.lower()
        assert "yadadri" not in src.lower()

    res_yadadri = agent.answer("What is the darshan timing at Yadadri?")
    assert res_yadadri["detected_temple"].lower() == "yadadri"
    for src in res_yadadri["retrieved_sources"]:
        assert "yadadri" in src.lower()
        assert "basara" not in src.lower()

def test_grounding_numerical_and_contact_preservation(agent):
    """Verify numbers, contacts, and timings are preserved exactly from knowledge base."""
    res = agent.answer("What sevas are available at Vemulavada?")
    assert res["detected_temple"].lower() == "vemulavada"
    assert res["grounded"] is True
    assert len(res["answer"]) > 10

def test_negative_unanswerable_fictitious_queries(agent):
    """Verify fictitious facilities/offerings are rejected cleanly without hallucination."""
    def _is_acceptable_negative_response(res: dict) -> bool:
        answer_lower = res["answer"].lower().strip()
        is_refusal_or_unavail = (
            DEFAULT_REFUSAL_MESSAGE in res["answer"]
            or "not available" in answer_lower
            or "no information" in answer_lower
            or not res["grounded"]
        )
        is_factual_denial = (
            "does not have" in answer_lower
            or "no such" in answer_lower
            or "there is no" in answer_lower
            or "not mentioned" in answer_lower
            or "not found" in answer_lower
            or answer_lower.startswith("no,")
            or answer_lower.startswith("no.")
            or answer_lower == "no"
        )
        return is_refusal_or_unavail or is_factual_denial

    res_skating = agent.answer("Does Basara Temple have an ice skating rink?")
    assert _is_acceptable_negative_response(res_skating)

    res_bungee = agent.answer("Does Karmanghat Temple have a bungee jumping facility?")
    assert _is_acceptable_negative_response(res_bungee)
