# Agent Skill 评估快速上手

MCP-CriticAgent 的 Skill 评估子系统是一套**确定性评估内核**：静态校验、双轨对比评分、tool-call 断言、触发准确性判定、benchmark 统计全部本地完成，不内置任何模型 API 依赖。

**架构定位（宿主 agent 模式）**：本评估器设计为可被打包成一个 skill，由宿主 agent（Codex / Claude Code 等）驱动——需要智能的部分（生成 with/without 两轮输出、rubric 判分）由宿主 agent 自己完成，本内核负责确定性的校验、评分、聚合。这与 anthropics/skills 的 skill-creator 架构一致：`scripts/` 是确定性工具，LLM 工作由读了 SKILL.md 的 agent 承担。CLI 的评估路径因此只保留确定性输入（`--target-output` / `--baseline-output`）；程序化 API（`run_skill_evals`）接受任意 provider / judge 注入。

评估语义对齐调研的第一梯队开源项目：静态规范参考 `agentskills/agentskills` 的 `skills-ref`；行为评估的 prompt 渲染、文件附件、judge 评分协议和 tool-call 断言参考 `darkrishabh/agent-skills-eval`；触发评估和 benchmark schema 参考 anthropics/skills 的 skill-creator。

## 三维评价体系与完备性依据

| 维度 | 回答的问题 | 封闭模型（完备性依据） | 包含的机制 |
| --- | --- | --- | --- |
| 规范合规 | 装不装得上 | **加载管线**（规范定义）：发现 → 解析 → 进 catalog → 激活 → 资源解析，五站全测 | 目录名/SKILL.md 存在、frontmatter 合法（含 block scalar）、name/description 约束、正文超长警告、引用文件存在、**脚本健康**（Python 语法检查、空文件警告） |
| 行为增益 | 用上了有没有用 | **可观测通道**（物理穷尽）：文本 / 工具调用 / 文件副作用 / 执行轨迹，四通道全有断言 | with/without 双轨 `pass_rate_delta`；确定性断言、rubric judge（fail-closed）、tool-call 断言（捕获不执行）、**file 断言**（含 transcript.txt 轨迹约定）；`--iterations` mean±stddev + **断言体检**保障测量可信 |
| 触发准确性 | 会不会被用上 | **二分类评估**（数学框架）：双向错误 × 跨边界输入 × 工作条件 × 测量保真 | `<available_skills>` catalog 探针、trigger_rate/threshold、near-miss 负例、distractors 干扰项 |

正交检查：**安全扫描**（不属于"装不装得上"，属于"装了会不会害你"）——secrets/私钥/硬编码凭证为 error，curl|sh、rm -rf、base64 解码执行、凭证外传指令等风险模式为 warning。信号源：aws-samples/sample-agent-skill-eval 与 SkillLens。

评分机制与测量统计服务于"行为增益"这一维，不单列为维度。

### 完备性声明的边界

- **类别完备**：三个封闭模型的每个格子都有检测器（规范定义 / 测量定义 / 数学框架分别背书封闭性）。
- **永远开放的三件事**：格子内样本是抽样（断言体检持续压缩此局限）；检测器保真度是经验问题（触发探针为自陈式，与真实激活可能有偏差，校准实验在 roadmap）；模型封闭性挂在当前生态版本（复查触发：agentskills 规范更新、skill-creator 大版本）。
- **已声明不测**：泛化性受用例样本量限制；多轮对话中的触发；渐进披露质量（触发后读没读对 references）；compatibility 声明属实性。
- **Roadmap（原创角度）**：无害性外溢测试（无关任务上 delta 应 ≈0）、catalog 挤压曲线（trigger_rate 随干扰项数量的衰减）、触发校准实验（自陈 vs 真实激活一致率）。

## Skill 目录结构

```text
my-skill/
├── SKILL.md              # 必须；YAML frontmatter + 指令正文
├── scripts/              # 可选；SKILL.md 里引用的脚本
├── references/           # 可选；补充文档
├── assets/               # 可选；模板等资源
└── evals/
    ├── evals.json           # 行为评估用例
    ├── trigger_queries.json # 可选；触发评估 query 集
    └── files/               # 可选；用例附带的 fixture 文件
```

`SKILL.md` frontmatter 至少要有 `name` 和 `description`，且 `name` 必须与目录名一致（小写字母、数字、连字符）。frontmatter 支持 YAML block scalar（`description: >` 折叠 / `description: |` 保留换行）。

## evals.json 格式

```json
{
  "skill_name": "my-skill",
  "evals": [
    {
      "id": "basic",
      "prompt": "Summarize the attached revenue file.",
      "files": ["evals/files/q3.csv"],
      "expected_output": "total revenue",
      "assertions": [
        {"type": "contains", "value": "total revenue"},
        {"type": "not_contains", "value": "I cannot"},
        {"type": "regex", "value": "\\d+"},
        "The answer explains the trend clearly"
      ]
    }
  ]
}
```

说明：

- `assertions` 分两类：
  - 确定性断言（本地评分）：`contains`、`not_contains`、`regex`、`equals` 四种 `{"type": ..., "value": ...}` 对象，或 `contains: xxx` / `not-contains: xxx` 前缀简写；
  - rubric 断言（自由文本）：纯字符串。程序化注入 judge 时由 judge 评分（协议见下），无 judge 时退化为 substring 匹配。
- 断言字段同时接受 `assertions` 和 `expectations`（openai/plugins skill 语料使用后者）。
- 没有 `assertions` 时使用 `expected_output`：有 judge 交给 judge 评，无 judge 退化为 substring 匹配。
- `files` 是相对 skill 目录的路径，内容以 `<file path="..." kind="..." bytes="...">` 块注入 prompt（with/without 两种模式都注入）。文本直接内联；超过 64KB 截断（`kind="too-large"`）；二进制跳过（`kind="binary-skipped"`）；不存在标记 `kind="missing"`、不中断评估；路径越出 skill 目录直接报错。
- `with_skill` 模式的 system message 除 SKILL.md 正文外，还包含 `references/` 下 .md/.mdx 全文和 `scripts/` 清单（只带 shebang 首行，不带脚本全文）。

## judge 评分协议（rubric assertions，程序化注入）

评分协议参考 `agent-skills-eval` 的 `grade.ts`，实现在 `src/core/skill_judge.py`：

- judge 收到严格 JSON 输出要求和评分原则（每个 PASS 必须给出具体证据、不给怀疑的好处、有标签无实质判 FAIL）；
- 返回不可解析时重试一次（附上坏响应）；仍失败则 fail-closed，所有 rubric 断言判 FAIL；
- judge 遗漏的断言同样判 FAIL。

宿主 agent 模式下，judge 就是宿主 agent 自己（或它 spawn 的 subagent）：对每条 rubric 断言按上述协议产出 `{text, passed, evidence}`。程序化用法：

```python
from src.core.skill_runner import LlmJudge, run_skill_evals

result = run_skill_evals(skill_dir, target_provider=my_provider, judge=LlmJudge(my_judge_provider))
```

`my_provider` 只需实现 `complete(prompt) -> str`（可选 `complete_chat(system, user, tools)`）。

## 静态校验（无需模型）

```powershell
# 单个 skill
uv run python -m src.main eval-skill <skill_dir> --strict --json

# 扫描整个 skill 集合并输出健康汇总
uv run python -m src.main list-skills <root> --health --strict --json
```

## 行为评估（CLI：确定性输入）

宿主 agent（或人工）先取得 with/without 两轮输出，交给内核评分：

```powershell
uv run python -m src.main eval-skill <skill_dir> `
  --run-evals `
  --target-output "<with-skill 轮的输出>" `
  --baseline-output "<without-skill 轮的输出>"
```

## tool-call 断言（捕获不执行）

用例可以带 OpenAI 格式的 `tools` 定义；provider 返回的 `tool_calls` 被**捕获但不执行**，用确定性断言本地评分：

```json
{
  "id": "uses-search",
  "prompt": "What is the latest revenue figure?",
  "tools": [
    {"type": "function", "function": {"name": "search", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}}}
  ],
  "tool_assertions": [
    {"type": "tool-called", "name": "search"},
    {"type": "tool-not-called", "name": "delete_file"},
    {"type": "tool-arg-contains", "name": "search", "path": "query", "value": "revenue"},
    {"type": "tool-arg-matches", "name": "search", "path": "query", "pattern": "revenue|earnings"},
    {"type": "tool-arg-equals", "name": "search", "path": "files[0]", "value": "a.csv"},
    {"type": "tool-call-count", "name": "search", "min": 1, "max": 2}
  ]
}
```

`path` 支持点号和下标（`input.command`、`files[0]`）。这层测的是"模型打算怎么用工具"，介于纯文本评估和真实执行之间。

## file 断言（文件产物 + 执行轨迹）

对齐 skill-creator 的 grader（对 outputs/ 目录评分）：宿主 agent 跑完用例后把产物目录交给内核评。四种类型：

```json
{
  "id": "makes-report",
  "prompt": "Build the quarterly report.",
  "file_assertions": [
    {"type": "file-exists", "path": "report.html"},
    {"type": "file-not-exists", "path": "debug.log"},
    {"type": "file-contains", "path": "report.html", "value": "revenue"},
    {"type": "file-matches", "path": "report.html", "pattern": "<h1>.*</h1>"},
    {"type": "file-contains", "path": "transcript.txt", "value": "read SKILL.md",
     "description": "the agent consulted the skill during the run"}
  ]
}
```

**保留约定**：`transcript.txt` 承载该轮的执行轨迹——宿主把 transcript 写进产物目录，过程质量断言（是否遵循 skill 流程、有没有乱重试）就走同一套 file 断言机制，这是行为增益维度的"执行轨迹"通道。

CLI 用法：`--target-outputs-dir <dir>` / `--baseline-outputs-dir <dir>` 分别指定两轮的产物目录；程序化用法：provider 返回的 `ProviderResult.output_files` 直接携带产物。

## 断言体检（测量可信度）

有 baseline 时自动运行（`summary.assertion_audit`），规则来自 agentskills 官方 evaluating-skills 指南：

- **无区分度断言**（两轮都通过）：模型不带 skill 也能满足，虚增通过率、测不出 skill 价值，建议删除或加严；
- **恒失败断言**（两轮都失败）：断言写错、过难或检查了错误的东西，建议修正。

CLI 报告会对两类断言输出 ⚠ 警告。

## 多次迭代与 benchmark 统计

单次运行受模型随机性影响，`--iterations N` 让每个用例每种模式跑 N 轮，summary 增加 `benchmark` 块（对齐 skill-creator / agentskills 官方 `benchmark.json` schema）：

```powershell
uv run python -m src.main eval-skill <skill_dir> --run-evals ... --iterations 3
```

输出 `run_summary.with_skill / without_skill` 的 `pass_rate` / `time_seconds` / `tokens` 各自 mean±stddev，以及两者的 delta。stddev 高说明用例 flaky 或 skill 指令有歧义。

## 触发准确性评估（description 质量）

skill 的 description 决定 agent 会不会选中它。`--check-triggers` 按 anthropics/skills skill-creator 的方法评测：把 skill 放进官方 `<available_skills>` catalog 注入 prompt，让模型对每条 query 决定激活哪个 skill，每条 query 跑 `--trigger-runs` 次（默认 3）算 trigger_rate，正例要求 ≥ `--trigger-threshold`（默认 0.5）、负例要求低于阈值。

query 集格式（`evals/trigger_queries.json` 或 `--trigger-queries` 指定）：

```json
[
  {"query": "summarize this email thread https://mail.google.com/...", "should_trigger": true},
  {"query": "write a fibonacci function", "should_trigger": false}
]
```

建议约 20 条、正负各半；最有价值的负例是 near-miss（与 skill 共享关键词但需要别的能力）。可用 `--distractors-root <dir>` 把其他 skill 加入 catalog 作干扰项，测试更真实。宿主 agent 模式下由宿主对每条 query 作激活决策；CLI 冒烟可用 `--target-output <skill名>` 验证链路。

报告输出 accuracy、should-trigger / should-not-trigger 分项通过率和失败 query 明细；accuracy < 1.0 时 exit 1。

已知局限：探针是"自陈式"（问模型会选哪个 skill），与真实 agent 的实际激活行为可能存在偏差；更高保真的方式是宿主 agent 在真实会话里观察自身的 skill 激活。

## 生态兼容性

- 断言字段兼容 `assertions` / `expectations`；frontmatter 兼容 YAML block scalar。
- 已用真实语料冒烟：openai/plugins 的 gmail / moody-s skill（静态校验 + evals 解析）、promptfoo `.agents/skills`（集合扫描）、skillsbench 的 docx skill。

## 保存 JSON 报告

```powershell
uv run python -m src.main eval-skill <skill_dir> --run-evals ... --output reports\my-skill.json
```

报告 payload 里除了完整 `eval_run`，还有一个精简 `report` 块：

- `skill_valid`：静态校验是否通过
- `with_skill_pass_rate` / `without_skill_pass_rate`：两种模式的通过率
- `pass_rate_delta` / `skill_improved_over_baseline`：skill 相对 baseline 的提升
- `provider_usage`：调用次数与延迟统计
- `eval_run.summary.grading`：judge 是否启用及 judge 模型
- `failed_runs`：失败用例及未通过的 assertion 证据
- `trigger`（启用触发评估时）：accuracy、分项通过率、失败 query

（token/耗时的原始差值仍保留在 `eval_run.summary.skill_uplift` 里供程序化消费，但不作为评价维度呈现。）

## 退出码

- 静态校验失败：exit 1
- `with_skill` pass rate 低于 1.0：exit 1
- 触发准确性 accuracy 低于 1.0：exit 1
- 其余情况：exit 0
