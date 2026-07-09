from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import sys
from pathlib import Path

from src.aggregation import build_summary, find_review_cases
from src.agents import AgentRuntime
from src.data_loader import load_eval_cases, load_eval_criteria
from src.graph import build_case_graph
from src.llm_client import SiliconFlowClient
from src.report_writer import generate_deterministic_report, generate_report
from src.utils import JsonlWriter, ensure_dir, write_json


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the multi-agent customer-service auto-reply quality evaluation pipeline."
    )
    parser.add_argument("--input-dir", default=".", help="Directory containing task3 input files.")
    parser.add_argument("--output", default="outputs", help="Output directory.")
    parser.add_argument("--model", default=None, help="SiliconFlow model name. Overrides SILICONFLOW_MODEL.")
    parser.add_argument("--temperature", type=float, default=0.1, help="LLM temperature.")
    parser.add_argument("--timeout", type=int, default=60, help="LLM request timeout seconds.")
    parser.add_argument("--max-retries", type=int, default=2, help="LLM request retry count.")
    parser.add_argument("--max-cases", type=int, default=None, help="Evaluate at most N cases.")
    parser.add_argument("--case-id", action="append", default=None, help="Evaluate one or more specific case ids.")
    parser.add_argument("--case-concurrency", type=int, default=1, help="Number of cases to evaluate concurrently.")
    parser.add_argument(
        "--no-response-format",
        action="store_true",
        help="Do not send OpenAI-compatible response_format=json_object to SiliconFlow.",
    )
    return parser.parse_args()


def select_cases(cases: list[dict], case_ids: list[str] | None, max_cases: int | None) -> list[dict]:
    selected = cases
    if case_ids:
        wanted = set(case_ids)
        selected = [case for case in selected if case["id"] in wanted]
    if max_cases is not None:
        selected = selected[:max_cases]
    return selected


def evaluate_case(graph, case: dict, criteria: dict) -> dict:
    state = graph.invoke(
        {
            "case": case,
            "criteria": criteria,
            "agent_scores": [],
            "agent_errors": [],
        }
    )
    final_result = state.get("final_result")
    if not final_result:
        final_result = {
            "id": case["id"],
            "user_question": case["user_question"],
            "auto_reply": case["auto_reply"],
            "final_score": None,
            "quality_level": "error",
            "dimension_scores": {},
            "strengths": [],
            "main_issues": ["LangGraph run finished without final_result."],
            "improvement_suggestion": "需要人工复核该 case。",
            "agent_disagreements": [],
            "agent_scores": state.get("agent_scores", []),
            "agent_errors": state.get("agent_errors", []),
            "needs_human_review": True,
        }
    return {
        "case": case,
        "state": state,
        "final_result": final_result,
    }


def main() -> int:
    args = parse_args()
    root = Path(args.input_dir).resolve()
    output_dir = ensure_dir(Path(args.output))
    prompt_dir = root / "prompts"

    try:
        criteria = load_eval_criteria(root / "task3_eval_criteria.md")
        cases = load_eval_cases(
            root / "task3_auto_replies.json",
            root / "task3_human_ref.json",
        )
        selected_cases = select_cases(cases, args.case_id, args.max_cases)

        if not selected_cases:
            raise ValueError("No cases selected for evaluation.")

        client = SiliconFlowClient.from_env(
            model=args.model,
            temperature=args.temperature,
            timeout_seconds=args.timeout,
            max_retries=args.max_retries,
            use_response_format=not args.no_response_format,
        )
        runtime = AgentRuntime(client=client, prompt_dir=prompt_dir)
        graph = build_case_graph(runtime)
    except Exception as exc:
        print(f"[init failed] {exc}", file=sys.stderr)
        return 2

    trace_path = output_dir / "agent_traces.jsonl"
    results: list[dict] = []
    case_concurrency = max(1, args.case_concurrency)

    with JsonlWriter(trace_path) as traces:
        if case_concurrency == 1:
            for index, case in enumerate(selected_cases, start=1):
                print(f"[{index}/{len(selected_cases)}] evaluating {case['id']}...")
                payload = evaluate_case(graph, case, criteria)
                state = payload["state"]
                results.append(payload["final_result"])

                for score in state.get("agent_scores", []):
                    traces.write({"case_id": case["id"], "type": "agent_score", **score})
                for error in state.get("agent_errors", []):
                    traces.write({"case_id": case["id"], "type": "agent_error", **error})
        else:
            print(f"[batch] evaluating {len(selected_cases)} cases with case concurrency={case_concurrency}...")
            with ThreadPoolExecutor(max_workers=case_concurrency) as executor:
                future_map = {executor.submit(evaluate_case, graph, case, criteria): case for case in selected_cases}
                completed = 0
                ordered_results: dict[str, dict] = {}
                for future in as_completed(future_map):
                    case = future_map[future]
                    completed += 1
                    print(f"[{completed}/{len(selected_cases)}] completed {case['id']}")
                    try:
                        payload = future.result()
                    except Exception as exc:
                        payload = {
                            "case": case,
                            "state": {
                                "agent_scores": [],
                                "agent_errors": [
                                    {
                                        "agent": "pipeline",
                                        "dimension": "case",
                                        "error": str(exc),
                                    }
                                ],
                            },
                            "final_result": {
                                "id": case["id"],
                                "user_question": case["user_question"],
                                "auto_reply": case["auto_reply"],
                                "final_score": None,
                                "quality_level": "error",
                                "dimension_scores": {},
                                "strengths": [],
                                "main_issues": [f"case 执行失败：{exc}"],
                                "improvement_suggestion": "请人工复核该 case，并检查运行日志。",
                                "agent_disagreements": [],
                                "agent_scores": [],
                                "agent_errors": [
                                    {
                                        "agent": "pipeline",
                                        "dimension": "case",
                                        "error": str(exc),
                                    }
                                ],
                                "needs_human_review": True,
                            },
                        }

                    state = payload["state"]
                    ordered_results[case["id"]] = payload["final_result"]
                    for score in state.get("agent_scores", []):
                        traces.write({"case_id": case["id"], "type": "agent_score", **score})
                    for error in state.get("agent_errors", []):
                        traces.write({"case_id": case["id"], "type": "agent_error", **error})

                results.extend(ordered_results[case["id"]] for case in selected_cases if case["id"] in ordered_results)

    summary = build_summary(results)
    review_cases = find_review_cases(results)

    eval_payload = {
        "metadata": {
            "provider": "siliconflow",
            "model": client.model,
            "case_count": len(results),
            "temperature": args.temperature,
        },
        "criteria": criteria,
        "summary": summary,
        "results": results,
    }

    write_json(output_dir / "eval_results.json", eval_payload)
    write_json(output_dir / "low_confidence_cases.json", review_cases)

    try:
        report_markdown = generate_report(runtime, summary=summary, results=results, criteria=criteria)
        (output_dir / "eval_report.md").write_text(report_markdown, encoding="utf-8")
    except Exception as exc:
        fallback_report = generate_deterministic_report(summary=summary, results=results)
        (output_dir / "eval_report.md").write_text(fallback_report, encoding="utf-8")
        print(f"[report warning] {exc}", file=sys.stderr)

    print(f"[done] results: {output_dir / 'eval_results.json'}")
    print(f"[done] report: {output_dir / 'eval_report.md'}")
    print(f"[done] traces: {trace_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
