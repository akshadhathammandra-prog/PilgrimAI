import sys
from pathlib import Path
import pytest
from unittest.mock import MagicMock

root_dir = Path(__file__).resolve().parent.parent
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.base_agent import AgentRouteDecision, BaseAgent
from app.agents.state import AgentState, AgentExecutionStep
from app.agents.router import AgentRouter
from app.agents.agent_coordinator import MasterAgentCoordinator


# ==============================================================================
# 1. Routing Unit Tests (Deterministic, LLM-Free)
# ==============================================================================

def test_single_agent_backward_compatibility():
    """Verify single-agent requests produce a 1-item execution_plan."""
    router = AgentRouter()
    decision = router.route("What are the timings for Basara temple?")
    assert decision.agent_type == "temple_info"
    assert decision.execution_plan == ["temple_info"]

def test_comparison_only_routing():
    """Verify pure comparison queries produce ['comparison']."""
    router = AgentRouter()
    decision = router.route("Compare Basara and Dharmapuri")
    assert decision.agent_type == "comparison"
    assert decision.execution_plan == ["comparison"]

def test_itinerary_only_routing():
    """Verify pure itinerary queries produce ['itinerary']."""
    router = AgentRouter()
    decision = router.route("Plan a trip to Basara")
    assert decision.agent_type == "itinerary"
    assert decision.execution_plan == ["itinerary"]

def test_temple_info_only_routing():
    """Verify pure temple info queries produce ['temple_info']."""
    router = AgentRouter()
    decision = router.route("Tell me about Dharmapuri temple")
    assert decision.agent_type == "temple_info"
    assert decision.execution_plan == ["temple_info"]

def test_comparison_to_itinerary_detection():
    """Verify 'compare and plan' multi-intent produces ['comparison', 'itinerary']."""
    router = AgentRouter()
    decision = router.route("Compare Basara and Dharmapuri and then plan a 2-day visit")
    assert decision.execution_plan == ["comparison", "itinerary"]
    assert "comparison" in decision.execution_plan
    assert "itinerary" in decision.execution_plan

def test_temple_info_to_itinerary_detection():
    """Verify 'info and plan' multi-intent produces ['temple_info', 'itinerary']."""
    router = AgentRouter()
    decision = router.route("Tell me about Dharmapuri and then plan my visit")
    assert decision.execution_plan == ["temple_info", "itinerary"]

def test_aggregation_to_itinerary_detection():
    """Verify 'aggregation and plan' multi-intent produces ['cross_temple_aggregation', 'itinerary']."""
    router = AgentRouter()
    decision = router.route("Which temples have accommodation and then plan a trip to them?")
    assert decision.execution_plan == ["cross_temple_aggregation", "itinerary"]

def test_temple_info_to_comparison_detection():
    """Verify 'info and compare' multi-intent produces ['temple_info', 'comparison']."""
    router = AgentRouter()
    decision = router.route("Tell me about Basara and compare it with Yadadri")
    assert decision.execution_plan == ["temple_info", "comparison"]

def test_maximum_two_agent_enforcement_in_routing():
    """Verify execution_plan is never longer than 2 items."""
    router = AgentRouter()
    decision = router.route("Tell me about Basara, compare with Yadadri, and then plan a 3-day itinerary across all temples")
    assert len(decision.execution_plan) <= 2

def test_simple_query_false_positive_protection():
    """Verify overlapping keywords in simple queries do not trigger false multi-intent."""
    router = AgentRouter()
    
    # "Compare timings" should be comparison only, not itinerary
    dec1 = router.route("Compare timings of Basara and Yadadri")
    assert dec1.execution_plan == ["comparison"]
    
    # "route to visit" should be itinerary only, not comparison
    dec2 = router.route("What route should I take to visit Yadadri?")
    assert dec2.execution_plan == ["itinerary"]
    
    # "timings and sevas" should be temple_info only
    dec3 = router.route("What are the timings and sevas at Dharmapuri?")
    assert dec3.execution_plan == ["temple_info"]

def test_deterministic_routing_stability():
    """Verify repeated routing calls for same query yield identical decisions."""
    router = AgentRouter()
    q = "Compare Basara and Dharmapuri and then plan a 2-day visit"
    decisions = [router.route(q) for _ in range(10)]
    first = decisions[0]
    for d in decisions[1:]:
        assert d.agent_type == first.agent_type
        assert d.execution_plan == first.execution_plan
        assert d.primary_temple == first.primary_temple
        assert d.secondary_temples == first.secondary_temples

# ==============================================================================
# 2. Execution Pipeline Unit Tests (with Mocks)
# ==============================================================================

def test_comparison_to_itinerary_execution():
    """Verify sequential execution of comparison -> itinerary pipeline."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Dharmapuri"],
        categories=["timings"],
        intent="comparison_and_itinerary",
        confidence=10.0,
        raw_query="Compare Basara and Dharmapuri and plan a visit",
        execution_plan=["comparison", "itinerary"]
    )
    
    mock_comp_agent = MagicMock()
    mock_comp_agent.name = "comparison"
    mock_comp_agent.execute.return_value = {
        "answer": "Basara opens at 4 AM. Dharmapuri opens at 5 AM.",
        "sources": ["basara/timings.json", "dharmapuri/timings.json"],
        "confidence_score": 10.0,
        "retrieved_chunks": 2
    }
    
    mock_itin_agent = MagicMock()
    mock_itin_agent.name = "itinerary"
    mock_itin_agent.execute.return_value = {
        "answer": "Day 1: Basara. Day 2: Dharmapuri.",
        "sources": ["basara/travel.json", "dharmapuri/travel.json"],
        "confidence_score": 10.0,
        "retrieved_chunks": 2
    }
    
    coordinator = MasterAgentCoordinator(
        router=mock_router,
        comparison_agent=mock_comp_agent,
        itinerary_agent=mock_itin_agent
    )
    
    state = coordinator.process_with_state("Compare Basara and Dharmapuri and plan a visit")
    
    assert "## Comparison" in state.final_answer
    assert "Basara opens at 4 AM" in state.final_answer
    assert "## Suggested Itinerary" in state.final_answer
    assert "Day 1: Basara" in state.final_answer
    assert state.active_agent == "comparison+itinerary"
    assert len(state.execution_trace) == 3  # route + step1 + step2

def test_temple_info_to_itinerary_execution():
    """Verify sequential execution of temple_info -> itinerary pipeline."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="temple_info",
        primary_temple="Dharmapuri",
        secondary_temples=[],
        categories=["history"],
        intent="temple_info_and_itinerary",
        confidence=10.0,
        raw_query="Tell me about Dharmapuri and plan my visit",
        execution_plan=["temple_info", "itinerary"]
    )
    
    mock_info_agent = MagicMock()
    mock_info_agent.name = "temple_info"
    mock_info_agent.execute.return_value = {
        "answer": "Dharmapuri is an ancient temple dedicated to Lord Narasimha.",
        "sources": ["dharmapuri/history.json"],
        "confidence_score": 10.0,
        "retrieved_chunks": 1
    }
    
    mock_itin_agent = MagicMock()
    mock_itin_agent.name = "itinerary"
    mock_itin_agent.execute.return_value = {
        "answer": "Day 1: Morning Darshan at Dharmapuri.",
        "sources": ["dharmapuri/timings.json"],
        "confidence_score": 10.0,
        "retrieved_chunks": 1
    }
    
    coordinator = MasterAgentCoordinator(
        router=mock_router,
        temple_info_agent=mock_info_agent,
        itinerary_agent=mock_itin_agent
    )
    
    state = coordinator.process_with_state("Tell me about Dharmapuri and plan my visit")
    assert "## Temple Information" in state.final_answer
    assert "## Suggested Itinerary" in state.final_answer
    assert state.active_agent == "temple_info+itinerary"

def test_intermediate_result_storage():
    """Verify both agent results are saved in state.agent_intermediate_results."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Yadadri"],
        categories=[],
        intent="comparison_and_itinerary",
        confidence=10.0,
        raw_query="test",
        execution_plan=["comparison", "itinerary"]
    )
    
    mock_comp = MagicMock()
    mock_comp.name = "comparison"
    mock_comp.execute.return_value = {"answer": "Comp ans", "sources": ["s1"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    mock_itin = MagicMock()
    mock_itin.name = "itinerary"
    mock_itin.execute.return_value = {"answer": "Itin ans", "sources": ["s2"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    coordinator = MasterAgentCoordinator(router=mock_router, comparison_agent=mock_comp, itinerary_agent=mock_itin)
    state = coordinator.process_with_state("test")
    
    assert "comparison" in state.agent_intermediate_results
    assert "itinerary" in state.agent_intermediate_results
    assert state.agent_intermediate_results["comparison"]["answer"] == "Comp ans"
    assert state.agent_intermediate_results["itinerary"]["answer"] == "Itin ans"

def test_multi_agent_source_deduplication():
    """Verify sources from both agents are unified, deduplicated, and sorted."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Yadadri"],
        categories=[],
        intent="comparison_and_itinerary",
        confidence=10.0,
        raw_query="test",
        execution_plan=["comparison", "itinerary"]
    )
    
    mock_comp = MagicMock()
    mock_comp.name = "comparison"
    mock_comp.execute.return_value = {"answer": "Comp", "sources": ["yadadri/timings.json", "basara/timings.json"], "confidence_score": 10.0, "retrieved_chunks": 2}
    
    mock_itin = MagicMock()
    mock_itin.name = "itinerary"
    mock_itin.execute.return_value = {"answer": "Itin", "sources": ["basara/timings.json", "basara/travel.json"], "confidence_score": 10.0, "retrieved_chunks": 2}
    
    coordinator = MasterAgentCoordinator(router=mock_router, comparison_agent=mock_comp, itinerary_agent=mock_itin)
    state = coordinator.process_with_state("test")
    
    assert state.sources == ["basara/timings.json", "basara/travel.json", "yadadri/timings.json"]
    assert state.retrieved_chunks == 4

def test_conservative_confidence_calculation():
    """Verify confidence score takes the minimum between the two pipeline agents."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Yadadri"],
        categories=[],
        intent="comparison_and_itinerary",
        confidence=10.0,
        raw_query="test",
        execution_plan=["comparison", "itinerary"]
    )
    
    mock_comp = MagicMock()
    mock_comp.name = "comparison"
    mock_comp.execute.return_value = {"answer": "Comp", "sources": ["s1"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    mock_itin = MagicMock()
    mock_itin.name = "itinerary"
    mock_itin.execute.return_value = {"answer": "Itin", "sources": ["s2"], "confidence_score": 5.0, "retrieved_chunks": 1}
    
    coordinator = MasterAgentCoordinator(router=mock_router, comparison_agent=mock_comp, itinerary_agent=mock_itin)
    state = coordinator.process_with_state("test")
    
    assert state.confidence_score == 5.0

def test_multi_step_execution_trace():
    """Verify execution_trace accurately records each discrete step and latency."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Yadadri"],
        categories=[],
        intent="comparison_and_itinerary",
        confidence=10.0,
        raw_query="test",
        execution_plan=["comparison", "itinerary"]
    )
    
    mock_comp = MagicMock()
    mock_comp.name = "comparison"
    mock_comp.execute.return_value = {"answer": "Comp", "sources": ["s1"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    mock_itin = MagicMock()
    mock_itin.name = "itinerary"
    mock_itin.execute.return_value = {"answer": "Itin", "sources": ["s2"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    coordinator = MasterAgentCoordinator(router=mock_router, comparison_agent=mock_comp, itinerary_agent=mock_itin)
    state = coordinator.process_with_state("test")
    
    trace = state.execution_trace
    assert len(trace) == 3
    assert trace[0].agent_name == "AgentRouter"
    assert trace[1].agent_name == "comparison"
    assert trace[1].action == "execute_pipeline_step_1"
    assert trace[2].agent_name == "itinerary"
    assert trace[2].action == "execute_pipeline_step_2"
    assert state.total_latency_ms >= 0.0

def test_first_agent_failure_handling():
    """Verify that when Agent 1 fails and Agent 2 succeeds, Agent 2 is preserved with note."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Yadadri"],
        categories=[],
        intent="comparison_and_itinerary",
        confidence=10.0,
        raw_query="test",
        execution_plan=["comparison", "itinerary"]
    )
    
    mock_comp = MagicMock()
    mock_comp.name = "comparison"
    mock_comp.execute.side_effect = RuntimeError("Comparison failed")
    
    mock_itin = MagicMock()
    mock_itin.name = "itinerary"
    mock_itin.execute.return_value = {"answer": "Itinerary details here", "sources": ["basara/travel.json"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    coordinator = MasterAgentCoordinator(router=mock_router, comparison_agent=mock_comp, itinerary_agent=mock_itin)
    state = coordinator.process_with_state("test")
    
    assert "Itinerary details here" in state.final_answer
    assert "could not be completed" in state.final_answer
    assert state.active_agent == "itinerary"
    assert state.execution_trace[1].status == "error"
    assert state.execution_trace[2].status == "success"

def test_second_agent_failure_with_partial_preservation():
    """Verify that when Agent 1 succeeds and Agent 2 fails, Agent 1 output is preserved."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Yadadri"],
        categories=[],
        intent="comparison_and_itinerary",
        confidence=10.0,
        raw_query="test",
        execution_plan=["comparison", "itinerary"]
    )
    
    mock_comp = MagicMock()
    mock_comp.name = "comparison"
    mock_comp.execute.return_value = {"answer": "Valid comparison output", "sources": ["basara/timings.json"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    mock_itin = MagicMock()
    mock_itin.name = "itinerary"
    mock_itin.execute.side_effect = RuntimeError("Itinerary LLM failure")
    
    coordinator = MasterAgentCoordinator(router=mock_router, comparison_agent=mock_comp, itinerary_agent=mock_itin)
    state = coordinator.process_with_state("test")
    
    assert "Valid comparison output" in state.final_answer
    assert "could not be completed" in state.final_answer
    assert state.active_agent == "comparison"
    assert state.sources == ["basara/timings.json"]
    assert state.execution_trace[1].status == "success"
    assert state.execution_trace[2].status == "error"

def test_coordinator_fallback_on_both_agents_failing():
    """Verify that if both pipeline agents fail, coordinator invokes safe RAG fallback."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Yadadri"],
        categories=[],
        intent="comparison_and_itinerary",
        confidence=10.0,
        raw_query="test",
        execution_plan=["comparison", "itinerary"]
    )
    
    mock_comp = MagicMock()
    mock_comp.name = "comparison"
    mock_comp.execute.side_effect = RuntimeError("Comp crash")
    
    mock_itin = MagicMock()
    mock_itin.name = "itinerary"
    mock_itin.execute.side_effect = RuntimeError("Itin crash")
    
    mock_rag = MagicMock()
    mock_rag.query.return_value = {"answer": "RAG fallback answer", "sources": ["fallback.json"], "confidence_score": 5.0, "retrieved_chunks": 1}
    
    coordinator = MasterAgentCoordinator(
        router=mock_router,
        rag_tool=mock_rag,
        comparison_agent=mock_comp,
        itinerary_agent=mock_itin
    )
    state = coordinator.process_with_state("test")
    
    assert state.final_answer == "RAG fallback answer"
    assert state.active_agent == "PilgrimRAGServiceFallback"

def test_no_third_agent_execution_under_any_circumstances():
    """Verify coordinator defensively clamps execution_plan to max 2 items even if router sends 3+."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Yadadri"],
        categories=[],
        intent="multi",
        confidence=10.0,
        raw_query="test",
        execution_plan=["comparison", "itinerary", "temple_info"]
    )
    
    mock_comp = MagicMock()
    mock_comp.name = "comparison"
    mock_comp.execute.return_value = {"answer": "Comp", "sources": ["s1"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    mock_itin = MagicMock()
    mock_itin.name = "itinerary"
    mock_itin.execute.return_value = {"answer": "Itin", "sources": ["s2"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    mock_info = MagicMock()
    mock_info.name = "temple_info"
    
    coordinator = MasterAgentCoordinator(
        router=mock_router,
        comparison_agent=mock_comp,
        itinerary_agent=mock_itin,
        temple_info_agent=mock_info
    )
    state = coordinator.process_with_state("test")
    
    # 3rd agent must NEVER be called
    mock_info.execute.assert_not_called()
    assert len(state.execution_plan) == 2
    assert state.execution_plan == ["comparison", "itinerary"]

def test_coordinator_process_backward_compatibility():
    """Verify process() wrapper returns standard dictionary format for multi-agent pipeline."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="comparison",
        primary_temple="Basara",
        secondary_temples=["Dharmapuri"],
        categories=[],
        intent="comparison_and_itinerary",
        confidence=10.0,
        raw_query="Compare Basara and Dharmapuri and plan a visit",
        execution_plan=["comparison", "itinerary"]
    )
    
    mock_comp = MagicMock()
    mock_comp.name = "comparison"
    mock_comp.execute.return_value = {"answer": "Comp text", "sources": ["s1"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    mock_itin = MagicMock()
    mock_itin.name = "itinerary"
    mock_itin.execute.return_value = {"answer": "Itin text", "sources": ["s2"], "confidence_score": 10.0, "retrieved_chunks": 1}
    
    coordinator = MasterAgentCoordinator(router=mock_router, comparison_agent=mock_comp, itinerary_agent=mock_itin)
    res = coordinator.process("Compare Basara and Dharmapuri and plan a visit")
    
    assert isinstance(res, dict)
    assert "question" in res
    assert "answer" in res
    assert "sources" in res
    assert "confidence_score" in res
    assert "retrieved_chunks" in res
    assert "agent_metadata" in res
    assert res["agent_metadata"]["agent_name"] == "comparison+itinerary"
    assert "execution_trace" in res["agent_metadata"]
