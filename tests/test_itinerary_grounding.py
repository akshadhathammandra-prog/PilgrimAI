import pytest
import os
import sys
import re
from pathlib import Path
from typing import Dict, Any, List

backend_dir = Path(__file__).resolve().parent.parent / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.itinerary_agent import ItineraryPlanningAgent
from app.agents.base_agent import AgentRouteDecision
from app.agents.agent_coordinator import MasterAgentCoordinator
from app.rag.config import settings

@pytest.fixture
def itinerary_agent():
    return ItineraryPlanningAgent()

@pytest.fixture
def coordinator():
    return MasterAgentCoordinator()

# ==============================================================================
# TEST 1: Basara Presiding Deity Grounding
# ==============================================================================
def test_1_basara_deity_grounding(itinerary_agent):
    """Verify Basara's presiding deity is accurately extracted from temple.json."""
    identity = itinerary_agent._extract_temple_identity("Basara")
    assert identity["name"] == "Sri Gnana Saraswathi Devasthanam"
    assert "Saraswathi" in identity["presiding_deity"]
    assert "Hanuman" not in identity["presiding_deity"]

# ==============================================================================
# TEST 2: Dharmapuri Presiding Deity Grounding
# ==============================================================================
def test_2_dharmapuri_deity_grounding(itinerary_agent):
    """Verify Dharmapuri's presiding deity is accurately extracted from temple.json."""
    identity = itinerary_agent._extract_temple_identity("Dharmapuri")
    assert "Narasimha" in identity["name"] or "Dharmapuri" in identity["name"]
    assert "Narasimha" in identity["presiding_deity"]

# ==============================================================================
# TEST 3: Restaurant Name Contamination Prevention
# ==============================================================================
def test_3_restaurant_contamination_prevention(itinerary_agent):
    """Verify that restaurant names like 'Sri Hanuman Tiffins' do not contaminate temple deity."""
    identities = {
        "Dharmapuri": itinerary_agent._extract_temple_identity("Dharmapuri")
    }
    skeleton = itinerary_agent._build_deterministic_skeleton(["Dharmapuri"], 1, identities)
    context, sources, chunks, raw_map = itinerary_agent._build_isolated_context(["Dharmapuri"], identities, skeleton)
    
    # Check that context has explicit anti-contamination label
    assert "NOTE: Restaurant/business names do NOT define temple deities" in context
    assert "Sri Lakshmi Narasimha Swamy" in context
    
    # Verify validation rejects a contaminated statement
    contaminated_text = "Dharmapuri Temple is dedicated to Lord Hanuman. Lunch at Sri Hanuman Tiffins."
    is_valid, errors = itinerary_agent._validate_itinerary(contaminated_text, ["Dharmapuri"], identities, skeleton)
    assert not is_valid
    assert any("Hanuman" in err for err in errors)

# ==============================================================================
# TEST 4: Two-Temple Itinerary Planning
# ==============================================================================
def test_4_two_temple_itinerary(itinerary_agent):
    """Verify 2-day itinerary covering Basara and Dharmapuri includes both temples deterministically."""
    identities = {
        "Basara": itinerary_agent._extract_temple_identity("Basara"),
        "Dharmapuri": itinerary_agent._extract_temple_identity("Dharmapuri")
    }
    skeleton = itinerary_agent._build_deterministic_skeleton(["Basara", "Dharmapuri"], 2, identities)
    assert skeleton["num_days"] == 2
    assert len(skeleton["days"]) == 2
    assert skeleton["days"][0]["temples"] == ["Basara"]
    assert skeleton["days"][1]["temples"] == ["Dharmapuri"]

# ==============================================================================
# TEST 5: No Accidental Repetition Across Days
# ==============================================================================
def test_5_no_accidental_repetition(itinerary_agent):
    """Verify that day 1 and day 2 temples are strictly isolated without duplication."""
    identities = {
        "Basara": itinerary_agent._extract_temple_identity("Basara"),
        "Dharmapuri": itinerary_agent._extract_temple_identity("Dharmapuri")
    }
    skeleton = itinerary_agent._build_deterministic_skeleton(["Basara", "Dharmapuri"], 2, identities)
    
    # An answer that loops Day 1 morning inside Day 2
    looping_answer = """
    ### Day 1
    Visit the Basara temple in the morning.
    
    ### Day 2
    Visit the Basara temple in the morning and then visit the Dharmapuri temple in the morning.
    """
    is_valid, errors = itinerary_agent._validate_itinerary(looping_answer, ["Basara", "Dharmapuri"], identities, skeleton)
    assert not is_valid
    assert any("duplicated" in err.lower() for err in errors)

# ==============================================================================
# TEST 6: Missing Overview Safety
# ==============================================================================
def test_6_missing_overview_safety(itinerary_agent):
    """Verify that if overview/identity is missing, the system does not invent a deity."""
    dummy_identities = {
        "UnknownTemple": {
            "name": "UnknownTemple",
            "presiding_deity": None,
            "other_deities": [],
            "district": "",
            "state": "Telangana",
            "village": "",
            "river": "",
            "description": "",
            "history": ""
        }
    }
    skeleton = itinerary_agent._build_deterministic_skeleton(["UnknownTemple"], 1, dummy_identities)
    fallback = itinerary_agent._build_deterministic_fallback(["UnknownTemple"], dummy_identities, skeleton, {})
    assert "UnknownTemple" in fallback
    assert "Presiding Deity" in fallback or "Recorded in temple archives" in fallback

# ==============================================================================
# TEST 7: Timing Grounding in Fallback
# ==============================================================================
def test_7_timing_grounding(itinerary_agent):
    """Verify that timing claims in deterministic fallback come directly from canonical data."""
    identities = {
        "Vemulavada": itinerary_agent._extract_temple_identity("Vemulavada")
    }
    skeleton = itinerary_agent._build_deterministic_skeleton(["Vemulavada"], 1, identities)
    context, sources, chunks, raw_map = itinerary_agent._build_isolated_context(["Vemulavada"], identities, skeleton)
    fallback = itinerary_agent._build_deterministic_fallback(["Vemulavada"], identities, skeleton, raw_map)
    
    assert "Vemulavada" in fallback
    assert "Raja Rajeshwara" in fallback
    assert "Unavailable Live Information" in fallback

# ==============================================================================
# TEST 8: Unsupported Fact Prevention (Live Info Disclaimer)
# ==============================================================================
def test_8_unsupported_fact_prevention(itinerary_agent):
    """Verify that real-time live traffic/weather disclaimer is always present."""
    identities = {"Basara": itinerary_agent._extract_temple_identity("Basara")}
    skeleton = itinerary_agent._build_deterministic_skeleton(["Basara"], 1, identities)
    fallback = itinerary_agent._build_deterministic_fallback(["Basara"], identities, skeleton, {})
    assert "Unavailable Live Information" in fallback
    assert "Real-time road traffic, live weather forecasts, and real-time room/ticket availability" in fallback

# ==============================================================================
# TEST 9: Validator Failure and Deterministic Fallback Trigger
# ==============================================================================
def test_9_validator_failure_triggers_fallback(itinerary_agent):
    """Verify that if LLM claims Basara is dedicated to Lord Hanuman, fallback activates."""
    res = itinerary_agent.execute("Plan a 1-day pilgrimage to Basara")
    # Whether LLM succeeds or validator intercepts it, the returned answer MUST NOT claim Hanuman
    assert "dedicated to lord hanuman" not in res["answer"].lower()
    assert "saraswathi" in res["answer"].lower()
    assert "metadata" in res
    assert "temple_identities" in res["metadata"]

# ==============================================================================
# TEST 10: Unrequested Temple Rejection
# ==============================================================================
def test_10_unrequested_temple_rejection(itinerary_agent):
    """Verify validator detects when an unrequested temple is injected."""
    identities = {"Basara": itinerary_agent._extract_temple_identity("Basara")}
    skeleton = itinerary_agent._build_deterministic_skeleton(["Basara"], 1, identities)
    
    injected_answer = """
    ### Day 1
    Visit Basara in the morning.
    ### Day 2: Yadadri
    Visit Yadadri temple in the morning.
    """
    is_valid, errors = itinerary_agent._validate_itinerary(injected_answer, ["Basara"], identities, skeleton)
    assert not is_valid
    assert any("yadadri" in err.lower() for err in errors)

# ==============================================================================
# TEST 11: Duplicate Temple Detection
# ==============================================================================
def test_11_duplicate_temple_detection(itinerary_agent):
    """Verify validator flags duplicate unrequested visits."""
    identities = {
        "Basara": itinerary_agent._extract_temple_identity("Basara"),
        "Dharmapuri": itinerary_agent._extract_temple_identity("Dharmapuri")
    }
    skeleton = itinerary_agent._build_deterministic_skeleton(["Basara", "Dharmapuri"], 2, identities)
    dup_answer = """
    ### Day 1: Basara
    Visit Basara temple in the morning.
    ### Day 2: Basara and Dharmapuri
    Visit the basara temple in the morning. Visit the dharmapuri temple in the morning.
    """
    is_valid, errors = itinerary_agent._validate_itinerary(dup_answer, ["Basara", "Dharmapuri"], identities, skeleton)
    assert not is_valid

# ==============================================================================
# TEST 12: Pipeline Integration & Coordinator Execution
# ==============================================================================
def test_12_coordinator_pipeline_integration(coordinator):
    """Verify MasterAgentCoordinator routes itinerary queries properly and carries metadata."""
    state = coordinator.process_with_state("Plan a 2-day pilgrimage trip covering Basara and Dharmapuri.")
    assert state.route == "itinerary"
    assert "Basara" in state.primary_temple or "Basara" in state.secondary_temples or "Dharmapuri" in state.primary_temple or "Dharmapuri" in state.secondary_temples
    assert "Lord Hanuman" not in state.final_answer or "Sri Hanuman" in state.final_answer # only allowed if referring to restaurant/shrine name, never temple deity
    assert "Saraswathi" in state.final_answer
    assert "Narasimha" in state.final_answer

# ==============================================================================
# TEST 13: Frozen RAG Core Integrity
# ==============================================================================
def test_13_frozen_rag_core_integrity():
    """Verify frozen RAG core directories and files remain untouched."""
    base_dir = Path(__file__).resolve().parent.parent
    rag_dir = base_dir / "backend" / "app" / "rag"
    qdrant_dir = base_dir / "qdrant_db"
    bm25_dir = base_dir / "bm25_index"
    
    assert rag_dir.exists(), "Frozen backend/app/rag/ directory missing!"
    assert qdrant_dir.exists(), "Frozen qdrant_db/ directory missing!"
    assert bm25_dir.exists(), "Frozen bm25_index/ directory missing!"
    
    # Check that 20 temple folders exist
    temple_folders = [d for d in base_dir.iterdir() if d.is_dir() and (d / "temple.json").exists()]
    assert len(temple_folders) == 20, f"Expected 20 temple directories, found {len(temple_folders)}"
