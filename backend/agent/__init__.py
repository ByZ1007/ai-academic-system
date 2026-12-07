"""Agent 编排层：任务规划、工具注册与 LangChain Core LCEL 编排。

默认旁路：编排链只生成计划与工具绑定，不改写 WorkflowState、不执行阶段任务；
真实工具调用通过显式执行器（executor.execute_tool）触发，全程留痕。
"""

from .executor import BLOCKED_TOOLS, executable_tools, execute_tool, validate_tool
from .planner import TaskPlan, TaskStep, build_task_plan
from .state import derive_progress, load_session_progress
from .tools import TOOL_REGISTRY, ToolSpec, as_langchain_tools, list_tools
from .workflow import AGENT_WORKFLOW, run_agent_workflow

__all__ = [
    "AGENT_WORKFLOW",
    "BLOCKED_TOOLS",
    "TOOL_REGISTRY",
    "TaskPlan",
    "TaskStep",
    "ToolSpec",
    "as_langchain_tools",
    "build_task_plan",
    "derive_progress",
    "executable_tools",
    "execute_tool",
    "list_tools",
    "load_session_progress",
    "run_agent_workflow",
    "validate_tool",
]
