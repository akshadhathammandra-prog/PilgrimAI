import sys
import time
from pathlib import Path
from unittest.mock import MagicMock
import pytest

root_dir = Path(__file__).resolve().parent.parent
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.memory import ConversationMemoryManager, ConversationTurn
from app.agents.base_agent import AgentRouteDecision
from app.agents.state import AgentState
from app.agents.agent_coordinator import MasterAgentCoordinator

# ==============================================================================
# 1. Basic Memory Operations
# ==============================================================================

def test_1_memory_manager_initialization():
    """Verify initialization with default and custom arguments."""
    mem_default = ConversationMemoryManager()
    assert mem_default.ttl_seconds == 1800
    assert mem_default.max_sessions == 1000
    assert mem_default.max_turns_per_session == 10

    mem_custom = ConversationMemoryManager(ttl_seconds=300, max_sessions=50, max_turns_per_session=5)
    assert mem_custom.ttl_seconds == 300
    assert mem_custom.max_sessions == 50
    assert mem_custom.max_turns_per_session == 5

def test_2_add_conversation_turn():
    """Verify adding a conversation turn stores expected fields and timestamps."""
    mem = ConversationMemoryManager()
    mem.add_turn(
        session_id="sess_1",
        question="Tell me about Dharmapuri",
        answer="Dharmapuri is dedicated to Lord Narasimha.",
        primary_temple="Dharmapuri",
        secondary_temples=[],
        categories=["history"],
        route="temple_info"
    )
    turns = mem.get_session("sess_1")
    assert len(turns) == 1
    assert turns[0].question == "Tell me about Dharmapuri"
    assert turns[0].primary_temple == "Dharmapuri"
    assert turns[0].route == "temple_info"
    assert turns[0].timestamp > 0

def test_3_get_recent_turns_and_limit():
    """Verify get_recent_turns limits return count accurately."""
    mem = ConversationMemoryManager(max_turns_per_session=10)
    for i in range(8):
        mem.add_turn("s1", f"Q{i}", f"A{i}")
    
    recent = mem.get_recent_turns("s1", limit=3)
    assert len(recent) == 3
    assert recent[-1].question == "Q7"
    assert recent[0].question == "Q5"

def test_4_get_active_temple():
    """Verify get_active_temple retrieves the most recent non-null temple context."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Q1", "A1", primary_temple="Basara", secondary_temples=["Yadadri"])
    mem.add_turn("s1", "Q2", "A2", primary_temple=None, secondary_temples=[])
    
    pri, sec = mem.get_active_temple("s1")
    assert pri == "Basara"
    assert sec == ["Yadadri"]

def test_5_clear_session():
    """Verify clear_session deletes all session memory."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Q1", "A1", primary_temple="Basara")
    assert len(mem.get_session("s1")) == 1
    mem.clear_session("s1")
    assert len(mem.get_session("s1")) == 0

def test_6_empty_session_behavior():
    """Verify operations on non-existent or empty session return safe empty defaults."""
    mem = ConversationMemoryManager()
    assert mem.get_session("non_existent") == []
    assert mem.get_recent_turns("non_existent") == []
    pri, sec = mem.get_active_temple("non_existent")
    assert pri is None
    assert sec == []

# ==============================================================================
# 2. Deterministic Anaphora Resolution Unit Tests
# ==============================================================================

def test_7_resolve_its():
    """Verify 'its' resolves to possessive temple name."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Tell me about Dharmapuri", "Answer", primary_temple="Dharmapuri")
    res, pri, sec = mem.resolve_anaphora("What are its timings?", "s1")
    assert "Dharmapuri's timings" in res
    assert pri == "Dharmapuri"

def test_8_resolve_it():
    """Verify 'it' resolves to temple name."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Tell me about Yadadri", "Answer", primary_temple="Yadadri")
    res, pri, sec = mem.resolve_anaphora("When was it built?", "s1")
    assert "Yadadri" in res
    assert "it" not in res.lower().split()

def test_9_resolve_there():
    """Verify 'there' resolves to 'at {temple}'."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Tell me about Yadadri", "Answer", primary_temple="Yadadri")
    res, pri, sec = mem.resolve_anaphora("What sevas are available there?", "s1")
    assert "at Yadadri" in res

def test_10_resolve_the_temple():
    """Verify 'the temple' resolves to temple name."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Tell me about Dharmapuri", "Answer", primary_temple="Dharmapuri")
    res, pri, sec = mem.resolve_anaphora("When does the temple open?", "s1")
    assert "Dharmapuri" in res

def test_11_resolve_this_and_that_temple():
    """Verify 'this temple' and 'that temple' resolve to temple name."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Tell me about Basara", "Answer", primary_temple="Basara")
    res1, _, _ = mem.resolve_anaphora("How to reach that temple?", "s1")
    assert "Basara" in res1
    
    res2, _, _ = mem.resolve_anaphora("What is the dress code at this temple?", "s1")
    assert "Basara" in res2

def test_12_no_resolution_without_context():
    """Verify query is unmodified when session has no previous context."""
    mem = ConversationMemoryManager()
    res, pri, sec = mem.resolve_anaphora("What are its timings?", "empty_session")
    assert res == "What are its timings?"
    assert pri is None

def test_13_explicit_temple_overrides_memory():
    """Verify explicit temple in current query overrides memory context completely."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Tell me about Dharmapuri", "Answer", primary_temple="Dharmapuri")
    res, pri, sec = mem.resolve_anaphora("What are the timings at Basara?", "s1")
    assert res == "What are the timings at Basara?"
    assert "Dharmapuri" not in res

def test_14_non_anaphoric_query_not_modified():
    """Verify generic or non-anaphoric queries are untouched."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Tell me about Dharmapuri", "Answer", primary_temple="Dharmapuri")
    
    res1, _, _ = mem.resolve_anaphora("How does a temple festival work?", "s1")
    assert res1 == "How does a temple festival work?"
    
    res2, _, _ = mem.resolve_anaphora("Which temples have accommodation?", "s1")
    assert res2 == "Which temples have accommodation?"

# ==============================================================================
# 3. Multi-Temple Context & Comparison Resolution
# ==============================================================================

def test_15_store_primary_and_secondary_temples():
    """Verify multi-temple turns store both primary and secondary temples."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Compare Basara and Dharmapuri", "Ans", primary_temple="Basara", secondary_temples=["Dharmapuri"])
    pri, sec = mem.get_active_temple("s1")
    assert pri == "Basara"
    assert sec == ["Dharmapuri"]

def test_16_resolve_multi_temple_their():
    """Verify 'their' resolves with both temples retained."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Compare Basara and Dharmapuri", "Ans", primary_temple="Basara", secondary_temples=["Dharmapuri"])
    res, pri, sec = mem.resolve_anaphora("What about their accommodation?", "s1")
    assert "Basara and Dharmapuri's accommodation" in res
    assert pri == "Basara"
    assert sec == ["Dharmapuri"]

def test_17_preserve_comparison_scope():
    """Verify follow-up comparison references retain multi-temple scope."""
    mem = ConversationMemoryManager()
    mem.add_turn("s1", "Compare Basara and Dharmapuri", "Ans", primary_temple="Basara", secondary_temples=["Dharmapuri"])
    res, pri, sec = mem.resolve_anaphora("Which of them opens earlier?", "s1")
    assert "Basara and Dharmapuri" in res

# ==============================================================================
# 4. Session Isolation & Statelessness
# ==============================================================================

def test_18_session_isolation():
    """Verify Session A and Session B maintain strictly separated contexts."""
    mem = ConversationMemoryManager()
    mem.add_turn("sess_A", "Tell me about Dharmapuri", "Ans", primary_temple="Dharmapuri")
    mem.add_turn("sess_B", "Tell me about Yadadri", "Ans", primary_temple="Yadadri")
    
    res_a, _, _ = mem.resolve_anaphora("What are its timings?", "sess_A")
    res_b, _, _ = mem.resolve_anaphora("What are its timings?", "sess_B")
    
    assert "Dharmapuri's" in res_a
    assert "Yadadri's" in res_b

def test_19_missing_session_id_is_stateless():
    """Verify queries with session_id=None are stateless."""
    mem = ConversationMemoryManager()
    mem.add_turn(None, "Tell me about Dharmapuri", "Ans", primary_temple="Dharmapuri")
    res, pri, sec = mem.resolve_anaphora("What are its timings?", None)
    assert res == "What are its timings?"

def test_20_session_cannot_inherit_cross_context():
    """Verify new session never inherits context from another active session."""
    mem = ConversationMemoryManager()
    mem.add_turn("sess_A", "Tell me about Dharmapuri", "Ans", primary_temple="Dharmapuri")
    res, pri, sec = mem.resolve_anaphora("What are its timings?", "sess_C")
    assert res == "What are its timings?"
    assert pri is None

# ==============================================================================
# 5. Capacity Bounds & TTL Eviction
# ==============================================================================

def test_21_max_turns_per_session_enforced():
    """Verify max turns per session bounds memory length."""
    mem = ConversationMemoryManager(max_turns_per_session=5)
    for i in range(12):
        mem.add_turn("s1", f"Q{i}", f"A{i}")
    turns = mem.get_session("s1")
    assert len(turns) == 5
    assert turns[0].question == "Q7"
    assert turns[-1].question == "Q11"

def test_22_ttl_eviction():
    """Verify expired sessions are evicted based on TTL."""
    mem = ConversationMemoryManager(ttl_seconds=1)
    mem.add_turn("s1", "Q1", "A1", primary_temple="Basara")
    # Artificially age the session
    mem._last_active["s1"] = time.time() - 10
    
    purged = mem.cleanup_expired_sessions()
    assert purged == 1
    assert mem.get_session("s1") == []

def test_23_lru_session_eviction():
    """Verify LRU session eviction removes the least recently used session when max_sessions is reached."""
    mem = ConversationMemoryManager(max_sessions=3)
    mem.add_turn("s1", "Q1", "A1")
    time.sleep(0.01)
    mem.add_turn("s2", "Q2", "A2")
    time.sleep(0.01)
    mem.add_turn("s3", "Q3", "A3")
    
    # Touch s1 so s2 becomes oldest
    mem.get_session("s1")
    
    # Add s4, triggering eviction of s2
    mem.add_turn("s4", "Q4", "A4")
    
    assert "s2" not in mem._sessions
    assert "s1" in mem._sessions
    assert "s3" in mem._sessions
    assert "s4" in mem._sessions

def test_24_expired_session_not_used_for_resolution():
    """Verify an expired session is not used for anaphora resolution."""
    mem = ConversationMemoryManager(ttl_seconds=1)
    mem.add_turn("s1", "Tell me about Dharmapuri", "Ans", primary_temple="Dharmapuri")
    mem._last_active["s1"] = time.time() - 10
    
    res, pri, sec = mem.resolve_anaphora("What are its timings?", "s1")
    assert res == "What are its timings?"
    assert pri is None

# ==============================================================================
# 6. Coordinator Integration & Multi-Turn Execution
# ==============================================================================

def test_25_coordinator_process_with_state_uses_resolved_query():
    """Verify coordinator uses resolved query for routing and execution."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="temple_info",
        primary_temple="Dharmapuri",
        secondary_temples=[],
        categories=["timings"],
        intent="targeted_fact",
        confidence=10.0,
        raw_query="What are Dharmapuri's timings?",
        execution_plan=["temple_info"]
    )
    
    mock_info = MagicMock()
    mock_info.name = "temple_info"
    mock_info.execute.return_value = {
        "answer": "Dharmapuri timings: 5:00 AM to 8:00 PM.",
        "sources": ["dharmapuri/timings.json"],
        "confidence_score": 10.0,
        "retrieved_chunks": 1
    }
    
    mem = ConversationMemoryManager()
    mem.add_turn("s_coord", "Tell me about Dharmapuri", "Dharmapuri info", primary_temple="Dharmapuri")
    
    coordinator = MasterAgentCoordinator(
        router=mock_router,
        temple_info_agent=mock_info,
        memory_manager=mem
    )
    
    state = coordinator.process_with_state("What are its timings?", session_id="s_coord")
    
    assert state.raw_query == "What are its timings?"
    assert "Dharmapuri's timings" in state.resolved_query
    mock_router.route.assert_called_with(state.resolved_query)

def test_26_coordinator_persists_turn_after_response():
    """Verify coordinator automatically saves conversation turn into session memory."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="temple_info",
        primary_temple="Basara",
        secondary_temples=[],
        categories=["timings"],
        intent="targeted_fact",
        confidence=10.0,
        raw_query="What are the timings of Basara?",
        execution_plan=["temple_info"]
    )
    mock_info = MagicMock()
    mock_info.name = "temple_info"
    mock_info.execute.return_value = {
        "answer": "Basara opens at 4:00 AM.",
        "sources": ["basara/timings.json"],
        "confidence_score": 10.0,
        "retrieved_chunks": 1
    }
    
    mem = ConversationMemoryManager()
    coordinator = MasterAgentCoordinator(router=mock_router, temple_info_agent=mock_info, memory_manager=mem)
    
    coordinator.process("What are the timings of Basara?", session_id="s_persist")
    
    turns = mem.get_session("s_persist")
    assert len(turns) == 1
    assert turns[0].question == "What are the timings of Basara?"
    assert turns[0].primary_temple == "Basara"
    assert "Basara opens at 4:00 AM" in turns[0].answer

def test_27_coordinator_memory_failure_safe_fallback():
    """Verify coordinator falls back cleanly to raw query if memory manager raises exception."""
    mock_router = MagicMock()
    mock_router.route.return_value = AgentRouteDecision(
        agent_type="temple_info",
        primary_temple=None,
        secondary_temples=[],
        categories=[],
        intent="targeted_fact",
        confidence=10.0,
        raw_query="What are its timings?",
        execution_plan=["temple_info"]
    )
    mock_info = MagicMock()
    mock_info.name = "temple_info"
    mock_info.execute.return_value = {"answer": "Fallback response", "sources": [], "confidence_score": 5.0, "retrieved_chunks": 0}
    
    broken_mem = MagicMock()
    broken_mem.resolve_anaphora.side_effect = RuntimeError("Memory disk corrupt")
    
    coordinator = MasterAgentCoordinator(router=mock_router, temple_info_agent=mock_info, memory_manager=broken_mem)
    state = coordinator.process_with_state("What are its timings?", session_id="s_err")
    
    assert state.raw_query == "What are its timings?"
    assert state.resolved_query == "What are its timings?"
    assert state.final_answer == "Fallback response"

# ==============================================================================
# 7. Multi-Turn End-to-End Scenarios (Scenarios A - E)
# ==============================================================================

def test_28_scenario_a_single_temple_followup():
    """Scenario A: Turn 1 'Tell me about Dharmapuri' -> Turn 2 'What are its timings?'"""
    mem = ConversationMemoryManager()
    mem.add_turn("sess_A", "Tell me about Dharmapuri", "Dharmapuri is located on the Godavari.", primary_temple="Dharmapuri")
    
    resolved, pri, sec = mem.resolve_anaphora("What are its timings?", "sess_A")
    assert "Dharmapuri's timings" in resolved
    assert pri == "Dharmapuri"

def test_29_scenario_b_explicit_override():
    """Scenario B: Turn 1 'Tell me about Dharmapuri' -> Turn 2 'What are Basara's timings?' (Explicit wins)"""
    mem = ConversationMemoryManager()
    mem.add_turn("sess_B", "Tell me about Dharmapuri", "Dharmapuri is located on the Godavari.", primary_temple="Dharmapuri")
    
    resolved, pri, sec = mem.resolve_anaphora("What are Basara's timings?", "sess_B")
    assert "Basara's timings" in resolved
    assert "Dharmapuri" not in resolved

def test_30_scenario_c_multi_temple_followup():
    """Scenario C: Turn 1 'Compare Basara and Dharmapuri' -> Turn 2 'What about their accommodation?'"""
    mem = ConversationMemoryManager()
    mem.add_turn("sess_C", "Compare Basara and Dharmapuri", "Comparison answer", primary_temple="Basara", secondary_temples=["Dharmapuri"])
    
    resolved, pri, sec = mem.resolve_anaphora("What about their accommodation?", "sess_C")
    assert "Basara and Dharmapuri's accommodation" in resolved
    assert pri == "Basara"
    assert sec == ["Dharmapuri"]

def test_31_scenario_d_unrelated_cross_temple_query():
    """Scenario D: Turn 1 'Tell me about Dharmapuri' -> Turn 2 'Which temples have accommodation?'"""
    mem = ConversationMemoryManager()
    mem.add_turn("sess_D", "Tell me about Dharmapuri", "Dharmapuri info", primary_temple="Dharmapuri")
    
    resolved, pri, sec = mem.resolve_anaphora("Which temples have accommodation?", "sess_D")
    assert resolved == "Which temples have accommodation?"

def test_32_scenario_e_session_isolation_across_turns():
    """Scenario E: Session A has Dharmapuri context; Session B 'What are its timings?' gets no context."""
    mem = ConversationMemoryManager()
    mem.add_turn("sess_1", "Tell me about Dharmapuri", "Info", primary_temple="Dharmapuri")
    
    resolved, pri, sec = mem.resolve_anaphora("What are its timings?", "sess_2")
    assert resolved == "What are its timings?"
    assert pri is None

def test_33_performance_benchmark_sub_millisecond():
    """Verify anaphora resolution executes in sub-millisecond time (< 1.0 ms)."""
    mem = ConversationMemoryManager()
    mem.add_turn("perf_sess", "Tell me about Dharmapuri", "Info", primary_temple="Dharmapuri")
    
    # Warmup
    for _ in range(10):
        mem.resolve_anaphora("What are its timings?", "perf_sess")
        
    start_t = time.perf_counter()
    iterations = 1000
    for _ in range(iterations):
        mem.resolve_anaphora("What are its timings?", "perf_sess")
    elapsed_ms = (time.perf_counter() - start_t) * 1000
    avg_ms = elapsed_ms / iterations
    
    assert avg_ms < 1.0, f"Average memory resolution time {avg_ms:.4f}ms exceeded target 1.0ms"

def test_34_scenario_f_implicit_attribute_followup():
    """Scenario F: Turn 1 'tell me about basara temple' -> Turn 2 'give me list of accomodations' -> Turn 3 'give me the list of hotels nearby'."""
    mem = ConversationMemoryManager()
    mem.add_turn("sess_F", "tell me about basara temple", "Basara info", primary_temple="Basara")
    
    r1, pri1, _ = mem.resolve_anaphora("give me list of accomodations", "sess_F")
    assert r1 == "give me list of accomodations at Basara"
    assert pri1 == "Basara"
    
    r2, pri2, _ = mem.resolve_anaphora("give me the list of hotels nearby", "sess_F")
    assert r2 == "give me the list of hotels nearby at Basara"
    assert pri2 == "Basara"

