from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .llm_client import SiliconFlowClient
from .schemas import (
    AGENT_DIMENSIONS,
    AgentError,
    AgentScore,
    CaseFinalResult,
    EvalCase,
    normalize_agent_score,
    normalize_final_result,
)


@dataclass
class AgentRuntime:
    client: SiliconFlowClient
    prompt_dir: Path

    def load_prompt(self, filename: str) -> str:
        path = self.prompt_dir / filename
        if not path.exists():
            raise FileNotFoundError(f"Missing prompt file: {path}")
        return path.read_text(encoding="utf-8")


def build_user_prompt(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def score_dimension(runtime: AgentRuntime, agent_name: str, case: EvalCase, criteria: dict) -> AgentScore:
    if agent_name not in AGENT_DIMENSIONS:
        raise ValueError(f"Unknown scoring agent: {agent_name}")

    dimension = AGENT_DIMENSIONS[agent_name]
    system_prompt = runtime.load_prompt(f"{agent_name}.md")
    user_prompt = build_user_prompt(
        {
            "task": "score_customer_service_auto_reply",
            "dimension": dimension,
            "eval_criteria": criteria,
            "case": case,
            "output_requirement": "Return one JSON object only.",
        }
    )
    raw = runtime.client.chat_json(system_prompt, user_prompt)
    return normalize_agent_score(raw, agent_name=agent_name, dimension=dimension)


def judge_case(
    runtime: AgentRuntime,
    case: EvalCase,
    criteria: dict,
    agent_scores: list[AgentScore],
    agent_errors: list[AgentError],
) -> CaseFinalResult:
    if not agent_scores:
        return {
            "id": case["id"],
            "user_question": case["user_question"],
            "auto_reply": case["auto_reply"],
            "final_score": None,
            "quality_level": "error",
            "dimension_scores": {},
            "strengths": [],
            "main_issues": ["所有评分 Agent 均失败，无法生成可信评分。"],
            "improvement_suggestion": "请检查硅基流动 API、模型配置和 Agent prompt，然后人工复核该 case。",
            "agent_disagreements": [],
            "agent_scores": agent_scores,
            "agent_errors": agent_errors,
            "needs_human_review": True,
        }

    system_prompt = runtime.load_prompt("chief_judge_agent.md")
    user_prompt = build_user_prompt(
        {
            "task": "judge_multi_agent_scores",
            "eval_criteria": criteria,
            "case": case,
            "agent_scores": agent_scores,
            "agent_errors": agent_errors,
            "weights": criteria.get("weights", {}),
            "output_requirement": "Return one JSON object only.",
        }
    )
    raw = runtime.client.chat_json(system_prompt, user_prompt)
    return normalize_final_result(
        raw,
        case=case,
        agent_scores=agent_scores,
        agent_errors=agent_errors,
        weights=criteria.get("weights"),
    )
