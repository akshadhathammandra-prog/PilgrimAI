# PilgrimAI — Phase 11: Multi-Agent Infrastructure & Production Integration Plan

**Document Version**: 1.0.0  
**Project**: PilgrimAI  
**Workspace**: `D:\PiligrimAI -c`  
**Date**: August 2026  
**Status**: Ready for Review / Execution  

---

## 1. Executive Summary & Architectural Target

Phase 11 integrates the certified local multi-agent system (`TempleInformationAgent`, `ComparisonAgent`, `CrossTempleAggregationAgent`, `ItineraryPlanningAgent`) with production infrastructure, conversation memory, shared state, lightweight observability, and a clean external API boundary for future extensions.

### Target System Architecture:
```
                              [ Web UI / API Client ]
                                         │
                                         ▼ (POST /chat)
                              [ FastAPI: app/api/chat.py ]
                                         │
                                         ▼
                            [ MasterAgentCoordinator ]
                                         │
                 ┌───────────────────────┴───────────────────────┐
                 │                                               │
                 ▼                                               ▼
     [ ConversationMemoryManager ]                      [ AgentRouter ]
     (Session Context & Anaphora)                       (Deterministic Priority)
                 │                                               │
                 └───────────────────────┬───────────────────────┘
                                         │ (Initializes AgentState)
                                         ▼
                                  [ AgentState ]
                                         │
                 ┌───────────────────────┼───────────────────────┐
                 ▼                       ▼                       ▼
         [ Local Domain Agents ]  [ Sequential Pipeline ] [ External API Adapter ]
         - TempleInfoAgent        (Compare -> Itinerary)  (Pluggable Facade)
         - ComparisonAgent                                (Mock / Future)
         - AggregationAgent                                      │
         - ItineraryAgent                                        ▼
                 │                                      [ Teammate API Agents ]
                 ▼                                      - Live Maps / Weather
          ┌──────────────┐                                       │
          │   RAGTool    │                                       │
          └──────┬───────┘                                       │
                 │ (Read-Only)                                   │
                 ▼                                               │
       [ Certified RAG Core ]                                    │
       - KnowledgeRegistry                                       │
       - Qdrant + BM25 + Cross-Encoder                           │
       - Ollama (qwen2.5:1.5b)                                   │
                 │                                               │
                 └───────────────────────┬───────────────────────┘
                                         │
                                         ▼
                            [ MultiAgentResponseAggregator ]
                            (Standardizes ChatResponse & Metadata)
                                         │
                                         ▼
                                [ ChatResponse JSON ]
```

---

## 2. Shared Agent State Specification (`AgentState`)

To eliminate duplicate retrieval, avoid cross-temple contamination, preserve source attribution, and maintain lightweight execution, the typed `AgentState` is defined:

```python
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import time
import uuid

@dataclass
class AgentExecutionStep:
    agent_name: str
    action: str
    start_time: float
    latency_ms: float = 0.0
    status: str = "success"  # "success" | "fallback" | "error"
    error_message: Optional[str] = None
    retrieved_chunks: int = 0
    sources: List[str] = field(default_factory=list)

@dataclass
class AgentState:
    # 1. Request Identity & Session
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    session_id: Optional[str] = None
    timestamp: float = field(default_factory=time.time)
    
    # 2. Query Context
    raw_query: str = ""
    resolved_query: str = ""  # Query after conversation anaphora resolution
    intent: str = "unknown"
    
    # 3. Entity Scope
    primary_temple: Optional[str] = None
    secondary_temples: List[str] = field(default_factory=list)
    categories: List[str] = field(default_factory=list)
    
    # 4. Routing & Pipeline
    route: str = "unsupported"
    route_confidence: float = 0.0
    active_agent: Optional[str] = None
    execution_plan: List[str] = field(default_factory=list)  # E.g. ["comparison", "itinerary"]
    
    # 5. Shared Context & Tool Results (Prevents Duplicate Retrieval)
    retrieved_context: Dict[str, Any] = field(default_factory=dict)
    agent_intermediate_results: Dict[str, Any] = field(default_factory=dict)
    
    # 6. Aggregated Output State
    final_answer: str = ""
    sources: List[str] = field(default_factory=list)
    confidence_score: float = 10.0
    retrieved_chunks: int = 0
    
    # 7. Observability & Tracing
    execution_trace: List[AgentExecutionStep] = field(default_factory=list)
    total_latency_ms: float = 0.0
```

---

## 3. Agent Handoff & Sequential Pipeline Contract

When a user query spans multiple intents (e.g., *"Compare Basara and Dharmapuri, and plan a 2-day visit"*):

1. **Pipeline Generation**:
   `AgentRouter` sets `execution_plan = ["comparison", "itinerary"]`.
2. **Step 1 (Comparison)**:
   `ComparisonAgent` executes, stores comparative context in `state.agent_intermediate_results["comparison"]`, and registers sources in `state.sources`.
3. **Step 2 (Itinerary Planning)**:
   `ItineraryPlanningAgent` consumes `state.agent_intermediate_results["comparison"]` and `state.primary_temple / secondary_temples`, avoiding re-fetching identical temple categories.
4. **Step 3 (Synthesis & Aggregation)**:
   `ResponseAggregator` merges intermediate text blocks into a cohesive response and deduplicates combined sources.

---

## 4. Local vs External API Boundary & Firewall Architecture

### Strict Isolation Rules:
1. **Zero Contamination of Core Data**:
   External API agents will NEVER read or write to:
   - `417 source temple JSON files`
   - `qdrant_db/`
   - `bm25_index/`
   - `KnowledgeRegistry` / `CategoryRegistry`
   - `AnswerScopeController` / `AnswerGroundingValidator`
2. **External API Tool Interface**:
   External agents communicate strictly via an abstract `ExternalAPITool` interface returning structured dataclasses (`NavigationResult`, `WeatherResult`, `PlacesResult`).
3. **Graceful Degradation / Local Fallback**:
   If an external API key is missing, network fails, or rate limits occur, the system automatically falls back to local knowledge base facts with an explicit disclaimer.

```python
class BaseExternalAPITool(ABC):
    @property
    @abstractmethod
    def tool_name(self) -> str:
        pass

    @abstractmethod
    def is_configured(self) -> bool:
        """Returns True if required API keys / services are present."""
        pass

    @abstractmethod
    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Executes API call or returns safe local fallback."""
        pass
```

---

## 5. Conversation Memory Manager Design

### Anaphora Resolution & Multi-Turn Context:
```python
@dataclass
class ConversationTurn:
    question: str
    answer: str
    primary_temple: Optional[str]
    categories: List[str]
    timestamp: float

class ConversationMemoryManager:
    """
    In-memory LRU session store tracking conversation history for anaphora resolution.
    """
    def __init__(self, ttl_seconds: int = 1800, max_sessions: int = 1000):
        self.sessions: Dict[str, List[ConversationTurn]] = {}
        self.ttl = ttl_seconds
        self.max_sessions = max_sessions

    def resolve_anaphora(self, query: str, session_id: Optional[str]) -> Tuple[str, Optional[str]]:
        """
        If query lacks a temple mention and uses pronouns ('its', 'there', 'it', 'the temple'),
        injects the active temple from session context.
        Returns: (resolved_query, active_temple)
        """
        pass
```

---

## 6. API Integration Contract (`POST /chat`)

### Integration in `backend/app/api/chat.py`:
Replace direct `PilgrimRAGService.answer()` with `MasterAgentCoordinator.process()`:

```python
@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    coordinator = get_master_agent_coordinator()
    state = coordinator.process_with_state(
        question=request.question,
        session_id=getattr(request, "session_id", None)
    )
    return ChatResponse(
        question=state.raw_query,
        answer=state.final_answer,
        retrieved_chunks=state.retrieved_chunks,
        sources=state.sources,
        confidence_score=state.confidence_score,
        session_id=state.session_id,
        agent_metadata={
            "agent_name": state.active_agent,
            "route": state.route,
            "latency_ms": state.total_latency_ms
        }
    )
```

---

## 7. Implementation Roadmap (Phases 11A – 11H)

### Phase 11A: Shared Agent State & Execution Tracing
- **Objective**: Implement typed `AgentState` and `AgentExecutionStep` models in `backend/app/agents/state.py`.
- **Files Likely to Change**: `backend/app/agents/state.py` [NEW], `backend/app/agents/base_agent.py` [UPDATE], `backend/app/agents/response_aggregator.py` [UPDATE].
- **Frozen Files (DO NOT TOUCH)**: All 417 source JSONs, `qdrant_db/`, `bm25_index/`, `rag/*`.
- **Owner**: **ME**

### Phase 11B: Multi-Intent Sequential Agent Handoffs
- **Objective**: Enable `MasterAgentCoordinator` to coordinate sequential multi-agent execution (e.g. comparison + itinerary).
- **Files Likely to Change**: `backend/app/agents/agent_coordinator.py`, `backend/app/agents/router.py`.
- **Owner**: **ME**

### Phase 11C: Conversation Memory & Multi-Turn Context
- **Objective**: Implement `ConversationMemoryManager` with session LRU cache and pronoun/anaphora resolution.
- **Files Likely to Change**: `backend/app/agents/memory.py` [NEW], `backend/app/agents/agent_coordinator.py`.
- **Owner**: **ME**

### Phase 11D: Production Integration with FastAPI `/chat`
- **Objective**: Connect `backend/app/api/chat.py` and `backend/app/main.py` directly to `MasterAgentCoordinator`.
- **Files Likely to Change**: `backend/app/api/chat.py`, `backend/app/main.py`.
- **Owner**: **ME**

### Phase 11E: External API Firewall & Adapter Boundary
- **Objective**: Build abstract `BaseExternalAPITool` and `ExternalAPIAdapter` with mock fallback implementations.
- **Files Likely to Change**: `backend/app/agents/external_tools.py` [NEW].
- **Owner**: **ME** (Facade & Safety Layer)

### Phase 11F: Teammate External API Agents (Future / Teammate)
- **Objective**: Implement Google Maps, OpenWeather, Places, and Voice agents using API keys.
- **Owner**: **TEAMMATE** (Out of local scope)

### Phase 11G: Comprehensive Test Suite & Observability
- **Objective**: Unit & integration tests for shared state, memory, handoffs, and `/chat` endpoint integration.
- **Files Likely to Change**: `tests/test_agent_state.py` [NEW], `tests/test_conversation_memory.py` [NEW], `tests/test_multi_agent_pipeline.py` [NEW].
- **Owner**: **ME**

### Phase 11H: End-to-End Production Certification
- **Objective**: Full-stack verification of all 20 temples, 55+ multi-agent tests, and 148 RAG regression tests.
- **Owner**: **ME**
