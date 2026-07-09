from __future__ import annotations

import json

from .agents import AgentRuntime


DIMENSION_LABELS = {
    "accuracy": "准确性",
    "helpfulness": "有用性",
    "tone": "语气",
    "hallucination_risk": "幻觉风险控制",
    "reference_alignment": "参考答案对齐度",
}

QUALITY_LABELS = {
    "excellent": "优秀",
    "good": "良好",
    "needs_improvement": "需改进",
    "poor": "差",
    "error": "错误",
}


def generate_report(runtime: AgentRuntime, summary: dict, results: list[dict], criteria: dict) -> str:
    system_prompt = runtime.load_prompt("report_agent.md")
    payload = {
        "task": "write_business_evaluation_report",
        "eval_criteria": criteria,
        "source_files": [
            "task3_auto_replies.json",
            "task3_human_ref.json",
            "task3_eval_criteria.md",
        ],
        "model_provider": "硅基流动真实 LLM 接口",
        "workflow": "LangGraph 编排 Accuracy、Helpfulness、Tone、HallucinationRisk、ReferenceAlignment 五个评分 Agent 并行评分，再由 ChiefJudgeAgent 仲裁。",
        "run_metadata": {
            "provider": "siliconflow",
            "model": runtime.client.model,
            "case_count": len(results),
        },
        "summary": summary,
        "case_results": results,
        "output_requirement": "Return one JSON object with a report_markdown field.",
    }
    raw = runtime.client.chat_json(system_prompt, json.dumps(payload, ensure_ascii=False, indent=2))
    report = raw.get("report_markdown")
    if not isinstance(report, str) or not report.strip():
        raise ValueError("ReportAgent did not return a non-empty report_markdown field.")
    return report


def generate_deterministic_report(summary: dict, results: list[dict]) -> str:
    scored_results = [result for result in results if isinstance(result.get("final_score"), (int, float))]
    good_results = [
        result for result in scored_results if result.get("quality_level") in {"good", "excellent"}
    ][:3]
    review_results = [result for result in results if _needs_review(result)]

    lines: list[str] = [
        "# 自动回复质量评估报告",
        "",
        "## 总体结论",
        "",
        _overall_conclusion(summary),
        "",
        "## 总体平均分和质量等级分布",
        "",
        f"- 样本数量：{summary.get('total_cases', 0)}",
        f"- 有效评分：{summary.get('scored_cases', 0)}",
        f"- 总体平均分：{summary.get('average_score')}",
        "- 质量等级分布：",
    ]

    distribution = summary.get("quality_distribution", {})
    for level in ["excellent", "good", "needs_improvement", "poor", "error"]:
        if level in distribution:
            lines.append(f"  - {QUALITY_LABELS.get(level, level)}：{distribution[level]}")

    lines.extend(["", "## 各指标平均分", ""])
    dimension_averages = summary.get("dimension_averages", {})
    for dimension in ["accuracy", "helpfulness", "tone", "hallucination_risk", "reference_alignment"]:
        lines.append(f"- {DIMENSION_LABELS[dimension]}：{dimension_averages.get(dimension)}")

    lines.extend(["", "## 表现较好的案例或回复特征", ""])
    if good_results:
        for result in good_results:
            strengths = "；".join(result.get("strengths", [])[:2]) or "整体质量相对较好。"
            lines.append(f"- `{result['id']}`：{strengths}")
    else:
        lines.append("- 本轮没有达到良好及以上等级的案例。")

    lines.extend(["", "## 最差 3 条 Case", ""])
    for case in summary.get("worst_cases", []):
        lines.extend(
            [
                f"### {case.get('id')}",
                "",
                f"- 最终分：{case.get('final_score')}",
                f"- 质量等级：{QUALITY_LABELS.get(case.get('quality_level'), case.get('quality_level'))}",
                "- 主要问题：",
            ]
        )
        for issue in case.get("main_issues", [])[:5]:
            lines.append(f"  - {issue}")
        suggestion = case.get("improvement_suggestion")
        if suggestion:
            lines.append(f"- 改进建议：{suggestion}")
        lines.append("")

    lines.extend(["## 高频问题类型", ""])
    for item in summary.get("top_issues", [])[:8]:
        lines.append(f"- {item.get('issue')}（{item.get('count')} 次）")

    lines.extend(["", "## 需要人工复核的 Case", ""])
    lines.append(f"- 数量：{len(review_results)}")
    if review_results:
        for result in review_results:
            issues = "；".join(result.get("main_issues", [])[:2]) or "低置信度或高风险。"
            lines.append(f"- `{result.get('id')}`：{issues}")

    lines.extend(
        [
            "",
            "## 改进建议",
            "",
            "1. 增强主动服务能力：对订单、物流、优惠券、商品参数等具体问题，优先索要必要信息并帮助用户推进，而不是让用户自行查询。",
            "2. 强化上下文理解：识别“这个商品”“我的订单”“顺便看看”等指代表达，避免把具体问题回答成通用说明。",
            "3. 降低模板化表达：投诉、焦虑、操作困难等场景需要更明确的安抚和下一步动作。",
            "4. 建立高风险场景人工复核机制：涉及账号安全、退款、补偿、过敏健康、质保承诺时，低分或低置信度 case 应进入人工复核。",
            "",
            "## 评估方法局限性",
            "",
            "- LLM 评分存在一定主观性，模型版本和提示词变化可能影响分数。",
            "- 人工参考答案不是唯一正确答案，本报告更关注关键服务动作是否覆盖。",
            "- 当前数据缺少真实订单、物流、商品库和优惠券状态，部分事实只能基于题目材料判断。",
            "- 20 条样本适合作为本批数据诊断，不能直接代表全量线上质量。",
            "",
            "## AI 工具使用情况",
            "",
            "- 使用 LangGraph 编排多个专业评分 Agent。",
            "- 使用硅基流动真实 LLM 对 20 条自动回复进行多维评分。",
            "- 未设计离线模拟评分；所有评分维度均来自真实 LLM 调用。",
        ]
    )

    return "\n".join(lines).rstrip() + "\n"


def _overall_conclusion(summary: dict) -> str:
    average = summary.get("average_score")
    distribution = summary.get("quality_distribution", {})
    poor = distribution.get("poor", 0) + distribution.get("error", 0)
    needs_improvement = distribution.get("needs_improvement", 0)
    total = summary.get("total_cases", 0) or 1
    if average is None:
        return "本轮评估未能形成有效总分，需要先检查模型调用和结构化输出。"
    if poor / total >= 0.3 or average < 70:
        return "自动回复整体质量仍需优化，暂不建议直接扩大覆盖范围；应优先修复低分场景和主动服务不足问题。"
    if needs_improvement / total >= 0.3:
        return "自动回复具备一定可用性，但仍有较多需改进案例，建议在限定场景内谨慎扩大覆盖。"
    return "自动回复整体表现较稳定，可以考虑在低风险场景中逐步扩大覆盖，并保留人工复核机制。"


def _needs_review(result: dict) -> bool:
    if result.get("needs_human_review"):
        return True
    if result.get("agent_errors"):
        return True
    final_score = result.get("final_score")
    if isinstance(final_score, (int, float)) and final_score < 60:
        return True
    for score in result.get("agent_scores", []):
        if score.get("confidence", 1) < 0.6:
            return True
    return False
