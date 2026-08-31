import sys
from pathlib import Path
import pytest

root_dir = Path(__file__).resolve().parent.parent
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.response_aggregator import ResponseAggregator

def test_aggregator_schema_correctness():
    """Verify output payload matches expected ChatResponse schema."""
    res = ResponseAggregator.aggregate(
        question="What are the timings?",
        answer="4:00 AM to 8:30 PM",
        sources=["basara/timings.json"],
        confidence_score=10.0,
        retrieved_chunks=1,
        agent_name="TempleInformationAgent",
        metadata={"route": "temple_info"}
    )

    assert res["question"] == "What are the timings?"
    assert res["answer"] == "4:00 AM to 8:30 PM"
    assert res["retrieved_chunks"] == 1
    assert res["sources"] == ["basara/timings.json"]
    assert res["confidence_score"] == 10.0
    assert res["agent_metadata"]["agent_name"] == "TempleInformationAgent"
    assert res["agent_metadata"]["route"] == "temple_info"

def test_aggregator_source_deduplication():
    """Verify sources are strictly deduplicated."""
    sources = ["basara/timings.json", "basara/timings.json", "basara/sevas.json", "basara/timings.json"]
    res = ResponseAggregator.aggregate(
        question="Test",
        answer="Test answer",
        sources=sources
    )
    assert res["sources"] == ["basara/sevas.json", "basara/timings.json"]

def test_aggregator_deterministic_ordering():
    """Verify sources are sorted alphabetically deterministically."""
    sources = ["yadadri/rules.json", "basara/timings.json", "dharmapuri/sevas.json"]
    res = ResponseAggregator.aggregate(
        question="Test",
        answer="Test answer",
        sources=sources
    )
    assert res["sources"] == ["basara/timings.json", "dharmapuri/sevas.json", "yadadri/rules.json"]

def test_aggregator_none_and_empty_sources():
    """Verify None or empty sources produce empty list."""
    res1 = ResponseAggregator.aggregate(question="Q", answer="A", sources=None)
    assert res1["sources"] == []

    res2 = ResponseAggregator.aggregate(question="Q", answer="A", sources=[])
    assert res2["sources"] == []

def test_aggregator_preserves_factual_answer_text():
    """Verify answer text is not altered or modified."""
    original_answer = "Exact multi-line\nanswer with *markdown* formatting."
    res = ResponseAggregator.aggregate(
        question="Q",
        answer=original_answer,
        sources=[]
    )
    assert res["answer"] == original_answer
