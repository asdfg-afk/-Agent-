from __future__ import annotations

from operator import add
from typing import Annotated, Literal, TypedDict


Dimension = Literal[
    "accuracy",
    "helpfulness",
    "tone",
    "hallucination_risk",
    "reference_alignment",
]

QUALITY_LEVELS = {"excellent", "good", "needs_improvement", "poor", "error"}

DEFAULT_WEIGHTS: dict[str, int] = {
    "accuracy": 25,
    "helpfulness": 30,
    "tone": 15,
    "hallucination_risk": 20,
    "reference_alignment": 10,
}

AGENT_DIMENSIONS: dict[str, str] = {
    "accuracy_agent": "accuracy",
    "helpfulness_agent": "helpfulness",
    "tone_agent": "tone",
    "hallucination_risk_agent": "hallucination_risk",
    "reference_alignment_agent": "reference_alignment",
}


class EvalCase(TypedDict):
    id: str
    user_question: str
    auto_reply: str
    human_reference: str
    annotator_notes: str


class AgentScore(TypedDict):
    agent: str
    dimension: str
    score: int
    confidence: float
    reason: str
    evidence: list[str]
    risk_flags: list[str]


class AgentError(TypedDict):
    agent: str
    dimension: str
    error: str


class CaseFinalResult(TypedDict, total=False):
    id: str
    user_question: str
    auto_reply: str
    final_score: float | None
    quality_level: str
    dimension_scores: dict[str, int]
    strengths: list[str]
    main_issues: list[str]
    improvement_suggestion: str
    agent_disagreements: list[str]
    agent_scores: list[AgentScore]
    agent_errors: list[AgentError]
    needs_human_review: bool


class EvalState(TypedDict, total=False):
    case: EvalCase
    criteria: dict
    agent_scores: Annotated[list[AgentScore], add]
    agent_errors: Annotated[list[AgentError], add]
    final_result: CaseFinalResult


class SchemaValidationError(ValueError):
    pass


def require_json_object(value: object, label: str) -> dict:
    if not isinstance(value, dict):
        raise SchemaValidationError(f"{label} must be a JSON object.")
    return value


def validate_score(value: object, label: str = "score") -> int:
    if isinstance(value, bool):
        raise SchemaValidationError(f"{label} must be an integer from 1 to 5.")
    try:
        score = int(value)
    except (TypeError, ValueError) as exc:
        raise SchemaValidationError(f"{label} must be an integer from 1 to 5.") from exc
    if score < 1 or score > 5:
        raise SchemaValidationError(f"{label} must be in range 1..5.")
    return score


def validate_confidence(value: object) -> float:
    try:
        confidence = float(value)
    except (TypeError, ValueError) as exc:
        raise SchemaValidationError("confidence must be a number from 0 to 1.") from exc
    if confidence < 0 or confidence > 1:
        raise SchemaValidationError("confidence must be in range 0..1.")
    return confidence


def as_str_list(value: object, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise SchemaValidationError(f"{label} must be a list.")
    return [str(item) for item in value]


def normalize_agent_score(raw: dict, agent_name: str, dimension: str) -> AgentScore:
    data = require_json_object(raw, agent_name)
    reason = str(data.get("reason", "")).strip()
    if not reason:
        raise SchemaValidationError(f"{agent_name}.reason cannot be empty.")

    evidence = as_str_list(data.get("evidence", []), "evidence")
    if not evidence:
        raise SchemaValidationError(f"{agent_name}.evidence must contain at least one item.")

    return {
        "agent": agent_name,
        "dimension": dimension,
        "score": validate_score(data.get("score")),
        "confidence": validate_confidence(data.get("confidence", 0.0)),
        "reason": reason,
        "evidence": evidence,
        "risk_flags": as_str_list(data.get("risk_flags", []), "risk_flags"),
    }


def calculate_weighted_score(dimension_scores: dict[str, int], weights: dict[str, int] | None = None) -> float | None:
    active_weights = weights or DEFAULT_WEIGHTS
    missing = [dimension for dimension in active_weights if dimension not in dimension_scores]
    if missing:
        return None
    total = 0.0
    for dimension, weight in active_weights.items():
        total += dimension_scores[dimension] / 5 * weight
    return round(total, 2)


def quality_level(score: float | None, dimension_scores: dict[str, int]) -> str:
    if score is None:
        return "error"

    if dimension_scores.get("accuracy", 5) <= 2:
        return "poor"
    if dimension_scores.get("hallucination_risk", 5) <= 2:
        return "poor"

    if score >= 85:
        level = "excellent"
    elif score >= 75:
        level = "good"
    elif score >= 60:
        level = "needs_improvement"
    else:
        level = "poor"

    if dimension_scores.get("hallucination_risk") == 3 and level in {"excellent", "good"}:
        return "needs_improvement"
    if (
        dimension_scores.get("helpfulness", 5) <= 2
        and dimension_scores.get("reference_alignment", 5) <= 2
        and level in {"excellent", "good"}
    ):
        return "needs_improvement"
    return level


def normalize_final_result(
    raw: dict,
    case: EvalCase,
    agent_scores: list[AgentScore],
    agent_errors: list[AgentError],
    weights: dict[str, int] | None = None,
) -> CaseFinalResult:
    data = require_json_object(raw, "ChiefJudgeAgent")
    dimension_scores = {score["dimension"]: score["score"] for score in agent_scores}
    scored_dimensions = set(dimension_scores)
    raw_dimension_scores = data.get("dimension_scores")
    if isinstance(raw_dimension_scores, dict):
        for dimension, value in raw_dimension_scores.items():
            if dimension in DEFAULT_WEIGHTS and dimension in scored_dimensions:
                dimension_scores[dimension] = validate_score(value, f"dimension_scores.{dimension}")

    final_score = calculate_weighted_score(dimension_scores, weights)
    level = quality_level(final_score, dimension_scores)

    needs_review = bool(data.get("needs_human_review", False))
    if agent_errors:
        needs_review = True
    if any(score["confidence"] < 0.6 for score in agent_scores):
        needs_review = True

    return {
        "id": case["id"],
        "user_question": case["user_question"],
        "auto_reply": case["auto_reply"],
        "final_score": final_score,
        "quality_level": level,
        "dimension_scores": dimension_scores,
        "strengths": as_str_list(data.get("strengths", []), "strengths"),
        "main_issues": as_str_list(data.get("main_issues", []), "main_issues"),
        "improvement_suggestion": str(data.get("improvement_suggestion", "")).strip()
        or "需要人工复核并补充改进建议。",
        "agent_disagreements": as_str_list(data.get("agent_disagreements", []), "agent_disagreements"),
        "agent_scores": agent_scores,
        "agent_errors": agent_errors,
        "needs_human_review": needs_review,
    }
