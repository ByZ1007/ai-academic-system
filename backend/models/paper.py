"""Pydantic 模型 —— 论文、主题聚类、检索结果"""

from pydantic import BaseModel
from typing import Literal


class PaperBase(BaseModel):
    title: str
    authors: list[str] = []
    abstract: str = ""
    year: int | None = None
    source: Literal["uploaded", "downloaded"] = "uploaded"
    source_id: str | None = None
    pdf_path: str | None = None
    keywords: list[str] = []
    citation_count: int = 0


class Paper(PaperBase):
    id: str
    selected: bool = False


class TopicCluster(BaseModel):
    id: str
    name: str
    description: str
    keywords: list[str]
    paper_ids: list[str]
    coherence_score: float = 0.0
    distinctiveness_score: float = 0.0
    coverage_score: float = 0.0


class SearchRequest(BaseModel):
    topic_id: str
    max_results: int = 20


class PaperSelectionRequest(BaseModel):
    paper_ids: list[str]
