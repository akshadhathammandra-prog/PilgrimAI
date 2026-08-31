# PilgrimAI

**PilgrimAI** is a 100% offline, local-first multi-agent AI system for Hindu temple pilgrimage guidance across Telangana.

---

## Architecture Overview

- **Core Search Engine**: Hybrid Retrieval using Qdrant (local on-disk vector store) + BM25 Lexical Search with Reciprocal Rank Fusion (RRF) and Cross-Encoder Re-ranking.
- **Multi-Agent Orchestration**: Deterministic `MasterAgentCoordinator` with specialized domain agents:
  - `TempleInformationAgent`: Single-temple factual and complete-list querying.
  - `ItineraryPlanningAgent`: Multi-day pilgrimage planning with anti-contamination boundaries and deity grounding.
  - `ComparisonAgent`: Cross-temple comparisons.
  - `CrossTempleAggregationAgent`: Comprehensive queries across all 20 canonical temples.
- **Local LLM**: Zero external cloud API calls using local Ollama (`gemma2:2b` / `qwen2.5`).
- **Complete List Retrieval**: Sub-millisecond deterministic retrieval for all 28+ sevas, accommodations, festivals, and facilities directly from authoritative JSON knowledge records.

---

## Running the Application

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Start Local Ollama
```bash
ollama serve
```

### 3. Start PilgrimAI Backend & UI
```bash
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser.

---

## Running Tests
```bash
pytest tests/ -v
```
