# Local Multi-Agent Architecture for PilgrimAI

```
                           +-------------------------+
                           |   Incoming User Query   |
                           +------------+------------+
                                        |
                                        v
                           +-------------------------+
                           |       AgentRouter       |
                           | (Deterministic Priority)|
                           +------------+------------+
                                        |
      +-------------------+-------------+-------------+--------------------+
      |                   |                           |                    |
      v                   v                           v                    v
+---------------+ +---------------+             +---------------+  +---------------+
|   Itinerary   | |  Comparison   |             | Cross-Temple  |  |    Temple     |
|Planning Agent | |     Agent     |             |  Aggregation  |  |  Information  |
+-------+-------+ +-------+-------+             +-------+-------+  +-------+-------+
        |                 |                             |                  |
        +-----------------+--------------+--------------+------------------+
                                         |
                                         v
                         +-------------------------------+
                         |            RAGTool            |
                         |  (Safe Typed RAG Delegation)  |
                         +---------------+---------------+
                                         |
                                         v
                         +-------------------------------+
                         |    Certified PilgrimRAGService|
                         |   - KnowledgeRegistry         |
                         |   - Qdrant Vector Search      |
                         |   - BM25 Sparse Search        |
                         |   - Cross-Encoder Reranker    |
                         |   - AnswerScopeController     |
                         |   - AnswerGroundingValidator  |
                         |   - Local Ollama (qwen2.5)    |
                         +---------------+---------------+
                                         |
                                         v
                         +-------------------------------+
                         |      ResponseAggregator       |
                         |  (Standardized ChatResponse)  |
                         +---------------+---------------+
                                         |
                                         v
                         +-------------------------------+
                         |      ChatResponse Object      |
                         +-------------------------------+
```

---

## Component Roles & Responsibilities

### 1. Deterministic Multi-Agent Router (`AgentRouter`)
- **Location**: `backend/app/agents/router.py`
- **Priority Tiering**:
  1. `itinerary`: Pilgrimage & tour scheduling
  2. `comparison`: Multi-temple comparative analysis
  3. `cross_temple_aggregation`: Global 20-temple property evaluation
  4. `temple_info`: Single-temple factual/category/overview queries
  5. `unsupported`: Guardrail-guided refusal
- **Performance**: Sub-millisecond regex & keyword evaluation with zero LLM overhead.

### 2. Specialized Local Domain Agents
- **`TempleInformationAgent`** (`backend/app/agents/temple_information_agent.py`): Answers single-temple factual inquiries preserving exact prices, timings, and contacts with 0% cross-temple contamination.
- **`ComparisonAgent`** (`backend/app/agents/comparison_agent.py`): Performs independent side-by-side retrieval across multiple temples and constructs structured comparative answers without guessing or fabricating differences.
- **`CrossTempleAggregationAgent`** (`backend/app/agents/cross_temple_aggregation_agent.py`): Scans all 20 canonical temples using deterministic 3-tier classification (`CONFIRMED_AVAILABLE`, `CONFIRMED_UNAVAILABLE`, `INFORMATION_NOT_AVAILABLE`).
- **`ItineraryPlanningAgent`** (`backend/app/agents/itinerary_agent.py`): Constructs structured pilgrimage travel schedules using solely local dataset facts, with explicit disclaimers for unrecorded live data (live traffic, real-time weather, room availability).

### 3. Controlled RAG Access Tool (`RAGTool`)
- **Location**: `backend/app/agents/rag_tool.py`
- **Purpose**: Exposes typed read-only methods to the underlying frozen `PilgrimRAGService` and `KnowledgeRegistry`.
- **Integrity**: Enforces zero code duplication and protects frozen indexes from direct modification.

### 4. Master Coordinator (`MasterAgentCoordinator`)
- **Location**: `backend/app/agents/agent_coordinator.py`
- **Purpose**: Dispatches routed requests to active agents and wraps all execution in a fail-safe fallback to `PilgrimRAGService.answer(question)` on any unhandled exception.

### 5. Response Aggregator (`ResponseAggregator`)
- **Location**: `backend/app/agents/response_aggregator.py`
- **Purpose**: Formats all agent responses into strict `ChatResponse` schemas with deduplicated and sorted sources.
