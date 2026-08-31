import logging
from typing import Dict, Any, List, Optional, Set, Tuple

from app.agents.base_agent import BaseAgent, AgentRouteDecision
from app.agents.rag_tool import RAGTool
from app.rag.category_registry import category_registry, CategoryRegistry
from app.rag.knowledge_registry import knowledge_registry, KnowledgeRegistry
from app.rag.completeness_validator import (
    completeness_validator,
    CompletenessValidator,
    CONFIRMED_AVAILABLE,
    CONFIRMED_UNAVAILABLE,
    INFORMATION_NOT_AVAILABLE
)
from app.rag.context_builder import context_builder, ContextBuilder
from app.rag.query_planner import query_planner, QueryPlanner

logger = logging.getLogger(__name__)

class CrossTempleAggregationAgent(BaseAgent):
    """
    Universal Category-Driven Cross-Temple Aggregation Engine for PilgrimAI.
    Dynamically scans all 20 temples across any registered category in CategoryRegistry.
    Supports both positive and negative aggregation, guarantees zero Top-K truncation,
    strictly distinguishes confirmed absence from missing data, and provides verified source grounding.
    """

    def __init__(
        self,
        rag_tool: Optional[RAGTool] = None,
        rag_service: Optional[Any] = None,
        cat_registry: Optional[CategoryRegistry] = None,
        k_registry: Optional[KnowledgeRegistry] = None,
        validator: Optional[CompletenessValidator] = None,
        builder: Optional[ContextBuilder] = None,
        planner: Optional[QueryPlanner] = None
    ):
        if rag_tool is not None:
            self.rag_tool = rag_tool
        elif rag_service is not None:
            self.rag_tool = RAGTool(rag_service=rag_service)
        else:
            self.rag_tool = RAGTool()

        self.category_registry = cat_registry or category_registry
        self.knowledge_registry = k_registry or knowledge_registry
        self.validator = validator or completeness_validator
        self.context_builder = builder or context_builder
        self.planner = planner or query_planner

    @property
    def name(self) -> str:
        return "cross_temple_aggregation"

    def detect_aggregation_intent(self, query: str) -> Optional[Dict[str, Any]]:
        """
        Detects whether a query is asking for cross-temple aggregation.
        Delegates to the deterministic QueryPlanner.
        """
        plan = self.planner.plan(query)
        if plan.retrieval_mode == "cross_temple_aggregation" and plan.categories:
            return {
                "is_aggregation": True,
                "property_key": plan.categories[0],
                "condition": plan.condition,
                "query": query,
                "plan": plan
            }
        return None

    def resolve_property(self, query: str) -> Optional[str]:
        """
        Resolves the query text to a canonical category key via CategoryRegistry.
        """
        matched = self.category_registry.match_categories(query)
        return matched[0] if matched else None

    def validate_match(self, data: Any, property_key: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Backward-compatible helper inspecting JSON content to determine if property is affirmative.
        Delegates to CompletenessValidator.
        Returns: (is_match, evidence_text, field_name)
        """
        status, evidence, field = self.validator.evaluate_availability(data, property_key)
        is_match = (status == CONFIRMED_AVAILABLE)
        return is_match, evidence, field

    def aggregate_temples(
        self,
        property_key: str,
        condition: str = "positive",
        query: str = ""
    ) -> Dict[str, Any]:
        """
        Universal category-driven aggregation across ALL 20 temples.
        Iterates over all temples, inspects source records, classifies into
        CONFIRMED_AVAILABLE, CONFIRMED_UNAVAILABLE, and INFORMATION_NOT_AVAILABLE,
        and returns complete verified results.
        """
        actual_condition = "positive"
        actual_query = query
        if condition in ("positive", "negative"):
            actual_condition = condition
        elif isinstance(condition, str) and len(condition) > 0:
            actual_query = condition
            plan = self.planner.plan(actual_query)
            actual_condition = plan.condition if plan.condition in ("positive", "negative") else "positive"

        temples = self.rag_tool.get_all_temples()
        evaluation_results: List[Dict[str, Any]] = []

        for temple_name in temples:
            data = self.rag_tool.get_temple_raw_data(temple_name, property_key)
            status, evidence, field = self.validator.evaluate_availability(data, property_key)

            # Get relative source file paths
            src_files = self.rag_tool.get_source_files(temple_name, property_key)
            src_path = src_files[0] if src_files else f"{temple_name.lower()}/{property_key}.json"

            item_record = {
                "temple": temple_name,
                "status": status,
                "evidence": evidence,
                "source_field": field,
                "source_file": src_path,
                "property": property_key,
                "matched": (status == CONFIRMED_AVAILABLE) if actual_condition == "positive" else (status == CONFIRMED_UNAVAILABLE),
                "confidence": 10.0
            }
            evaluation_results.append(item_record)

        # Validate completeness across 20 temples
        val_summary = self.validator.validate_cross_temple_aggregation(
            category=property_key,
            condition=actual_condition,
            evaluation_results=evaluation_results,
            total_scope=len(temples)
        )

        if actual_condition == "negative":
            matches = val_summary["confirmed_unavailable"]
        else:
            matches = val_summary["confirmed_available"]

        deduped_matches = self.deduplicate_results(matches)
        sources = sorted(list({m["source_file"] for m in deduped_matches if m.get("source_file")}))

        return {
            "property_key": property_key,
            "category": property_key,
            "condition": actual_condition,
            "total_temples_searched": len(temples),
            "total_scope_evaluated": len(temples),
            "matching_temples_count": len(deduped_matches),
            "matches": deduped_matches,
            "confirmed_available": val_summary["confirmed_available"],
            "confirmed_unavailable": val_summary["confirmed_unavailable"],
            "information_not_available": val_summary["information_not_available"],
            "sources": sources,
            "complete": val_summary["complete_evaluation"]
        }

    def deduplicate_results(self, matches: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Deduplicates matched items preserving distinct canonical temple entries.
        """
        seen: Set[str] = set()
        deduped = []
        for m in matches:
            t = m["temple"]
            if t not in seen:
                seen.add(t)
                deduped.append(m)
        return deduped

    def format_response(self, aggregation_result: Dict[str, Any], query: str = "") -> str:
        """
        Formats deterministic, source-grounded response using ContextBuilder.
        """
        return self.context_builder.build_cross_temple_context(aggregation_result, query)

    def execute(
        self,
        question: str,
        route_decision: Optional[AgentRouteDecision] = None,
        state: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Executes cross-temple aggregation query across all 20 canonical temples.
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

        # Resolve category and condition
        category = None
        if route_decision and route_decision.categories:
            category = route_decision.categories[0]
        else:
            category = self.resolve_property(cleaned_question)

        condition = "positive"
        if route_decision and route_decision.intent == "negative":
            condition = "negative"
        else:
            plan = self.planner.plan(cleaned_question)
            condition = plan.condition if plan.condition in ("positive", "negative") else "positive"
            if not category and plan.categories:
                category = plan.categories[0]

        if not category:
            # Fallback to standard RAG query if no category resolved
            rag_res = self.rag_tool.query(cleaned_question)
            return {
                "answer": rag_res.get("answer", "Could not determine category for cross-temple aggregation."),
                "sources": rag_res.get("sources", []),
                "confidence_score": rag_res.get("confidence_score", 0.0),
                "retrieved_chunks": rag_res.get("retrieved_chunks", 1),
                "metadata": {
                    "agent_name": self.name,
                    "note": "no_category_resolved"
                }
            }

        agg_res = self.aggregate_temples(property_key=category, condition=condition, query=cleaned_question)
        answer_text = self.format_response(agg_res, query=cleaned_question)

        return {
            "answer": answer_text,
            "sources": agg_res["sources"],
            "confidence_score": 10.0,
            "retrieved_chunks": len(agg_res["matches"]),
            "metadata": {
                "agent_name": self.name,
                "category": category,
                "condition": condition,
                "total_temples_searched": agg_res["total_temples_searched"],
                "matching_count": agg_res["matching_temples_count"],
                "route": "cross_temple_aggregation"
            }
        }
