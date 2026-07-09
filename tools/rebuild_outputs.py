from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.aggregation import build_summary, find_review_cases
from src.agents import AgentRuntime
from src.data_loader import load_eval_criteria
from src.llm_client import SiliconFlowClient
from src.report_writer import generate_deterministic_report, generate_report
from src.utils import write_json


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Merge retry results and rebuild output artifacts.")
    parser.add_argument("--primary", default="outputs/eval_results.json")
    parser.add_argument("--replacement", action="append", default=[])
    parser.add_argument("--output", default="outputs")
    parser.add_argument("--criteria", default="task3_eval_criteria.md")
    parser.add_argument("--prompts", default="prompts")
    parser.add_argument("--regenerate-report", action="store_true")
    return parser.parse_args()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    args = parse_args()
    primary_path = ROOT / args.primary
    output_dir = ROOT / args.output
    output_dir.mkdir(parents=True, exist_ok=True)

    payload = load_json(primary_path)
    results_by_id = {result["id"]: result for result in payload.get("results", [])}

    for replacement in args.replacement:
        replacement_payload = load_json(ROOT / replacement)
        for result in replacement_payload.get("results", []):
            results_by_id[result["id"]] = result

    ordered_ids = [result["id"] for result in payload.get("results", [])]
    merged_results = [results_by_id[case_id] for case_id in ordered_ids if case_id in results_by_id]
    summary = build_summary(merged_results)
    review_cases = find_review_cases(merged_results)

    payload["metadata"]["case_count"] = len(merged_results)
    payload["summary"] = summary
    payload["results"] = merged_results

    write_json(output_dir / "eval_results.json", payload)
    write_json(output_dir / "low_confidence_cases.json", review_cases)
    with (output_dir / "agent_traces.jsonl").open("w", encoding="utf-8") as trace_file:
        for result in merged_results:
            case_id = result.get("id")
            for score in result.get("agent_scores", []):
                trace_file.write(
                    json.dumps({"case_id": case_id, "type": "agent_score", **score}, ensure_ascii=False)
                    + "\n"
                )
            for error in result.get("agent_errors", []):
                trace_file.write(
                    json.dumps({"case_id": case_id, "type": "agent_error", **error}, ensure_ascii=False)
                    + "\n"
                )

    if args.regenerate_report:
        criteria = load_eval_criteria(ROOT / args.criteria)
        client = SiliconFlowClient.from_env(
            model=payload.get("metadata", {}).get("model"),
            temperature=payload.get("metadata", {}).get("temperature", 0.1),
            timeout_seconds=180,
            max_retries=3,
        )
        runtime = AgentRuntime(client=client, prompt_dir=ROOT / args.prompts)
        report = generate_report(runtime, summary=summary, results=merged_results, criteria=criteria)
        (output_dir / "eval_report.md").write_text(report, encoding="utf-8")
    else:
        report = generate_deterministic_report(summary=summary, results=merged_results)
        (output_dir / "eval_report.md").write_text(report, encoding="utf-8")

    print(f"[done] merged results: {output_dir / 'eval_results.json'}")
    print(f"[done] low confidence cases: {output_dir / 'low_confidence_cases.json'}")
    print(f"[done] rebuilt traces: {output_dir / 'agent_traces.jsonl'}")
    print(f"[done] rebuilt report: {output_dir / 'eval_report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
