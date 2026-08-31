import logging
import traceback
import time
from typing import Dict, Any, Optional

from app.agents.base_agent import BaseAgent, AgentRouteDecision
from app.agents.state import AgentState, AgentExecutionStep
from app.agents.rag_tool import RAGTool
from app.agents.router import AgentRouter, agent_router
from app.agents.response_aggregator import ResponseAggregator
from app.agents.memory import ConversationMemoryManager
from app.agents.temple_information_agent import TempleInformationAgent
from app.agents.comparison_agent import ComparisonAgent
from app.agents.cross_temple_aggregation_agent import CrossTempleAggregationAgent
from app.agents.itinerary_agent import ItineraryPlanningAgent
from app.rag.guardrail import DEFAULT_REFUSAL_MESSAGE

logger = logging.getLogger(__name__)

class MasterAgentCoordinator:
    """
    Master Orchestration Agent Coordinator for PilgrimAI.
    
    Coordinates deterministic query routing, specialized domain agents
    (TempleInformationAgent, ComparisonAgent, CrossTempleAggregationAgent, ItineraryPlanningAgent),
    safe RAG tool execution, standardized response aggregation, typed AgentState tracing,
    and deterministic conversation memory / multi-turn context management.
    
    Guarantees:
    - Zero crash fallback to certified PilgrimRAGService on any agent/router exception.
    - 100% local, offline execution with zero cloud/external API dependencies.
    - Full ChatResponse contract compliance.
    """

    def __init__(
        self,
        router: Optional[AgentRouter] = None,
        rag_tool: Optional[RAGTool] = None,
        temple_info_agent: Optional[TempleInformationAgent] = None,
        comparison_agent: Optional[ComparisonAgent] = None,
        cross_temple_agent: Optional[CrossTempleAggregationAgent] = None,
        itinerary_agent: Optional[ItineraryPlanningAgent] = None,
        memory_manager: Optional[ConversationMemoryManager] = None
    ):
        self.router = router or agent_router
        self.rag_tool = rag_tool or RAGTool()
        self.aggregator = ResponseAggregator()
        self.memory_manager = memory_manager or ConversationMemoryManager()

        # Initialize production domain agents
        self.temple_info_agent = temple_info_agent or TempleInformationAgent(rag_tool=self.rag_tool)
        self.comparison_agent = comparison_agent or ComparisonAgent(rag_tool=self.rag_tool)
        self.cross_temple_agent = cross_temple_agent or CrossTempleAggregationAgent(rag_tool=self.rag_tool)
        self.itinerary_agent = itinerary_agent or ItineraryPlanningAgent(rag_tool=self.rag_tool)


    def _get_agent(self, agent_type: str) -> Optional[BaseAgent]:
        if agent_type == "cross_temple_aggregation":
            return self.cross_temple_agent
        elif agent_type == "comparison":
            return self.comparison_agent
        elif agent_type == "itinerary":
            return self.itinerary_agent
        elif agent_type in ("temple_info", "temple_information"):
            return self.temple_info_agent
        return None

    def _persist_turn_if_needed(self, state: AgentState) -> None:
        """Persists a conversation turn into memory manager if session_id is active."""
        if state.session_id and state.raw_query.strip() and state.final_answer:
            try:
                self.memory_manager.add_turn(
                    session_id=state.session_id,
                    question=state.raw_query.strip(),
                    answer=state.final_answer,
                    primary_temple=state.primary_temple,
                    secondary_temples=state.secondary_temples,
                    categories=state.categories,
                    route=state.route
                )
            except Exception as e:
                logger.error(f"Failed to persist conversation turn for session '{state.session_id}': {e}")

    def process_with_state(self, question: str, session_id: Optional[str] = None) -> AgentState:
        """
        Executes query through the multi-agent system and populates a typed AgentState container.
        Supports single-agent dispatch, deterministic 2-agent sequential execution pipelines,
        and multi-turn conversation memory / anaphora resolution.
        """
        cleaned_question = question.strip() if question else ""
        raw_query = question or ""

        # 0. Conversation Memory / Anaphora Resolution (Runs before routing)
        resolved_question = cleaned_question
        if session_id and cleaned_question:
            try:
                resolved_question, mem_primary, mem_secondaries = self.memory_manager.resolve_anaphora(
                    cleaned_question, session_id
                )
            except Exception as mem_err:
                logger.error(f"Error in memory manager anaphora resolution: {mem_err}. Falling back to raw query.")
                resolved_question = cleaned_question

        state = AgentState(
            raw_query=raw_query,
            resolved_query=resolved_question,
            session_id=session_id
        )

        if not cleaned_question:
            step = AgentExecutionStep(agent_name="MasterAgentCoordinator", action="validate_query")
            step.mark_completed(status="error", error_message="empty_query")
            state.add_execution_step(step)
            state.final_answer = "Please provide a valid question."
            state.confidence_score = -999.0
            state.active_agent = "MasterAgentCoordinator"
            return state

        agent_type = "unknown"
        try:
            # 1. Deterministic Multi-Agent Routing (on resolved query)
            route_step = AgentExecutionStep(agent_name="AgentRouter", action="route")
            decision = self.router.route(state.resolved_query)
            agent_type = decision.agent_type
            route_step.mark_completed(status="success")
            state.add_execution_step(route_step)

            # Update State with Routing Metadata
            state.route = decision.agent_type
            state.intent = decision.intent
            state.primary_temple = decision.primary_temple
            state.secondary_temples = list(decision.secondary_temples)
            state.categories = list(decision.categories)
            state.route_confidence = decision.confidence

            # Defensive enforcement of maximum 2 agents per execution plan
            raw_plan = decision.execution_plan if decision.execution_plan else ([decision.agent_type] if decision.agent_type != "unsupported" else [])
            execution_plan = raw_plan[:2]
            state.execution_plan = list(execution_plan)

            if not execution_plan or decision.agent_type == "unsupported":
                unsupported_step = AgentExecutionStep(agent_name="MasterAgentCoordinator", action="out_of_scope_guardrail")
                unsupported_step.mark_completed(status="success")
                state.add_execution_step(unsupported_step)
                state.final_answer = DEFAULT_REFUSAL_MESSAGE
                state.confidence_score = 0.0
                state.active_agent = "MasterAgentCoordinator"
                self._persist_turn_if_needed(state)
                return state

            # -------------------------------------------------------------
            # Single-Agent Execution (len(execution_plan) == 1)
            # -------------------------------------------------------------
            if len(execution_plan) == 1:
                target_agent_name = execution_plan[0]
                state.active_agent = target_agent_name
                exec_step = AgentExecutionStep(agent_name=target_agent_name, action="execute")
                
                agent = self._get_agent(target_agent_name)
                if agent:
                    agent_res = agent.execute(state.resolved_query, decision, state=state)
                    active_agent_name = agent.name
                else:
                    agent_res = self.rag_tool.query(state.resolved_query)
                    active_agent_name = "MasterAgentCoordinator"

                state.agent_intermediate_results[target_agent_name] = agent_res
                state.final_answer = agent_res.get("answer", DEFAULT_REFUSAL_MESSAGE)
                state.add_sources(agent_res.get("sources", []))
                state.confidence_score = float(agent_res.get("confidence_score", 10.0 if state.sources else 0.0))
                state.retrieved_chunks = int(agent_res.get("retrieved_chunks", len(state.sources)))
                state.active_agent = active_agent_name

                exec_step.mark_completed(
                    status="success",
                    retrieved_chunks=state.retrieved_chunks,
                    sources=state.sources
                )
                state.add_execution_step(exec_step)
                self._persist_turn_if_needed(state)
                return state

            # -------------------------------------------------------------
            # Sequential Multi-Agent Execution Pipeline (len(execution_plan) == 2)
            # -------------------------------------------------------------
            agent1_name = execution_plan[0]
            agent2_name = execution_plan[1]
            
            agent1_res: Optional[Dict[str, Any]] = None
            agent1_error: Optional[str] = None
            agent2_res: Optional[Dict[str, Any]] = None
            agent2_error: Optional[str] = None

            # Step 1: Execute Agent 1
            state.active_agent = agent1_name
            exec_step1 = AgentExecutionStep(agent_name=agent1_name, action="execute_pipeline_step_1")
            try:
                agent1 = self._get_agent(agent1_name)
                if agent1:
                    agent1_res = agent1.execute(state.resolved_query, decision, state=state)
                else:
                    agent1_res = self.rag_tool.query(state.resolved_query)

                state.agent_intermediate_results[agent1_name] = agent1_res
                step1_sources = agent1_res.get("sources", [])
                step1_chunks = int(agent1_res.get("retrieved_chunks", len(step1_sources)))
                exec_step1.mark_completed(
                    status="success",
                    retrieved_chunks=step1_chunks,
                    sources=step1_sources
                )
            except Exception as e1:
                logger.error(f"Error executing pipeline Agent 1 '{agent1_name}': {e1}")
                agent1_error = str(e1)
                exec_step1.mark_completed(status="error", error_message=agent1_error)
            
            state.add_execution_step(exec_step1)

            # Step 2: Execute Agent 2 (with access to shared state)
            state.active_agent = agent2_name
            exec_step2 = AgentExecutionStep(agent_name=agent2_name, action="execute_pipeline_step_2")
            try:
                agent2 = self._get_agent(agent2_name)
                if agent2:
                    agent2_res = agent2.execute(state.resolved_query, decision, state=state)
                else:
                    agent2_res = self.rag_tool.query(state.resolved_query)

                state.agent_intermediate_results[agent2_name] = agent2_res
                step2_sources = agent2_res.get("sources", [])
                step2_chunks = int(agent2_res.get("retrieved_chunks", len(step2_sources)))
                exec_step2.mark_completed(
                    status="success",
                    retrieved_chunks=step2_chunks,
                    sources=step2_sources
                )
            except Exception as e2:
                logger.error(f"Error executing pipeline Agent 2 '{agent2_name}': {e2}")
                agent2_error = str(e2)
                exec_step2.mark_completed(status="error", error_message=agent2_error)
            
            state.add_execution_step(exec_step2)

            # Step 3: Synthesis and Output Resolution
            def _get_section_title(agent_id: str) -> str:
                if agent_id == "comparison":
                    return "Comparison"
                elif agent_id == "itinerary":
                    return "Suggested Itinerary"
                elif agent_id in ("temple_info", "temple_information"):
                    return "Temple Information"
                elif agent_id == "cross_temple_aggregation":
                    return "Temples Overview"
                return agent_id.replace("_", " ").title()

            # Case A: Both Agents Succeeded
            if agent1_res and not agent1_error and agent2_res and not agent2_error:
                ans1 = agent1_res.get("answer", "").strip()
                ans2 = agent2_res.get("answer", "").strip()
                
                title1 = _get_section_title(agent1_name)
                title2 = _get_section_title(agent2_name)
                
                combined_answer = f"## {title1}\n\n{ans1}\n\n---\n\n## {title2}\n\n{ans2}"
                state.final_answer = combined_answer
                
                all_sources = agent1_res.get("sources", []) + agent2_res.get("sources", [])
                state.add_sources(all_sources)
                
                chunks1 = int(agent1_res.get("retrieved_chunks", len(agent1_res.get("sources", []))))
                chunks2 = int(agent2_res.get("retrieved_chunks", len(agent2_res.get("sources", []))))
                state.retrieved_chunks = chunks1 + chunks2
                
                conf1 = float(agent1_res.get("confidence_score", 10.0 if agent1_res.get("sources") else 0.0))
                conf2 = float(agent2_res.get("confidence_score", 10.0 if agent2_res.get("sources") else 0.0))
                state.confidence_score = min(conf1, conf2)
                state.active_agent = f"{agent1_name}+{agent2_name}"
                self._persist_turn_if_needed(state)
                return state

            # Case B: Agent 1 Succeeded, Agent 2 Failed
            elif agent1_res and not agent1_error:
                ans1 = agent1_res.get("answer", "").strip()
                title1 = _get_section_title(agent1_name)
                fail_title2 = _get_section_title(agent2_name).lower()
                
                state.final_answer = f"## {title1}\n\n{ans1}\n\n*(Note: The {fail_title2} portion could not be completed for this request.)*"
                state.add_sources(agent1_res.get("sources", []))
                state.confidence_score = float(agent1_res.get("confidence_score", 10.0 if state.sources else 0.0))
                state.retrieved_chunks = int(agent1_res.get("retrieved_chunks", len(state.sources)))
                state.active_agent = agent1_name
                self._persist_turn_if_needed(state)
                return state

            # Case C: Agent 1 Failed, Agent 2 Succeeded
            elif agent2_res and not agent2_error:
                ans2 = agent2_res.get("answer", "").strip()
                title2 = _get_section_title(agent2_name)
                fail_title1 = _get_section_title(agent1_name).lower()
                
                state.final_answer = f"*(Note: The {fail_title1} portion could not be completed.)*\n\n## {title2}\n\n{ans2}"
                state.add_sources(agent2_res.get("sources", []))
                state.confidence_score = float(agent2_res.get("confidence_score", 10.0 if state.sources else 0.0))
                state.retrieved_chunks = int(agent2_res.get("retrieved_chunks", len(state.sources)))
                state.active_agent = agent2_name
                self._persist_turn_if_needed(state)
                return state

            # Case D: Both Failed -> Fallback to certified RAG
            else:
                raise RuntimeError(f"Both pipeline agents failed: {agent1_name} ({agent1_error}), {agent2_name} ({agent2_error})")


        except Exception as e:
            logger.error(f"Error in multi-agent routing/execution for '{agent_type}': {e}. Triggering certified RAG fallback.")
            error_step = AgentExecutionStep(agent_name=agent_type, action="execute")
            error_step.mark_completed(status="error", error_message=str(e))
            state.add_execution_step(error_step)

            fallback_step = AgentExecutionStep(agent_name="PilgrimRAGServiceFallback", action="fallback_query")
            try:
                fallback_res = self.rag_tool.query(state.resolved_query)
                state.final_answer = fallback_res.get("answer", DEFAULT_REFUSAL_MESSAGE)
                state.add_sources(fallback_res.get("sources", []))
                state.confidence_score = float(fallback_res.get("confidence_score", 0.0))
                state.retrieved_chunks = int(fallback_res.get("retrieved_chunks", len(state.sources)))
                state.active_agent = "PilgrimRAGServiceFallback"

                fallback_step.mark_completed(
                    status="fallback",
                    retrieved_chunks=state.retrieved_chunks,
                    sources=state.sources
                )
                state.add_execution_step(fallback_step)
                self._persist_turn_if_needed(state)
                return state
            except Exception as fallback_err:
                logger.critical(f"Critical error during RAG fallback: {fallback_err}")
                crit_step = AgentExecutionStep(agent_name="PilgrimRAGServiceCriticalFallback", action="critical_fallback")
                crit_step.mark_completed(status="error", error_message=str(fallback_err))
                state.add_execution_step(crit_step)
                state.final_answer = DEFAULT_REFUSAL_MESSAGE
                state.confidence_score = -999.0
                state.active_agent = "PilgrimRAGServiceCriticalFallback"
                self._persist_turn_if_needed(state)
                return state

    def process(self, question: str, session_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Processes a user question through the multi-agent pipeline:
        1. Resolves anaphora via conversation memory (if session_id provided).
        2. Validates query and routes via AgentState.
        3. Dispatches to specialized agent.
        4. Standardizes response via ResponseAggregator.
        5. Persists turn to memory.
        6. Falls back safely to certified PilgrimRAGService on any failure.
        """
        cleaned_question = question.strip() if question else ""
        if not cleaned_question:
            return self.aggregator.aggregate(
                question=question,
                answer="Please provide a valid question.",
                sources=[],
                confidence_score=-999.0,
                retrieved_chunks=0,
                agent_name="MasterAgentCoordinator",
                metadata={"error": "empty_query"}
            )

        state = self.process_with_state(cleaned_question, session_id=session_id)
        
        meta = {
            "route": state.route,
            "request_id": state.request_id
        }
        if state.session_id:
            meta["session_id"] = state.session_id
            meta["resolved_query"] = state.resolved_query

        if state.active_agent == "PilgrimRAGServiceFallback":
            for step in state.execution_trace:
                if step.status == "error" and step.error_message:
                    meta["fallback_reason"] = step.error_message
                    break
            meta["original_route"] = state.route
        elif state.active_agent == "PilgrimRAGServiceCriticalFallback":
            meta["critical_error"] = state.execution_trace[-1].error_message if state.execution_trace else "unknown"

        return self.aggregator.aggregate(
            question=cleaned_question,
            answer=state.final_answer,
            sources=state.sources,
            confidence_score=state.confidence_score,
            retrieved_chunks=state.retrieved_chunks,
            agent_name=state.active_agent or "MasterAgentCoordinator",
            metadata=meta,
            state=state
        )

_master_agent_coordinator: Optional[MasterAgentCoordinator] = None

def get_master_agent_coordinator() -> MasterAgentCoordinator:
    global _master_agent_coordinator
    if _master_agent_coordinator is None:
        from app.api.chat import get_rag_service
        rag_svc = get_rag_service()
        shared_rag_tool = RAGTool(rag_service=rag_svc)
        _master_agent_coordinator = MasterAgentCoordinator(rag_tool=shared_rag_tool)
    return _master_agent_coordinator

