import sys
from pathlib import Path
import pytest
import time

root_dir = Path(__file__).resolve().parent.parent
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.state import AgentState, AgentExecutionStep
from app.agents.response_aggregator import ResponseAggregator

def test_execution_step_lifecycle():
    """Verify execution step transitions and latency computation."""
    step = AgentExecutionStep(agent_name="TestAgent", action="retrieval")
    assert step.latency_ms == 0.0
    time.sleep(0.01)
    step.mark_completed(status="success", retrieved_chunks=2, sources=["srisaila/timings.json"])
    assert step.latency_ms > 0
    assert step.status == "success"
    assert step.retrieved_chunks == 2
    assert step.sources == ["srisaila/timings.json"]

    d = step.to_dict()
    assert d["agent_name"] == "TestAgent"
    assert d["action"] == "retrieval"
    assert d["status"] == "success"
    assert d["retrieved_chunks"] == 2
    assert d["sources"] == ["srisaila/timings.json"]

def test_state_serialization_with_traces():
    """Verify AgentState.to_dict serialization includes all tracing data."""
    state = AgentState(raw_query="Test query", resolved_query="Test query", primary_temple="Yadadri")
    step1 = AgentExecutionStep(agent_name="Router", action="route")
    step1.mark_completed(status="success")
    step2 = AgentExecutionStep(agent_name="TempleInfo", action="execute")
    step2.mark_completed(status="success", retrieved_chunks=1, sources=["yadadri/faq.json"])

    state.add_execution_step(step1)
    state.add_execution_step(step2)
    state.final_answer = "Yadadri is open daily."
    state.add_sources(["yadadri/faq.json"])

    state_dict = state.to_dict()
    assert state_dict["raw_query"] == "Test query"
    assert state_dict["primary_temple"] == "Yadadri"
    assert state_dict["final_answer"] == "Yadadri is open daily."
    assert len(state_dict["execution_trace"]) == 2
    assert state_dict["total_latency_ms"] >= 0.0

def test_response_aggregator_with_state():
    """Verify ResponseAggregator seamlessly embeds state metadata."""
    state = AgentState(raw_query="Test query", resolved_query="Test query", session_id="sess-123")
    step = AgentExecutionStep(agent_name="TempleInformationAgent", action="execute")
    step.mark_completed(status="success")
    state.add_execution_step(step)

    res = ResponseAggregator.aggregate(
        question=state.raw_query,
        answer="Sample answer",
        sources=["basara/timings.json"],
        confidence_score=10.0,
        retrieved_chunks=1,
        agent_name="TempleInformationAgent",
        state=state
    )

    assert res["question"] == "Test query"
    assert res["answer"] == "Sample answer"
    assert res["sources"] == ["basara/timings.json"]
    assert res["agent_metadata"]["agent_name"] == "TempleInformationAgent"
    assert res["agent_metadata"]["request_id"] == state.request_id
    assert res["agent_metadata"]["session_id"] == "sess-123"
    assert "execution_trace" in res["agent_metadata"]
    assert len(res["agent_metadata"]["execution_trace"]) == 1
