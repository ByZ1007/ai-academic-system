"""统一工具注册表（Tool Calling）。

把 backend/services 与阶段路由里已经存在的真实函数注册为 LangChain
`StructuredTool`，供 Agent 编排层规划、绑定与（显式）调用。

注册本身不执行任何工具；只有调用 tool.invoke / tool.ainvoke 才会落到真实服务。
异步服务请用 ainvoke，同步服务两者皆可。
"""

from __future__ import annotations

import asyncio
import inspect
import json
from dataclasses import dataclass
from typing import Any, Callable

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from ..services import (
    cluster_service,
    experiment_service,
    knowledge_graph,
    paper_service,
    proposal_service,
    review_service,
    writing_service,
)
from ..services.prompt_pipeline import build_messages
from ..routers.stage4_experiment import _run_code


class AgentToolInput(BaseModel):
    """工具统一入参：payload 是 JSON 字符串，键为 handler 的真实参数名。"""

    payload: str = Field(default="{}", description="JSON 对象字符串，键为真实服务函数的参数名")
    session_id: str = Field(default="", description="可选会话 ID，用于 WebSocket 事件推送")


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    stage: int
    capability: str
    handler: Callable[..., Any]

    @property
    def parameters(self) -> list[str]:
        return list(inspect.signature(self.handler).parameters)

    @property
    def signature(self) -> str:
        return str(inspect.signature(self.handler))

    @property
    def is_async(self) -> bool:
        return inspect.iscoroutinefunction(self.handler)

    @property
    def entrypoint(self) -> str:
        return f"{self.handler.__module__}.{self.handler.__name__}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "stage": self.stage,
            "capability": self.capability,
            "entrypoint": self.entrypoint,
            "signature": self.signature,
            "parameters": self.parameters,
            "is_async": self.is_async,
        }


# ─── 注册表：每一项都绑定到一个真实的现有实现 ───
_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("parse_uploaded_pdf", "解析用户上传的 PDF，提取标题/作者/摘要/关键词", 1, "输入解析", paper_service.parse_pdf),
    ToolSpec("search_arxiv_papers", "从 arXiv 检索论文", 1, "文献检索", paper_service.search_arxiv),
    ToolSpec("search_semantic_scholar", "从 Semantic Scholar 检索论文", 1, "文献检索", paper_service.search_semantic_scholar),
    ToolSpec("search_openalex_papers", "从 OpenAlex 检索论文", 1, "文献检索", paper_service.search_openalex),
    ToolSpec("search_crossref_papers", "从 CrossRef 检索论文", 1, "文献检索", paper_service.search_crossref),
    ToolSpec("search_dblp_papers", "从 DBLP 检索论文", 1, "文献检索", paper_service.search_dblp),
    ToolSpec("cluster_topics", "把论文集聚类成 3-5 个候选研究方向", 1, "主题聚类", cluster_service.cluster_papers),
    ToolSpec("build_knowledge_graph", "从论文集抽取知识图谱", 2, "知识图谱", knowledge_graph.extract_knowledge_graph),
    ToolSpec("write_literature_review", "生成结构化中文文献综述", 2, "综述生成", review_service.generate_literature_review),
    ToolSpec("identify_research_gaps", "识别研究空白", 3, "方案生成", proposal_service.identify_research_gaps),
    ToolSpec("generate_experiment_ideas", "生成候选实验思路", 3, "方案生成", proposal_service.generate_experiment_ideas),
    ToolSpec("generate_research_proposal", "生成完整研究方案", 3, "方案生成", proposal_service.generate_research_proposal),
    ToolSpec("generate_experiment_plan", "生成实验计划与可执行代码", 4, "实验执行", experiment_service.generate_experiment_plan),
    ToolSpec("execute_experiment_code", "在受限目录中真实运行实验代码", 4, "实验执行", _run_code),
    ToolSpec("generate_experiment_design", "生成实验设计文档", 4, "文档生成", experiment_service.generate_experiment_design),
    ToolSpec("write_full_paper", "按大纲撰写论文全文", 5, "文档生成", writing_service.write_full_paper),
    ToolSpec("peer_review_paper", "对论文做 5 维度同行评审", 5, "同行评审", writing_service.peer_review_paper),
    ToolSpec("prepare_llm_messages", "用 LangChain ChatPromptTemplate 归一化消息", 0, "提示词编排", build_messages),
)

TOOL_REGISTRY: dict[str, ToolSpec] = {spec.name: spec for spec in _SPECS}


def list_tools() -> list[dict[str, Any]]:
    """返回可供 API / 前端读取的工具清单（不含函数对象）。"""
    return [spec.to_dict() for spec in TOOL_REGISTRY.values()]


def _prepare_kwargs(spec: ToolSpec, payload: str, session_id: str) -> dict[str, Any]:
    try:
        kwargs = json.loads(payload or "{}")
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("payload 必须是合法的 JSON 对象字符串") from exc
    if not isinstance(kwargs, dict):
        raise ValueError("payload 必须解析为 JSON 对象")

    allowed = spec.parameters
    unknown = sorted(set(kwargs) - set(allowed))
    if unknown:
        raise ValueError(f"{spec.name} 不接受参数 {unknown}；可用参数：{allowed}")
    if session_id and "session_id" in allowed and "session_id" not in kwargs:
        kwargs["session_id"] = session_id
    return kwargs


def _stringify(result: Any) -> str:
    if isinstance(result, str):
        return result
    try:
        return json.dumps(result, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(result)


def _make_runners(spec: ToolSpec):
    """为每个 spec 生成同步/异步 runner，闭包绑定避免循环内延迟绑定。"""

    def run(payload: str = "{}", session_id: str = "") -> str:
        kwargs = _prepare_kwargs(spec, payload, session_id)
        if spec.is_async:
            raise RuntimeError(f"{spec.name} 是异步服务，请使用 ainvoke(...) 调用")
        return _stringify(spec.handler(**kwargs))

    async def arun(payload: str = "{}", session_id: str = "") -> str:
        kwargs = _prepare_kwargs(spec, payload, session_id)
        if spec.is_async:
            result = await spec.handler(**kwargs)
        else:
            result = await asyncio.to_thread(spec.handler, **kwargs)
        return _stringify(result)

    return run, arun


def as_langchain_tools() -> list[StructuredTool]:
    """把注册表转换成 LangChain Core 的 StructuredTool 列表。"""
    tools: list[StructuredTool] = []
    for spec in TOOL_REGISTRY.values():
        run, arun = _make_runners(spec)
        tools.append(
            StructuredTool.from_function(
                func=run,
                coroutine=arun,
                name=spec.name,
                description=(
                    f"[阶段{spec.stage}·{spec.capability}] {spec.description}；"
                    f"真实入口 {spec.entrypoint}{spec.signature}"
                ),
                args_schema=AgentToolInput,
                infer_schema=False,
            )
        )
    return tools
