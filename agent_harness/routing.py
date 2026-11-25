from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Iterable


SKILL_FEATURES = (
    "planning",
    "reasoning",
    "terminal",
    "file_operations",
    "debugging",
    "retrieval",
    "verification",
    "safety",
    "data_processing",
    "networking",
    "coding",
    "long_context",
    "structured_output",
    "tool_calling",
)

_SKILL_TERMS: dict[str, tuple[str, ...]] = {
    "planning": ("plan", "steps", "sequence", "workflow", "decompose", "strategy"),
    "reasoning": ("why", "how", "analyze", "compare", "evaluate", "infer", "diagnose"),
    "terminal": ("bash", "shell", "command", "execute", "run", "process", "port", "server"),
    "file_operations": ("file", "read", "write", "edit", "create", "copy", "move", "directory", "folder"),
    "debugging": ("bug", "error", "fix", "debug", "failure", "traceback", "troubleshoot"),
    "retrieval": ("search", "find", "retrieve", "lookup", "grep", "query", "catalog"),
    "verification": ("verify", "check", "validate", "test", "confirm", "criteria", "expected"),
    "safety": ("safe", "blocked", "permission", "secret", "credential", "destructive", "network"),
    "data_processing": ("csv", "json", "data", "parse", "transform", "aggregate", "report"),
    "networking": ("http", "url", "api", "socket", "curl", "wget", "listen", "port"),
    "coding": ("python", "script", "code", "function", "module", "test", "repository"),
    "long_context": ("long", "history", "context", "conversation", "state", "memory"),
    "structured_output": ("json", "xml", "yaml", "schema", "format", "structured"),
    "tool_calling": ("tool", "function", "call", "argument", "parameter", "tool_call"),
}

_TERM_RE = re.compile(r"[a-z0-9_]+")


def extract_skills(text: str) -> tuple[str, ...]:
    tokens = set(_TERM_RE.findall(text.lower()))
    skills: list[str] = []
    for skill, terms in _SKILL_TERMS.items():
        if any(term in tokens for term in terms):
            skills.append(skill)
    return tuple(skills)


def vectorize_skills(skills: Iterable[str]) -> tuple[float, ...]:
    selected = set(skills)
    return tuple(1.0 if feature in selected else 0.0 for feature in SKILL_FEATURES)


def cosine_similarity(left: Iterable[float], right: Iterable[float]) -> float:
    a = list(left)
    b = list(right)
    if len(a) != len(b):
        raise ValueError("vectors must have the same dimension")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


@dataclass(frozen=True)
class CandidateProfile:
    name: str
    skills: tuple[str, ...] = ()
    tools: tuple[str, ...] = ("bash", "read", "write", "edit", "list")
    parser: str = "native"
    role: str = "agent"
    model: str = ""
    endpoint: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    health: float = 1.0
    capacity: float = 1.0
    latency_seconds: float = 0.0

    def vector(self) -> tuple[float, ...]:
        return vectorize_skills(self.skills)


@dataclass(frozen=True)
class RouteScore:
    candidate: CandidateProfile
    score: float
    skill_match: float
    health: float
    capacity: float
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate": self.candidate.name,
            "score": round(self.score, 6),
            "skill_match": round(self.skill_match, 6),
            "health": self.health,
            "capacity": self.capacity,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class RoutingDecision:
    prompt: str
    task_vector: tuple[float, ...]
    selected: CandidateProfile | None
    ranked: tuple[RouteScore, ...]
    required_skills: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "prompt": self.prompt,
            "required_skills": list(self.required_skills),
            "selected": self.selected.name if self.selected else None,
            "ranked": [score.to_dict() for score in self.ranked],
        }


class VectorRouter:
    def __init__(
        self,
        candidates: Iterable[CandidateProfile],
        *,
        fallback: CandidateProfile | str | None = None,
        allow_unmatched: bool = False,
    ) -> None:
        self.candidates = tuple(candidates)
        if not self.candidates:
            raise ValueError("at least one routing candidate is required")
        if isinstance(fallback, str):
            matches = [candidate for candidate in self.candidates if candidate.name == fallback]
            if not matches:
                raise ValueError(f"unknown fallback candidate: {fallback}")
            fallback = matches[0]
        self.fallback = fallback or (self.candidates[0] if not allow_unmatched else None)
        self.allow_unmatched = allow_unmatched

    def route(
        self,
        prompt: str,
        *,
        required_skills: Iterable[str] = (),
        top_k: int = 3,
    ) -> RoutingDecision:
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        detected_skills = tuple(extract_skills(prompt))
        selected_skills = tuple(required_skills) if required_skills else detected_skills
        task_vector = vectorize_skills(selected_skills)
        scores: list[RouteScore] = []
        for candidate in self.candidates:
            skill_match = cosine_similarity(task_vector, candidate.vector())
            health = max(0.0, min(1.0, candidate.health))
            capacity = max(0.0, min(1.0, candidate.capacity))
            latency_penalty = 1.0 / (1.0 + max(0.0, candidate.latency_seconds) / 60.0)
            score = skill_match * health * capacity * latency_penalty
            reasons = [
                f"skill_match={skill_match:.3f}",
                f"health={health:.3f}",
                f"capacity={capacity:.3f}",
            ]
            if candidate.latency_seconds:
                reasons.append(f"latency_penalty={latency_penalty:.3f}")
            scores.append(
                RouteScore(
                    candidate=candidate,
                    score=score,
                    skill_match=skill_match,
                    health=health,
                    capacity=capacity,
                    reasons=tuple(reasons),
                )
            )
        scores.sort(key=lambda item: (-item.score, item.candidate.name))
        ranked = tuple(scores[: max(1, top_k)])
        selected_score = ranked[0] if ranked and ranked[0].score > 0 else None
        selected = selected_score.candidate if selected_score else self.fallback
        if selected is None and not self.allow_unmatched:
            selected = self.candidates[0]
        return RoutingDecision(
            prompt=prompt,
            task_vector=task_vector,
            selected=selected,
            ranked=ranked,
            required_skills=selected_skills,
        )


def default_candidates() -> tuple[CandidateProfile, ...]:
    return (
        CandidateProfile(
            name="minicpm5-x1-370",
            skills=("terminal", "file_operations", "tool_calling", "verification"),
            parser="minicpm5",
            role="executor",
            model="minicpm5-2b",
            endpoint="http://100.64.43.123:1234/v1",
            metadata={"node": "x1-370", "backend": "dflash", "quantization": "fp16"},
        ),
        CandidateProfile(
            name="minicpm5-local-tunnel",
            skills=("terminal", "file_operations", "tool_calling", "verification"),
            parser="minicpm5",
            role="executor",
            model="minicpm5-2b",
            endpoint="http://127.0.0.1:1235/v1",
            metadata={"node": "x1-370", "transport": "ssh-tunnel"},
        ),
        CandidateProfile(
            name="vibethinker",
            skills=("planning", "reasoning", "verification", "long_context"),
            parser="native",
            role="reasoner",
            model="VibeThinker-3B",
            endpoint="http://127.0.0.1:1234/v1",
        ),
        CandidateProfile(
            name="lfm25",
            skills=("terminal", "file_operations", "tool_calling"),
            parser="lfm25",
            role="executor",
            model="lfm2.5-1.2b-instruct",
        ),
        CandidateProfile(
            name="refinedtoolcallv5",
            skills=("terminal", "file_operations", "tool_calling", "structured_output"),
            parser="refined",
            role="executor",
            model="RefinedToolCallV5-3b",
        ),
    )


__all__ = [
    "CandidateProfile",
    "RouteScore",
    "RoutingDecision",
    "SKILL_FEATURES",
    "VectorRouter",
    "cosine_similarity",
    "default_candidates",
    "extract_skills",
    "vectorize_skills",
]
