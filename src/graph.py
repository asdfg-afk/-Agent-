from __future__ import annotations

from .agents import AgentRuntime, judge_case, score_dimension
from .schemas import AGENT_DIMENSIONS, EvalState


def build_case_graph(runtime: AgentRuntime):
    try:
        from langgraph.graph import END, StateGraph
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency: langgraph. Install it with `pip install -r requirements.txt`."
        ) from exc

    builder = StateGraph(EvalState)

    def prepare_case(state: EvalState) -> dict:
        return {}

    def make_score_node(agent_name: str):
        def node(state: EvalState) -> dict:
            dimension = AGENT_DIMENSIONS[agent_name]
            try:
                score = score_dimension(runtime, agent_name, state["case"], state["criteria"])
                return {"agent_scores": [score]}
            except Exception as exc:
                return {
                    "agent_errors": [
                        {
                            "agent": agent_name,
                            "dimension": dimension,
                            "error": str(exc),
                        }
                    ]
                }

        return node

    def chief_judge(state: EvalState) -> dict:
        try:
            final_result = judge_case(
                runtime,
                case=state["case"],
                criteria=state["criteria"],
                agent_scores=state.get("agent_scores", []),
                agent_errors=state.get("agent_errors", []),
            )
        except Exception as exc:
            case = state["case"]
            final_result = {
                "id": case["id"],
                "user_question": case["user_question"],
                "auto_reply": case["auto_reply"],
                "final_score": None,
                "quality_level": "error",
                "dimension_scores": {
                    score["dimension"]: score["score"] for score in state.get("agent_scores", [])
                },
                "strengths": [],
                "main_issues": [f"ChiefJudgeAgent 失败：{exc}"],
                "improvement_suggestion": "请人工复核该 case，并检查 chief_judge_agent prompt 或硅基流动调用结果。",
                "agent_disagreements": [],
                "agent_scores": state.get("agent_scores", []),
                "agent_errors": state.get("agent_errors", []),
                "needs_human_review": True,
            }
        return {"final_result": final_result}

    builder.add_node("prepare_case", prepare_case)
    for agent_name in AGENT_DIMENSIONS:
        builder.add_node(agent_name, make_score_node(agent_name))
    builder.add_node("chief_judge", chief_judge)

    builder.set_entry_point("prepare_case")
    for agent_name in AGENT_DIMENSIONS:
        builder.add_edge("prepare_case", agent_name)
    builder.add_edge(list(AGENT_DIMENSIONS), "chief_judge")
    builder.add_edge("chief_judge", END)

    return builder.compile()
