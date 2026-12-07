"""显式任务规划（Task Planning）。

把研究目标拆解为带阶段归属、依赖关系与人工审批点的结构化任务计划。
本模块只产出计划数据：不改写 WorkflowState、不调用工具、不触发阶段推进。
五阶段的实际执行仍由 backend/routers 与 JobManager 负责。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


# 与现有五阶段路由一一对应，并覆盖「文献检索 → 方案制定 → 实验执行 → 同行评审」闭环。
# tool 字段对应 backend/agent/tools.py 中注册的具名工具。
_STEP_TEMPLATE: tuple[dict[str, Any], ...] = (
    {
        "id": "collect_papers",
        "stage": 1,
        "name": "解析用户上传的 PDF 论文",
        "tool": "parse_uploaded_pdf",
        "depends_on": [],
        "description": "论文是运行时输入：由用户手动上传，或从检索结果下载后解析元数据。",
    },
    {
        "id": "search_literature",
        "stage": 1,
        "name": "5 源并行检索补充文献",
        "tool": "search_arxiv_papers",
        "depends_on": ["collect_papers"],
        "description": "arXiv / Semantic Scholar / OpenAlex / CrossRef / DBLP 并行检索。",
    },
    {
        "id": "select_direction",
        "stage": 1,
        "name": "主题聚类与研究方向选择",
        "tool": "cluster_topics",
        "depends_on": ["search_literature"],
        "requires_approval": True,
        "approval_key": "selected_topic",
        "description": "Human-in-the-loop 关卡：由用户选定研究方向后才推进下游阶段。",
    },
    {
        "id": "analyze_literature",
        "stage": 2,
        "name": "构建领域知识图谱",
        "tool": "build_knowledge_graph",
        "depends_on": ["select_direction"],
        "description": "从最终论文集抽取论文、作者、关键词与方法之间的关系。",
    },
    {
        "id": "write_review",
        "stage": 2,
        "name": "撰写文献综述",
        "tool": "write_literature_review",
        "depends_on": ["analyze_literature"],
        "description": "按预算生成结构化中文综述，参考文献来自真实输入元数据。",
    },
    {
        "id": "identify_gaps",
        "stage": 3,
        "name": "识别研究空白与实验思路",
        "tool": "identify_research_gaps",
        "depends_on": ["write_review"],
        "description": "基于综述与图谱定位研究空白并给出候选实验思路。",
    },
    {
        "id": "draft_proposal",
        "stage": 3,
        "name": "生成研究方案",
        "tool": "generate_research_proposal",
        "depends_on": ["identify_gaps"],
        "requires_approval": True,
        "approval_key": "research_proposal_approved",
        "description": "Human-in-the-loop 关卡：对应 /api/stage3/{id}/research-proposal/approval。",
    },
    {
        "id": "plan_experiment",
        "stage": 4,
        "name": "生成实验计划与代码",
        "tool": "generate_experiment_plan",
        "depends_on": ["draft_proposal"],
        "requires_approval": True,
        "approval_key": "experiment_plan_approved",
        "description": "Human-in-the-loop 关卡：对应 /api/stage4/{id}/experiment-plan/approval。",
    },
    {
        "id": "run_experiment",
        "stage": 4,
        "name": "本地执行实验代码并自动纠错",
        "tool": "execute_experiment_code",
        "depends_on": ["plan_experiment"],
        "description": "实验代码在受限目录中真实运行，异常时由 LLM 自动修复并重试。",
    },
    {
        "id": "write_paper",
        "stage": 5,
        "name": "撰写学术论文全文",
        "tool": "write_full_paper",
        "depends_on": ["run_experiment"],
        "description": "按大纲逐节生成，整合方案、实验结果与综述。",
    },
    {
        "id": "peer_review",
        "stage": 5,
        "name": "5 维度同行评审",
        "tool": "peer_review_paper",
        "depends_on": ["write_paper"],
        "description": "方法学、清晰度、创新性、完整性与建议，评审结果可触发回溯重做。",
    },
)


@dataclass
class TaskStep:
    id: str
    stage: int
    name: str
    tool: str
    depends_on: list[str] = field(default_factory=list)
    requires_approval: bool = False
    approval_key: str | None = None
    status: str = "pending"
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TaskPlan:
    goal: str
    steps: list[TaskStep]
    session_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "session_id": self.session_id,
            "steps": [step.to_dict() for step in self.steps],
        }

    def approval_points(self) -> list[TaskStep]:
        return [step for step in self.steps if step.requires_approval]

    def steps_at(self, stage: int) -> list[TaskStep]:
        return [step for step in self.steps if step.stage == stage]

    def ready_steps(self) -> list[TaskStep]:
        return [step for step in self.steps if step.status == "ready"]


def build_task_plan(
    goal: str,
    session_id: str | None = None,
    approved: set[str] | None = None,
    completed: set[str] | None = None,
) -> TaskPlan:
    """生成任务计划。

    approved: 已通过人工审批的 approval_key 集合。
    completed: 已完成的 step.id 集合，用于推导依赖与下游状态。
    """
    approved = set(approved or ())
    completed = set(completed or ())
    steps: list[TaskStep] = []

    for raw in _STEP_TEMPLATE:
        step = TaskStep(**raw)
        if step.id in completed:
            step.status = "done"
        elif not all(dep in completed for dep in step.depends_on):
            step.status = "blocked"
        elif step.requires_approval and step.approval_key not in approved:
            step.status = "awaiting_approval"
        else:
            step.status = "ready"
        steps.append(step)

    return TaskPlan(goal=goal.strip(), steps=steps, session_id=session_id)
