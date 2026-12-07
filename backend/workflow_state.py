def clear_downstream_state(state: dict, from_stage: int) -> dict:
    """当从指定阶段重新生成时，清空该阶段及下游阶段的数据（保留键，设为空值）。"""
    if from_stage <= 5:
        state["paper_outline"] = None
        state["final_paper_content"] = {}
        state["peer_review"] = None
    if from_stage <= 4:
        state["experiment_plan_approved"] = False
        state["experiment_design_content"] = ""
        state["experiment_design_path"] = None
        state["experiment_plan"] = None
        state["experiment_code_path"] = None
        state["experiment_results"] = None
    if from_stage <= 3:
        state["research_proposal_approved"] = False
        state["research_proposal_feedback"] = ""
        state["research_proposal_content"] = ""
        state["research_gaps"] = []
        state["selected_gap"] = None
        state["experiment_ideas"] = []
        state["selected_experiment"] = None
    if from_stage <= 2:
        state["literature_review_content"] = ""
        state["knowledge_graph"] = None
    if from_stage <= 1:
        state["final_papers"] = []
        state["topic_clusters"] = []
        state["selected_topic"] = None
        state["downloaded_papers"] = []
    return state
