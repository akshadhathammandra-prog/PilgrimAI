import logging
from typing import Dict, Any, List, Optional

from app.agents.base_agent import BaseAgent, AgentRouteDecision
from app.agents.rag_tool import RAGTool
from app.agents.complete_list_retriever import complete_list_retriever, CompleteListRetriever
from app.rag.guardrail import DEFAULT_REFUSAL_MESSAGE

logger = logging.getLogger(__name__)

class TempleInformationAgent(BaseAgent):
    """
    Local Temple Information Agent for PilgrimAI.
    
    Handles single-temple factual, category, complete-list, and overview queries.
    Guarantees:
    - Complete-List deterministic formatting with exact item counts and zero truncation.
    - Preserves exact numbers, contacts, prices, and timings directly from knowledge base records.
    - Zero hallucination or ungrounded assertions.
    - Full temple isolation (no cross-temple contamination).
    - Adheres to standard ChatResponse format.
    """

    def __init__(
        self,
        rag_tool: Optional[RAGTool] = None,
        list_retriever: Optional[CompleteListRetriever] = None
    ):
        self.rag_tool = rag_tool or RAGTool()
        self.list_retriever = list_retriever or complete_list_retriever

    @property
    def name(self) -> str:
        return "temple_information"

    def execute(
        self,
        question: str,
        route_decision: Optional[AgentRouteDecision] = None,
        state: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Executes single-temple information retrieval and answering.
        Selects deterministic complete-list path for completeness queries,
        and standard frozen RAG pipeline for factual queries.
        """
        cleaned_question = question.strip() if question else ""
        if not cleaned_question:
            return {
                "answer": "Please provide a valid question.",
                "sources": [],
                "confidence_score": -999.0,
                "retrieved_chunks": 0,
                "metadata": {
                    "agent_name": self.name,
                    "error": "empty_query"
                }
            }

        # -------------------------------------------------------------
        # 1. Deterministic Complete-List Query Detection
        # -------------------------------------------------------------
        is_complete_list = self.list_retriever.is_complete_list_query(cleaned_question)
        if route_decision and route_decision.intent == "complete_list":
            is_complete_list = True

        primary_temple = None
        secondary_temples = []
        categories = []

        if route_decision:
            primary_temple = route_decision.primary_temple
            secondary_temples = route_decision.secondary_temples or []
            categories = route_decision.categories or []
        else:
            plan = getattr(getattr(self.rag_tool.rag, "planner", None), "plan", lambda q: None)(cleaned_question)
            if plan:
                primary_temple = plan.temples[0] if plan.temples else None
                categories = plan.categories or []

        # If completeness query is detected:
        if is_complete_list:
            detected_category = categories[0] if categories else self.list_retriever.detect_category(cleaned_question)
            
            # Scenario A: No temple identified from query or session
            if not primary_temple:
                return {
                    "answer": "Please specify which temple you would like the complete list for.",
                    "sources": [],
                    "confidence_score": 0.0,
                    "retrieved_chunks": 0,
                    "metadata": {
                        "agent_name": self.name,
                        "primary_temple": None,
                        "categories": [detected_category] if detected_category else [],
                        "route": "complete_list",
                        "completeness_status": "CLARIFICATION_REQUIRED",
                        "expected_item_count": 0,
                        "returned_item_count": 0,
                        "is_complete_list": True
                    }
                }

            # Scenario B: Multi-temple complete list (e.g. "List all accommodation for Basara and Dharmapuri")
            if secondary_temples and detected_category:
                all_temples = [primary_temple] + secondary_temples
                combined_answers = []
                all_sources = []
                total_expected = 0
                total_returned = 0

                for t in all_temples:
                    res_t = self.list_retriever.retrieve_and_format(t, detected_category, cleaned_question)
                    combined_answers.append(res_t["answer"])
                    all_sources.extend(res_t["sources"])
                    total_expected += res_t["expected_item_count"]
                    total_returned += res_t["returned_item_count"]

                return {
                    "answer": "\n\n---\n\n".join(combined_answers),
                    "sources": sorted(list(set(all_sources))),
                    "confidence_score": 10.0,
                    "retrieved_chunks": len(all_temples),
                    "metadata": {
                        "agent_name": self.name,
                        "primary_temple": primary_temple,
                        "secondary_temples": secondary_temples,
                        "categories": [detected_category],
                        "route": "complete_list",
                        "completeness_status": "COMPLETE" if total_returned == total_expected and total_expected > 0 else "INCOMPLETE",
                        "expected_item_count": total_expected,
                        "returned_item_count": total_returned,
                        "is_complete_list": True
                    }
                }

            # Scenario C: Single-temple complete list
            if detected_category:
                res = self.list_retriever.retrieve_and_format(primary_temple, detected_category, cleaned_question)
                return {
                    "answer": res["answer"],
                    "sources": res["sources"],
                    "confidence_score": res["confidence_score"],
                    "retrieved_chunks": 1,
                    "metadata": {
                        "agent_name": self.name,
                        "primary_temple": primary_temple,
                        "categories": [detected_category],
                        "route": "complete_list",
                        "completeness_status": res["completeness_status"],
                        "expected_item_count": res["expected_item_count"],
                        "returned_item_count": res["returned_item_count"],
                        "is_complete_list": True
                    }
                }

        # -------------------------------------------------------------
        # 2. Standard Factual RAG Path (Frozen Baseline)
        # -------------------------------------------------------------
        rag_res = self.rag_tool.query(cleaned_question)
        
        answer_text = rag_res.get("answer", DEFAULT_REFUSAL_MESSAGE)
        sources = rag_res.get("sources", [])
        confidence_score = rag_res.get("confidence_score", 0.0)
        retrieved_chunks = rag_res.get("retrieved_chunks", len(sources))

        if not primary_temple and sources:
            primary_temple = sources[0].split("/")[0].capitalize()

        # Resilient offline fallback if local LLM is down or encounters an error
        if ("Ollama Connection Error" in answer_text or answer_text == DEFAULT_REFUSAL_MESSAGE) and primary_temple:
            cat = categories[0] if categories else None
            if not cat:
                from app.rag.category_registry import category_registry
                matched_cats = category_registry.match_categories(cleaned_question)
                if matched_cats:
                    cat = matched_cats[0]
            if cat:
                parent_text = self.rag_tool.retrieve_category(primary_temple, cat)
                if not parent_text:
                    raw_data = self.rag_tool.get_temple_raw_data(primary_temple, cat)
                    if raw_data:
                        import json
                        if isinstance(raw_data, (dict, list)):
                            parent_text = json.dumps(raw_data, indent=2, ensure_ascii=False)
                        else:
                            parent_text = str(raw_data)
                if parent_text:
                    answer_text = f"### {primary_temple} — {cat.replace('_', ' ').title()}\n\n{parent_text.strip()}"
                    srcs = self.rag_tool.get_source_files(primary_temple, cat)
                    if srcs:
                        sources = srcs
                    confidence_score = 10.0

        return {
            "answer": answer_text,
            "sources": sources,
            "confidence_score": confidence_score,
            "retrieved_chunks": retrieved_chunks,
            "metadata": {
                "agent_name": self.name,
                "primary_temple": primary_temple,
                "categories": categories,
                "route": "temple_info",
                "is_complete_list": False
            }
        }

    def answer(self, query: str) -> Dict[str, Any]:
        """
        Backward-compatible answer() method for existing tests/callers.
        """
        res = self.execute(query)
        primary_temple = res["metadata"].get("primary_temple") or ""
        return {
            "answer": res["answer"],
            "detected_temple": primary_temple,
            "retrieved_sources": res["sources"],
            "confidence_score": res["confidence_score"],
            "grounded": res["confidence_score"] > 0,
            "metadata": res["metadata"]
        }
