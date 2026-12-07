import { create } from 'zustand'

export type Stage1Step = 'upload' | 'clustering' | 'topics' | 'search' | 'select'

export interface Paper {
  id: string
  title: string
  authors: string[]
  abstract: string
  year: number | null
  source: 'uploaded' | 'downloaded'
  source_id: string | null
  pdf_path: string | null
  keywords: string[]
  citation_count: number
  selected: boolean
}

export interface TopicCluster {
  id: string
  name: string
  description: string
  keywords: string[]
  paper_ids: string[]
  coherence_score: number
  distinctiveness_score: number
  coverage_score: number
}

export interface ResearchGap {
  id: string
  title: string
  description: string
  novelty_score: number
  feasibility_score: number
  relevant_citations: string[]
}

export interface ExperimentIdea {
  id: string
  title: string
  algorithm_description: string
  recommended_dataset: string
  feasibility_assessment: string
  computational_requirements: string
  expected_outcomes: string
}

interface WorkflowState {
  sessionId: string | null
  currentStage: number
  stageStatus: Record<number, 'pending' | 'in_progress' | 'completed' | 'awaiting_input'>

  // Stage 1
  stage1Step: Stage1Step
  uploadedPapers: Paper[]
  topicClusters: TopicCluster[]
  selectedTopic: TopicCluster | null
  downloadedPapers: Paper[]
  finalPapers: Paper[]

  // Stage 2
  knowledgeGraph: { nodes: any[]; edges: any[] } | null
  literatureReviewContent: string
  literatureReviewPath: string | null

  // Stage 3
  researchGaps: ResearchGap[]
  selectedGap: ResearchGap | null
  experimentIdeas: ExperimentIdea[]
  selectedExperiment: ExperimentIdea | null
  researchProposalContent: string

  // Stage 4
  experimentPlan: any | null
  experimentDesignContent: string
  experimentDesignPath: string | null
  experimentResults: any | null

  // Stage 5
  paperOutline: any | null
  paperContent: Record<string, string>
  peerReview: any | null

  // Chat regeneration tracking
  regeneratedModule: { stage: number; module: string; timestamp: number } | null

  // Active job tracking (survives navigation)
  activeJobs: Record<number, { job_id: string; module: string; type: string }>

  // Project naming
  projectName: string

  // Actions
  setSessionId: (id: string) => void
  setProjectName: (name: string) => void
  setCurrentStage: (stage: number) => void
  setStage1Step: (step: Stage1Step) => void
  setStageStatus: (stage: number, status: 'pending' | 'in_progress' | 'completed' | 'awaiting_input') => void
  setUploadedPapers: (papers: Paper[] | ((prev: Paper[]) => Paper[])) => void
  setTopicClusters: (clusters: TopicCluster[] | ((prev: TopicCluster[]) => TopicCluster[])) => void
  setSelectedTopic: (topic: TopicCluster | null) => void
  setDownloadedPapers: (papers: Paper[] | ((prev: Paper[]) => Paper[])) => void
  setFinalPapers: (papers: Paper[] | ((prev: Paper[]) => Paper[])) => void
  setKnowledgeGraph: (kg: { nodes: any[]; edges: any[] } | null) => void
  setLiteratureReview: (content: string, path: string | null) => void
  setResearchGaps: (gaps: ResearchGap[] | ((prev: ResearchGap[]) => ResearchGap[])) => void
  setSelectedGap: (gap: ResearchGap | null) => void
  setExperimentIdeas: (ideas: ExperimentIdea[] | ((prev: ExperimentIdea[]) => ExperimentIdea[])) => void
  setSelectedExperiment: (idea: ExperimentIdea | null) => void
  setResearchProposal: (content: string) => void
  setExperimentPlan: (plan: any) => void
  setExperimentDesign: (content: string, path: string | null) => void
  setExperimentResults: (results: any) => void
  setPaperOutline: (outline: any) => void
  setPaperContent: (content: Record<string, string>) => void
  setPeerReview: (review: any) => void
  setRegeneratedModule: (info: { stage: number; module: string; timestamp: number } | null) => void
  setActiveJob: (stage: number, job: { job_id: string; module: string; type: string } | null) => void
  resetDownstream: (fromStage: number) => void
}

export const useWorkflowStore = create<WorkflowState>((set) => ({
  sessionId: null,
  currentStage: 1,
  stageStatus: {},

  stage1Step: 'upload',
  uploadedPapers: [],
  topicClusters: [],
  selectedTopic: null,
  downloadedPapers: [],
  finalPapers: [],

  knowledgeGraph: null,
  literatureReviewContent: '',
  literatureReviewPath: null,

  researchGaps: [],
  selectedGap: null,
  experimentIdeas: [],
  selectedExperiment: null,
  researchProposalContent: '',

  experimentPlan: null,
  experimentDesignContent: '',
  experimentDesignPath: null,
  experimentResults: null,

  paperOutline: null,
  paperContent: {},
  peerReview: null,

  regeneratedModule: null,

  activeJobs: {},

  projectName: '',

  setSessionId: (id) => set({ sessionId: id }),
  setProjectName: (name) => set({ projectName: name }),
  setCurrentStage: (stage) => set({ currentStage: stage }),
  setStage1Step: (step: Stage1Step) => set({ stage1Step: step }),
  setStageStatus: (stage, status) =>
    set((s) => ({ stageStatus: { ...s.stageStatus, [stage]: status } })),
  setUploadedPapers: (papers) => set((s) => {
    const next = typeof papers === 'function' ? papers(s.uploadedPapers) : papers
    return Array.isArray(next) ? { uploadedPapers: next } : {}
  }),
  setTopicClusters: (clusters) => set((s) => {
    const next = typeof clusters === 'function' ? clusters(s.topicClusters) : clusters
    return Array.isArray(next) ? { topicClusters: next } : {}
  }),
  setSelectedTopic: (topic) => set({ selectedTopic: topic }),
  setDownloadedPapers: (papers) => set((s) => {
    const next = typeof papers === 'function' ? papers(s.downloadedPapers) : papers
    return Array.isArray(next) ? { downloadedPapers: next } : {}
  }),
  setFinalPapers: (papers) => set((s) => {
    const next = typeof papers === 'function' ? papers(s.finalPapers) : papers
    return Array.isArray(next) ? { finalPapers: next } : {}
  }),
  setKnowledgeGraph: (kg) => set({ knowledgeGraph: kg }),
  setLiteratureReview: (content, path) =>
    set({ literatureReviewContent: content, literatureReviewPath: path }),
  setResearchGaps: (gaps) => set((s) => {
    const next = typeof gaps === 'function' ? gaps(s.researchGaps) : gaps
    return Array.isArray(next) ? { researchGaps: next } : {}
  }),
  setSelectedGap: (gap) => set({ selectedGap: gap }),
  setExperimentIdeas: (ideas) => set((s) => {
    const next = typeof ideas === 'function' ? ideas(s.experimentIdeas) : ideas
    return Array.isArray(next) ? { experimentIdeas: next } : {}
  }),
  setSelectedExperiment: (idea) => set({ selectedExperiment: idea }),
  setResearchProposal: (content) => set({ researchProposalContent: content }),
  setExperimentPlan: (plan) => set({ experimentPlan: plan }),
  setExperimentDesign: (content, path) =>
    set({ experimentDesignContent: content, experimentDesignPath: path }),
  setExperimentResults: (results) => set({ experimentResults: results }),
  setPaperOutline: (outline) => set({ paperOutline: outline }),
  setPaperContent: (content) => set({ paperContent: content }),
  setPeerReview: (review) => set({ peerReview: review }),
  setRegeneratedModule: (info) => set({ regeneratedModule: info }),

  setActiveJob: (stage, job) =>
    set((s) => {
      const jobs = { ...s.activeJobs }
      if (job) {
        jobs[stage] = job
      } else {
        delete jobs[stage]
      }
      return { activeJobs: jobs }
    }),

  resetDownstream: (fromStage) =>
    set((s) => {
      const reset: Partial<WorkflowState> = {}
      const newStatus = { ...s.stageStatus }
      // Reset the target stage's own status (critical for chat backtrack:
      // backend pops fromStage from stage_status, frontend must match)
      newStatus[fromStage] = 'pending'
      if (fromStage <= 1) {
        reset.stage1Step = 'upload'
        reset.uploadedPapers = []; reset.topicClusters = []; reset.selectedTopic = null; reset.downloadedPapers = []; reset.finalPapers = []
        newStatus[1] = 'pending'
      }
      if (fromStage < 5) {
        reset.paperOutline = null; reset.paperContent = {}; reset.peerReview = null
        newStatus[5] = 'pending'
      }
      if (fromStage < 4) {
        reset.experimentPlan = null; reset.experimentDesignContent = ''; reset.experimentDesignPath = null; reset.experimentResults = null
        newStatus[4] = 'pending'
      }
      if (fromStage < 3) {
        reset.researchGaps = []; reset.selectedGap = null; reset.experimentIdeas = []; reset.selectedExperiment = null; reset.researchProposalContent = ''
        newStatus[3] = 'pending'
      }
      if (fromStage < 2) {
        reset.knowledgeGraph = null; reset.literatureReviewContent = ''; reset.literatureReviewPath = null
        newStatus[2] = 'pending'
      }
      reset.stageStatus = newStatus
      return { ...reset, currentStage: fromStage }
    }),
}))
