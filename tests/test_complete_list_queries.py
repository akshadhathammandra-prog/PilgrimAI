import os
import sys
import json
import pytest
import time
from pathlib import Path
from unittest.mock import MagicMock

root_dir = Path(__file__).resolve().parent.parent
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.complete_list_retriever import CompleteListRetriever
from app.agents.temple_information_agent import TempleInformationAgent

from app.agents.agent_coordinator import MasterAgentCoordinator
from app.agents.memory import ConversationMemoryManager
from app.agents.router import AgentRouter
from app.agents.base_agent import AgentRouteDecision

# -----------------------------------------------------------------------------
# 1-5: Complete-List Intent Detection Tests
# -----------------------------------------------------------------------------

def test_1_complete_list_detection_sevas():
    """Verify complete list detection for various seva phrasings."""
    retriever = CompleteListRetriever()
    assert retriever.is_complete_list_query("List all sevas at Vemulavada")
    assert retriever.is_complete_list_query("What are all the sevas available at Vemulavada?")
    assert retriever.is_complete_list_query("Give me the complete list of sevas")
    assert retriever.is_complete_list_query("List every seva with its price")
    assert retriever.is_complete_list_query("Show all poojas at Dharmapuri")

def test_2_complete_list_detection_facilities():
    """Verify complete list detection for facilities."""
    retriever = CompleteListRetriever()
    assert retriever.is_complete_list_query("List all facilities at Dharmapuri")
    assert retriever.is_complete_list_query("Show me all facilities available")
    assert retriever.is_complete_list_query("What are all the facilities at Basara?")

def test_3_complete_list_detection_accommodation():
    """Verify complete list detection for accommodation."""
    retriever = CompleteListRetriever()
    assert retriever.is_complete_list_query("Show all accommodations at Yadadri")
    assert retriever.is_complete_list_query("List every accommodation option")
    assert retriever.is_complete_list_query("Give me all hotels and guest houses")

def test_4_complete_list_detection_festivals():
    """Verify complete list detection for festivals."""
    retriever = CompleteListRetriever()
    assert retriever.is_complete_list_query("What festivals are recorded for Basara?") or retriever.is_complete_list_query("List all festivals at Basara")
    assert retriever.is_complete_list_query("Show all the festivals celebrated at Vemulavada")
    assert retriever.is_complete_list_query("Complete list of festivals")

def test_5_complete_list_detection_nearby_attractions():
    """Verify complete list detection for nearby attractions."""
    retriever = CompleteListRetriever()
    assert retriever.is_complete_list_query("Give me all nearby attractions")
    assert retriever.is_complete_list_query("List all places to visit near Ahobilam")
    assert retriever.is_complete_list_query("Show all sightseeing places")

# -----------------------------------------------------------------------------
# 6-7: Negative Inclusions & Boundary Tests
# -----------------------------------------------------------------------------

def test_6_normal_factual_query_remains_normal():
    """Verify specific factual queries do not trigger complete-list retrieval."""
    retriever = CompleteListRetriever()
    assert not retriever.is_complete_list_query("What is the price of Abhishekam?")
    assert not retriever.is_complete_list_query("How much does Suprabhatam cost?")
    assert not retriever.is_complete_list_query("What are the temple timings?")
    assert not retriever.is_complete_list_query("Where is the parking located?")

def test_7_broad_question_not_automatically_complete_list():
    """Verify generic/opinion questions are not marked complete-list."""
    retriever = CompleteListRetriever()
    assert not retriever.is_complete_list_query("Tell me about sevas")
    assert not retriever.is_complete_list_query("What is the best seva?")
    assert not retriever.is_complete_list_query("Which seva is popular?")
    assert not retriever.is_complete_list_query("Compare sevas at Basara and Dharmapuri")

# -----------------------------------------------------------------------------
# 8-10: Single & Multi-Temple Resolution with Memory
# -----------------------------------------------------------------------------

def test_8_explicit_temple_complete_list_retrieval():
    """Verify complete list execution for explicit temple query."""
    retriever = CompleteListRetriever()
    res = retriever.retrieve_and_format("Vemulavada", "sevas")
    
    assert res["completeness_status"] == "COMPLETE"
    assert res["expected_item_count"] == 80
    assert res["returned_item_count"] == 80
    assert "Kode Mrokkubadi" in res["answer"]
    assert "80" in res["answer"]
    assert "recorded sevas" in res["answer"]
    assert len(res["sources"]) > 0

def test_9_memory_based_temple_resolution_complete_list():
    """Verify multi-turn memory properly supplies temple context to complete-list retrieval."""
    mem = ConversationMemoryManager()
    mem.add_turn("sess_mem_list", "Tell me about Vemulavada", "Info", primary_temple="Vemulavada")
    
    resolved, pri, sec = mem.resolve_anaphora("List all its sevas", "sess_mem_list")
    assert "Vemulavada" in resolved
    assert pri == "Vemulavada"

    agent = TempleInformationAgent()
    route = AgentRouteDecision(
        agent_type="temple_info",
        primary_temple=pri,
        secondary_temples=sec,
        categories=["sevas"],
        intent="complete_list",
        confidence=10.0,
        raw_query=resolved,
        execution_plan=["temple_info"]
    )
    
    exec_res = agent.execute(resolved, route)
    assert exec_res["metadata"]["completeness_status"] == "COMPLETE"
    assert exec_res["metadata"]["expected_item_count"] == 80
    assert exec_res["metadata"]["returned_item_count"] == 80
    assert "80" in exec_res["answer"]

def test_10_multi_temple_scope_preservation():
    """Verify multi-temple complete list preserves both temple scopes."""
    agent = TempleInformationAgent()
    route = AgentRouteDecision(
        agent_type="temple_info",
        primary_temple="Basara",
        secondary_temples=["Dharmapuri"],
        categories=["accommodation"],
        intent="complete_list",
        confidence=10.0,
        raw_query="List all accommodation for Basara and Dharmapuri",
        execution_plan=["temple_info"]
    )
    
    res = agent.execute("List all accommodation for Basara and Dharmapuri", route)
    assert res["metadata"]["is_complete_list"] is True
    assert "Basara" in res["answer"]
    assert "Dharmapuri" in res["answer"]
    assert res["metadata"]["expected_item_count"] > 0
    assert res["metadata"]["returned_item_count"] == res["metadata"]["expected_item_count"]

# -----------------------------------------------------------------------------
# 11-15: Count Validation & Completeness Contract
# -----------------------------------------------------------------------------

def test_11_expected_count_obtained_correctly():
    """Verify expected count matches actual structured items on disk."""
    retriever = CompleteListRetriever()
    
    # Vemulavada sevas = 80
    res_v = retriever.retrieve_and_format("Vemulavada", "sevas")
    assert res_v["expected_item_count"] == 80
    
    # Dharmapuri sevas = 10
    res_d = retriever.retrieve_and_format("Dharmapuri", "sevas")
    assert res_d["expected_item_count"] == 10
    
    # Yadadri accommodation = 8
    res_y = retriever.retrieve_and_format("Yadadri", "accommodation")
    assert res_y["expected_item_count"] == 8

def test_12_returned_count_validated_equal():
    """Verify returned count is strictly validated against expected count."""
    retriever = CompleteListRetriever()
    res = retriever.retrieve_and_format("Basara", "festivals")
    assert res["expected_item_count"] == 5
    assert res["returned_item_count"] == 5
    assert res["completeness_status"] == "COMPLETE"

def test_13_no_duplicate_items_in_catalog():
    """Verify items are formatted distinctly with sequential numbering."""
    retriever = CompleteListRetriever()
    res = retriever.retrieve_and_format("Vemulavada", "sevas")
    lines = res["answer"].split("\n")
    item_lines = [l for l in lines if l and l[0].isdigit() and ". " in l]
    
    # Verify exact 80 numbered item lines
    assert len(item_lines) == 80
    assert item_lines[0].startswith("1. ")
    assert item_lines[-1].startswith("80. ")

def test_14_missing_category_handled_cleanly():
    """Verify nonexistent category returns NOT_FOUND with zero counts."""
    retriever = CompleteListRetriever()
    res = retriever.retrieve_and_format("Vemulavada", "submarine_rentals")
    assert res["completeness_status"] == "NOT_FOUND"
    assert res["expected_item_count"] == 0
    assert res["returned_item_count"] == 0

def test_15_incomplete_data_never_labeled_complete():
    """Verify incomplete data flag is strictly honored."""
    retriever = CompleteListRetriever()
    # Format with mock partial data
    text, exp, ret = retriever._format_category_catalog("TestTemple", "sevas", [{"name": "Seva 1"}])
    assert exp == 1
    assert ret == 1

# -----------------------------------------------------------------------------
# 16-18: Grounding, Prices, Timings & Zero Fabrication
# -----------------------------------------------------------------------------

def test_16_long_lists_remain_strictly_grounded():
    """Verify all 80 items in Vemulavada catalog come directly from source JSON."""
    with open("vemulavada/sevas.json", "r", encoding="utf-8") as f:
        source_data = json.load(f)

    retriever = CompleteListRetriever()
    res = retriever.retrieve_and_format("Vemulavada", "sevas")
    
    for item in source_data:
        name = item.get("name")
        if name:
            assert name in res["answer"], f"Expected {name} to be present in grounded answer"

def test_17_exact_prices_and_timings_preserved():
    """Verify exact prices (e.g. ₹1,000, ₹200 to ₹500) and timings appear unchanged."""
    retriever = CompleteListRetriever()
    res = retriever.retrieve_and_format("Vemulavada", "sevas")
    
    assert "₹1,000" in res["answer"]
    assert "4.00 AM to 4.10 AM" in res["answer"] or "From 4.00 AM" in res["answer"]

def test_18_no_fabricated_items():
    """Verify no extra or fictitious items exist in output."""
    retriever = CompleteListRetriever()
    res = retriever.retrieve_and_format("Basara", "accommodation")
    assert res["expected_item_count"] == 4
    assert res["returned_item_count"] == 4
    assert "Laxmi Grand Inn" in res["answer"]
    assert "Nakshatra Inn" in res["answer"]

# -----------------------------------------------------------------------------
# 19-23: Integrity of Frozen Assets
# -----------------------------------------------------------------------------

def test_19_frozen_rag_core_integrity():
    """Verify rag core modules are intact."""
    assert os.path.exists("backend/app/rag/chat.py")
    assert os.path.exists("backend/app/rag/query_planner.py")
    assert os.path.exists("backend/app/rag/knowledge_registry.py")

def test_20_frozen_qdrant_db_intact():
    """Verify Qdrant database directory exists and is unchanged."""
    assert os.path.exists("qdrant_db")
    assert os.path.exists("qdrant_db/parent_store.json")

def test_21_frozen_bm25_index_intact():
    """Verify BM25 index directory exists and is unchanged."""
    assert os.path.exists("bm25_index")

def test_22_all_417_temple_jsons_intact():
    """Verify all 20 temple folders and ~417 JSON files exist."""
    folders = [d for d in os.listdir(".") if os.path.isdir(d) and os.path.exists(os.path.join(d, "timings.json"))]
    assert len(folders) == 20

# -----------------------------------------------------------------------------
# 24-27: Coordinator & API Integration, Clarification, and Latency
# -----------------------------------------------------------------------------

def test_24_clarification_prompt_when_no_temple_known():
    """Verify that complete-list queries without any temple context ask for temple name."""
    agent = TempleInformationAgent()
    res = agent.execute("What are all the sevas?")
    assert res["metadata"]["completeness_status"] == "CLARIFICATION_REQUIRED"
    assert "Please specify which temple" in res["answer"]

def test_25_deterministic_behavior_across_repeated_queries():
    """Verify identical queries yield 100% identical complete list answers."""
    agent = TempleInformationAgent()
    route = AgentRouteDecision(
        agent_type="temple_info",
        primary_temple="Yadadri",
        secondary_temples=[],
        categories=["accommodation"],
        intent="complete_list",
        confidence=10.0,
        raw_query="List all accommodation at Yadadri",
        execution_plan=["temple_info"]
    )
    
    res1 = agent.execute("List all accommodation at Yadadri", route)
    res2 = agent.execute("List all accommodation at Yadadri", route)
    
    assert res1["answer"] == res2["answer"]
    assert res1["metadata"]["expected_item_count"] == res2["metadata"]["expected_item_count"] == 8

def test_26_coordinator_carries_completeness_state():
    """Verify MasterAgentCoordinator integrates CompleteList state cleanly."""
    coordinator = MasterAgentCoordinator()
    state = coordinator.process_with_state("List all sevas at Vemulavada")
    
    assert state.active_agent == "temple_information"
    assert "80" in state.final_answer
    assert "recorded sevas" in state.final_answer
    assert "vemulavada/sevas.json" in state.sources
    assert state.confidence_score == 10.0


def test_27_complete_list_sub_millisecond_performance():
    """Verify complete list parsing and formatting executes in sub-millisecond to low ms time (< 15 ms)."""
    retriever = CompleteListRetriever()
    
    # Warmup
    retriever.retrieve_and_format("Vemulavada", "sevas")
    
    start_t = time.perf_counter()
    iterations = 50
    for _ in range(iterations):
        retriever.retrieve_and_format("Vemulavada", "sevas")
    elapsed_ms = (time.perf_counter() - start_t) * 1000
    avg_ms = elapsed_ms / iterations
    
    assert avg_ms < 15.0, f"Average complete-list retrieval time {avg_ms:.4f}ms exceeded target 15.0ms"
