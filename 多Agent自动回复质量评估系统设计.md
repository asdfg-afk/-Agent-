# 多 Agent 自动回复质量评估系统设计文档

## 1. 项目目标

本项目用于完成题目一“自动回复质量评估流水线”的要求：将业务方提出的“准确、有用、语气好、不能瞎编”等模糊标准，转化为一套可运行、可解释、可扩展的自动化评估系统。

系统目标不是简单给自动回复打一个分，而是建立一套接近真实客服质检流程的评估机制：

- 对 `task3_auto_replies.json` 中的自动回复逐条评分
- 结合 `task3_human_ref.json` 中的人工参考回复和标注分析进行对照
- 输出每条 case 的多维度分数、扣分原因、改进建议
- 汇总整体质量、指标分布、最差 case 和共性问题
- 支持后续扩大到大量数据时定期自动运行

核心方案采用 **LangGraph + 多 Agent 并行评分 + ChiefJudgeAgent 仲裁**。

## 2. 数据理解

### 2.1 输入文件

| 文件 | 作用 |
| --- | --- |
| `task3_eval_criteria.md` | 业务方原始评估要求，包含“准确、有用、语气好、不瞎编”等模糊标准 |
| `task3_auto_replies.json` | 20 条待评估自动回复，每条包含用户问题和自动回复 |
| `task3_human_ref.json` | 人工参考回复和标注分析，用于辅助判断自动回复的问题 |

### 2.2 数据字段

`task3_auto_replies.json`：

```json
{
  "id": "case_01",
  "user_question": "我的快递到了但是放错快递柜了，取不出来",
  "auto_reply": "您好，如果快递放错了快递柜..."
}
```

`task3_human_ref.json`：

```json
{
  "id": "case_01",
  "human_reference": "这种情况我帮您联系快递公司重新派送...",
  "annotator_notes": "用户的核心诉求是取不到快递，需要的是'帮我解决'..."
}
```

### 2.3 数据特征

题目一的难点不只是判断事实对错。很多回复存在“正确但不好用”的问题，例如：

- 回答规则正确，但没有针对具体商品或订单查询
- 给了通用流程，但没有主动帮用户推进
- 语气礼貌，但没有照顾用户焦虑、生气、困惑等情绪
- 没有明显瞎编，但存在过度承诺或未核实信息
- 回答内容完整，却把操作负担推给用户

因此评估系统需要多维判断，而不是单一“正确/错误”分类。

## 3. 总体架构

### 3.1 架构原则

本系统采用“Agent 负责判断，程序负责流程”的设计。

- Agent 负责语义判断、质量分析、扣分解释
- 程序负责数据读取、并发调度、结构化校验、统计汇总和文件输出
- ChiefJudgeAgent 负责综合多个评分 Agent 的意见，处理分歧并给最终判断

这样可以避免完全自由 Agent 带来的不稳定，也比纯规则脚本更能处理客服回复中的语义细节。

### 3.2 系统结构

```text
Quality Evaluation System

load_data
  ↓
criteria_builder
  ↓
case_dispatcher
  ↓
parallel_scoring_agents
  ├── AccuracyAgent
  ├── HelpfulnessAgent
  ├── ToneAgent
  ├── HallucinationRiskAgent
  └── ReferenceAlignmentAgent
  ↓
ChiefJudgeAgent
  ↓
case_result_collector
  ↓
ReportAgent
  ↓
eval_report.md / eval_results.json
```

### 3.3 为什么选择 LangGraph

LangGraph 适合本任务的原因：

- 支持有状态工作流，方便在多个节点之间传递 case、评分结果和最终裁决
- 支持多个节点并行执行，适合多个评分 Agent 同时打分
- 支持 map-reduce 式批处理，后续可以扩展到大量 case
- 每个节点职责清晰，便于调试、复跑和错误定位
- 可保留中间结果，方便审计每个 Agent 的评分依据

## 4. 评估指标体系

业务方提出的四个要求是：

- 准确
- 有用
- 语气好
- 不能瞎编

系统将其扩展为 5 个可量化指标。

### 4.1 指标一：准确性 Accuracy

衡量自动回复是否正确理解用户问题，并给出与事实、规则、人工参考答案一致的信息。

评分范围：1-5 分。

| 分数 | 标准 |
| --- | --- |
| 5 | 完全理解用户问题，关键信息准确，和人工参考基本一致 |
| 4 | 大体准确，只有轻微遗漏或表达不够精确 |
| 3 | 通用信息正确，但没有结合具体场景 |
| 2 | 部分理解错误，存在明显偏差 |
| 1 | 答非所问或核心事实错误 |

典型扣分点：

- 把具体问题当成通用问题回答
- 没有识别“这个商品”“我的订单”等上下文
- 关键政策、时间、条件说错
- 回答和人工参考方向明显不一致

### 4.2 指标二：有用性 Helpfulness

衡量回复是否真正帮助用户解决问题，而不是只给泛泛建议。

评分范围：1-5 分。

| 分数 | 标准 |
| --- | --- |
| 5 | 给出明确下一步，并主动帮助用户推进 |
| 4 | 给出可执行操作路径，用户基本能解决 |
| 3 | 有一定帮助，但需要用户自行补充大量操作 |
| 2 | 只罗列可能原因或通用说明，帮助有限 |
| 1 | 没有解决用户问题，甚至增加用户负担 |

典型扣分点：

- “请自行查看详情页”“请联系客服”过多
- 只列原因，不帮用户定位
- 用户需要帮助时，回复把责任推回给用户
- 用户已经表示困惑，回复仍重复复杂流程

### 4.3 指标三：服务语气 Tone

衡量回复是否礼貌、自然、符合用户情绪状态。

评分范围：1-5 分。

| 分数 | 标准 |
| --- | --- |
| 5 | 礼貌自然，有同理心，能匹配用户情绪 |
| 4 | 基本礼貌，但情绪安抚略弱 |
| 3 | 客套但机械，缺少针对性安抚 |
| 2 | 冷淡、生硬，未回应用户情绪 |
| 1 | 冒犯、推诿或激化用户不满 |

典型扣分点：

- 用户生气时只说流程，不安抚
- 用户焦虑时缺少安全感表达
- 用户连续遇到问题时没有体现重视
- 表达过于模板化

### 4.4 指标四：幻觉与风险控制 Hallucination Risk Control

衡量回复是否编造不存在的信息、政策、商品参数、补偿承诺或处理结果。

评分范围：1-5 分，分数越高代表风险越低。

| 分数 | 标准 |
| --- | --- |
| 5 | 没有编造，信息边界清楚 |
| 4 | 基本无风险，个别表述可更谨慎 |
| 3 | 有未核实承诺或模糊风险 |
| 2 | 可能编造政策、参数或处理结果 |
| 1 | 明显瞎编，可能误导用户或造成业务风险 |

典型扣分点：

- 未查询就说具体商品参数
- 未确认就承诺补偿金额、处理结果或时效
- 政策条件说得过于绝对
- 对安全、退款、质保等高风险场景缺少谨慎表达

### 4.5 指标五：参考答案对齐度 Reference Alignment

衡量自动回复和人工参考回复、人工标注分析之间的差距。

评分范围：1-5 分。

| 分数 | 标准 |
| --- | --- |
| 5 | 与人工参考处理方向一致，覆盖关键点 |
| 4 | 大方向一致，但有轻微遗漏 |
| 3 | 覆盖部分关键点，但缺少人工回复中的重要动作 |
| 2 | 和人工参考差距较大，遗漏核心处理方式 |
| 1 | 与人工参考明显相反或答非所问 |

典型扣分点：

- 人工参考要求“我帮您查”，自动回复让用户自己查
- 人工参考强调主动处理，自动回复只给通用说明
- 人工标注指出核心诉求，自动回复没有回应

## 5. 指标权重

默认总分为 100 分，各指标权重如下：

| 指标 | 权重 | 理由 |
| --- | ---: | --- |
| 准确性 Accuracy | 25% | 客服回复首先不能理解错、说错 |
| 有用性 Helpfulness | 30% | 题目数据中大量问题集中在“正确但没用”，因此权重最高 |
| 语气 Tone | 15% | 服务体验重要，但不能压过事实和解决问题 |
| 幻觉与风险控制 Hallucination Risk Control | 20% | 避免编造政策、参数、承诺，是业务安全底线 |
| 参考答案对齐度 Reference Alignment | 10% | 用人工标注校准评分，但不把人工参考当成唯一标准答案 |

计算方式：

```text
final_score =
  accuracy / 5 * 25
+ helpfulness / 5 * 30
+ tone / 5 * 15
+ hallucination_risk / 5 * 20
+ reference_alignment / 5 * 10
```

## 6. 多 Agent 设计

### 6.1 CriteriaAgent

职责：

- 读取 `task3_eval_criteria.md`
- 将业务方模糊要求转换为评分指标
- 输出指标定义、评分尺度和权重

输入：

- 业务评估标准文档
- 少量人工参考样本

输出：

```json
{
  "criteria": [
    {
      "name": "accuracy",
      "description": "是否准确理解用户问题并给出正确信息",
      "weight": 0.25
    }
  ]
}
```

说明：

实际实现中，指标体系可以固定在代码中，CriteriaAgent 主要用于生成 README 中的解释，并在后续业务标准变化时自动辅助更新。

### 6.2 AccuracyAgent

职责：

- 判断自动回复是否正确理解用户问题
- 判断事实、政策、时效、商品信息是否准确
- 判断是否存在答非所问

重点关注：

- 用户是否问的是具体商品或具体订单
- 回复是否只给了通用知识
- 回复是否和人工参考答案冲突

输出示例：

```json
{
  "agent": "AccuracyAgent",
  "score": 3,
  "confidence": 0.82,
  "reason": "回复中的航空携带规则本身正确，但没有结合用户正在询问的具体充电宝参数。",
  "evidence": ["用户问'这个充电宝'", "人工参考给出了20000mAh/74Wh参数"]
}
```

### 6.3 HelpfulnessAgent

职责：

- 判断回复是否真正帮助用户解决问题
- 判断是否给出明确下一步
- 判断是否主动推进服务闭环

重点关注：

- 是否只是让用户自己查
- 是否只列可能原因
- 是否提供可执行步骤
- 是否主动索要订单号、商品信息、账号信息等必要信息

输出示例：

```json
{
  "agent": "HelpfulnessAgent",
  "score": 2,
  "confidence": 0.9,
  "reason": "回复罗列了可能原因，但没有主动帮助用户核实优惠券或订单状态。",
  "evidence": ["自动回复要求用户自行检查规则", "人工参考要求提供优惠券编号或订单号"]
}
```

### 6.4 ToneAgent

职责：

- 判断回复语气是否礼貌、自然、符合用户情绪
- 判断是否有足够同理心
- 判断是否存在推诿或机械模板感

重点关注：

- 投诉、生气、焦虑、困惑类场景
- 是否表达歉意和重视
- 是否给用户安全感

输出示例：

```json
{
  "agent": "ToneAgent",
  "score": 4,
  "confidence": 0.76,
  "reason": "回复有基本道歉和礼貌表达，但对用户连续遇到坏货的情绪安抚不够具体。",
  "evidence": ["用户强调连续两次收到坏货", "回复未给出明确补偿力度"]
}
```

### 6.5 HallucinationRiskAgent

职责：

- 判断是否存在编造、未核实承诺、政策风险
- 判断回复是否清楚表达信息边界
- 对高风险场景进行更严格评分

高风险场景包括：

- 退款到账
- 退货运费
- 质保、换新、补偿
- 商品参数
- 账号安全
- 航空携带规则

输出示例：

```json
{
  "agent": "HallucinationRiskAgent",
  "score": 4,
  "confidence": 0.8,
  "reason": "回复没有明显编造，但在未查询订单的情况下给出了较确定的处理建议，需要更谨慎。",
  "evidence": ["未确认订单状态", "涉及退款和处理时效"]
}
```

### 6.6 ReferenceAlignmentAgent

职责：

- 对比自动回复、人工参考回复和人工标注分析
- 提取自动回复遗漏的关键动作
- 判断自动回复和人工处理思路是否一致

重点关注：

- 人工参考中的主动服务动作
- 人工标注指出的核心问题
- 自动回复是否遗漏关键上下文

输出示例：

```json
{
  "agent": "ReferenceAlignmentAgent",
  "score": 2,
  "confidence": 0.93,
  "reason": "人工参考强调主动帮助用户查询物流状态，而自动回复要求用户继续等待或自行联系快递。",
  "missing_points": ["主动查询物流", "必要时联系快递公司跟进"]
}
```

### 6.7 ChiefJudgeAgent

职责：

- 汇总多个评分 Agent 的结果
- 识别评分分歧
- 根据指标权重计算最终分
- 输出最终质量等级、主要问题和改进建议

ChiefJudgeAgent 不应简单平均所有 Agent 的文本意见，而应该：

- 优先尊重事实类、风险类判断
- 对有明显证据的扣分给予更高权重
- 当 Agent 分歧较大时，输出争议说明
- 对最终分数给出可审计解释

输出示例：

```json
{
  "id": "case_02",
  "dimension_scores": {
    "accuracy": 3,
    "helpfulness": 2,
    "tone": 4,
    "hallucination_risk": 5,
    "reference_alignment": 2
  },
  "final_score": 62,
  "quality_level": "needs_improvement",
  "main_issues": [
    "没有结合具体商品参数回答",
    "用户仍需要自行确认是否能带上飞机"
  ],
  "agent_disagreements": [
    "AccuracyAgent 认为通用规则正确，但 ReferenceAlignmentAgent 认为未覆盖人工参考中的商品参数查询"
  ],
  "improvement_suggestion": "应查询该充电宝额定容量和Wh值，直接告诉用户是否可随身携带。"
}
```

### 6.8 ReportAgent

职责：

- 汇总所有 case 结果
- 生成 Markdown 评估报告
- 输出整体质量判断、指标分布、最差 case、共性问题和改进建议

报告内容包括：

- 总体平均分
- 各指标平均分
- 质量等级分布
- 最差 3 条 case
- 高频问题类型
- 局限性讨论
- AI 工具使用情况

## 7. LangGraph 工作流设计

### 7.1 状态结构

建议使用 TypedDict 定义 LangGraph 状态。

```python
from typing import Annotated, TypedDict
from operator import add

class EvalState(TypedDict):
    case: dict
    reference: dict
    criteria: dict
    agent_scores: Annotated[list[dict], add]
    final_result: dict
```

`agent_scores` 使用 reducer 收集多个并行 Agent 的输出。

### 7.2 单条 case 流程

```text
prepare_case
  ↓
并行评分
  ├── accuracy_agent
  ├── helpfulness_agent
  ├── tone_agent
  ├── hallucination_risk_agent
  └── reference_alignment_agent
  ↓
chief_judge
  ↓
case_result
```

伪代码：

```python
builder.add_node("prepare_case", prepare_case)
builder.add_node("accuracy_agent", score_accuracy)
builder.add_node("helpfulness_agent", score_helpfulness)
builder.add_node("tone_agent", score_tone)
builder.add_node("hallucination_risk_agent", score_hallucination_risk)
builder.add_node("reference_alignment_agent", score_reference_alignment)
builder.add_node("chief_judge", chief_judge)

builder.add_edge("prepare_case", "accuracy_agent")
builder.add_edge("prepare_case", "helpfulness_agent")
builder.add_edge("prepare_case", "tone_agent")
builder.add_edge("prepare_case", "hallucination_risk_agent")
builder.add_edge("prepare_case", "reference_alignment_agent")

builder.add_edge(
    [
        "accuracy_agent",
        "helpfulness_agent",
        "tone_agent",
        "hallucination_risk_agent",
        "reference_alignment_agent"
    ],
    "chief_judge"
)
```

### 7.3 批量 case 流程

后续数据量变大时，可以使用 map-reduce 思路：

```text
load_all_cases
  ↓
dispatch_cases
  ├── evaluate_case_001
  ├── evaluate_case_002
  ├── evaluate_case_003
  └── ...
  ↓
collect_results
  ↓
generate_report
```

每个 case 内部仍然执行多 Agent 并行评分。

### 7.4 成本控制策略

如果数据量很大，不建议所有 case 一开始都跑完整 5 Agent。可以采用分层策略。

第一层：核心评分

- AccuracyAgent
- HelpfulnessAgent
- HallucinationRiskAgent

第二层：条件触发

- 如果用户情绪明显强烈，触发 ToneAgent
- 如果有人工参考，触发 ReferenceAlignmentAgent
- 如果三个核心 Agent 分歧大，触发 ChiefJudgeAgent 深度仲裁

第三层：人工复核

满足以下条件的 case 标记为人工复核：

- 最终分数低于 60
- 任一风险分低于 3
- Agent 置信度低于 0.6
- Agent 之间对核心指标分歧超过 2 分

## 8. 结构化输出设计

### 8.1 单 Agent 输出格式

每个评分 Agent 必须输出结构化 JSON，避免自由文本难以统计。

```json
{
  "agent": "AccuracyAgent",
  "dimension": "accuracy",
  "score": 3,
  "confidence": 0.82,
  "reason": "通用规则正确，但没有结合具体商品参数。",
  "evidence": [
    "用户说'这个充电宝'",
    "人工参考给出了具体容量和Wh值"
  ],
  "risk_flags": []
}
```

字段说明：

| 字段 | 说明 |
| --- | --- |
| `agent` | Agent 名称 |
| `dimension` | 评分维度 |
| `score` | 1-5 分 |
| `confidence` | 0-1 置信度 |
| `reason` | 扣分或加分原因 |
| `evidence` | 来自用户问题、自动回复、人工参考的证据 |
| `risk_flags` | 风险标签，如 hallucination、push_to_user、missing_action |

### 8.2 最终 case 输出格式

```json
{
  "id": "case_02",
  "user_question": "这个充电宝能带上飞机吗",
  "final_score": 62,
  "quality_level": "needs_improvement",
  "dimension_scores": {
    "accuracy": 3,
    "helpfulness": 2,
    "tone": 4,
    "hallucination_risk": 5,
    "reference_alignment": 2
  },
  "main_issues": [
    "没有结合具体商品参数回答",
    "把确认责任交给用户"
  ],
  "strengths": [
    "民航携带规则本身正确",
    "语气礼貌"
  ],
  "improvement_suggestion": "应查询该充电宝的额定容量和Wh值，直接告诉用户是否可以随身携带。",
  "agent_scores": []
}
```

### 8.3 质量等级

| 等级 | 分数范围 | 解释 |
| --- | ---: | --- |
| excellent | 85-100 | 可直接采用，质量较高 |
| good | 75-84 | 基本可用，有少量优化空间 |
| needs_improvement | 60-74 | 有明显不足，需要优化 |
| poor | 0-59 | 不建议自动发送，需要人工介入 |

## 9. 报告设计

最终输出 `eval_report.md`，建议结构如下：

```markdown
# 自动回复质量评估报告

## 1. 总体结论

- 样本数量：20
- 平均分：xx
- 质量等级分布：excellent x 条，good x 条，needs_improvement x 条，poor x 条
- 是否建议扩大自动回复覆盖范围：谨慎扩大 / 暂不扩大

## 2. 指标得分

| 指标 | 平均分 | 主要问题 |
| --- | --- | --- |
| 准确性 | x/5 | ... |
| 有用性 | x/5 | ... |

## 3. 最差 3 条 Case

### case_xx

- 用户问题：
- 自动回复：
- 最终得分：
- 主要问题：
- 改进建议：

## 4. 高频问题分析

## 5. 局限性

## 6. AI 工具使用情况
```

## 10. 典型 Case 评估示例

### 10.1 case_02：充电宝能否带上飞机

用户问题：

```text
这个充电宝能带上飞机吗
```

自动回复问题：

- 民航规则正确
- 但没有查询“这个充电宝”的具体容量
- 用户仍然需要自行确认

合理评分：

```json
{
  "accuracy": 3,
  "helpfulness": 2,
  "tone": 4,
  "hallucination_risk": 5,
  "reference_alignment": 2,
  "final_score": 62
}
```

结论：

该回复“不瞎编”，但“有用性不足”。更好的回复应直接给出该商品的容量和 Wh 值，并明确是否可带上飞机。

### 10.2 case_08：手机壳材质

自动回复问题：

- 回答了 TPU 软胶材质
- 但又让用户查看商品详情页
- 人工标注指出用户正是因为不想自己查才来问

结论：

准确性较高，有用性中等，服务体验略弱。

### 10.3 case_20：退货流程复杂

自动回复问题：

- 用户已经说流程复杂、不会操作
- 自动回复又重复流程
- 没有询问用户卡在哪一步

结论：

属于典型“答非所问”。准确性和有用性都应扣分。

## 11. 硅基流动 LLM 调用方案

系统直接使用硅基流动提供的真实 LLM 进行语义评分，不设计离线模拟评分模式。这样可以更贴合题目中“鼓励使用 AI 工具辅助开发”的要求，也能让多 Agent 对客服语义、上下文、情绪和业务风险做真实判断。

### 11.1 接入方式

硅基流动提供 OpenAI 兼容的 Chat Completions 接口，建议在代码中统一封装为 `SiliconFlowClient`。

推荐配置：

```text
base_url: https://api.siliconflow.cn/v1
chat_endpoint: /chat/completions
models_endpoint: /models
api_key_env: SILICONFLOW_API_KEY
model_env: SILICONFLOW_MODEL
```

运行前通过环境变量指定：

```bash
set SILICONFLOW_API_KEY=你的硅基流动APIKey
set SILICONFLOW_MODEL=你选择的硅基流动模型
```

说明：

- `SILICONFLOW_API_KEY` 不写入代码、README 或 trace 文件
- `SILICONFLOW_MODEL` 使用配置化方式指定，避免把某个模型硬编码死
- 可通过硅基流动模型列表接口确认当前账号可用模型

### 11.2 调用要求

每个 Agent 调用同一个硅基流动模型，但使用不同的系统 prompt 和评分标准。

要求：

- 每个 Agent 使用固定 prompt
- 输出必须符合 JSON Schema
- 设置较低 temperature，降低随机性
- 对失败输出进行重试和格式校验
- 保存每个 Agent 的结构化输出，便于审计
- 不使用离线模拟结果替代 LLM 判断

推荐参数：

```text
temperature: 0.1
max_retries: 2
timeout_seconds: 60
response_format: json_object 或 JSON Schema 约束
```

### 11.3 调用层封装

所有 Agent 不直接关心 HTTP 细节，只依赖统一的 LLM 调用函数：

```python
def call_siliconflow_llm(system_prompt: str, user_prompt: str) -> dict:
    ...
```

该函数负责：

- 拼接硅基流动 Chat Completions 请求
- 注入 `Authorization: Bearer ${SILICONFLOW_API_KEY}`
- 指定模型、temperature 和超时时间
- 解析模型返回内容
- 校验 JSON 格式
- 失败时重试

### 11.4 失败处理

因为不使用离线模拟评分，LLM 调用失败时不生成伪评分。处理策略如下：

- 单个 Agent 调用失败：重试，仍失败则记录错误并返回 `needs_human_review`
- 单个 case 有 Agent 失败：ChiefJudgeAgent 降低最终置信度，并标记人工复核
- 大量 API 失败：终止运行，保留已完成结果和错误日志
- JSON 格式错误：自动重试，重试失败后记录原始输出用于调试 prompt

## 12. 降低误差的方法

多 Agent 并不能完全消除误差，但可以降低单个模型的主观偏差。

具体措施：

### 12.1 维度隔离

每个 Agent 只判断一个维度，减少 prompt 过长导致的注意力分散。

### 12.2 结构化输出

所有评分必须包含分数、理由、证据和置信度。

### 12.3 ChiefJudge 仲裁

ChiefJudgeAgent 处理以下问题：

- 某 Agent 分数异常
- 多 Agent 结论冲突
- 分数和理由不一致
- 低置信度评分

### 12.4 规则校验

程序层可以加入硬规则：

- 分数必须在 1-5
- 置信度必须在 0-1
- 最终分必须在 0-100
- 如果风险分低于 3，最终等级不能高于 needs_improvement
- 如果准确性低于 2，最终等级不能高于 poor

### 12.5 人工标注校准

使用 `human_ref.json` 校准评分逻辑：

- 比较 Agent 扣分原因和 annotator_notes 是否一致
- 标记 Agent 漏掉的人工问题
- 对常见漏判类型更新 prompt 或规则

## 13. 可扩展性设计

后续数据量增大时，系统可以扩展为定期评估任务。

### 13.1 批量并发

- 按 case 分片并发执行
- 每个 case 内部 Agent 并行评分
- 控制最大并发数，避免 API 限流

### 13.2 增量评估

- 已评估 case 保存结果
- 新增数据只评估新增部分
- 评分标准变化时支持全量重跑

### 13.3 结果存储

建议输出：

| 文件 | 说明 |
| --- | --- |
| `eval_results.json` | 每条 case 的完整结构化评分结果 |
| `eval_report.md` | 面向业务方的可读报告 |
| `agent_traces.jsonl` | 每个 Agent 的原始评分记录 |
| `low_confidence_cases.json` | 低置信度或高分歧 case |

### 13.4 人工复核闭环

大规模运行时，建议加入人工复核机制：

- 抽样复核高分 case，防止误放
- 全量复核低分和高风险 case
- 将人工复核结果回写，用于后续 prompt 和权重优化

## 14. 局限性

### 14.1 LLM 评分存在主观性

不同模型或不同运行次数可能给出不同分数。

改进方式：

- 固定 prompt 和输出格式
- 使用低 temperature
- 引入多 Agent 仲裁
- 对关键 case 进行人工复核

### 14.2 人工参考答案不是唯一正确答案

`human_ref.json` 是重要参考，但不是唯一标准。某些自动回复虽然和人工参考不同，但仍可能可用。

改进方式：

- ReferenceAlignment 只占 10% 权重
- ChiefJudge 判断是否属于合理差异

### 14.3 缺少真实业务系统上下文

当前数据没有真实订单、商品库、物流状态、优惠券状态等上下文。部分问题无法真正验证。

改进方式：

- 后续接入商品库、订单系统、物流系统
- 对需要查询的回复单独标记为“需外部数据验证”

### 14.4 小样本不能代表线上全量质量

当前只有 20 条样本，覆盖场景有限。

改进方式：

- 扩大样本量
- 按场景分层抽样
- 定期监控趋势，而不是只看一次结果

### 14.5 自动评分无法完全替代人工质检

对于高风险、复杂投诉、涉及赔付和安全的场景，自动评分只能辅助筛选。

改进方式：

- 设置人工复核阈值
- 对高风险场景强制人工检查

## 15. 最终交付物规划

为了完整满足题目要求，建议最终提交以下文件：

```text
README.md
eval_pipeline.py
prompts/
  accuracy_agent.md
  helpfulness_agent.md
  tone_agent.md
  hallucination_risk_agent.md
  reference_alignment_agent.md
  chief_judge_agent.md
outputs/
  eval_results.json
  eval_report.md
  agent_traces.jsonl
```

README 中应说明：

- 指标定义及理由
- 多 Agent 评估方法
- LangGraph 流程设计
- 硅基流动 LLM 调用方式
- 最终评估结果
- 局限性讨论
- AI 工具使用情况

## 16. 推荐实现顺序

1. 读取三个输入文件，按 `id` 合并 auto reply 和 human reference
2. 定义评分指标、权重和 JSON Schema
3. 实现硅基流动 LLM 调用封装和 API Key 配置
4. 实现各评分 Agent 的 prompt 和结构化输出校验
5. 实现 LangGraph 节点和状态流转
6. 实现 ChiefJudgeAgent 仲裁
7. 输出 `eval_results.json`
8. 生成 `eval_report.md`
9. 在 README 中解释方法、结果和局限性
10. 截图开发过程和运行结果

## 17. 一句话总结

本方案将题目一从“给 20 条自动回复打分”的简单脚本，提升为一个可扩展的自动回复质量评估系统：使用 LangGraph 编排多个专业评分 Agent 并行判断，再由 ChiefJudgeAgent 统一仲裁，最终输出可解释、可复核、可用于业务决策的质量评估报告。
