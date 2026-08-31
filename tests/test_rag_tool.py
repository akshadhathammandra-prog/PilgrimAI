import sys
from pathlib import Path
import pytest
from unittest.mock import MagicMock, patch
from langchain_core.documents import Document

root_dir = Path(__file__).resolve().parent.parent
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.rag_tool import RAGTool
from app.rag.chat import PilgrimRAGService

@pytest.fixture
def rag_tool():
    return RAGTool()

def test_rag_tool_delegates_query(rag_tool):
    """Test RAGTool query delegates directly to PilgrimRAGService.answer."""
    mock_service = MagicMock(spec=PilgrimRAGService)
    mock_service.answer.return_value = {
        "question": "What are the timings at Basara?",
        "answer": "4:00 AM to 8:30 PM",
        "retrieved_chunks": 1,
        "sources": ["basara/timings.json"],
        "confidence_score": 10.0
    }

    tool = RAGTool(rag_service=mock_service)
    res = tool.query("What are the timings at Basara?")

    assert res["answer"] == "4:00 AM to 8:30 PM"
    mock_service.answer.assert_called_once_with("What are the timings at Basara?")

def test_rag_tool_query_temple_alias(rag_tool):
    """Test query_temple behaves identically to query."""
    mock_service = MagicMock(spec=PilgrimRAGService)
    mock_service.answer.return_value = {"answer": "Sample answer", "sources": []}

    tool = RAGTool(rag_service=mock_service)
    res = tool.query_temple("Tell me about Yadadri")

    assert res["answer"] == "Sample answer"
    mock_service.answer.assert_called_once_with("Tell me about Yadadri")

def test_rag_tool_retrieve_category(rag_tool):
    """Test direct parent document retrieval for a category via KnowledgeRegistry."""
    parent_text = rag_tool.retrieve_category("Dharmapuri", "sevas")
    assert parent_text is not None
    assert "Abhishekam" in parent_text or "seva" in parent_text.lower()

def test_rag_tool_retrieve_documents(rag_tool):
    """Test document retrieval with metadata filtering."""
    docs = rag_tool.retrieve_documents("What are the timings of Basara Temple?", temple="Basara", top_k=2)
    assert len(docs) > 0
    for doc in docs:
        assert isinstance(doc, Document)
        assert "basara" in str(doc.metadata.get("path", "")).lower() or "basara" in str(doc.metadata.get("temple", "")).lower()

def test_rag_tool_get_all_temples(rag_tool):
    """Test retrieving all 20 canonical temples."""
    temples = rag_tool.get_all_temples()
    assert len(temples) == 20
    assert "Ahobilam" in temples
    assert "Yadadri" in temples

def test_rag_tool_source_files_lookup(rag_tool):
    """Test source file lookup via KnowledgeRegistry."""
    sources = rag_tool.get_source_files("Basara", "timings")
    assert len(sources) > 0
    assert any("timings.json" in s for s in sources)

def test_rag_tool_does_not_mutate_rag_data(rag_tool):
    """Verify that RAGTool access is strictly read-only and does not mutate underlying structures."""
    initial_temples = list(rag_tool.get_all_temples())
    rag_tool.retrieve_category("Basara", "sevas")
    rag_tool.get_source_files("Dharmapuri", "festivals")
    after_temples = list(rag_tool.get_all_temples())
    assert initial_temples == after_temples
