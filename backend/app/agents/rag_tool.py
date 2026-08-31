import logging
from typing import Dict, Any, List, Optional, TYPE_CHECKING
from langchain_core.documents import Document

from app.rag.config import settings

if TYPE_CHECKING:
    from app.rag.chat import PilgrimRAGService

logger = logging.getLogger(__name__)

_shared_rag_instance: Optional[Any] = None

class RAGTool:
    """
    Standardized typed tool interface exposing the frozen PilgrimRAGService
    and underlying KnowledgeRegistry to multi-agent components.
    
    Guarantees:
    - Zero duplication of retrieval or inference logic.
    - Preserves temple isolation, category boundaries, and certified guardrails.
    - Read-only delegation to the frozen production RAG pipeline.
    """

    def __init__(self, rag_service: Optional[Any] = None):
        self._rag = rag_service

    @property
    def rag(self):
        global _shared_rag_instance
        if self._rag is not None:
            return self._rag
        if _shared_rag_instance is None:
            from app.api.chat import get_rag_service
            _shared_rag_instance = get_rag_service()
        return _shared_rag_instance

    def query(self, question: str) -> Dict[str, Any]:
        """
        Executes end-to-end RAG answer generation on a question via PilgrimRAGService.
        """
        return self.rag.answer(question)

    def query_temple(self, question: str) -> Dict[str, Any]:
        """
        Alias for query() for semantic clarity in temple-specific agents.
        """
        return self.query(question)

    def retrieve_category(self, temple: str, category: str) -> Optional[str]:
        """
        Retrieves the complete parent text for a temple and category from KnowledgeRegistry.
        Returns None if not found.
        """
        return self.rag.knowledge_registry.get_complete_parent(temple, category)

    def retrieve_documents(
        self,
        query: str,
        temple: Optional[str] = None,
        category: Optional[str] = None,
        top_k: int = settings.FINAL_RERANK_TOP_K
    ) -> List[Document]:
        """
        Retrieves top-k candidate Document objects using metadata-filtered hybrid search.
        """
        return self.rag.retrieve_with_metadata(
            query=query,
            temple=temple,
            category=category,
            top_k=top_k
        )

    def get_all_temples(self) -> List[str]:
        """
        Returns list of all 20 canonical temple names from KnowledgeRegistry.
        """
        return self.rag.knowledge_registry.get_temples()

    def get_source_files(self, temple: str, category: str) -> List[str]:
        """
        Returns list of relative source file paths for a given temple and category.
        """
        return self.rag.knowledge_registry.get_source_files(temple, category)

    def has_category(self, temple: str, category: str) -> bool:
        """
        Checks whether a temple has records for the specified canonical category.
        """
        return self.rag.knowledge_registry.has_category(temple, category)

    def get_temple_raw_data(self, temple: str, category: str) -> Optional[Any]:
        """
        Reads source JSON data directly from disk via KnowledgeRegistry.
        """
        return self.rag.knowledge_registry.get_temple_raw_data(temple, category)
