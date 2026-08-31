import re
import time
import logging
import threading
from dataclasses import dataclass, field
from typing import List, Optional, Tuple, Dict
from collections import OrderedDict

logger = logging.getLogger(__name__)

# Canonical temple ontology names for quick explicit mention check
KNOWN_TEMPLES = [
    "Basara", "Dharmapuri", "Yadadri", "Vemulavada", "Kaleshwaram",
    "Bhadrachalam", "Kondagattu", "Komuravelli", "Alampur",
    "Ramappa", "Thousand Pillar", "Ujjaini Mahakali", "Bhadrakali",
    "Keesaragutta", "Surendrapuri", "Kolankupaka", "Chilkur Balaji",
    "Birla Mandir", "Sanghi", "Jubilee Hills Peddamma"
]

@dataclass
class ConversationTurn:
    """Represents a single conversational turn within a session."""
    question: str
    answer: str
    primary_temple: Optional[str] = None
    secondary_temples: List[str] = field(default_factory=list)
    categories: List[str] = field(default_factory=list)
    route: Optional[str] = None
    timestamp: float = field(default_factory=time.time)


class ConversationMemoryManager:
    """
    Lightweight, thread-safe, deterministic in-memory conversation store with
    TTL eviction, LRU session pruning, and rule-based zero-LLM anaphora resolution.
    """

    def __init__(
        self,
        ttl_seconds: int = 1800,
        max_sessions: int = 1000,
        max_turns_per_session: int = 10,
    ):
        self.ttl_seconds = ttl_seconds
        self.max_sessions = max_sessions
        self.max_turns_per_session = max_turns_per_session
        
        # OrderedDict for LRU: session_id -> list[ConversationTurn]
        self._sessions: OrderedDict[str, List[ConversationTurn]] = OrderedDict()
        # session_id -> last_activity_timestamp
        self._last_active: Dict[str, float] = {}
        self._lock = threading.Lock()

        # Regex patterns for deterministic anaphora resolution
        self._anaphora_patterns = [
            (re.compile(r"\b(its|it's)\b", re.IGNORECASE), "possessive"),
            (re.compile(r"\b(it)\b", re.IGNORECASE), "subject"),
            (re.compile(r"\b(there)\b", re.IGNORECASE), "locative"),
            (re.compile(r"\b(that\s+temple|the\s+temple|this\s+temple)\b", re.IGNORECASE), "nominal"),
            (re.compile(r"\b(their)\b", re.IGNORECASE), "plural_possessive"),
            (re.compile(r"\b(them|both(\s+temples)?)\b", re.IGNORECASE), "plural_objective"),
        ]

        # Targeted implicit follow-up triggers for entity/service queries without explicit pronouns
        self._implicit_attribute_patterns = [
            re.compile(r"\b(accomodations?|accommodations?|hotels?|rooms?|lodging|lodges?|guest\s*houses?|places\s+to\s+stay)\b", re.IGNORECASE),
            re.compile(r"\b(sevas?|poojas?|pujas?|darshanam?|darshan|abhishekam|archana|ticket\s*costs?|prices?|rates?|fees?)\b", re.IGNORECASE),

            re.compile(r"\b(timings?|schedule|opening\s*hours?|closing\s*time|slots?)\b", re.IGNORECASE),
            re.compile(r"\b(restaurants?|food|meals?|annadanam|prasadam|tiffin|eateries|places\s+to\s+eat)\b", re.IGNORECASE),
            re.compile(r"\b(nearby(\s+attractions?)?|places\s+to\s+visit|attractions?|surroundings?)\b", re.IGNORECASE),
            re.compile(r"\b(how\s+to\s+reach|travel|bus|train|nearest\s+railway|airport|distance|transport|route)\b", re.IGNORECASE),
            re.compile(r"\b(rules?|dress\s*code|dos\s*and\s*don'?ts?|guidelines?)\b", re.IGNORECASE),
            re.compile(r"\b(phone\s*numbers?|contacts?|emergency|helpline)\b", re.IGNORECASE),
            re.compile(r"\b(wheelchairs?|disabilit(y|ies)|ramps?|elderly|lifts?|special\s+needs?)\b", re.IGNORECASE),
        ]

    def _cleanup_expired_locked(self, now: float) -> None:

        """Evicts expired sessions based on TTL (called while holding lock)."""
        expired_sessions = [
            sid for sid, last_t in self._last_active.items()
            if (now - last_t) > self.ttl_seconds
        ]
        for sid in expired_sessions:
            self._sessions.pop(sid, None)
            self._last_active.pop(sid, None)

    def cleanup_expired_sessions(self) -> int:
        """Public method to clean up expired sessions. Returns number of purged sessions."""
        with self._lock:
            before = len(self._sessions)
            self._cleanup_expired_locked(time.time())
            return before - len(self._sessions)

    def get_session(self, session_id: str) -> List[ConversationTurn]:
        """Retrieves all turns for a session if not expired, moving it to MRU."""
        if not session_id:
            return []
        now = time.time()
        with self._lock:
            self._cleanup_expired_locked(now)
            if session_id not in self._sessions:
                return []
            self._sessions.move_to_end(session_id)
            self._last_active[session_id] = now
            return list(self._sessions[session_id])

    def add_turn(
        self,
        session_id: str,
        question: str,
        answer: str,
        primary_temple: Optional[str] = None,
        secondary_temples: Optional[List[str]] = None,
        categories: Optional[List[str]] = None,
        route: Optional[str] = None,
    ) -> None:
        """Appends a new conversation turn to the specified session."""
        if not session_id:
            return
        now = time.time()
        turn = ConversationTurn(
            question=question,
            answer=answer,
            primary_temple=primary_temple,
            secondary_temples=list(secondary_temples) if secondary_temples else [],
            categories=list(categories) if categories else [],
            route=route,
            timestamp=now
        )
        with self._lock:
            self._cleanup_expired_locked(now)
            if session_id in self._sessions:
                self._sessions.move_to_end(session_id)
            else:
                # LRU capacity eviction if max_sessions reached
                while len(self._sessions) >= self.max_sessions:
                    oldest_sid, _ = self._sessions.popitem(last=False)
                    self._last_active.pop(oldest_sid, None)
                self._sessions[session_id] = []

            turns = self._sessions[session_id]
            turns.append(turn)
            # Bound turns per session
            if len(turns) > self.max_turns_per_session:
                self._sessions[session_id] = turns[-self.max_turns_per_session:]
            self._last_active[session_id] = now

    def get_recent_turns(self, session_id: str, limit: int = 10) -> List[ConversationTurn]:
        """Returns the most recent N turns for a session."""
        turns = self.get_session(session_id)
        return turns[-limit:] if turns else []

    def get_active_temple(self, session_id: str) -> Tuple[Optional[str], List[str]]:
        """
        Returns (primary_temple, secondary_temples) from the most recent turn
        in the session that has temple context.
        """
        turns = self.get_session(session_id)
        for turn in reversed(turns):
            if turn.primary_temple or turn.secondary_temples:
                return turn.primary_temple, list(turn.secondary_temples)
        return None, []

    def clear_session(self, session_id: str) -> None:
        """Explicitly deletes a session."""
        if not session_id:
            return
        with self._lock:
            self._sessions.pop(session_id, None)
            self._last_active.pop(session_id, None)

    def _has_explicit_temple(self, query: str) -> bool:
        """Checks if the query already explicitly mentions a known temple."""
        q_lower = query.lower()
        for temple in KNOWN_TEMPLES:
            # Word boundary check for temple name
            pattern = rf"\b{re.escape(temple.lower())}\b"
            if re.search(pattern, q_lower):
                return True
        return False

    def _is_explicit_cross_temple_query(self, query: str) -> bool:
        """Checks if the query is explicitly asking across multiple/all temples or comparison."""
        q_lower = query.lower()
        cross_patterns = [
            r"\bwhich\s+temples?\b",
            r"\ball\s+temples?\b",
            r"\blist\s+all\s+temples?\b",
            r"\bevery\s+temple\b",
            r"\btemples\s+in\s+telangana\b",
            r"\bacross\s+(all\s+)?temples?\b",
            r"\bcompare\b",
        ]
        return any(re.search(pat, q_lower) for pat in cross_patterns)

    def resolve_anaphora(
        self,
        query: str,
        session_id: Optional[str]
    ) -> Tuple[str, Optional[str], List[str]]:
        """
        Deterministically resolves pronouns, references, and implicit follow-up queries
        using active session memory.
        Returns: (resolved_query, primary_temple, secondary_temples)
        """
        cleaned = query.strip() if query else ""
        if not cleaned or not session_id:
            return cleaned, None, []

        try:
            # Rule 1: Explicit temple names always win and take precedence
            if self._has_explicit_temple(cleaned):
                return cleaned, None, []

            # Retrieve active temple context
            primary_temple, secondary_temples = self.get_active_temple(session_id)
            if not primary_temple and not secondary_temples:
                # No previous temple context
                return cleaned, None, []

            # Rule 2: Explicit cross-temple / aggregation queries should not be constrained to single temple
            if self._is_explicit_cross_temple_query(cleaned):
                return cleaned, None, []

            # Check if query has explicit anaphoric triggers
            has_anaphora = False
            for pattern, _ in self._anaphora_patterns:
                if pattern.search(cleaned):
                    has_anaphora = True
                    break

            resolved = cleaned

            if has_anaphora:
                # Multi-temple context resolution
                if secondary_temples and primary_temple:
                    temples_str = f"{primary_temple} and {', '.join(secondary_temples)}" if len(secondary_temples) > 1 else f"{primary_temple} and {secondary_temples[0]}"
                    
                    # Check plural references first
                    if re.search(r"\btheir\b", resolved, re.IGNORECASE):
                        resolved = re.sub(r"\btheir\b", f"{temples_str}'s", resolved, flags=re.IGNORECASE)
                    if re.search(r"\b(them|both(\s+temples)?)\b", resolved, re.IGNORECASE):
                        resolved = re.sub(r"\b(them|both(\s+temples)?)\b", temples_str, resolved, flags=re.IGNORECASE)
                    
                    # Single pronoun fallback for multi-temple (replace with multi-temple representation)
                    if re.search(r"\b(its|it's)\b", resolved, re.IGNORECASE):
                        resolved = re.sub(r"\b(its|it's)\b", f"{temples_str}'s", resolved, flags=re.IGNORECASE)
                    if re.search(r"\b(it|that\s+temple|the\s+temple|this\s+temple)\b", resolved, re.IGNORECASE):
                        resolved = re.sub(r"\b(it|that\s+temple|the\s+temple|this\s+temple)\b", temples_str, resolved, flags=re.IGNORECASE)
                    if re.search(r"\bthere\b", resolved, re.IGNORECASE):
                        resolved = re.sub(r"\bthere\b", f"at {temples_str}", resolved, flags=re.IGNORECASE)

                    return resolved, primary_temple, secondary_temples

                # Single-temple context resolution
                if primary_temple:
                    # 1. Possessive "its" / "it's" -> "Dharmapuri's"
                    resolved = re.sub(r"\b(its|it's)\b", f"{primary_temple}'s", resolved, flags=re.IGNORECASE)
                    # 2. Locative "there" -> "at Dharmapuri"
                    resolved = re.sub(r"\bthere\b", f"at {primary_temple}", resolved, flags=re.IGNORECASE)
                    # 3. Nominal references "that temple", "the temple", "this temple" -> "Dharmapuri"
                    resolved = re.sub(r"\b(that\s+temple|the\s+temple|this\s+temple)\b", primary_temple, resolved, flags=re.IGNORECASE)
                    # 4. Subject pronoun "it" -> "Dharmapuri"
                    resolved = re.sub(r"\bit\b", primary_temple, resolved, flags=re.IGNORECASE)

                    return resolved, primary_temple, []

            # Check if query matches targeted implicit attribute patterns (e.g. "give me list of accomodations", "hotels nearby")
            matches_implicit_attr = any(pat.search(cleaned) for pat in self._implicit_attribute_patterns)
            if matches_implicit_attr:
                if primary_temple and not secondary_temples:
                    resolved = f"{cleaned} at {primary_temple}"
                    return resolved, primary_temple, []
                elif primary_temple and secondary_temples:
                    temples_str = f"{primary_temple} and {', '.join(secondary_temples)}" if len(secondary_temples) > 1 else f"{primary_temple} and {secondary_temples[0]}"
                    resolved = f"{cleaned} for {temples_str}"
                    return resolved, primary_temple, secondary_temples

            return cleaned, primary_temple, secondary_temples


        except Exception as e:
            logger.error(f"Error resolving anaphora for query '{query}' in session '{session_id}': {e}")
            # Fallback cleanly to original query on any failure
            return cleaned, None, []

