from __future__ import annotations

from collections import Counter, defaultdict

from .schemas import DEFAULT_WEIGHTS


def build_summary(results: list[dict]) -> dict:
    scored = [result for result in results if isinstance(result.get("final_score"), (int, float))]
    average_score = round(sum(result["final_score"] for result in scored) / len(scored), 2) if scored else None

    dimension_totals: dict[str, list[int]] = defaultdict(list)
    quality_counter: Counter[str] = Counter()
    issue_counter: Counter[str] = Counter()

    for result in results:
        quality_counter.update([result.get("quality_level", "error")])
        for dimension, value in result.get("dimension_scores", {}).items():
            if isinstance(value, int):
                dimension_totals[dimension].append(value)
        for issue in result.get("main_issues", []):
            issue_counter.update([issue])

    dimension_averages = {
        dimension: round(sum(values) / len(values), 2) if values else None
        for dimension, values in dimension_totals.items()
    }
    for dimension in DEFAULT_WEIGHTS:
        dimension_averages.setdefault(dimension, None)

    worst_cases = sorted(
        [result for result in results if isinstance(result.get("final_score"), (int, float))],
        key=lambda item: item["final_score"],
    )[:3]

    return {
        "total_cases": len(results),
        "scored_cases": len(scored),
        "unscored_cases": len(results) - len(scored),
        "average_score": average_score,
        "dimension_averages": dimension_averages,
        "quality_distribution": dict(quality_counter),
        "worst_cases": [
            {
                "id": case["id"],
                "final_score": case["final_score"],
                "quality_level": case["quality_level"],
                "main_issues": case.get("main_issues", []),
                "improvement_suggestion": case.get("improvement_suggestion", ""),
            }
            for case in worst_cases
        ],
        "top_issues": [{"issue": issue, "count": count} for issue, count in issue_counter.most_common(10)],
    }


def find_review_cases(results: list[dict]) -> list[dict]:
    review_cases: list[dict] = []
    for result in results:
        low_confidence = any(score.get("confidence", 1) < 0.6 for score in result.get("agent_scores", []))
        has_error = bool(result.get("agent_errors"))
        low_score = isinstance(result.get("final_score"), (int, float)) and result["final_score"] < 60
        if result.get("needs_human_review") or low_confidence or has_error or low_score:
            review_cases.append(
                {
                    "id": result.get("id"),
                    "final_score": result.get("final_score"),
                    "quality_level": result.get("quality_level"),
                    "needs_human_review": True,
                    "main_issues": result.get("main_issues", []),
                    "agent_errors": result.get("agent_errors", []),
                }
            )
    return review_cases
