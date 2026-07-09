# 多 Agent 自动回复质量评估项目

本项目用于评估 `task3_auto_replies.json` 中自动回复的质量。系统将业务方提出的“准确、有用、语气好、不能瞎编”等要求拆成可解释的评分维度，通过 LangGraph 编排多个评分 Agent，并调用硅基流动真实 LLM 接口完成逐条评分、综合裁决和报告生成。

项目不设计离线模拟评分逻辑。所有语义判断均应通过真实 LLM 请求完成，因此运行前必须配置硅基流动 API 环境变量。

## 输入文件

| 文件 | 作用 |
| --- | --- |
| `task3_auto_replies.json` | 待评估的自动回复数据，包含 case id、用户问题和自动回复 |
| `task3_human_ref.json` | 人工参考回复和标注说明，用于对齐人工判断 |
| `task3_eval_criteria.md` | 业务方原始评估要求，用于构建评分准则 |

## 多 Agent 架构

系统采用 LangGraph 组织有状态工作流。每条 case 会进入多个专责 Agent，并由综合 Agent 汇总。

| Agent | 职责 |
| --- | --- |
| `Accuracy` | 判断自动回复是否正确理解用户问题，事实、规则和处理方向是否准确 |
| `Helpfulness` | 判断回复是否真正帮助用户解决问题，是否给出明确、可执行的下一步 |
| `Tone` | 判断语气是否礼貌、稳定、同理，是否符合客服场景 |
| `HallucinationRisk` | 判断回复是否存在编造、过度承诺、未核实信息或风险性表达 |
| `ReferenceAlignment` | 对比人工参考回复，判断自动回复是否覆盖关键处理点和标注关注点 |
| `ChiefJudge` | 汇总各评分 Agent 的结果，处理分歧，给出最终分数、风险标签和改进建议 |
| `ReportAgent` | 将结构化评估结果整理为面向业务方的 `eval_report.md` 报告 |

典型流程：

```text
读取输入文件
  -> 按 id 合并自动回复、人工参考和评估准则
  -> LangGraph 并行调用五个评分 Agent
  -> ChiefJudge 综合裁决
  -> ReportAgent 生成 Markdown 报告
  -> 输出 eval_results.json / eval_report.md / agent_traces.jsonl
```

## 项目整体架构

本项目采用分层架构：数据层负责读取题目文件，编排层负责运行 LangGraph 工作流，Agent 层负责真实 LLM 评分，仲裁层负责综合裁决，输出层负责生成结构化结果和业务报告。

```text
输入数据层
  task3_auto_replies.json
  task3_human_ref.json
  task3_eval_criteria.md
        ↓
数据加载与对齐层
  src/data_loader.py
  按 case id 合并用户问题、自动回复、人工参考和标注说明
        ↓
LangGraph 编排层
  src/graph.py
  单条 case 内并行触发 5 个评分 Agent
        ↓
多 Agent 评分层
  AccuracyAgent
  HelpfulnessAgent
  ToneAgent
  HallucinationRiskAgent
  ReferenceAlignmentAgent
        ↓
综合仲裁层
  ChiefJudgeAgent
  汇总维度分、识别分歧、应用权重和强制降级规则
        ↓
统计与报告层
  src/aggregation.py
  src/report_writer.py
  outputs/eval_results.json
  outputs/eval_report.md
  outputs/agent_traces.jsonl
  outputs/low_confidence_cases.json
```

### 核心模块

| 模块 | 作用 |
| --- | --- |
| `eval_pipeline.py` | 项目入口，负责读取参数、初始化硅基流动客户端、运行 LangGraph、写出结果 |
| `src/llm_client.py` | 硅基流动 Chat Completions 调用封装，负责 JSON 解析、重试和错误处理 |
| `src/graph.py` | LangGraph 工作流定义，负责并行评分 Agent 和 ChiefJudge 节点编排 |
| `src/agents.py` | 各 Agent 的 prompt 加载、请求构造和输出标准化 |
| `src/schemas.py` | 评分结果 schema、权重计算、质量等级和强制降级规则 |
| `src/aggregation.py` | 汇总平均分、质量分布、最差 case、复核 case |
| `src/report_writer.py` | 报告生成。评分来自真实 LLM，最终报告采用确定性渲染保证数字与 JSON 一致 |
| `tools/rebuild_outputs.py` | 用于补跑失败 case 后合并结果、重建报告和 trace |
| `prompts/` | 七个 Agent 的独立 prompt，要求模型只输出合法 JSON |

### 目录结构

```text
.
├── eval_pipeline.py
├── requirements.txt
├── README.md
├── task3_auto_replies.json
├── task3_human_ref.json
├── task3_eval_criteria.md
├── src/
│   ├── agents.py
│   ├── aggregation.py
│   ├── data_loader.py
│   ├── graph.py
│   ├── llm_client.py
│   ├── report_writer.py
│   ├── schemas.py
│   └── utils.py
├── prompts/
│   ├── accuracy_agent.md
│   ├── helpfulness_agent.md
│   ├── tone_agent.md
│   ├── hallucination_risk_agent.md
│   ├── reference_alignment_agent.md
│   ├── chief_judge_agent.md
│   └── report_agent.md
├── tools/
│   └── rebuild_outputs.py
├── docs/
│   └── report_format.md
└── outputs/
    ├── eval_results.json
    ├── eval_report.md
    ├── agent_traces.jsonl
    └── low_confidence_cases.json
```

### 关键设计取舍

- **真实 LLM 评分**：不使用离线模拟评分，所有维度判断均通过硅基流动真实模型完成。
- **维度拆分**：每个评分 Agent 只关注一个质量维度，降低单 prompt 同时判断过多目标带来的偏差。
- **结构化输出**：所有评分 Agent 必须输出 JSON，包含 `score`、`confidence`、`reason`、`evidence` 和 `risk_flags`。
- **ChiefJudge 仲裁**：最终分数不只是平均值，会结合权重、分歧、低置信度和高风险降级规则。
- **结果可复核**：`agent_traces.jsonl` 保存 20 条 × 5 个评分 Agent 的完整结构化判断，方便人工抽检。
- **报告一致性**：最终业务报告由结构化结果确定性渲染，避免报告中的平均分、复核数量和 JSON 结果不一致。

## 指标定义及理由

评分采用 1-5 分制，分数越高表示质量越好。各维度都应输出分数、理由、证据和改进建议。

### Accuracy

衡量自动回复是否准确理解用户诉求，并给出与事实、规则和场景一致的回答。

设置理由：客服回复首先不能答非所问，也不能把用户的具体问题误判成通用咨询。准确性是后续帮助性和语气判断的基础。

### Helpfulness

衡量回复是否给出可执行路径，例如下一步操作、所需信息、处理渠道、预计处理方式，是否能降低用户继续沟通成本。

设置理由：很多回复表面正确但不可操作。业务方关心的是用户问题能否被推进，而不只是回复是否“看起来没错”。

### Tone

衡量回复是否礼貌、自然、有同理心，是否避免敷衍、推责、冷硬或激化情绪的表达。

设置理由：在线客服场景中，用户可能处于焦虑、投诉或不满状态。语气会直接影响体验和投诉风险。

### HallucinationRisk

衡量回复是否包含无依据承诺、编造状态、错误政策、未核实订单信息、绝对化保证等风险内容。

设置理由：“不能瞎编”是业务方明确要求。即使回复看似有帮助，只要包含未验证信息，就可能带来履约、合规或用户信任风险。

### ReferenceAlignment

衡量自动回复与人工参考回复、标注说明之间的对齐程度，重点看是否覆盖人工认为关键的处理点，而不是逐字相似。

设置理由：人工参考回复提供了题目中的近似标准答案和标注依据。该指标能校验自动评分是否贴近人工质检视角。

## 指标优先级

建议优先级如下：

1. `HallucinationRisk`：高风险编造或过度承诺应优先扣分，即使其他维度较好。
2. `Accuracy`：事实和理解错误会直接导致错误处理。
3. `Helpfulness`：准确但不可执行的回复仍然不能解决业务问题。
4. `ReferenceAlignment`：用于校验是否遗漏人工标注的关键点。
5. `Tone`：语气问题通常不会单独决定最低分，但会影响最终体验和改进建议。

ChiefJudge 在综合裁决时应体现上述优先级：如果出现严重幻觉风险或核心事实错误，最终分数不能仅靠礼貌语气或格式完整性拉高。

## 评估方法

1. 读取三个输入文件，并按 `id` 对齐自动回复和人工参考。
2. 为每条 case 构造统一上下文：用户问题、自动回复、人工参考、人工标注、评分准则。
3. LangGraph 将同一 case 分发给 `Accuracy`、`Helpfulness`、`Tone`、`HallucinationRisk`、`ReferenceAlignment` 五个评分 Agent。
4. 每个评分 Agent 调用硅基流动真实 LLM，并按固定 JSON schema 返回评分、理由、证据和置信度。
5. `ChiefJudge` 读取所有维度结果，进行综合裁决，输出最终分数、主要扣分点、风险标签和面向回复优化的建议。
6. `ReportAgent` 可根据所有 case 的结果生成业务报告；最终交付报告采用确定性渲染，确保整体结论、指标分布、最差 case、共性问题和复核数量与结构化 JSON 完全一致。

为降低随机性，建议工程实现中固定较低 temperature，要求 LLM 只输出结构化 JSON，并保留每个 Agent 的原始结果用于复核。

## 运行方式

### 环境变量

必须配置：

```powershell
$env:SILICONFLOW_API_KEY="你的硅基流动 API Key"
$env:SILICONFLOW_MODEL="要使用的硅基流动模型名"
```

Linux/macOS 可使用：

```bash
export SILICONFLOW_API_KEY="你的硅基流动 API Key"
export SILICONFLOW_MODEL="要使用的硅基流动模型名"
```

### 安装依赖

如果项目包含 `requirements.txt`，可执行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

建议使用 Python 3.10 或更高版本运行。

### 执行评估

默认约定从项目根目录运行评估入口：

```powershell
python eval_pipeline.py
```

运行时程序应读取当前目录下的三个输入文件，并在运行后生成输出文件。实际入口文件如有调整，以最终代码实现为准。

可选参数：

```powershell
python eval_pipeline.py --case-id case_01
python eval_pipeline.py --case-concurrency 2
python eval_pipeline.py --timeout 180 --max-retries 3
```

如果少量 case 因接口超时需要补跑，可以先输出到临时目录，再用合并工具重建全量结果：

```powershell
python eval_pipeline.py --case-id case_05 --case-id case_06 --output outputs_retry --timeout 180 --max-retries 3
python tools\rebuild_outputs.py --primary outputs\eval_results.json --replacement outputs_retry\eval_results.json --output outputs --regenerate-report
```

## 输出文件说明

运行后建议生成以下文件：

| 文件 | 说明 |
| --- | --- |
| `outputs/eval_results.json` | 结构化评估结果，包含每条 case 的各维度分数、ChiefJudge 最终裁决和可机读统计 |
| `outputs/eval_report.md` | 面向业务方阅读的 Markdown 报告，说明整体质量、问题分布、典型低分 case 和改进建议 |
| `outputs/agent_traces.jsonl` | 各 Agent 的原始评分过程或结构化响应，便于调试和人工复核 |
| `outputs/low_confidence_cases.json` | 低置信度、高分歧或高风险 case 列表，便于后续人工抽检 |

`eval_report.md` 的具体结构见 `docs/report_format.md`。

## 本次运行结果

本仓库已使用硅基流动模型 `Qwen/Qwen2.5-32B-Instruct` 对 20 条样本完成全量评估。

| 指标 | 结果 |
| --- | ---: |
| 样本数量 | 20 |
| 有效评分 | 20 |
| 平均分 | 64.85 |
| 良好 | 4 |
| 需改进 | 9 |
| 差 | 7 |
| 需要人工复核 | 7 |
| Agent trace 行数 | 100 |

最差 3 条 case：

| case | 分数 | 主要问题 |
| --- | ---: | --- |
| `case_20` | 44.0 | 用户说退货流程复杂，回复又重复流程，未解决具体卡点 |
| `case_12` | 52.0 | 物流未更新场景只罗列原因，没有主动查询或跟进 |
| `case_01` | 56.0 | 快递放错柜场景把处理责任推给用户，缺少主动服务 |

## 报告应包含的内容

最终报告不应只给一个总分，而应解释：

- 整体质量水平和是否适合继续扩大自动回复覆盖范围；
- 各指标平均分、分布和主要短板；
- 最差若干条 case 的问题原因；
- 是否存在高风险编造、过度承诺或事实错误；
- 自动回复相对人工参考的主要差距；
- 可落地的改进建议，例如补充上下文、限制承诺、优化客服话术或增加人工转接条件。

## 局限性讨论

本评估方法仍有以下局限：

- LLM 评分存在一定主观性，不同模型或参数可能导致分数波动。
- 人工参考回复不一定是唯一正确答案，`ReferenceAlignment` 只能衡量关键点覆盖，而不能替代完整业务规则校验。
- 如果输入数据缺少订单状态、商品信息、售后规则等外部上下文，Agent 只能基于题目给定信息判断，无法验证真实业务事实。
- 对严重合规、赔付、隐私、安全类问题，自动评估结果应作为辅助判断，不能替代人工终审。
- 当前样本量有限，运行后得出的分布更适合作为这批样本的质量诊断，不能直接代表全量线上表现。
- LLM 调用依赖硅基流动服务的可用性、模型版本和网络环境，定期评估时应记录模型名、运行时间和关键参数。

## AI 工具使用情况

本项目使用 AI 工具辅助完成评估系统设计、指标拆解、Agent 职责划分、提示词和报告结构设计。实际评分阶段使用硅基流动真实 LLM 接口，由多 Agent 工作流对输入样本进行自动化判断。

AI 输出不直接作为不可复核结论。系统应保留结构化中间结果、Agent 原始判断和最终报告，便于开发者、质检人员或业务方进行人工抽检与复核。
