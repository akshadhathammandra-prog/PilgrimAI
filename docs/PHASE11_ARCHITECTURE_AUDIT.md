# PilgrimAI — Phase 11: Multi-Agent Architecture Audit

**Document Version**: 1.0.0  
**Project**: PilgrimAI  
**Workspace**: `D:\PiligrimAI -c`  
**Date**: August 2026  
**Auditor**: Antigravity Local Multi-Agent Lead  

---

## 1. System Overview & Audit Objective

The objective of this audit is to inspect the actual codebase of PilgrimAI to establish a complete, accurate inventory and architectural baseline following the certification of:
1. **Phases 1–9**: The 100% Local Offline RAG Engine across 20 Telangana Temples (417 JSON files, 21 canonical categories, dual-index Qdrant + BM25, Cross-Encoder reranker, 5-route orchestrator, scope controller, grounding validator, and Ollama `qwen2.5:1.5b`).
2. **Phase 10 Prompt 1**: The Multi-Agent Foundation (`BaseAgent`, `RAGTool`, `AgentRouter`, `ResponseAggregator`, `MasterAgentCoordinator`).
3. **Phase 10 Prompt 2**: The Four Local Knowledge Agents (`TempleInformationAgent`, `ComparisonAgent`, `CrossTempleAggregationAgent`, `ItineraryPlanningAgent`).

This audit analyzes what is currently implemented, what remains to be implemented, the exact boundaries between local offline components and future external API components, shared state, conversation memory, and production integration readiness.

---

## 2. Complete Repository Inventory

| Component / Path | Responsibility | Key Dependencies | Status / Lifecycle | Frozen? | Phase 11 Editable? |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **`backend/app/main.py`** | FastAPI server initialization, CORS, startup pre-warming, static UI mounting | `fastapi`, `app.api.chat` | Production Runtime | No | **Yes** (hook coordinator) |
| **`backend/app/api/chat.py`** | `POST /chat` HTTP endpoint, `ChatRequest`, `ChatResponse` models | `fastapi`, `pydantic`, `app.rag.chat` | Production Runtime | No | **Yes** (connect coordinator) |
| **`backend/app/rag/chat.py`** | `PilgrimRAGService` 5-route universal retrieval orchestrator | `qdrant-client`, `rank-bm25`, `sentence-transformers`, `torch` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/query_planner.py`** | Deterministic intent, temple alias, and route planner | `re`, `app.rag.category_registry` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/knowledge_registry.py`** | In-memory 20-temple canonical metadata and raw file provider | `json`, `pathlib` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/category_registry.py`** | 21 canonical categories, synonyms, and subfield definitions | `re`, `json` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/answer_scope_controller.py`** | Strict scope derivation, chunk filtering, and scoped prompts | `re`, `langchain_core` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/answer_grounding_validator.py`** | Grounding verification, cross-temple sanitization | `re`, `langchain_core` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/llm.py`** | Local Ollama REST client (`qwen2.5:1.5b`) | `requests`, `app.rag.config` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/config.py`** | System settings and directory paths | `pydantic_settings` / `python-dotenv` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/vectordb.py`** | Local on-disk Qdrant embedded client wrapper | `qdrant_client` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/bm25.py`** | Local BM25 sparse index persistence manager | `rank_bm25`, `pickle` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/reranker.py`** | Cross-Encoder reranker (`ms-marco-MiniLM-L-6-v2`) | `sentence_transformers` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/context_builder.py`** | Formats targeted, multi-cat, overview, and agg context | `langchain_core` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/rag/completeness_validator.py`** | 3-tier availability evaluator (`CONFIRMED_AVAILABLE`, etc.) | `json` | Production Runtime | **FROZEN** | **NO** (Strictly Read-Only) |
| **`backend/app/agents/base_agent.py`** | `BaseAgent` abstract class and `AgentRouteDecision` dataclass | `abc`, `dataclasses` | Production Runtime | No | **Yes** (Extend with AgentState) |
| **`backend/app/agents/rag_tool.py`** | Safe, read-only typed facade over `PilgrimRAGService` | `app.rag.chat` | Production Runtime | No | **Yes** (Add scoped queries if needed) |
| **`backend/app/agents/router.py`** | Deterministic multi-agent query router with 5-priority tiering | `app.rag.query_planner` | Production Runtime | No | **Yes** (Refine multi-intent routing) |
| **`backend/app/agents/response_aggregator.py`** | Standardizes agent output envelopes and deduplicates sources | `typing` | Production Runtime | No | **Yes** (Include trace & latency metadata) |
| **`backend/app/agents/agent_coordinator.py`** | `MasterAgentCoordinator` orchestrator and fail-safe fallback | `app.agents.*` | Production Runtime | No | **Yes** (Integrate shared state & memory) |
| **`backend/app/agents/temple_information_agent.py`** | Single-temple factual agent with strict numerical precision | `app.agents.rag_tool` | Production Runtime | No | **Yes** (State-aware execution) |
| **`backend/app/agents/comparison_agent.py`** | Multi-temple comparative agent with per-temple isolation | `app.agents.rag_tool`, `app.rag.llm` | Production Runtime | No | **Yes** (State-aware execution) |
| **`backend/app/agents/cross_temple_aggregation_agent.py`** | 20-temple exhaustive scanner with 3-tier classification | `app.agents.rag_tool`, `app.rag.knowledge_registry` | Production Runtime | No | **Yes** (State-aware execution) |
| **`backend/app/agents/itinerary_agent.py`** | Pilgrimage scheduling agent with mandatory live-data disclaimer | `app.agents.rag_tool`, `app.rag.llm` | Production Runtime | No | **Yes** (State-aware execution) |
| **`backend/app/agents/prompts/*.py`** | Grounded system and user prompt templates | `app.agents` | Production Runtime | No | **Yes** (Refine templates) |
| **`backend/app/static/*`** | Frontend web UI (`index.html`, `style.css`, `app.js`) | Vanilla HTML/CSS/JS + Lucide | UI Static Files | No | **Yes** (Optional UI enhancements) |
| **`tests/test_agent_*.py`** | Unit & integration tests for multi-agent layer (55 tests) | `pytest`, `pytest-asyncio` | Test Suite | No | **Yes** (Expand test suite) |
| **`tests/test_*.py` (RAG)** | 148 certified regression tests for RAG pipeline | `pytest` | Test Suite | **FROZEN** | **NO** (Baseline verification only) |
| **`evaluation/*`** | RAG benchmark suite, grounding & contamination evaluators | `requests`, `numpy` | Evaluation Suite | **FROZEN** | **NO** (Reference only) |
| **`417 Temple JSON Files`** | Source truth dataset across 20 temple directories | On-disk JSON | Production Dataset | **FROZEN** | **NO** (Strictly Read-Only) |
| **`qdrant_db/`** | On-disk vector database collection (1,578 parent chunks) | SQLite/Qdrant storage | Production DB | **FROZEN** | **NO** (Strictly Read-Only) |
| **`bm25_index/`** | On-disk inverted sparse index (4,458 passage chunks) | Pickle storage | Production DB | **FROZEN** | **NO** (Strictly Read-Only) |

---

## 3. Certified RAG Core Audit & Safe Isolation Boundary

The RAG Core has been audited and confirmed intact:
- **Zero Hallucination / Zero Contamination**: `AnswerScopeController` and `AnswerGroundingValidator` filter chunks and sanitize output before delivery.
- **5-Route Determinism**: `QueryPlanner` deterministically routes queries without LLM hallucination.
- **Parent Retrieval**: `KnowledgeRegistry` and parent chunk storage preserve complete tables, pooja lists, and timing schedules without chunk fragmentation.

### Safe Isolation Boundary:
```
┌────────────────────────────────────────────────────────┐
│                   Agent Layer                          │
│  (TempleInfo, Comparison, Aggregation, Itinerary)      │
└───────────────────────────┬────────────────────────────┘
                            │ (Calls only typed methods)
                            ▼
┌────────────────────────────────────────────────────────┐
│                     RAGTool                            │
│  - query(question)                                     │
│  - retrieve_category(temple, category)                 │
│  - retrieve_documents(query, temple, category, top_k)  │
│  - get_all_temples()                                   │
│  - get_source_files(temple, category)                  │
│  - has_category(temple, category)                      │
│  - get_temple_raw_data(temple, category)               │
└───────────────────────────┬────────────────────────────┘
                            │ (Read-Only Access)
                            ▼
┌────────────────────────────────────────────────────────┐
│           Certified RAG Core (FROZEN)                  │
│  PilgrimRAGService, KnowledgeRegistry, QueryPlanner,   │
│  CategoryRegistry, AnswerScopeController, Validator,   │
│  Qdrant, BM25, Cross-Encoder, LocalLLMService          │
└────────────────────────────────────────────────────────┘
```
**Audit Finding**: The `RAGTool` provides complete, non-invasive encapsulation. Domain agents do not access raw file pointers or mutate database objects directly.

---

## 4. Phase 10 Multi-Agent Foundation Audit

### 4.1 Implemented Components
1. **`BaseAgent` (`backend/app/agents/base_agent.py`)**:
   - Defines abstract property `name -> str`.
   - Defines abstract method `execute(question: str, route_decision: Optional[AgentRouteDecision]) -> Dict[str, Any]`.
   - Standard output dictionary schema:
     ```python
     {
         "answer": str,
         "sources": List[str],
         "confidence_score": float,
         "retrieved_chunks": int,
         "metadata": Optional[Dict[str, Any]]
     }
     ```
2. **`AgentRouter` (`backend/app/agents/router.py`)**:
   - Deterministic regex & keyword priority router:
     1. `itinerary` (triggers: "itinerary", "trip", "plan", "tour", "day 1")
     2. `comparison` (triggers: 2+ temples detected OR "compare", "versus", "vs")
     3. `cross_temple_aggregation` (triggers: property scan without single temple)
     4. `temple_info` (triggers: 1 temple detected or general temple category)
     5. `unsupported` (triggers: out-of-domain or empty query)
3. **`ResponseAggregator` (`backend/app/agents/response_aggregator.py`)**:
   - Deduplicates and alphabetically sorts sources.
   - Preserves exact factual answer text with zero modification.
   - Packages `agent_metadata` dictionary with agent name and custom routing attributes.
4. **`MasterAgentCoordinator` (`backend/app/agents/agent_coordinator.py`)**:
   - Manages agent lifecycle and dispatching.
   - Wraps routing and agent execution in `try...except` block, triggering fail-safe fallback to `PilgrimRAGService.answer(query)` on any exception.
   - Implements singleton accessor `get_master_agent_coordinator()`.

### 4.2 Architectural Gaps & Limitations
- **Stateless Execution**: Coordinator and agents currently execute purely per-request with no shared state object or history tracking.
- **FastAPI / Chat Endpoint Disconnect**: `backend/app/api/chat.py` currently invokes `get_rag_service().answer(cleaned_question)` directly instead of `get_master_agent_coordinator().process(cleaned_question)`.
- **Single-Agent Dispatch**: Coordinator only executes 1 agent per request. Multi-intent queries (e.g. "Compare Basara and Dharmapuri, and then plan an itinerary") are currently routed solely to the highest-priority agent.

---

## 5. Audit of the Four Local Knowledge Agents

| Agent | Module | Input | Output | LLM Invocation | Grounding / Source Behavior | Failure Fallback |
| :--- | :--- | :--- | :--- | :---: | :--- | :--- |
| **`TempleInformationAgent`** | `temple_information_agent.py` | Query + `AgentRouteDecision` | Standard Agent Dict | Indirect (via `RAGTool.query()`) | Direct chunk paths from RAG retrieval; exact number preservation | Fallback refusal message |
| **`ComparisonAgent`** | `comparison_agent.py` | Query + `AgentRouteDecision` | Standard Agent Dict | **Direct** (via `COMPARISON_SYSTEM_PROMPT`) | Independent per-temple retrieval; explicit missing-value disclosure | Formatted fallback summary on LLM error |
| **`CrossTempleAggregationAgent`** | `cross_temple_aggregation_agent.py` | Query + `AgentRouteDecision` | Standard Agent Dict | **None** (Deterministic Rule-Based) | Scans all 20 temples via `KnowledgeRegistry`; verifies exact JSON fields | Fallback to standard RAG query |
| **`ItineraryPlanningAgent`** | `itinerary_agent.py` | Query + `AgentRouteDecision` | Standard Agent Dict | **Direct** (via `ITINERARY_SYSTEM_PROMPT`) | Multi-category retrieval across 7 categories; mandatory live-data disclaimer | Structured rule-based day template on LLM error |

### Identified Duplication & Refactoring Opportunities:
- Temple alias resolution (`_to_canonical_temple`, `_extract_temples_from_query`) is partially re-declared across `ComparisonAgent` and `ItineraryPlanningAgent`. This logic should be unified in `AgentRouter` or a shared utility without modifying frozen RAG modules.
- LLM connection error formatting is duplicated in `ComparisonAgent` and `ItineraryPlanningAgent`.

---

## 6. Complete Inventory of Remaining Planned Agents

Based on project architecture documents (`docs/LOCAL_AGENT_ARCHITECTURE.md`, `docs/FINAL_ARCHITECTURE.md`, `PHASE10_ARCHITECTURE_PLAN.md`):

| Agent | Purpose | Local / API / Hybrid | Key Dependencies | Planned Owner |
| :--- | :--- | :---: | :--- | :---: |
| **`MultiAgentCoordinator`** (Enhancements) | Shared state, memory, multi-intent orchestration, execution tracing | **LOCAL** | Internal Python state, `AgentRouter`, `ResponseAggregator` | **ME** |
| **`SessionMemoryAgent` / Manager** | Conversation context, multi-turn entity resolution ("its timings") | **LOCAL** | In-memory / LRU session cache | **ME** |
| **`ExternalAPIAdapterAgent`** (Facade / Firewall) | Standardized pluggable gateway for external APIs with local fallback | **HYBRID** | Abstract API interface, mock provider | **ME** |
| **`LiveNavigationAgent`** | Real-time GPS routing, travel duration, traffic conditions | **EXTERNAL API** | Google Maps Directions API / Distance Matrix API | **TEAMMATE** |
| **`LivePlacesBookingAgent`** | Live hotel availability, restaurant ratings, operational status | **EXTERNAL API** | Google Places API / Booking Engine API | **TEAMMATE** |
| **`LiveWeatherAgent`** | Current weather conditions and seasonal rainfall forecasts | **EXTERNAL API** | OpenWeatherMap / IMD Weather API | **TEAMMATE** |
| **`VoiceMultilingualAgent`** | Speech-to-Text (STT) and Text-to-Speech (TTS) for regional languages | **EXTERNAL API** | Bhashini / Whisper / Cloud Speech API | **TEAMMATE** |

---

## 7. Shared Infrastructure Audit (Items A–M)

| Infrastructure Item | Current State | Location | Sufficiency | Required Enhancement for Phase 11 | Phase |
| :--- | :---: | :--- | :---: | :--- | :---: |
| **A. Agent State** | Partial | `AgentRouteDecision` | Insufficient (stateless) | Implement typed `AgentState` model | Phase 11A |
| **B. Conversation Context** | None | None | Missing | In-memory multi-turn session cache & entity resolution | Phase 11C |
| **C. Agent Handoffs** | Partial | Coordinator direct dispatch | Basic (single-hop) | Multi-agent sequential pipeline support in Coordinator | Phase 11B |
| **D. Tool Execution** | Exists | `RAGTool` | Sufficient for local RAG | Add external tool contract interface | Phase 11E |
| **E. Agent Results** | Exists | `ResponseAggregator` | Sufficient | Add tracing & latency breakdown metadata | Phase 11A |
| **F. Error Handling** | Exists | Coordinator `try...catch` | Good | Standardize structured error propagation across all agents | Phase 11A |
| **G. Response Synthesis** | Exists | Prompts & Aggregator | Good | Support multi-agent synthesized responses | Phase 11B |
| **H. Observability** | Partial | `logging` | Basic | Lightweight structured trace (`ExecutionTrace`) in metadata | Phase 11D |
| **I. Session Memory** | None | None | Missing | Session store with TTL / LRU eviction | Phase 11C |
| **J. User Context** | None | None | Missing | Optional user preference container (e.g. language, budget) | Phase 11A |
| **K. Correlation IDs** | None | None | Missing | UUID `request_id` passed through state and response | Phase 11A |
| **L. Latency Tracking** | None | None | Missing | Execution time breakdown (routing_ms, agent_ms, rag_ms) | Phase 11D |
| **M. Confidence Score** | Exists | RAG guardrail float | Good | Propagate confidence from tools to final response | Phase 11A |

---

## 8. Conversation Memory & Multi-Turn Analysis

### Current Status:
- Currently, `/chat` is completely stateless. Every HTTP request is treated as an isolated query.
- **Test Case Evaluation**:
  - Turn 1: `"Tell me about Dharmapuri."` $\rightarrow$ Routes to `temple_info`, returns Dharmapuri overview.
  - Turn 2: `"What are its timings?"` $\rightarrow$ `detect_all_temples("What are its timings?")` returns `[]`. `QueryPlanner` fails to detect a temple and matches category `"timings"`. It either executes broad search across all temples or fails grounding.
- **Requirement for Phase 11**:
  - Implement a lightweight, local `ConversationMemoryManager` that maintains the active `primary_temple` and recent categories per `session_id`.
  - When an incoming query contains anaphora / pronouns (e.g. "its", "there", "the temple", "it") and no explicit temple name, resolve the temple from the session context.

---

## 9. Routing Audit & Ambiguity Handling

| Query Example | Current Routing | Recommended Phase 11 Handling |
| :--- | :--- | :--- |
| `"Plan a trip to Dharmapuri and compare it with Yadadri."` | `itinerary` (due to "plan a trip") | Sequence: `ComparisonAgent` $\rightarrow$ `ItineraryPlanningAgent` OR unified synthesized itinerary with comparison table |
| `"What is the best route to visit Yadadri and Bhadrachalam?"` | `itinerary` (due to "route to visit") | `ItineraryPlanningAgent` (local facts) with live-traffic disclaimer |
| `"Which temple is better for families?"` | `temple_info` (with no temple $\rightarrow$ low confidence) | `cross_temple_aggregation` scanning `facilities` or `unsupported` refusal with guidance |
| `"Tell me about Dharmapuri and then plan my visit."` | `itinerary` (priority 1) | Sequential multi-agent handoff: `TempleInformationAgent` + `ItineraryPlanningAgent` |

---

## 10. API Contract & Production Integration Audit

### Current `ChatResponse` Model:
```python
class ChatResponse(BaseModel):
    question: str
    answer: str
    retrieved_chunks: int
    sources: List[str]
    confidence_score: float
```

### Proposed Backward-Compatible Extension:
```python
class ChatResponse(BaseModel):
    question: str
    answer: str
    retrieved_chunks: int
    sources: List[str]
    confidence_score: float
    session_id: Optional[str] = None
    agent_metadata: Optional[Dict[str, Any]] = None
    execution_trace: Optional[Dict[str, Any]] = None
```
**Backward Compatibility Guarantee**: All existing frontend clients expecting only `question`, `answer`, `sources`, and `confidence_score` will continue functioning without any changes.

---

## 11. Security, Performance & Frozen RAG Verification

1. **Security & Secrets**:
   - 0 API keys in codebase.
   - `.env` and `.env.example` only specify local file paths and local Ollama port `11434`.
   - Zero unsafe tool execution (`eval`, `exec`, shell spawning prohibited in agents).
2. **Performance**:
   - Router latency: $< 1$ ms (deterministic regex).
   - Local RAG retrieval: $\sim 50-150$ ms.
   - LLM generation (Ollama `qwen2.5:1.5b`): $\sim 1.2 - 3.5$ seconds depending on context length.
   - Sequential multi-agent execution should be strictly capped at max 2 sub-agent steps to prevent user timeouts.
3. **Frozen Component Integrity**:
   - All 417 source temple JSONs, `qdrant_db/`, `bm25_index/`, and core RAG modules remain 100% untouched and certified.
