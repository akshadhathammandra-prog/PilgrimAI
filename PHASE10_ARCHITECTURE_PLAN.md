# PilgrimAI — Phase 10: Local Multi-Agent Layer Architecture Plan

## 1. Executive Summary & Verification Context

Phase 9 successfully completed and certified the **100% Local Offline RAG System** for PilgrimAI across:
- **20 Telangana Temples** (Ahobilam, Badrachalam, Balkampet, Basara, Birla Mandir, Chilkur, Dharmapuri, Edupayal, Jogulamba(New), Kaleshvaram, Karmanghat, Medaram, Ramappa, Srisaila, Thousand Pillar, Ttd, Ujjaini, Veera Satyanarayana, Vemulavada, Yadadri)
- **417 source JSON files** mapped into **21 canonical categories**
- **Dual-index hybrid retrieval**: Local on-disk Qdrant (1,578 parent chunks, `all-MiniLM-L6-v2`) + Local BM25 (4,458 passage chunks) + RRF + Cross-Encoder Reranker (`ms-marco-MiniLM-L-6-v2`)
- **Deterministic 5-Route Query Orchestrator**: Targeted, Complete Category, Cross-Temple Aggregation, Multi-Category, Broad Temple Overview
- **Strict Guardrails**: `AnswerScopeController` + `AnswerGroundingValidator` enforcing 0% cross-temple contamination, 0% benchmark hallucination, and 0% unrelated category bleed
- **Local Inference**: Ollama `qwen2.5:1.5b` (offline, 0 cloud dependency)
- **FastAPI Backend + Modern Responsive Web UI**: 148/148 unit/regression tests passing + 5/5 full-stack smoke tests passing

**Objective for Phase 10**:
Design and integrate a **Local Multi-Agent Layer** on top of the certified RAG pipeline. This layer will coordinate specialized domain agents (Temple Info, Cross-Temple Aggregation, Multi-Temple Comparison, and Itinerary/Pilgrimage Planning) through deterministic routing, structured tool calling, and response synthesis—without modifying or degrading the certified RAG retrieval core or API contracts.

---

## 2. Current Architecture Review

```
[ Web UI / Client ]
       │
       ▼ (POST /chat)
[ FastAPI Router: backend/app/api/chat.py ]
       │
       ▼ (service.answer(question))
[ PilgrimRAGService: backend/app/rag/chat.py ]
       ├── QueryPlanner (Deterministic Intent & Scope Analysis)
       ├── AnswerScopeController (Scope Derivation & Chunk Filtering)
       ├── 5 Retrieval Routes:
       │     ├─ Route 1: Cross-Temple Aggregation (CrossTempleAggregationAgent)
       │     ├─ Route 2: Single-Temple Complete Category (KnowledgeRegistry Parent)
       │     ├─ Route 3: Multi-Category Context (KnowledgeRegistry + Hybrid)
       │     ├─ Route 4: Broad Temple Overview (KnowledgeRegistry Synthesis)
       │     └─ Route 5: Targeted Query (Dense + Sparse + RRF + Cross-Encoder Top-3)
       ├── LocalLLMService (Ollama REST: qwen2.5:1.5b)
       └── AnswerGroundingValidator (Sanitization & Anti-Hallucination)
       │
       ▼ (ChatResponse JSON)
[ Web UI / Client ]
```

### Key Current Characteristics & Reusable Components:
1. **Entry Point**: `app/api/chat.py` initializes `PilgrimRAGService` and calls `service.answer(cleaned_question)`.
2. **Deterministic Routing**: `QueryPlanner` identifies temples, categories, conditions, and routes without LLM overhead.
3. **Verified Knowledge Structures**: `KnowledgeRegistry` and `CategoryRegistry` provide instant in-memory lookups for all 20 temples and 21 categories.
4. **Existing Agent Baseline**:
   - `CrossTempleAggregationAgent` (`backend/app/agents/cross_temple_aggregation_agent.py`): Performs 20-temple scans and 3-tier availability classification (`CONFIRMED_AVAILABLE`, `CONFIRMED_UNAVAILABLE`, `INFORMATION_NOT_AVAILABLE`).
   - `TempleInformationAgent` (`backend/app/agents/temple_information_agent.py`): Answers single-temple factual queries using RAG context.

---

## 3. Proposed Local Multi-Agent Architecture

```
                       [ Web UI / API Client ]
                                  │
                                  ▼ POST /chat
                      [ FastAPI: app/api/chat.py ]
                                  │
                                  ▼
           [ Master Agent Coordinator / AgentRouter ]
           (backend/app/agents/agent_coordinator.py)
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        ▼                         ▼                         ▼
 [ TempleInformationAgent ] [ CrossTempleAggregationAgent ] [ PilgrimageItineraryAgent ]
 (Single-Temple Fact/List)  (20-Temple Property Scan)     (Multi-Temple/Day Planning)
        │                         │                         │
        └─────────────────────────┼─────────────────────────┘
                                  │
                                  ▼
                    [ Multi-Temple Comparison Agent ]
                    (Compare 2+ specific temples)
                                  │
                                  ▼
                    ┌───────────────────────────┐
                    │     RAG Tool Interface    │
                    │ (app/agents/rag_tool.py)  │
                    └─────────────┬─────────────┘
                                  │
                                  ▼
                   [ PilgrimRAGService (FROZEN) ]
          (Targeted, Complete, Multi-Cat, Broad Routes)
                                  │
                                  ▼
                   [ LocalLLMService (qwen2.5:1.5b) ]
                                  │
                                  ▼
                   [ MultiAgentResponseAggregator ]
                   (backend/app/agents/aggregator.py)
                                  │
                                  ▼
                       [ ChatResponse Payload ]
```

---

## 4. Agent Responsibilities & Taxonomy

| Agent | Module | Primary Responsibility | Input Triggers / Intent | Tools / Dependencies |
| :--- | :--- | :--- | :--- | :--- |
| **Master Agent Coordinator** | `backend/app/agents/agent_coordinator.py` | Orchestrates query flow, invokes Router, delegates to specialized agents, formats final output | All incoming `/chat` queries | `AgentRouter`, all specialized agents, `ResponseAggregator` |
| **Agent Router** | `backend/app/agents/router.py` | Deterministically classifies query intent, targets, and routes to appropriate agent | Natural language question | `QueryPlanner`, `CategoryRegistry`, Regex Matchers |
| **Temple Information Agent** | `backend/app/agents/temple_information_agent.py` | Handles single-temple factual, complete-list, multi-category, and broad inquiries | Single temple identified + targeted/category inquiry | `RAGTool`, `AnswerScopeController`, `AnswerGroundingValidator` |
| **Cross-Temple Aggregation Agent** | `backend/app/agents/cross_temple_aggregation_agent.py` | Exhaustively scans all 20 temples for category presence/absence (e.g. river bank, wheelchair, accommodation) | Aggregation triggers across temples | `KnowledgeRegistry`, `CompletenessValidator`, `ContextBuilder` |
| **Temple Comparison Agent** | `backend/app/agents/comparison_agent.py` | Performs side-by-side comparison between 2 or more specified temples across categories | 2+ temples mentioned + comparison intent (e.g., "Compare Basara and Dharmapuri timings") | `RAGTool`, `KnowledgeRegistry`, Comparison Prompt/Context Builder |
| **Pilgrimage Itinerary Agent** | `backend/app/agents/itinerary_agent.py` | Synthesizes feasible travel routes, daily darshan schedules, accommodation, and travel distances across 1 or more temples | Itinerary/trip planning queries (e.g., "2-day itinerary for Warangal temples", "plan a trip to Basara and Dharmapuri") | `RAGTool`, `KnowledgeRegistry` (travel, timings, accommodation), Itinerary Formatter |
| **RAG Tool Interface** | `backend/app/agents/rag_tool.py` | Standardized agent tool providing typed retrieval access to frozen `PilgrimRAGService` | Agent tool calls | `PilgrimRAGService` |
| **Response Aggregator** | `backend/app/agents/response_aggregator.py` | Unifies multi-agent outputs, enforces consistent metadata, confidence scores, and source grounding | Agent execution results | Standard payload schemas |

---

## 5. Component Interfaces & Specifications

### 5.1 RAG Tool Interface (`app/agents/rag_tool.py`)
```python
class RAGTool:
    """
    Standardized typed tool interface exposing PilgrimRAGService to agents.
    Does not modify any underlying RAG logic.
    """
    def __init__(self, rag_service: Optional[PilgrimRAGService] = None):
        self.rag = rag_service or PilgrimRAGService()

    def query_temple(self, question: str) -> Dict[str, Any]:
        """Execute full RAG pipeline on a question."""
        return self.rag.answer(question)

    def retrieve_category(self, temple: str, category: str) -> Optional[str]:
        """Direct parent context lookup via KnowledgeRegistry."""
        return self.rag.knowledge_registry.get_complete_parent(temple, category)

    def retrieve_documents(self, query: str, temple: Optional[str] = None, category: Optional[str] = None, top_k: int = 3) -> List[Document]:
        """Targeted hybrid retrieval."""
        return self.rag.retrieve_with_metadata(query, temple=temple, category=category, top_k=top_k)
```

### 5.2 Agent Router Interface (`app/agents/router.py`)
```python
@dataclass
class AgentRouteDecision:
    agent_type: str        # "temple_info", "cross_temple_agg", "comparison", "itinerary", "unsupported"
    primary_temple: Optional[str]
    secondary_temples: List[str]
    categories: List[str]
    intent: str
    confidence: float
    raw_query: str

class AgentRouter:
    """Deterministic, zero-latency classifier routing queries to domain agents."""
    def __init__(self, planner: Optional[QueryPlanner] = None, cat_registry: Optional[CategoryRegistry] = None):
        self.planner = planner or query_planner
        self.cat_registry = cat_registry or category_registry

    def route(self, query: str) -> AgentRouteDecision:
        # 1. Check for itinerary / trip planning patterns
        # 2. Check for multi-temple comparison (2+ temples detected)
        # 3. Check for 20-temple aggregation (no single temple + aggregation trigger)
        # 4. Fallback to single-temple information agent
        pass
```

### 5.3 Response Aggregator Interface (`app/agents/response_aggregator.py`)
```python
class ResponseAggregator:
    """Standardizes outputs from all agents into the certified ChatResponse schema."""
    @staticmethod
    def aggregate(
        question: str,
        answer: str,
        sources: List[str],
        confidence_score: float = 10.0,
        retrieved_chunks: int = 1,
        agent_name: str = "MasterCoordinator",
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        return {
            "question": question,
            "answer": answer,
            "retrieved_chunks": retrieved_chunks,
            "sources": sorted(list(set(sources))),
            "confidence_score": confidence_score,
            "agent_metadata": {
                "agent_name": agent_name,
                **(metadata or {})
            }
        }
```

---

## 6. End-to-End Data Flow

```
1. User sends query: "Compare timings and sevas of Basara and Vemulavada"
2. FastAPI `/chat` endpoint forwards `question` to `MasterAgentCoordinator.process(question)`.
3. `AgentRouter.route(question)` evaluates:
   - Detected temples: `["Basara", "Vemulavada"]` (Length = 2)
   - Categories: `["timings", "sevas"]`
   - Intent: `"comparison"` -> Selects `TempleComparisonAgent`.
4. `TempleComparisonAgent` executes:
   - Invokes `RAGTool` to retrieve `timings` & `sevas` for Basara (`KnowledgeRegistry` / parent resolution).
   - Invokes `RAGTool` to retrieve `timings` & `sevas` for Vemulavada.
   - Formats structured comparison context.
   - Generates grounded side-by-side comparison using `LocalLLMService` (or deterministic table synthesis).
   - Collects verified sources: `["basara/timings.json", "basara/sevas.json", "vemulavada/timings.json", "vemulavada/sevas.json"]`.
5. `ResponseAggregator` standardizes payload:
   - `question`: "Compare timings and sevas of Basara and Vemulavada"
   - `answer`: Markdown structured comparison
   - `sources`: `["basara/sevas.json", "basara/timings.json", "vemulavada/sevas.json", "vemulavada/timings.json"]`
   - `confidence_score`: 10.0
6. FastAPI returns HTTP 200 `ChatResponse` to Web UI.

---

## 7. Error Handling & Fallback Strategy

1. **Ollama Offline / Connection Failure**:
   - Return clean fallback message: `⚠️ Ollama Connection Error: Local Ollama is not running. Please start Ollama locally (ollama run qwen2.5:1.5b).`
2. **Unsupported / Irrelevant Queries**:
   - `AgentRouter` classifies as `unsupported` or `RelevanceGuardrail` triggers `DEFAULT_REFUSAL_MESSAGE`.
3. **Missing Category Data for a Temple**:
   - Clear factual denial via `CompletenessValidator`: `"Information for {category} is not available in the {temple} knowledge base."`
4. **Agent-Level Exceptions**:
   - Try-catch block in `MasterAgentCoordinator` falls back directly to frozen `PilgrimRAGService.answer(query)` ensuring 100% resilience and zero user-facing crash.

---

## 8. Testing Strategy

1. **Unit Tests (`tests/test_multi_agent_layer.py`)**:
   - Router accuracy across single-temple, cross-temple, comparison, itinerary, and unsupported queries.
   - `RAGTool` interface contract and isolation.
   - `TempleComparisonAgent` multi-temple extraction and formatting.
   - `PilgrimageItineraryAgent` day-plan generation and source tracking.
   - `ResponseAggregator` schema compliance.
2. **Integration Tests (`tests/test_agent_coordinator.py`)**:
   - End-to-end routing from coordinator to specialized agents.
   - Cross-temple isolation during comparison queries (no bleed from unrequested 3rd temples).
   - Fallback mechanism to `PilgrimRAGService` on edge cases.
3. **Regression Safety (`tests/test_phase9_production.py`, `tests/test_universal_orchestrator.py`, `tests/test_final_production_smoke.py`)**:
   - All 148 existing regression tests and 5 full-stack smoke tests must pass with 100% pass rate.

---

## 9. File Action Matrix

### 9.1 Files Inspected (Read-Only)
- `backend/app/main.py`
- `backend/app/api/chat.py`
- `backend/app/rag/chat.py`
- `backend/app/rag/query_planner.py`
- `backend/app/rag/answer_scope_controller.py`
- `backend/app/rag/answer_grounding_validator.py`
- `backend/app/rag/knowledge_registry.py`
- `backend/app/rag/category_registry.py`
- `backend/app/rag/config.py`
- `backend/app/rag/llm.py`
- `backend/app/agents/__init__.py`
- `backend/app/agents/temple_information_agent.py`
- `backend/app/agents/cross_temple_aggregation_agent.py`
- `backend/app/agents/prompts/temple_information_prompt.py`
- `backend/app/static/app.js`
- `docs/FINAL_ARCHITECTURE.md`
- Existing test suites in `tests/` and evaluation suites in `evaluation/`

### 9.2 Proposed New / Refactored Files in Phase 10
- `backend/app/agents/agent_coordinator.py` [NEW] — Master coordinator managing agents & fallback.
- `backend/app/agents/router.py` [NEW] — Deterministic Multi-Agent Router.
- `backend/app/agents/rag_tool.py` [NEW] — Safe wrapper exposing `PilgrimRAGService` as an agent tool.
- `backend/app/agents/comparison_agent.py` [NEW] — Specialized agent for comparing 2+ temples.
- `backend/app/agents/itinerary_agent.py` [NEW] — Specialized agent for pilgrimage itinerary planning.
- `backend/app/agents/response_aggregator.py` [NEW] — Response and metadata standardization.
- `backend/app/agents/prompts/comparison_prompt.py` [NEW] — Grounded comparison prompt template.
- `backend/app/agents/prompts/itinerary_prompt.py` [NEW] — Grounded itinerary prompt template.
- `backend/app/agents/__init__.py` [UPDATE] — Expose all agent classes cleanly.
- `tests/test_agent_router.py` [NEW] — Unit tests for deterministic agent routing.
- `tests/test_comparison_agent.py` [NEW] — Unit tests for multi-temple comparison.
- `tests/test_itinerary_agent.py` [NEW] — Unit tests for pilgrimage itinerary planning.
- `tests/test_agent_coordinator_integration.py` [NEW] — Integration tests for Master Coordinator.

### 9.3 Existing Files That Must Remain Untouched
- All 417 Temple JSON source files across 20 temple directories (`basara/`, `yadadri/`, `dharmapuri/`, etc.)
- `qdrant_db/` (Vector database on-disk storage)
- `bm25_index/` (BM25 sparse index on-disk storage)
- `backend/app/rag/query_planner.py` (Certified 5-route deterministic query planner)
- `backend/app/rag/answer_scope_controller.py` (Certified AnswerScope enforcement)
- `backend/app/rag/answer_grounding_validator.py` (Certified Grounding validator)
- `backend/app/rag/category_registry.py` (Certified 21-category schema)
- `backend/app/rag/knowledge_registry.py` (Certified 20-temple registry)
- `backend/app/rag/config.py` (Certified system configuration)
- `backend/app/rag/llm.py` (Certified Ollama REST client)
- `backend/app/static/` (Certified HTML/CSS/JS frontend)

---

## 10. Integration Points

1. **FastAPI Chat Endpoint (`backend/app/api/chat.py`)**:
   - Replace direct call to `service.answer(question)` with call to `coordinator.process(question)`.
   - Maintain 100% backward compatibility with `ChatRequest` and `ChatResponse` pydantic models.
2. **Pre-warming on Startup (`backend/app/main.py`)**:
   - Pre-warm `get_agent_coordinator()` during FastAPI startup event alongside `get_rag_service()`.
3. **Web UI Compatibility**:
   - Zero UI changes needed; payload contains identical `question`, `answer`, `sources`, `confidence_score` keys.
