import logging
from typing import List, Optional
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.agents.agent_coordinator import get_master_agent_coordinator, MasterAgentCoordinator
from app.rag.chat import PilgrimRAGService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Chat"])

class ChatRequest(BaseModel):
    question: str = Field(..., description="User query about temple details", json_schema_extra={"example": "What are the timings of Basara Temple?"})
    session_id: Optional[str] = Field(None, description="Optional session ID for conversation memory", json_schema_extra={"example": "session-123"})


class AgentExecutionStepModel(BaseModel):
    agent_name: str
    action: str
    status: str
    latency_ms: float
    retrieved_chunks: int = 0
    sources: List[str] = []
    error_message: Optional[str] = None

class AgentMetadataModel(BaseModel):
    route: Optional[str] = None
    execution_plan: List[str] = []
    request_id: Optional[str] = None
    resolved_query: Optional[str] = None
    session_id: Optional[str] = None
    active_agent: Optional[str] = None
    execution_trace: List[AgentExecutionStepModel] = []
    completeness_status: Optional[str] = None
    expected_item_count: Optional[int] = None
    returned_item_count: Optional[int] = None

class ChatResponse(BaseModel):
    question: str
    answer: str
    retrieved_chunks: int
    sources: List[str]
    confidence_score: float
    agent_metadata: Optional[AgentMetadataModel] = None

_service_instance: Optional[PilgrimRAGService] = None

def get_rag_service() -> PilgrimRAGService:
    global _service_instance
    if _service_instance is None:
        try:
            _service_instance = PilgrimRAGService()
        except FileNotFoundError as e:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Local vector DB or BM25 index not found. Please run ingestion first. Error: {str(e)}"
            )
        except Exception as e:
            logger.error(f"Failed to initialize local RAG service: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Error initializing local RAG service: {str(e)}"
            )
    return _service_instance

@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    """
    Production Chat Endpoint for PilgrimAI.
    Routes queries through the MasterAgentCoordinator with full session context,
    multi-intent sequential execution, and structured execution tracing.
    """
    cleaned_question = request.question.strip() if request.question else ""
    if not cleaned_question:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question field cannot be empty."
        )

    if len(cleaned_question) > 2000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question exceeds maximum allowed length of 2000 characters."
        )

    session_id = request.session_id.strip() if request.session_id else None
    if session_id and len(session_id) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Session ID exceeds maximum allowed length of 128 characters."
        )

    try:
        coordinator = get_master_agent_coordinator()
        state = coordinator.process_with_state(cleaned_question, session_id=session_id)

        # Build sanitized execution trace
        trace_models = [
            AgentExecutionStepModel(
                agent_name=step.agent_name,
                action=step.action,
                status=step.status,
                latency_ms=round(step.latency_ms, 2),
                retrieved_chunks=step.retrieved_chunks,
                sources=step.sources,
                error_message=step.error_message
            )
            for step in state.execution_trace
        ]

        completeness_status = None
        expected_item_count = None
        returned_item_count = None
        
        # Extract completeness metadata if present in intermediate agent results
        for res in state.agent_intermediate_results.values():
            if isinstance(res, dict):
                meta = res.get("metadata", {})
                if meta.get("is_complete_list"):
                    completeness_status = meta.get("completeness_status")
                    expected_item_count = meta.get("expected_item_count")
                    returned_item_count = meta.get("returned_item_count")
                    break

        metadata = AgentMetadataModel(
            route=state.route,
            execution_plan=state.execution_plan,
            request_id=state.request_id,
            resolved_query=state.resolved_query,
            session_id=state.session_id,
            active_agent=state.active_agent,
            execution_trace=trace_models,
            completeness_status=completeness_status,
            expected_item_count=expected_item_count,
            returned_item_count=returned_item_count
        )

        return ChatResponse(
            question=state.raw_query,
            answer=state.final_answer,
            retrieved_chunks=state.retrieved_chunks,
            sources=state.sources,
            confidence_score=state.confidence_score,
            agent_metadata=metadata
        )
    except Exception as e:
        logger.error(f"Error in chat endpoint: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while processing your request."
        )
