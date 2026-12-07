import api from '../api/client'
import { useWorkflowStore } from './workflowStore'

export interface Project {
  id: string
  name: string
  updated_at: string
  current_stage: number
  paper_count: number
  stage_status: ReturnType<typeof useWorkflowStore.getState>['stageStatus']
}

export const projectKey = 'research-project'

export async function openProject(id: string, requestedStage?: number, signal?: AbortSignal) {
  const { data } = await api.get('/projects/' + encodeURIComponent(id), { signal })
  if (signal?.aborted) return
  const state = data.state
  const stage = Math.min(requestedStage || 5, data.current_stage)
  sessionStorage.setItem(projectKey, id)
  useWorkflowStore.setState({
    ...useWorkflowStore.getInitialState(),
    sessionId: id,
    projectName: state.project_name || '',
    currentStage: stage,
    stageStatus: data.stage_status,
    uploadedPapers: state.uploaded_papers || [],
    topicClusters: state.topic_clusters || [],
    selectedTopic: state.selected_topic || null,
    downloadedPapers: state.downloaded_papers || [],
    finalPapers: state.final_papers || [],
    knowledgeGraph: state.knowledge_graph || null,
    literatureReviewContent: state.literature_review_content || '',
    literatureReviewPath: state.literature_review_path || null,
    researchGaps: state.research_gaps || [],
    selectedGap: state.selected_gap || null,
    experimentIdeas: state.experiment_ideas || [],
    selectedExperiment: state.selected_experiment || null,
    researchProposalContent: state.research_proposal_content || '',
    experimentPlan: state.experiment_plan || null,
    experimentDesignContent: state.experiment_design_content || '',
    experimentDesignPath: state.experiment_design_path || null,
    experimentResults: state.experiment_results || null,
    paperOutline: state.paper_outline || null,
    paperContent: state.final_paper_content || {},
    peerReview: state.peer_review || null,
  })
  return stage
}
