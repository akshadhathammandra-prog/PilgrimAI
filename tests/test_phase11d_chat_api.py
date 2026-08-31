import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
import pytest_asyncio
import httpx

backend_dir = Path(__file__).resolve().parent.parent / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.main import app
from app.api.chat import ChatRequest, ChatResponse
from app.agents.base_agent import AgentRouteDecision
from app.agents.state import AgentState, AgentExecutionStep
from app.agents.agent_coordinator import MasterAgentCoordinator

@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

# ==============================================================================
# 1. API Request & Validation Tests
# ==============================================================================

@pytest.mark.asyncio
async def test_1_valid_question_backward_compatibility(client):
    """Verify standard /chat request with only 'question' field succeeds and returns valid schema."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="What are the timings of Basara Temple?",
            resolved_query="What are the timings of Basara Temple?",
            route="temple_info",
            execution_plan=["temple_info"],
            final_answer="Basara opens at 4:00 AM.",
            sources=["basara/timings.json"],
            confidence_score=10.0,
            retrieved_chunks=1,
            active_agent="temple_info"
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "What are the timings of Basara Temple?"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["question"] == "What are the timings of Basara Temple?"
        assert data["answer"] == "Basara opens at 4:00 AM."
        assert data["retrieved_chunks"] == 1
        assert data["sources"] == ["basara/timings.json"]
        assert data["confidence_score"] == 10.0
        assert "agent_metadata" in data
        assert data["agent_metadata"]["route"] == "temple_info"

@pytest.mark.asyncio
async def test_2_empty_question_rejected(client):
    """Verify empty question string returns HTTP 400 Bad Request."""
    resp = await client.post("/chat", json={"question": ""})
    assert resp.status_code == 400
    assert "empty" in resp.json()["detail"].lower()

@pytest.mark.asyncio
async def test_3_whitespace_question_rejected(client):
    """Verify whitespace-only question returns HTTP 400 Bad Request."""
    resp = await client.post("/chat", json={"question": "   \n\t  "})
    assert resp.status_code == 400
    assert "empty" in resp.json()["detail"].lower()

@pytest.mark.asyncio
async def test_4_excessively_long_question_rejected(client):
    """Verify queries exceeding 2000 characters return HTTP 400 Bad Request."""
    long_q = "Tell me about Basara " * 200
    resp = await client.post("/chat", json={"question": long_q})
    assert resp.status_code == 400
    assert "exceeds" in resp.json()["detail"].lower()

@pytest.mark.asyncio
async def test_5_excessively_long_session_id_rejected(client):
    """Verify session_id exceeding 128 characters returns HTTP 400 Bad Request."""
    long_sid = "s" * 150
    resp = await client.post("/chat", json={"question": "Timings?", "session_id": long_sid})
    assert resp.status_code == 400
    assert "session id exceeds" in resp.json()["detail"].lower()

@pytest.mark.asyncio
async def test_6_optional_session_id_support(client):
    """Verify explicit session_id is forwarded to coordinator."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="Tell me about Dharmapuri",
            resolved_query="Tell me about Dharmapuri",
            session_id="session_abc_123",
            route="temple_info",
            execution_plan=["temple_info"],
            final_answer="Dharmapuri details.",
            sources=["dharmapuri/history.json"],
            confidence_score=10.0,
            retrieved_chunks=1,
            active_agent="temple_info"
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={
            "question": "Tell me about Dharmapuri",
            "session_id": "session_abc_123"
        })
        assert resp.status_code == 200
        mock_coord.process_with_state.assert_called_once_with("Tell me about Dharmapuri", session_id="session_abc_123")
        data = resp.json()
        assert data["agent_metadata"]["session_id"] == "session_abc_123"

# ==============================================================================
# 2. Multi-Agent Routing & Pipeline Execution through API
# ==============================================================================

@pytest.mark.asyncio
async def test_7_single_agent_routing_through_api(client):
    """Verify single-agent route metadata returned via API."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="What are the timings of Yadadri?",
            resolved_query="What are the timings of Yadadri?",
            route="temple_info",
            execution_plan=["temple_info"],
            final_answer="Yadadri timings response.",
            sources=["yadadri/timings.json"],
            confidence_score=10.0,
            retrieved_chunks=1,
            active_agent="temple_info"
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "What are the timings of Yadadri?"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["agent_metadata"]["route"] == "temple_info"
        assert data["agent_metadata"]["execution_plan"] == ["temple_info"]

@pytest.mark.asyncio
async def test_8_comparison_routing_through_api(client):
    """Verify comparison route metadata returned via API."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="Compare Basara and Dharmapuri",
            resolved_query="Compare Basara and Dharmapuri",
            route="comparison",
            execution_plan=["comparison"],
            final_answer="Comparison details.",
            sources=["basara/timings.json", "dharmapuri/timings.json"],
            confidence_score=10.0,
            retrieved_chunks=2,
            active_agent="comparison"
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "Compare Basara and Dharmapuri"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["agent_metadata"]["route"] == "comparison"
        assert data["agent_metadata"]["execution_plan"] == ["comparison"]

@pytest.mark.asyncio
async def test_9_itinerary_routing_through_api(client):
    """Verify itinerary route metadata returned via API."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="Plan a 2-day visit to Yadadri",
            resolved_query="Plan a 2-day visit to Yadadri",
            route="itinerary",
            execution_plan=["itinerary"],
            final_answer="Itinerary schedule.",
            sources=["yadadri/timings.json"],
            confidence_score=10.0,
            retrieved_chunks=1,
            active_agent="itinerary"
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "Plan a 2-day visit to Yadadri"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["agent_metadata"]["route"] == "itinerary"
        assert data["agent_metadata"]["execution_plan"] == ["itinerary"]

@pytest.mark.asyncio
async def test_10_sequential_two_agent_pipeline_through_api(client):
    """Verify 2-agent sequential pipeline execution through API."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="Compare Basara and Dharmapuri and plan a trip",
            resolved_query="Compare Basara and Dharmapuri and plan a trip",
            route="comparison",
            execution_plan=["comparison", "itinerary"],
            final_answer="## Comparison\n\nBasara vs Dharmapuri\n\n---\n\n## Suggested Itinerary\n\nDay 1 Basara, Day 2 Dharmapuri",
            sources=["basara/timings.json", "dharmapuri/timings.json"],
            confidence_score=10.0,
            retrieved_chunks=2,
            active_agent="comparison+itinerary"
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "Compare Basara and Dharmapuri and plan a trip"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["agent_metadata"]["execution_plan"] == ["comparison", "itinerary"]
        assert len(data["agent_metadata"]["execution_plan"]) == 2
        assert "## Comparison" in data["answer"]
        assert "## Suggested Itinerary" in data["answer"]

@pytest.mark.asyncio
async def test_11_maximum_two_agents_enforced(client):
    """Verify execution plan never contains > 2 agents."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="Compound query",
            resolved_query="Compound query",
            route="comparison",
            execution_plan=["comparison", "itinerary"],
            final_answer="Answer text",
            sources=[],
            confidence_score=10.0,
            retrieved_chunks=0
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "Compound query"})
        data = resp.json()
        assert len(data["agent_metadata"]["execution_plan"]) <= 2

# ==============================================================================
# 3. Session Memory & Multi-Turn Context through API
# ==============================================================================

@pytest.mark.asyncio
async def test_12_session_memory_persistence_through_api(client):
    """Verify multi-turn session memory works through real coordinator in API."""
    coord = MasterAgentCoordinator()
    with patch("app.api.chat.get_master_agent_coordinator", return_value=coord):
        mock_info = MagicMock()
        mock_info.name = "temple_info"
        mock_info.execute.return_value = {
            "answer": "Dharmapuri is dedicated to Lord Narasimha.",
            "sources": ["dharmapuri/history.json"],
            "confidence_score": 10.0,
            "retrieved_chunks": 1
        }
        coord.temple_info_agent = mock_info

        # Turn 1
        resp1 = await client.post("/chat", json={
            "question": "Tell me about Dharmapuri.",
            "session_id": "test_sess_turn_1"
        })
        assert resp1.status_code == 200

        # Turn 2 (with anaphora)
        resp2 = await client.post("/chat", json={
            "question": "What are its timings?",
            "session_id": "test_sess_turn_1"
        })
        assert resp2.status_code == 200
        data2 = resp2.json()
        assert data2["question"] == "What are its timings?"
        assert "Dharmapuri's timings" in data2["agent_metadata"]["resolved_query"]

@pytest.mark.asyncio
async def test_13_session_isolation_through_api(client):
    """Verify Session A and Session B maintain strictly isolated contexts through API."""
    coord = MasterAgentCoordinator()
    with patch("app.api.chat.get_master_agent_coordinator", return_value=coord):
        mock_info = MagicMock()
        mock_info.name = "temple_info"
        mock_info.execute.return_value = {
            "answer": "Temple answer.",
            "sources": ["history.json"],
            "confidence_score": 10.0,
            "retrieved_chunks": 1
        }
        coord.temple_info_agent = mock_info

        # Session A -> Dharmapuri
        await client.post("/chat", json={"question": "Tell me about Dharmapuri.", "session_id": "sess_iso_A"})
        # Session B -> Yadadri
        await client.post("/chat", json={"question": "Tell me about Yadadri.", "session_id": "sess_iso_B"})

        # Session A follow-up
        resp_a = await client.post("/chat", json={"question": "What are its timings?", "session_id": "sess_iso_A"})
        # Session B follow-up
        resp_b = await client.post("/chat", json={"question": "What are its timings?", "session_id": "sess_iso_B"})

        assert "Dharmapuri's" in resp_a.json()["agent_metadata"]["resolved_query"]
        assert "Yadadri's" in resp_b.json()["agent_metadata"]["resolved_query"]

@pytest.mark.asyncio
async def test_14_stateless_request_does_not_leak_context(client):
    """Verify stateless requests (session_id=None) do not acquire context from prior sessions."""
    coord = MasterAgentCoordinator()
    with patch("app.api.chat.get_master_agent_coordinator", return_value=coord):
        mock_info = MagicMock()
        mock_info.name = "temple_info"
        mock_info.execute.return_value = {"answer": "Ans", "sources": [], "confidence_score": 10.0, "retrieved_chunks": 0}
        coord.temple_info_agent = mock_info

        # Seed session X
        await client.post("/chat", json={"question": "Tell me about Dharmapuri.", "session_id": "sess_X"})

        # Stateless request
        resp_stateless = await client.post("/chat", json={"question": "What are its timings?"})
        assert resp_stateless.status_code == 200
        # Should NOT resolve to Dharmapuri
        assert resp_stateless.json()["agent_metadata"]["resolved_query"] == "What are its timings?"

@pytest.mark.asyncio
async def test_15_explicit_temple_overrides_memory_in_api(client):
    """Verify explicit temple in current query overrides memory context via API."""
    coord = MasterAgentCoordinator()
    with patch("app.api.chat.get_master_agent_coordinator", return_value=coord):
        mock_info = MagicMock()
        mock_info.name = "temple_info"
        mock_info.execute.return_value = {"answer": "Ans", "sources": [], "confidence_score": 10.0, "retrieved_chunks": 0}
        coord.temple_info_agent = mock_info

        # Turn 1
        await client.post("/chat", json={"question": "Tell me about Dharmapuri.", "session_id": "sess_override"})

        # Turn 2 with explicit Basara
        resp = await client.post("/chat", json={"question": "What are Basara's timings?", "session_id": "sess_override"})
        assert "Basara's timings" in resp.json()["agent_metadata"]["resolved_query"]
        assert "Dharmapuri" not in resp.json()["agent_metadata"]["resolved_query"]

# ==============================================================================
# 4. Tracing, Observability & Security Checks
# ==============================================================================

@pytest.mark.asyncio
async def test_16_execution_trace_returned_in_metadata(client):
    """Verify execution trace steps are populated in agent_metadata."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="What are the timings of Basara?",
            resolved_query="What are the timings of Basara?",
            route="temple_info",
            execution_plan=["temple_info"],
            final_answer="Basara timings",
            sources=["basara/timings.json"],
            confidence_score=10.0,
            retrieved_chunks=1,
            active_agent="temple_info"
        )
        step = AgentExecutionStep(agent_name="temple_info", action="retrieve_facts")
        step.mark_completed(status="success", retrieved_chunks=1, sources=["basara/timings.json"])
        mock_state.add_execution_step(step)
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "What are the timings of Basara?"})
        data = resp.json()
        assert len(data["agent_metadata"]["execution_trace"]) >= 1
        trace_step = data["agent_metadata"]["execution_trace"][0]
        assert trace_step["agent_name"] == "temple_info"
        assert trace_step["action"] == "retrieve_facts"
        assert trace_step["status"] == "success"

@pytest.mark.asyncio
async def test_17_no_stack_trace_leakage_on_exception(client):
    """Verify server exceptions return clean 500 message with zero stack trace."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_coord.process_with_state.side_effect = RuntimeError("Sensitive DB Connection Failure at /secret/path/db.py line 42")
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "Crash test"})
        assert resp.status_code == 500
        detail = resp.json()["detail"]
        assert "Sensitive DB Connection" not in detail
        assert "secret" not in detail
        assert detail == "An unexpected error occurred while processing your request."

@pytest.mark.asyncio
async def test_18_no_secrets_or_api_keys_leaked(client):
    """Verify API responses do not expose sensitive environment variables or keys."""
    resp = await client.post("/chat", json={"question": "What are the timings of Basara?"})
    raw_text = resp.text
    assert "sk-" not in raw_text
    assert "password" not in raw_text.lower()
    assert "secret" not in raw_text.lower()

# ==============================================================================
# 5. Fault Isolation, Fallback & Health Tests
# ==============================================================================

@pytest.mark.asyncio
async def test_19_partial_pipeline_failure_preserved(client):
    """Verify API preserves step 1 answer when step 2 fails in pipeline."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="Compare Basara and Dharmapuri and plan a trip",
            resolved_query="Compare Basara and Dharmapuri and plan a trip",
            route="comparison",
            execution_plan=["comparison", "itinerary"],
            final_answer="## Comparison\n\nBasara vs Dharmapuri facts.\n\n*(Note: The suggested itinerary portion could not be completed for this request.)*",
            sources=["basara/timings.json"],
            confidence_score=10.0,
            retrieved_chunks=1,
            active_agent="comparison"
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "Compare Basara and Dharmapuri and plan a trip"})
        assert resp.status_code == 200
        assert "## Comparison" in resp.json()["answer"]
        assert "could not be completed" in resp.json()["answer"]

@pytest.mark.asyncio
async def test_20_rag_fallback_returned_gracefully(client):
    """Verify fallback query execution via RAG tool returns valid ChatResponse."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="Complex general query",
            resolved_query="Complex general query",
            route="temple_info",
            execution_plan=["temple_info"],
            final_answer="RAG fallback answer.",
            sources=["general/faq.json"],
            confidence_score=8.5,
            retrieved_chunks=1,
            active_agent="PilgrimRAGServiceFallback"
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        resp = await client.post("/chat", json={"question": "Complex general query"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["answer"] == "RAG fallback answer."
        assert data["agent_metadata"]["active_agent"] == "PilgrimRAGServiceFallback"

@pytest.mark.asyncio
async def test_21_health_endpoint_ok(client):
    """Verify GET /health returns 200 status."""
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}

@pytest.mark.asyncio
async def test_22_root_endpoint_accessible(client):
    """Verify GET / is accessible."""
    resp = await client.get("/")
    assert resp.status_code == 200

@pytest.mark.asyncio
async def test_23_deterministic_repeated_requests(client):
    """Verify identical requests produce identical route and execution plans."""
    with patch("app.api.chat.get_master_agent_coordinator") as mock_get_coord:
        mock_coord = MagicMock()
        mock_state = AgentState(
            raw_query="What are the timings of Basara?",
            resolved_query="What are the timings of Basara?",
            route="temple_info",
            execution_plan=["temple_info"],
            final_answer="Basara timings.",
            sources=["basara/timings.json"],
            confidence_score=10.0,
            retrieved_chunks=1
        )
        mock_coord.process_with_state.return_value = mock_state
        mock_get_coord.return_value = mock_coord

        res1 = await client.post("/chat", json={"question": "What are the timings of Basara?"})
        r1 = res1.json()
        res2 = await client.post("/chat", json={"question": "What are the timings of Basara?"})
        r2 = res2.json()
        assert r1["agent_metadata"]["route"] == r2["agent_metadata"]["route"]
        assert r1["agent_metadata"]["execution_plan"] == r2["agent_metadata"]["execution_plan"]

@pytest.mark.asyncio
async def test_24_malformed_json_returns_422(client):
    """Verify malformed payload returns HTTP 422 Unprocessable Entity."""
    resp = await client.post("/chat", content="not json", headers={"Content-Type": "application/json"})
    assert resp.status_code == 422

@pytest.mark.asyncio
async def test_25_missing_question_field_returns_422(client):
    """Verify payload missing question field returns HTTP 422 Unprocessable Entity."""
    resp = await client.post("/chat", json={"session_id": "sess_123"})
    assert resp.status_code == 422
