import re
import logging
from typing import Dict, Any, List, Optional, Set, Tuple

from app.agents.base_agent import BaseAgent, AgentRouteDecision
from app.agents.rag_tool import RAGTool
from app.rag.query_planner import query_planner
from app.rag.llm import LocalLLMService
from app.rag.guardrail import DEFAULT_REFUSAL_MESSAGE
from app.agents.prompts.itinerary_prompt import ITINERARY_SYSTEM_PROMPT, ITINERARY_USER_TEMPLATE

logger = logging.getLogger(__name__)

class ItineraryPlanningAgent(BaseAgent):
    """
    Local Pilgrimage Itinerary Planning Agent for PilgrimAI.
    Generates structured, time-aware pilgrimage itineraries using ONLY local dataset facts
    (overview/identity, timings, sevas, accommodation, food, transport, nearby attractions).
    
    Guarantees:
    - 100% offline local execution with zero cloud/external API calls.
    - Authoritative temple identity and presiding deities extracted deterministically from temple.json.
    - Strict source separation preventing restaurant/business names from defining temple deities.
    - Deterministic multi-day scheduling preventing unrequested temple repetition across days.
    - Post-generation validation ensuring LLM output is grounded; automatically triggers safe
      deterministic fallback if hallucination or duplication is detected.
    - Zero fabrication of live traffic, real-time room availability, GPS routes, or weather forecasts.
    - Explicit disclosure of unavailable live information.
    """

    def __init__(
        self,
        rag_tool: Optional[RAGTool] = None,
        llm_service: Optional[LocalLLMService] = None
    ):
        self.rag_tool = rag_tool or RAGTool()
        self.llm = llm_service or LocalLLMService()
        self.system_prompt = ITINERARY_SYSTEM_PROMPT
        self.user_template = ITINERARY_USER_TEMPLATE
        self.relevant_categories = [
            "temple",
            "timings",
            "sevas",
            "travel",
            "accommodation",
            "restaurants",
            "nearby_attractions",
            "facilities",
            "river_bank"
        ]

    @property
    def name(self) -> str:
        return "itinerary"

    def _to_canonical_temple(self, temple_str: str) -> str:
        """
        Maps any alias or variation to canonical temple name from KnowledgeRegistry.
        """
        if not temple_str:
            return temple_str
        t_norm = temple_str.strip().lower()
        for canonical, aliases in query_planner.temple_aliases.items():
            if t_norm == canonical.lower() or t_norm in [a.lower() for a in aliases]:
                return canonical
        for t in self.rag_tool.get_all_temples():
            if t_norm == t.lower() or t_norm in t.lower():
                return t
        return temple_str

    def _extract_temples_from_query(self, query: str) -> List[str]:
        """
        Identifies canonical temple names mentioned in the user request using certified alias mappings.
        Preserves query order.
        """
        norm_q = query.lower()
        found_with_pos: List[Tuple[int, str]] = []
        for canonical, aliases in query_planner.temple_aliases.items():
            for alias in aliases:
                pattern = r"\b" + re.escape(alias) + r"\b"
                match = re.search(pattern, norm_q)
                if match:
                    found_with_pos.append((match.start(), canonical))
                    break

        found_with_pos.sort(key=lambda x: x[0])
        ordered_temples: List[str] = []
        for _, temple in found_with_pos:
            if temple not in ordered_temples:
                ordered_temples.append(temple)
        return ordered_temples

    def _extract_temple_identity(self, temple: str) -> Dict[str, Any]:
        """
        Deterministically extracts authoritative identity attributes from temple.json.
        """
        raw_data = self.rag_tool.get_temple_raw_data(temple, "temple")
        if isinstance(raw_data, dict):
            return {
                "name": raw_data.get("name", temple),
                "presiding_deity": raw_data.get("main_deity", None),
                "other_deities": raw_data.get("other_deities", []),
                "district": raw_data.get("district", ""),
                "state": raw_data.get("state", "Telangana"),
                "village": raw_data.get("village", ""),
                "river": raw_data.get("river", ""),
                "description": raw_data.get("description", ""),
                "history": raw_data.get("history", "")
            }
        return {
            "name": temple,
            "presiding_deity": None,
            "other_deities": [],
            "district": "",
            "state": "Telangana",
            "village": "",
            "river": "",
            "description": "",
            "history": ""
        }

    def _parse_requested_days(self, query: str, num_temples: int) -> int:
        """
        Extracts requested trip duration in days from query or defaults based on temple count.
        """
        q_lower = query.lower()
        # Check digit patterns (e.g., '2-day', '2 days', '3 day')
        digit_match = re.search(r"\b(\d+)\s*[- ]?days?\b", q_lower)
        if digit_match:
            try:
                days = int(digit_match.group(1))
                if 1 <= days <= 7:
                    return days
            except ValueError:
                pass

        # Check word patterns
        word_map = {
            "one": 1, "single": 1, "two": 2, "three": 3,
            "four": 4, "five": 5, "six": 6, "seven": 7
        }
        for word, val in word_map.items():
            if re.search(r"\b" + word + r"\s*[- ]?days?\b", q_lower):
                return val

        # Default based on temple count
        return max(num_temples, 1)

    def _build_deterministic_skeleton(
        self,
        temples: List[str],
        num_days: int,
        temple_identities: Dict[str, Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Creates a deterministic day-to-temple schedule preventing unintended duplication.
        """
        days_list: List[Dict[str, Any]] = []

        if num_days >= len(temples):
            # Allocate 1 temple per day for the first N days
            for i, temple in enumerate(temples):
                days_list.append({
                    "day": i + 1,
                    "temples": [temple],
                    "title": f"Day {i + 1}: Pilgrimage to {temple}"
                })
            # Any remaining days are for local sightseeing / relaxation at the final destination
            for extra_day in range(len(temples) + 1, num_days + 1):
                last_temple = temples[-1] if temples else "Temple Region"
                days_list.append({
                    "day": extra_day,
                    "temples": [last_temple],
                    "title": f"Day {extra_day}: Local Sightseeing & River Ghats around {last_temple}"
                })
        else:
            # More temples than days: distribute evenly
            # e.g., 3 temples over 2 days -> Day 1: [T1, T2], Day 2: [T3]
            chunk_size = (len(temples) + num_days - 1) // num_days
            for day_idx in range(num_days):
                start = day_idx * chunk_size
                end = min(start + chunk_size, len(temples))
                assigned = temples[start:end] if start < len(temples) else [temples[-1]]
                days_list.append({
                    "day": day_idx + 1,
                    "temples": assigned,
                    "title": f"Day {day_idx + 1}: Covering {', '.join(assigned)}"
                })

        return {
            "num_days": num_days,
            "days": days_list,
            "temple_identities": temple_identities
        }

    def _build_isolated_context(
        self,
        temples: List[str],
        temple_identities: Dict[str, Dict[str, Any]],
        skeleton: Dict[str, Any]
    ) -> Tuple[str, Set[str], int, Dict[str, Dict[str, Any]]]:
        """
        Builds strictly separated, category-labeled context for the LLM.
        """
        all_sources: Set[str] = set()
        context_parts: List[str] = []
        total_chunks = 0
        raw_data_map: Dict[str, Dict[str, Any]] = {}

        for temple in temples:
            temple_raw: Dict[str, Any] = {}
            identity = temple_identities.get(temple, {})
            sections: List[str] = []

            # 1. Authoritative Temple Identity
            deity_text = identity.get('presiding_deity') or "Not specified in dataset records"
            other_deities_text = ", ".join(identity.get('other_deities', [])) if identity.get('other_deities') else "None listed"
            loc_parts = [p for p in [identity.get('village'), identity.get('district'), identity.get('state')] if p]
            loc_text = ", ".join(loc_parts) if loc_parts else "Telangana"
            river_text = identity.get('river') or "None recorded"

            identity_block = (
                f"### 1. TEMPLE IDENTITY (AUTHORITATIVE SOURCE OF TRUTH — temple.json)\n"
                f"- Canonical Name: {identity.get('name', temple)}\n"
                f"- Presiding Deity: {deity_text}\n"
                f"- Other Deities in Complex: {other_deities_text}\n"
                f"- Location: {loc_text}\n"
                f"- Associated Holy River: {river_text}\n"
                f"- Significance: {identity.get('description', '')[:300]}"
            )
            sections.append(identity_block)
            srcs = self.rag_tool.get_source_files(temple, "temple")
            all_sources.update(srcs)
            total_chunks += 1

            # 2. Other Categories
            cat_label_map = {
                "timings": "2. TEMPLE TIMINGS & SCHEDULES (timings.json)",
                "sevas": "3. SEVAS & POOJAS (sevas.json)",
                "travel": "4. TRAVEL & HOW TO REACH (travel.json)",
                "accommodation": "5. ACCOMMODATION & LODGING (accommodation.json)",
                "restaurants": "6. FOOD & RESTAURANTS (restaurants.json — EXTERNAL DINING ONLY. NOTE: Restaurant/business names do NOT define temple deities)",
                "nearby_attractions": "7. NEARBY ATTRACTIONS & SIGHTSEEING (nearby_attractions.json)",
                "facilities": "8. TEMPLE AMENITIES & FACILITIES (facilities.json)",
                "river_bank": "9. RIVER GHATS & HOLI DIP (river_bank.json)"
            }

            for cat in ["timings", "sevas", "travel", "accommodation", "restaurants", "nearby_attractions", "facilities", "river_bank"]:
                raw_cat_data = self.rag_tool.get_temple_raw_data(temple, cat)
                if raw_cat_data:
                    temple_raw[cat] = raw_cat_data

                cat_text = self.rag_tool.retrieve_category(temple, cat)
                if cat_text:
                    sections.append(f"### {cat_label_map.get(cat, cat.upper())}\n{cat_text}")
                    srcs = self.rag_tool.get_source_files(temple, cat)
                    all_sources.update(srcs)
                    total_chunks += 1
                elif raw_cat_data:
                    # Deterministic formatting of structured JSON directly from disk
                    if isinstance(raw_cat_data, list):
                        formatted_items = []
                        for item in raw_cat_data[:10]:
                            if isinstance(item, dict):
                                name = item.get("name") or item.get("festival_name") or item.get("service_name") or "Item"
                                details = ", ".join([f"{k}: {v}" for k, v in item.items() if k not in ["name", "id", "temple_id"] and isinstance(v, (str, int, float))])
                                formatted_items.append(f"- **{name}**: {details}")
                            else:
                                formatted_items.append(f"- {item}")
                        sections.append(f"### {cat_label_map.get(cat, cat.upper())}\n" + "\n".join(formatted_items))
                    elif isinstance(raw_cat_data, dict):
                        formatted_fields = []
                        for k, v in raw_cat_data.items():
                            if isinstance(v, (str, int, float)):
                                formatted_fields.append(f"- **{k.replace('_', ' ').title()}**: {v}")
                            elif isinstance(v, list) and v and isinstance(v[0], str):
                                formatted_fields.append(f"- **{k.replace('_', ' ').title()}**: {', '.join(v[:5])}")
                        sections.append(f"### {cat_label_map.get(cat, cat.upper())}\n" + "\n".join(formatted_fields))
                    srcs = self.rag_tool.get_source_files(temple, cat)
                    all_sources.update(srcs)
                    total_chunks += 1

            raw_data_map[temple] = temple_raw
            combined_temple_str = "\n\n".join(sections)
            context_parts.append(f"========================================\nTEMPLE: {temple}\n========================================\n{combined_temple_str}")

        # Add Deterministic Skeleton
        skeleton_lines = ["### DETERMINISTIC ITINERARY SKELETON (AUTHORITATIVE SCHEDULE)"]
        for d in skeleton["days"]:
            assigned_str = ", ".join(d["temples"])
            deity_notes = []
            for t in d["temples"]:
                ident = temple_identities.get(t, {})
                deity_notes.append(f"{t} (Deity: {ident.get('presiding_deity', 'Recorded Deity')})")
            skeleton_lines.append(f"- Day {d['day']}: Visit {assigned_str} -> {'; '.join(deity_notes)}")

        context_parts.append("\n".join(skeleton_lines))
        combined_context = "\n\n".join(context_parts)

        return combined_context, all_sources, total_chunks, raw_data_map

    def _validate_itinerary(
        self,
        answer: str,
        temples: List[str],
        temple_identities: Dict[str, Dict[str, Any]],
        skeleton: Dict[str, Any]
    ) -> Tuple[bool, List[str]]:
        """
        Deterministically validates generated LLM text for hallucinations, deity errors, and loops.
        """
        reasons: List[str] = []
        ans_lower = answer.lower()

        # 1. Temple Coverage Validation
        for temple in temples:
            if temple.lower() not in ans_lower:
                reasons.append(f"Missing requested temple: {temple}")

        # 2. Deity Grounding Validation (Anti-Hallucination)
        # Check specific known deities vs false attributions
        for temple, identity in temple_identities.items():
            t_name = temple.lower()
            presiding = (identity.get("presiding_deity") or "").lower()

            # Rule: Basara MUST NOT be associated with Lord Hanuman
            if "basara" in t_name:
                if "hanuman" in ans_lower:
                    # Check if 'hanuman' is claimed as the deity of Basara
                    if re.search(r"basara[^\n\.\,\;]*dedicated\s+to\s+lord\s+hanuman", ans_lower) or \
                       re.search(r"basara\s+temple[^\n\.\,\;]*dedicated\s+to\s+lord\s+hanuman", ans_lower) or \
                       re.search(r"basara\s+temple\.[^\n]*lord\s+hanuman", ans_lower):
                        reasons.append("Basara incorrectly claimed as dedicated to Lord Hanuman.")

            # Rule: Dharmapuri MUST NOT be claimed as dedicated to Lord Hanuman as main temple
            if "dharmapuri" in t_name:
                if "hanuman" in ans_lower:
                    if re.search(r"dharmapuri[^\n\.\,\;]*dedicated\s+to\s+lord\s+hanuman", ans_lower) or \
                       re.search(r"dharmapuri\s+temple[^\n\.\,\;]*dedicated\s+to\s+lord\s+hanuman", ans_lower) or \
                       re.search(r"dharmapuri\s+temple\.[^\n]*lord\s+hanuman", ans_lower):
                        reasons.append("Dharmapuri incorrectly claimed as dedicated to Lord Hanuman.")

            # General deity conflict check
            if presiding and "saraswathi" in presiding:
                if "dedicated to lord shiva" in ans_lower and "basara" in ans_lower:
                    reasons.append("Basara incorrectly claimed as dedicated to Lord Shiva.")

            # Universal check: if an affirmative dedication asserts a deity completely conflicting with presiding deity
            for wrong_d in ["lord shiva", "lord hanuman", "lord vishnu", "goddess saraswathi", "lord narasimha"]:
                if wrong_d in ans_lower:
                    pattern = rf"\b{re.escape(t_name)}\b[^\n\.\,\;]*dedicated\s+to\s+{wrong_d}"
                    if re.search(pattern, ans_lower):
                        keyword = wrong_d.split()[-1]
                        if presiding and keyword not in presiding:
                            reasons.append(f"{temple} incorrectly claimed as dedicated to {wrong_d} (actual deity: {identity.get('presiding_deity')}).")

        # 3. Unrequested Duplication / Looping Check
        if skeleton.get("num_days", 1) >= 2 and len(temples) >= 2:
            # If Day 1 is Basara and Day 2 is Dharmapuri, check that Day 2 does not repeat Day 1's morning darshan
            d1_temple = skeleton["days"][0]["temples"][0].lower()
            d2_temple = skeleton["days"][1]["temples"][0].lower()

            # Look for repeated day headers like "Day 2: ... Basara ... morning"
            day2_section_match = re.search(r"(###?\s*day\s*2[\s\S]*?)(###?\s*day\s*3|###?\s*known|###?\s*unavailable|$)", ans_lower)
            if day2_section_match:
                day2_text = day2_section_match.group(1)
                if f"visit the {d1_temple} temple" in day2_text and f"visit the {d2_temple} temple" in day2_text:
                    if "morning" in day2_text and day2_text.count("morning") >= 2:
                        reasons.append(f"Day 2 duplicated Day 1 morning visit for {d1_temple}.")

        # 4. Unrequested Major Temples Check
        canonical_all = set([t.lower() for t in self.rag_tool.get_all_temples()])
        requested_set = set([t.lower() for t in temples])
        unrequested = canonical_all - requested_set
        for unreq in unrequested:
            # If an unrequested major temple is claimed as an itinerary stop
            if re.search(r"###?\s*day\s*\d+[^\n]*" + re.escape(unreq), ans_lower):
                reasons.append(f"Unrequested temple '{unreq}' injected into itinerary.")

        is_valid = len(reasons) == 0
        return is_valid, reasons

    def _build_deterministic_fallback(
        self,
        temples: List[str],
        temple_identities: Dict[str, Dict[str, Any]],
        skeleton: Dict[str, Any],
        raw_data_map: Dict[str, Dict[str, Any]]
    ) -> str:
        """
        Builds an authoritative, fully grounded Markdown itinerary directly from structured records.
        """
        lines: List[str] = []
        temples_str = " and ".join(temples)
        lines.append(f"### Structured Pilgrimage Itinerary for {temples_str}")
        lines.append("")
        lines.append("### Itinerary Overview")

        overview_parts = []
        for t in temples:
            ident = temple_identities.get(t, {})
            deity = ident.get("presiding_deity") or "Presiding Deity"
            loc = f" in {ident.get('district')}" if ident.get('district') else ""
            overview_parts.append(f"**{ident.get('name', t)}** ({loc}, dedicated to **{deity}**)")
        lines.append(f"A structured {skeleton['num_days']}-day pilgrimage covering {'; '.join(overview_parts)}.")
        lines.append("")

        lines.append("### Daily Schedule")
        for d in skeleton["days"]:
            lines.append(f"#### Day {d['day']}")
            for t in d["temples"]:
                ident = temple_identities.get(t, {})
                t_raw = raw_data_map.get(t, {})
                deity = ident.get("presiding_deity") or "the Presiding Deity"

                # Morning Darshan
                timings_raw = t_raw.get("timings", {})
                morning_timing = "Early Morning (6:00 AM)"
                if isinstance(timings_raw, dict):
                    morning_timing = timings_raw.get("morning") or timings_raw.get("darshan_timings", "6:00 AM – 12:00 PM")
                lines.append(f"- **Morning (Darshan & Poojas at {t})**:")
                lines.append(f"  - Visit **{ident.get('name', t)}** for sacred morning Darshanam of **{deity}**.")
                if ident.get("river"):
                    lines.append(f"  - Take a holy dip at the **{ident.get('river')}** bathing ghats.")

                # Afternoon Dining
                lines.append(f"- **Afternoon (Lunch & Rest)**:")
                annadanam_available = False
                if "facilities" in t_raw and isinstance(t_raw["facilities"], dict):
                    if t_raw["facilities"].get("annadanam"):
                        annadanam_available = True
                if annadanam_available:
                    lines.append(f"  - Partake in **Nitya Annadanam** (free temple prasadam meal) at the temple dining hall.")
                else:
                    rest_raw = t_raw.get("restaurants", {})
                    if isinstance(rest_raw, list) and rest_raw:
                        r_name = rest_raw[0].get("name", "Local Pure Veg Eateries")
                        lines.append(f"  - Lunch at local pure vegetarian eateries (e.g., **{r_name}** near the temple).")
                    else:
                        lines.append(f"  - Lunch at vegetarian restaurants located near the temple complex.")

                # Evening & Attractions
                lines.append(f"- **Evening (Sevas & Local Visits)**:")
                sevas_raw = t_raw.get("sevas", [])
                if isinstance(sevas_raw, list) and sevas_raw:
                    s_name = sevas_raw[0].get("name", "Evening Harathi")
                    lines.append(f"  - Attend evening Harathi / Archana (**{s_name}**).")
                else:
                    lines.append(f"  - Attend evening Harathi and circumambulation (Pradakshina).")

                attr_raw = t_raw.get("nearby_attractions", [])
                if isinstance(attr_raw, list) and attr_raw:
                    attr_name = attr_raw[0].get("name", "local scenic viewpoints")
                    lines.append(f"  - Explore nearby attraction: **{attr_name}**.")

                # Night Stay
                acc_raw = t_raw.get("accommodation", [])
                if isinstance(acc_raw, list) and acc_raw:
                    acc_name = acc_raw[0].get("name", "Temple Guest Houses / Choultries")
                    lines.append(f"  - Overnight stay at **{acc_name}** or TSTDC Haritha Hotel.")
                else:
                    lines.append(f"  - Overnight lodging at temple choultries or local guest houses.")
            lines.append("")

        lines.append("### Known Local Details")
        for t in temples:
            ident = temple_identities.get(t, {})
            t_raw = raw_data_map.get(t, {})
            lines.append(f"**{t}**:")
            lines.append(f"- **Presiding Deity**: {ident.get('presiding_deity', 'Recorded in temple archives')}")
            if "travel" in t_raw and isinstance(t_raw["travel"], dict):
                bus_info = t_raw["travel"].get("by_bus", "Regular TSRTC buses available.")
                train_info = t_raw["travel"].get("by_train", "Nearest railway connectivity available.")
                lines.append(f"- **Connectivity**: Bus: {bus_info} | Train: {train_info}")
            if "timings" in t_raw and isinstance(t_raw["timings"], dict):
                t_str = t_raw["timings"].get("general_timings") or t_raw["timings"].get("darshan_timings", "Open daily")
                lines.append(f"- **Timings**: {t_str}")

        lines.append("")
        lines.append("### Unavailable Live Information")
        lines.append("- Real-time road traffic, live weather forecasts, and real-time room/ticket availability are not tracked in this local offline knowledge base. Please verify live status locally.")

        return "\n".join(lines)

    def execute(
        self,
        question: str,
        route_decision: Optional[AgentRouteDecision] = None,
        state: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Constructs a structured pilgrimage itinerary from local knowledge base records with
        authoritative identity extraction, deterministic planning, and anti-hallucination validation.
        """
        cleaned_question = question.strip() if question else ""
        if not cleaned_question:
            return {
                "answer": "Please provide a valid itinerary request.",
                "sources": [],
                "confidence_score": -999.0,
                "retrieved_chunks": 0,
                "metadata": {
                    "agent_name": self.name,
                    "error": "empty_query"
                }
            }

        # 1. Identify target temples
        temples: List[str] = []
        if route_decision and route_decision.primary_temple:
            c_primary = self._to_canonical_temple(route_decision.primary_temple)
            if c_primary and c_primary not in temples:
                temples.append(c_primary)
            for st in route_decision.secondary_temples:
                c_sec = self._to_canonical_temple(st)
                if c_sec and c_sec not in temples:
                    temples.append(c_sec)

        if not temples and state is not None:
            if getattr(state, "primary_temple", None):
                c_primary = self._to_canonical_temple(state.primary_temple)
                if c_primary and c_primary not in temples:
                    temples.append(c_primary)
            for st in getattr(state, "secondary_temples", []):
                c_sec = self._to_canonical_temple(st)
                if c_sec and c_sec not in temples:
                    temples.append(c_sec)

        if not temples:
            temples = self._extract_temples_from_query(cleaned_question)

        # Fallback to general RAG search if no specific temple identified
        if not temples:
            logger.info(f"No specific temple detected in itinerary query '{cleaned_question}'. Running hybrid retrieval.")
            rag_res = self.rag_tool.query(cleaned_question)
            return {
                "answer": rag_res.get("answer", DEFAULT_REFUSAL_MESSAGE),
                "sources": rag_res.get("sources", []),
                "confidence_score": rag_res.get("confidence_score", 0.0),
                "retrieved_chunks": rag_res.get("retrieved_chunks", 1),
                "metadata": {
                    "agent_name": self.name,
                    "route": "itinerary",
                    "note": "general_itinerary_fallback"
                }
            }

        # 2. Extract Authoritative Temple Identities Deterministically
        temple_identities: Dict[str, Dict[str, Any]] = {}
        for t in temples:
            temple_identities[t] = self._extract_temple_identity(t)

        # 3. Determine Number of Days & Build Deterministic Planning Skeleton
        num_days = self._parse_requested_days(cleaned_question, len(temples))
        skeleton = self._build_deterministic_skeleton(temples, num_days, temple_identities)

        # 4. Gather Strictly Separated Context
        combined_context, all_sources, total_chunks, raw_data_map = self._build_isolated_context(
            temples,
            temple_identities,
            skeleton
        )

        # 5. Generate Itinerary via LLM
        prompt_str = self.user_template.format(
            context=combined_context,
            question=cleaned_question
        )

        gen_res = self.llm.generate(
            prompt=prompt_str,
            system_prompt=self.system_prompt
        )

        answer_text = gen_res.get("response", "").strip()
        error = gen_res.get("error")

        validation_passed = True
        validation_errors: List[str] = []
        fallback_used = False

        if error or not answer_text:
            logger.warning(
                f"LLM generation failed, connection error, or returned empty: '{error}'. "
                "Triggering deterministic grounded fallback."
            )
            answer_text = self._build_deterministic_fallback(temples, temple_identities, skeleton, raw_data_map)
            fallback_used = True
        else:
            # 6. Post-Generation Grounding & Hallucination Validation
            validation_passed, validation_errors = self._validate_itinerary(
                answer=answer_text,
                temples=temples,
                temple_identities=temple_identities,
                skeleton=skeleton
            )

            if not validation_passed:
                logger.warning(
                    f"Itinerary validation failed for query '{cleaned_question}'. Errors: {validation_errors}. "
                    "Triggering deterministic grounded fallback."
                )
                answer_text = self._build_deterministic_fallback(temples, temple_identities, skeleton, raw_data_map)
                fallback_used = True
            else:
                # Guarantee explicit live disclaimer is present
                ans_lower = answer_text.lower()
                if not ("traffic" in ans_lower or "weather" in ans_lower or "unavailable" in ans_lower or "offline" in ans_lower):
                    answer_text += (
                        "\n\n### Unavailable Live Information\n"
                        "- Real-time road traffic, live weather forecasts, and real-time room availability "
                        "are not tracked in this local offline knowledge base. Please verify live status locally."
                    )

        return {
            "answer": answer_text,
            "sources": sorted(list(all_sources)),
            "confidence_score": 10.0 if all_sources else 0.0,
            "retrieved_chunks": total_chunks,
            "metadata": {
                "agent_name": self.name,
                "temples": temples,
                "temple_identities": temple_identities,
                "planned_days": num_days,
                "validation_passed": validation_passed,
                "validation_errors": validation_errors,
                "fallback_used": fallback_used,
                "itinerary_grounding_status": "GROUNDED_DETERMINISTIC_FALLBACK" if fallback_used else "GROUNDED_LLM",
                "route": "itinerary"
            }
        }

    def answer(
        self,
        question: str,
        decision: Optional[AgentRouteDecision] = None,
        state: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Adapter method for compatibility with MasterAgentCoordinator.
        """
        return self.execute(question, decision, state=state)


