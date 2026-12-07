"""Pydantic 模型 —— 工作流状态、阶段输出、会话信息"""

from pydantic import BaseModel
from .paper import Paper, TopicCluster


class ResearchGap(BaseModel):
    id: str
    title: str
    description: str
    novelty_score: float = 0.0
    feasibility_score: float = 0.0
    relevant_citations: list[str] = []


class ExperimentIdea(BaseModel):
    id: str
    title: str
    algorithm_description: str
    recommended_dataset: str
    feasibility_assessment: str
    computational_requirements: str
    expected_outcomes: str


class PaperOutline(BaseModel):
    sections: list[dict] = []


class PeerReviewFeedback(BaseModel):
    methodology: str = ""
    clarity: str = ""
    novelty: str = ""
    completeness: str = ""
    suggestions: list[str] = []
    overall_rating: str = ""


class WorkflowState(BaseModel):
    session_id: str = ""
    current_stage: int = 1
    stage_status: dict[int, str] = {}

    # 阶段一输出
    uploaded_papers: list[Paper] = []
    topic_clusters: list[TopicCluster] = []
    selected_topic: dict | None = None
    downloaded_papers: list[Paper] = []
    final_papers: list[Paper] = []

    # 阶段二输出
    knowledge_graph: dict | None = None
    literature_review_path: str | None = None
    literature_review_content: str = ""

    # 阶段三输出
    research_gaps: list[ResearchGap] = []
    selected_gap: dict | None = None
    experiment_ideas: list[ExperimentIdea] = []
    selected_experiment: dict | None = None
    research_proposal_path: str | None = None
    research_proposal_content: str = ""

    # 阶段四输出
    experiment_plan: dict | None = None
    experiment_code_path: str | None = None
    experiment_results: dict | None = None

    # 阶段五输出
    paper_outline: dict | None = None
    final_paper_path: str | None = None
    final_paper_content: dict[str, str] = {}
    peer_review: dict | None = None
