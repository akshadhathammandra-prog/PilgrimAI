import sys
from pathlib import Path
import pytest
import time
import uuid

root_dir = Path(__file__).resolve().parent.parent
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.state import AgentState, AgentExecutionStep
from app.agents.agent_coordinator import MasterAgentCoordinator
from app.agents.response_aggregator import ResponseAggregator

def test_1_state_construction():
    """Test 1: Verify AgentState() can be constructed with expected defaults."""
    state = AgentState()
    assert state.request_id is not None
    assert isinstance(state.request_id, str)
    assert len(state.request_id) > 10
    assert state.timestamp > 0
    assert state.raw_query == ""
    assert state.resolved_query == ""
    assert state.intent == "unknown"
    assert state.primary_temple is None
    assert state.secondary_temples == []
    assert state.categories == []
    assert state.route == "unsupported"
    assert state.route_confidence == 0.0
    assert state.active_agent is None
    assert state.execution_plan == []
    assert state.retrieved_context == {}
    assert state.agent_intermediate_results == {}
    assert state.final_answer == ""
    assert state.sources == []
    assert state.confidence_score == 10.0
    assert state.retrieved_chunks == 0
    assert state.execution_trace == []
    assert state.total_latency_ms == 0.0

def test_2_uuid_request_id():
    """Test 2: Create two states and verify independent UUID request_ids."""
    state1 = AgentState()
    state2 = AgentState()
    assert state1.request_id != state2.request_id
    # Verify valid UUID format
    uuid_obj1 = uuid.UUID(state1.request_id)
    uuid_obj2 = uuid.UUID(state2.request_id)
    assert uuid_obj1.version == 4
    assert uuid_obj2.version == 4

def test_3_mutable_collection_isolation():
    """Test 3: Verify mutable default collections are completely isolated across instances."""
    state1 = AgentState()
    state2 = AgentState()

    # Modify state1
    state1.sources.append("basara/timings.json")
    state1.secondary_temples.append("Vemulavada")
    state1.categories.append("timings")
    state1.retrieved_context["basara"] = "Morning 4am"
    state1.agent_intermediate_results["step1"] = {"done": True}
    step = AgentExecutionStep(agent_name="TestAgent", action="test")
    state1.add_execution_step(step)

    # Verify state2 remains pristine
    assert state2.sources == []
    assert state2.secondary_temples == []
    assert state2.categories == []
    assert state2.retrieved_context == {}
    assert state2.agent_intermediate_results == {}
    assert state2.execution_trace == []
    assert state2.total_latency_ms == 0.0

def test_4_query_fields():
    """Test 4: Verify query context fields can be populated and read."""
    state = AgentState(
        raw_query="What are its timings?",
        resolved_query="What are the timings of Dharmapuri?",
        intent="specific_fact"
    )
    assert state.raw_query == "What are its timings?"
    assert state.resolved_query == "What are the timings of Dharmapuri?"
    assert state.intent == "specific_fact"

def test_5_entity_fields():
    """Test 5: Verify entity scope fields work correctly."""
    state = AgentState(
        primary_temple="Basara",
        secondary_temples=["Dharmapuri", "Vemulavada"],
        categories=["timings", "sevas"]
    )
    assert state.primary_temple == "Basara"
    assert state.secondary_temples == ["Dharmapuri", "Vemulavada"]
    assert state.categories == ["timings", "sevas"]

def test_6_execution_plan_isolation():
    """Test 6: Verify execution_plan is independent per state instance."""
    state1 = AgentState(execution_plan=["comparison", "itinerary"])
    state2 = AgentState()
    assert state1.execution_plan == ["comparison", "itinerary"]
    assert state2.execution_plan == []

def test_7_execution_trace_step():
    """Test 7: Create an AgentExecutionStep and verify all fields."""
    step = AgentExecutionStep(
        agent_name="TempleInformationAgent",
        action="retrieve_category",
        retrieved_chunks=2,
        sources=["basara/timings.json"]
    )
    assert step.agent_name == "TempleInformationAgent"
    assert step.action == "retrieve_category"
    assert step.status == "success"
    assert step.error_message is None
    assert step.retrieved_chunks == 2
    assert step.sources == ["basara/timings.json"]
    assert step.start_time > 0
    assert step.latency_ms == 0.0

def test_8_trace_append_and_latency():
    """Test 8: Verify execution steps can be appended and update total latency."""
    state = AgentState()
    step1 = AgentExecutionStep(agent_name="AgentRouter", action="route", start_time=time.time() - 0.05)
    step1.mark_completed(status="success")
    assert step1.latency_ms > 0

    step2 = AgentExecutionStep(agent_name="TempleInformationAgent", action="execute", start_time=time.time() - 0.1)
    step2.mark_completed(status="success", retrieved_chunks=3, sources=["basara/timings.json"])

    state.add_execution_step(step1)
    state.add_execution_step(step2)

    assert len(state.execution_trace) == 2
    assert state.total_latency_ms == step1.latency_ms + step2.latency_ms
    d = state.to_dict()
    assert len(d["execution_trace"]) == 2
    assert d["execution_trace"][0]["agent_name"] == "AgentRouter"
    assert d["execution_trace"][1]["agent_name"] == "TempleInformationAgent"

def test_9_error_trace():
    """Test 9: Verify error step recording."""
    step = AgentExecutionStep(agent_name="ComparisonAgent", action="llm_generate")
    step.mark_completed(status="error", error_message="Ollama connection timeout")
    assert step.status == "error"
    assert step.error_message == "Ollama connection timeout"

def test_10_fallback_trace():
    """Test 10: Verify fallback step recording."""
    step = AgentExecutionStep(agent_name="PilgrimRAGServiceFallback", action="rag_fallback")
    step.mark_completed(status="fallback", retrieved_chunks=1, sources=["dharmapuri/general.json"])
    assert step.status == "fallback"
    assert step.retrieved_chunks == 1
    assert step.sources == ["dharmapuri/general.json"]

def test_11_sources_deduplication():
    """Test 11: Verify add_sources merges and deduplicates alphabetically."""
    state = AgentState()
    state.add_sources(["yadadri/rules.json", "basara/timings.json"])
    state.add_sources(["basara/timings.json", "dharmapuri/faq.json", ""])
    assert state.sources == ["basara/timings.json", "dharmapuri/faq.json", "yadadri/rules.json"]

def test_12_confidence_compatibility():
    """Test 12: Verify default confidence_score conforms to project standard (10.0)."""
    state = AgentState()
    assert state.confidence_score == 10.0

def test_13_backward_compatibility_with_coordinator():
    """Test 13: Verify MasterAgentCoordinator.process_with_state returns full AgentState."""
    coordinator = MasterAgentCoordinator()
    state = coordinator.process_with_state("What are the timings of Basara?")
    assert isinstance(state, AgentState)
    assert state.route == "temple_info"
    assert state.primary_temple == "Basara"
    assert state.final_answer != ""
    assert len(state.sources) > 0
    assert len(state.execution_trace) >= 2
    assert state.execution_trace[0].agent_name == "AgentRouter"

    # Also verify standard process() works seamlessly
    res = coordinator.process("What are the timings of Basara?")
    assert "question" in res
    assert "answer" in res
    assert "sources" in res
    assert "confidence_score" in res
    assert "agent_metadata" in res
    assert "request_id" in res["agent_metadata"]
    assert "execution_trace" in res["agent_metadata"]
