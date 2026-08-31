import re
import logging
from typing import List, Optional, Dict, Any

from app.agents.base_agent import AgentRouteDecision
from app.rag.query_planner import query_planner, QueryPlanner, QueryPlan
from app.rag.category_registry import category_registry, CategoryRegistry

logger = logging.getLogger(__name__)

class AgentRouter:
    """
    100% Local, deterministic multi-agent query router for PilgrimAI.
    
    Evaluates incoming user queries and selects the appropriate specialized domain agent
    without LLM invocation or external API dependencies.
    
    Strict Routing Priority:
    1. Itinerary / Trip Planning ('itinerary')
    2. Multi-Temple Comparison ('comparison')
    3. Cross-Temple Aggregation ('cross_temple_aggregation')
    4. Single-Temple Information ('temple_info')
    5. Unsupported / Fallback ('unsupported')
    """

    def __init__(
        self,
        planner: Optional[QueryPlanner] = None,
        cat_registry: Optional[CategoryRegistry] = None
    ):
        self.planner = planner or query_planner
        self.category_registry = cat_registry or category_registry

        # Itinerary and trip planning regex triggers
        self.itinerary_triggers = [
            r"\b(itinerary|trip|tour|travel\s+plan|visit\s+plan|pilgrimage\s+plan|pilgrimage)\b",
            r"\b(plan\s+(a\s+|my\s+|our\s+|the\s+)?(\d+\s*[-_ ]?day(s)?\s+)?(visit|trip|tour|itinerary|pilgrimage))\b",
            r"\b(\d+\s*[-_ ]?day(s)?\s+(trip|tour|itinerary|plan|visit|pilgrimage))\b",
            r"\b(day\s*1|day\s*2|day\s*3)\b",
            r"\b(how\s+to\s+visit\s+(both|multiple|all))\b",
            r"\b(route\s+(.+?\s+)?(from|to|between))\b",
            r"\b(how\s+to\s+reach|how\s+can\s+i\s+reach|how\s+to\s+get\s+to|best\s+way\s+to\s+reach)\b"
        ]


        # Comparison triggers
        self.comparison_triggers = [
            r"\b(compare|comparison|versus|vs\.?|difference\s+between|differences\s+between|which\s+(one\s+)?is\s+(better|closer|older|larger|more\s+famous))\b",
            r"\b(distinguish\s+between|contrast\s+between)\b"
        ]

        # Multi-intent sequencing triggers
        self.sequencing_triggers = [
            r"\band\s+then\b",
            r"\bthen\s+plan\b",
            r"\bafter\s+that\b",
            r"\bfollowed\s+by\b",
            r"\balso\s+plan\b",
            r"\band\s+plan\b",
            r"\band\s+create\s+(an?\s+)?itinerary\b",
            r"\bfirst\s+.+\s+then\b",
            r"\band\s+compare\s+(it\s+)?with\b",
            r"\band\s+compare\b",
            r"\balso\s+compare\b"
        ]


    def detect_all_temples(self, query: str) -> List[str]:
        """
        Detects all canonical temple names present in the query using the
        QueryPlanner's certified alias mappings and word-boundary regexes.
        Returns deduplicated list preserving appearance order.
        """
        q_norm = query.lower()
        found_temples: List[str] = []

        # Check all canonical temple aliases from QueryPlanner
        for canonical_id, aliases in self.planner.temple_aliases.items():
            for alias in sorted(aliases, key=len, reverse=True):
                pattern = r'\b' + re.escape(alias) + r'\b'
                if re.search(pattern, q_norm):
                    if canonical_id not in found_temples:
                        found_temples.append(canonical_id)
                    break
        return found_temples

    def route(self, query: str) -> AgentRouteDecision:
        """
        Deterministically evaluates query and returns an AgentRouteDecision
        with an execution_plan supporting up to 2 sequential agents.
        """
        q_clean = query.strip()
        q_lower = q_clean.lower()

        if not q_clean:
            return AgentRouteDecision(
                agent_type="unsupported",
                primary_temple=None,
                secondary_temples=[],
                categories=[],
                intent="empty_query",
                confidence=0.0,
                raw_query=query,
                execution_plan=[]
            )

        # 1. Detect all mentioned canonical temples
        detected_temples = self.detect_all_temples(q_clean)
        primary_temple = detected_temples[0] if detected_temples else None
        secondary_temples = detected_temples[1:] if len(detected_temples) > 1 else []

        # 2. Match categories via CategoryRegistry
        matched_categories = self.category_registry.match_categories(q_clean)

        # 3. Derive underlying RAG QueryPlan for standard classification
        base_plan = self.planner.plan(q_clean)

        # 4. Trigger flags
        is_itinerary_trigger = any(re.search(pat, q_lower) for pat in self.itinerary_triggers)
        is_comparison_trigger = any(re.search(pat, q_lower) for pat in self.comparison_triggers)
        is_aggregation_trigger = (
            base_plan.retrieval_mode == "cross_temple_aggregation" or
            (not primary_temple and base_plan.intent == "aggregation")
        )
        is_sequencing = any(re.search(pat, q_lower) for pat in self.sequencing_triggers)
        has_info_intro = any(intro in q_lower for intro in ["tell me about", "info on", "information about", "details of", "give me info", "explain about"])

        # -------------------------------------------------------------
        # MULTI-INTENT SEQUENTIAL PIPELINES (Strict Max-2 Agents)
        # -------------------------------------------------------------

        # Pipeline A: Comparison -> Itinerary
        # e.g., "Compare Basara and Dharmapuri and then plan a 2-day visit"
        # e.g., "Compare Basara and Dharmapuri and plan a trip"
        if len(detected_temples) >= 2 and (is_comparison_trigger or "compare" in q_lower) and is_itinerary_trigger:
            return AgentRouteDecision(
                agent_type="comparison",
                primary_temple=primary_temple,
                secondary_temples=secondary_temples,
                categories=matched_categories,
                intent="comparison_and_itinerary",
                confidence=10.0,
                raw_query=q_clean,
                execution_plan=["comparison", "itinerary"]
            )

        # Pipeline B: Temple Info -> Itinerary
        # e.g., "Tell me about Dharmapuri and then plan my visit"
        # e.g., "Give me info on Basara and plan a 2 day trip"
        if primary_temple and is_itinerary_trigger and (is_sequencing or has_info_intro or "and plan" in q_lower or "then plan" in q_lower):
            return AgentRouteDecision(
                agent_type="temple_info",
                primary_temple=primary_temple,
                secondary_temples=secondary_temples,
                categories=matched_categories,
                intent="temple_info_and_itinerary",
                confidence=10.0,
                raw_query=q_clean,
                execution_plan=["temple_info", "itinerary"]
            )

        # Pipeline C: Aggregation -> Itinerary
        # e.g., "Which temples have accommodation and then plan a trip to them?"
        if is_aggregation_trigger and is_itinerary_trigger and is_sequencing:
            return AgentRouteDecision(
                agent_type="cross_temple_aggregation",
                primary_temple=None,
                secondary_temples=[],
                categories=matched_categories,
                intent="aggregation_and_itinerary",
                confidence=10.0,
                raw_query=q_clean,
                execution_plan=["cross_temple_aggregation", "itinerary"]
            )

        # Pipeline D: Temple Info -> Comparison
        # e.g., "Tell me about Basara and compare it with Yadadri"
        if len(detected_temples) >= 2 and has_info_intro and (is_comparison_trigger or "compare" in q_lower or is_sequencing):
            return AgentRouteDecision(
                agent_type="temple_info",
                primary_temple=primary_temple,
                secondary_temples=secondary_temples,
                categories=matched_categories,
                intent="temple_info_and_comparison",
                confidence=10.0,
                raw_query=q_clean,
                execution_plan=["temple_info", "comparison"]
            )

        # -------------------------------------------------------------
        # SINGLE-INTENT DETERMINISTIC ROUTES
        # -------------------------------------------------------------

        # Priority 1: Itinerary / Trip Planning
        if is_itinerary_trigger:
            return AgentRouteDecision(
                agent_type="itinerary",
                primary_temple=primary_temple,
                secondary_temples=secondary_temples,
                categories=matched_categories,
                intent="itinerary_planning",
                confidence=10.0,
                raw_query=q_clean,
                execution_plan=["itinerary"]
            )

        # Priority 2: Multi-Temple Comparison
        if len(detected_temples) >= 2 or (is_comparison_trigger and len(detected_temples) >= 2):
            return AgentRouteDecision(
                agent_type="comparison",
                primary_temple=primary_temple,
                secondary_temples=secondary_temples,
                categories=matched_categories,
                intent="multi_temple_comparison",
                confidence=10.0,
                raw_query=q_clean,
                execution_plan=["comparison"]
            )

        # Priority 3: Cross-Temple Aggregation
        if is_aggregation_trigger:
            return AgentRouteDecision(
                agent_type="cross_temple_aggregation",
                primary_temple=None,
                secondary_temples=[],
                categories=matched_categories,
                intent=base_plan.intent,
                confidence=10.0,
                raw_query=q_clean,
                execution_plan=["cross_temple_aggregation"]
            )

        # Priority 4: Single-Temple Information
        if primary_temple:
            return AgentRouteDecision(
                agent_type="temple_info",
                primary_temple=primary_temple,
                secondary_temples=[],
                categories=matched_categories,
                intent=base_plan.intent,
                confidence=10.0,
                raw_query=q_clean,
                execution_plan=["temple_info"]
            )

        # If no temple is mentioned, but matched registered categories exist
        if matched_categories and base_plan.retrieval_mode != "unsupported":
            return AgentRouteDecision(
                agent_type="temple_info",
                primary_temple=None,
                secondary_temples=[],
                categories=matched_categories,
                intent=base_plan.intent,
                confidence=5.0,
                raw_query=q_clean,
                execution_plan=["temple_info"]
            )

        # -------------------------------------------------------------
        # Priority 5: Unsupported / Out-of-Domain Query
        # -------------------------------------------------------------
        return AgentRouteDecision(
            agent_type="unsupported",
            primary_temple=None,
            secondary_temples=[],
            categories=[],
            intent="unsupported",
            confidence=0.0,
            raw_query=q_clean,
            execution_plan=[]
        )

agent_router = AgentRouter()
