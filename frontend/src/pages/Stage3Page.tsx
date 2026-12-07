import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useWorkflowStore } from '../store/workflowStore'
import type { ResearchGap, ExperimentIdea } from '../store/workflowStore'
import { useChatStore } from '../store/chatStore'
import { useRegenerationHighlight } from '../hooks/useRegenerationHighlight'
import {
  triggerGaps, getGapsStatus, getGapsResult,
  triggerIdeas, getIdeasStatus, getIdeasResult,
  triggerProposal, getProposalStatus, getProposalResult, getProposalApproval, approveProposal,
} from '../api/stage3'
import { openOutputsFolder } from '../api/stage1'

export default function Stage3Page() {
  const navigate = useNavigate()
  const sessionId = useWorkflowStore((s) => s.sessionId)
  const stageStatus = useWorkflowStore((s) => s.stageStatus)
  const finalPapers = useWorkflowStore((s) => s.finalPapers)
  const researchGaps = useWorkflowStore((s) => s.researchGaps)
  const selectedGap = useWorkflowStore((s) => s.selectedGap)
  const experimentIdeas = useWorkflowStore((s) => s.experimentIdeas)
  const selectedExperiment = useWorkflowStore((s) => s.selectedExperiment)
  const proposalContent = useWorkflowStore((s) => s.researchProposalContent)
  const setResearchGaps = useWorkflowStore((s) => s.setResearchGaps)
  const setSelectedGap = useWorkflowStore((s) => s.setSelectedGap)
  const setExperimentIdeas = useWorkflowStore((s) => s.setExperimentIdeas)
  const setSelectedExperiment = useWorkflowStore((s) => s.setSelectedExperiment)
  const setResearchProposal = useWorkflowStore((s) => s.setResearchProposal)
  const setStageStatus = useWorkflowStore((s) => s.setStageStatus)
  const setCurrentStage = useWorkflowStore((s) => s.setCurrentStage)
  const resetDownstream = useWorkflowStore((s) => s.resetDownstream)

  const chatOpen = useChatStore((s) => s.isOpen)
  const toggleChat = useChatStore((s) => s.setIsOpen)
  const setChatContext = useChatStore((s) => s.setContext)

  const [loading, setLoading] = useState('')
  const [loadingModule, setLoadingModule] = useState('')
  const [error, setError] = useState('')
  const [gapsDone, setGapsDone] = useState(false)
  const [ideasDone, setIdeasDone] = useState(false)
  const [proposalDone, setProposalDone] = useState(false)
  const [proposalApproved, setProposalApproved] = useState(false)
  const [revisionFeedback, setRevisionFeedback] = useState('')

  // Active job tracking
  const activeJobs = useWorkflowStore((s) => s.activeJobs)
  const setActiveJob = useWorkflowStore((s) => s.setActiveJob)

  // Expandable detail states
  const [expandedGap, setExpandedGap] = useState<string | null>(null)
  const [expandedIdea, setExpandedIdea] = useState<string | null>(null)

  // Auto-scroll to regenerated module
  useRegenerationHighlight(3, {
    gaps: 'module-gaps',
    research_gaps: 'module-gaps',
    ideas: 'module-ideas',
    experiment_ideas: 'module-ideas',
    proposal: 'module-proposal',
    research_proposal: 'module-proposal',
  })
  const regeneratedModule = useWorkflowStore((s) => s.regeneratedModule)

  useEffect(() => {
    if (stageStatus[3] !== 'completed') setStageStatus(3, 'in_progress')
    if (finalPapers.length === 0) {
      navigate('/stage/1', { replace: true })
      return
    }
  }, [])

  useEffect(() => {
    if (!sessionId) return
    getProposalApproval(sessionId).then((result) => setProposalApproved(result.approved)).catch(() => {})
  }, [sessionId])

  // React to store data changes (from regeneration or initial load)
  useEffect(() => { if (researchGaps.length > 0) setGapsDone(true) }, [researchGaps])
  useEffect(() => { if (selectedGap && experimentIdeas.length > 0) setIdeasDone(true) }, [experimentIdeas, selectedGap])
  useEffect(() => { if (selectedExperiment && proposalContent) setProposalDone(true) }, [proposalContent, selectedExperiment])

  // Auto-complete: if proposal exists (e.g. after chat regeneration), mark stage as completed
  useEffect(() => {
    if (proposalApproved && proposalContent && stageStatus[3] !== 'completed') {
      setStageStatus(3, 'completed')
    }
  }, [proposalApproved, proposalContent, stageStatus])

  // When chat regenerates a module, skip to that module
  useEffect(() => {
    if (!regeneratedModule || regeneratedModule.stage !== 3) return
    const m = regeneratedModule.module
    if (m === 'proposal' || m === 'research_proposal') {
      setGapsDone(true); setIdeasDone(true); setProposalDone(true)
    } else if (m === 'ideas' || m === 'experiment_ideas') {
      setGapsDone(true); setIdeasDone(true)
    } else {
      setGapsDone(true)
    }
  }, [regeneratedModule])

  // Auto-resume active job on mount
  useEffect(() => {
    const job = activeJobs[3]
    if (!job || !sessionId) return
    if (job.type === 'gaps') {
      setLoading('恢复研究空白识别任务...'); setLoadingModule('gaps')
      pollGapsStatus(job.job_id)
    } else if (job.type === 'ideas') {
      setGapsDone(true)
      setLoading('恢复实验思路生成任务...'); setLoadingModule('ideas')
      pollIdeasStatus(job.job_id)
    } else if (job.type === 'proposal') {
      setGapsDone(true)
      setIdeasDone(true)
      setLoading('恢复研究方案撰写任务...'); setLoadingModule('proposal')
      pollProposalStatus(job.job_id)
    }
  }, [activeJobs[3]])

  const pollGapsStatus = (jid: string) => {
    const poll = async () => {
      const s = await getGapsStatus(sessionId!, jid)
      if (s.status === 'completed') {
        const r = await getGapsResult(sessionId!, jid)
        setResearchGaps(r.gaps || [])
        setGapsDone(true)
        setLoading(''); setLoadingModule('')
        setActiveJob(3, null)
      } else if (s.status === 'failed') {
        setError('研究空白识别失败: ' + (s.message || ''))
        setLoading(''); setLoadingModule('')
        setActiveJob(3, null)
      } else {
        setLoading(s.message || '识别中...')
        setTimeout(poll, 2000)
      }
    }
    poll()
  }

  const handleGenerateGaps = async () => {
    setLoading('正在识别研究空白...'); setLoadingModule('gaps')
    setError('')
    try {
      const { job_id } = await triggerGaps(sessionId!)
      setActiveJob(3, { job_id, module: 'gaps', type: 'gaps' })
      pollGapsStatus(job_id)
    } catch (e: any) { setError(e.message); setLoading(''); setLoadingModule(''); setActiveJob(3, null) }
  }

  const handleSelectGap = (gap: ResearchGap) => {
    // Just select, don't auto-trigger — user confirms explicitly
    setSelectedGap(gap)
    setExperimentIdeas([])
    setSelectedExperiment(null)
    setResearchProposal('')
    setIdeasDone(false)
    setProposalDone(false)
  }

  const pollIdeasStatus = (jid: string) => {
    const poll = async () => {
      const s = await getIdeasStatus(sessionId!, jid)
      if (s.status === 'completed') {
        const r = await getIdeasResult(sessionId!, jid)
        setExperimentIdeas(r.ideas || [])
        setIdeasDone(true)
        setLoading(''); setLoadingModule('')
        setActiveJob(3, null)
      } else if (s.status === 'failed') {
        setError('实验思路生成失败: ' + (s.message || ''))
        setLoading(''); setLoadingModule('')
        setActiveJob(3, null)
      } else {
        setLoading(s.message || '生成实验思路中...')
        setTimeout(poll, 2000)
      }
    }
    poll()
  }

  const handleConfirmGap = async () => {
    if (!selectedGap) return
    setLoading('正在生成实验思路...'); setLoadingModule('ideas')
    setError('')
    try {
      const { job_id } = await triggerIdeas(sessionId!, selectedGap)
      setActiveJob(3, { job_id, module: 'ideas', type: 'ideas' })
      pollIdeasStatus(job_id)
    } catch (e: any) { setError(e.message); setLoading(''); setLoadingModule(''); setActiveJob(3, null) }
  }

  const handleSelectIdea = (idea: ExperimentIdea) => {
    // Just select, don't auto-trigger — user confirms explicitly
    setSelectedExperiment(idea)
    setResearchProposal('')
    setProposalDone(false)
  }

  const pollProposalStatus = (jid: string) => {
    const poll = async () => {
      const s = await getProposalStatus(sessionId!, jid)
      if (s.status === 'completed') {
        const r = await getProposalResult(sessionId!, jid)
        setResearchProposal(r.content || '')
        setProposalDone(true)
        setStageStatus(3, 'awaiting_input')
        setLoading(''); setLoadingModule('')
        setActiveJob(3, null)
      } else if (s.status === 'failed') {
        setError('研究方案撰写失败: ' + (s.message || ''))
        setLoading(''); setLoadingModule('')
        setActiveJob(3, null)
      } else {
        setLoading(s.message || '撰写中...')
        setTimeout(poll, 2000)
      }
    }
    poll()
  }

  const handleConfirmIdea = async (feedback = '') => {
    if (!selectedExperiment) return
    setLoading('正在撰写研究方案...'); setLoadingModule('proposal')
    setError('')
    try {
      const { job_id } = await triggerProposal(sessionId!, selectedExperiment, feedback)
      setProposalApproved(false)
      setStageStatus(3, 'in_progress')
      setActiveJob(3, { job_id, module: 'proposal', type: 'proposal' })
      pollProposalStatus(job_id)
    } catch (e: any) { setError(e.message); setLoading(''); setLoadingModule(''); setActiveJob(3, null) }
  }

  const handleApproveProposal = async () => {
    try {
      await approveProposal(sessionId!)
      setProposalApproved(true)
      setError('')
    } catch (e: any) { setError(e.message) }
  }

  const handleNext = () => {
    if (!proposalApproved) return
    setCurrentStage(4)
    navigate('/stage/4')
  }

  const handleRegenerateGaps = () => {
    setSelectedGap(null)
    setExperimentIdeas([])
    setSelectedExperiment(null)
    setResearchProposal('')
    setIdeasDone(false)
    setProposalDone(false)
    resetDownstream(3)
    handleGenerateGaps()
  }

  const handleRegenerateIdeas = () => {
    setExperimentIdeas([])
    setSelectedExperiment(null)
    setResearchProposal('')
    setIdeasDone(false)
    setProposalDone(false)
    resetDownstream(3)
    handleConfirmGap()
  }

  const handleRegenerateProposal = () => {
    setResearchProposal('')
    setProposalDone(false)
    resetDownstream(3)
    handleConfirmIdea()
  }

  const scoreColor = (v: number) => {
    if (v >= 8) return 'text-green-600 bg-green-50'
    if (v >= 6) return 'text-blue-600 bg-blue-50'
    return 'text-yellow-600 bg-yellow-50'
  }

  // Compute best gap by composite score
  const bestGapScore = Math.max(...researchGaps.map(g => g.novelty_score * 0.5 + g.feasibility_score * 0.5), 0)
  // Compute best idea by feasibility assessment
  const ideaFeasibilityScore = (idea: ExperimentIdea) => {
    const fa = idea.feasibility_assessment || ''
    if (fa.includes('高') || fa.includes('high')) return 3
    if (fa.includes('中') || fa.includes('medium')) return 2
    return 1
  }
  const bestIdeaScore = Math.max(...experimentIdeas.map(ideaFeasibilityScore), 0)

  return (
    <div className="max-w-6xl mx-auto p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-gray-800">阶段三：研究方案撰写</h2>
        <span className="text-xs text-gray-500">基于 {finalPapers.length} 篇论文</span>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg p-3 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError('')} className="text-red-400 hover:text-red-600 ml-3">&times;</button>
        </div>
      )}

      {/* 模块 1: 研究空白识别 */}
      <section id="module-gaps">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-base font-semibold text-gray-800">1. 研究空白识别</h3>
          <div className="flex items-center gap-2">
            {gapsDone && researchGaps.length > 0 && (
              <button onClick={handleRegenerateGaps} disabled={!!loadingModule}
                className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                重新生成
              </button>
            )}
            {!gapsDone && !loadingModule && (
              <button onClick={handleGenerateGaps} className="text-xs px-3 py-1 bg-blue-600 text-white rounded-lg hover:bg-blue-700">
                识别研究空白
              </button>
            )}
          </div>
        </div>

        {loadingModule === 'gaps' && (
          <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-3">
            <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
            {loading}
          </div>
        )}

        {researchGaps.length > 0 && (
          <>
            <p className="text-xs text-amber-600 mb-3">带"推荐"标记的为创新性×可行性综合评分最高的研究方向</p>
            <div className="grid gap-3">
              {researchGaps.map((gap, i) => {
                const composite = gap.novelty_score * 0.5 + gap.feasibility_score * 0.5
                const isBest = composite === bestGapScore && bestGapScore > 0
                const isExpanded = expandedGap === gap.id

                return (
                  <div key={i}
                    className={`bg-white border rounded-xl transition-all relative ${
                      selectedGap?.title === gap.title
                        ? 'border-blue-500 ring-2 ring-blue-100'
                        : 'border-gray-200 hover:border-blue-300 cursor-pointer'
                    }`}
                    onClick={() => handleSelectGap(gap)}
                  >
                    {isBest && (
                      <span className="absolute -top-2 -right-2 text-[10px] px-2 py-0.5 bg-amber-400 text-white rounded-full font-bold shadow-sm z-10">
                        推荐
                      </span>
                    )}

                    <div className="p-4">
                      <div className="flex max-lg:flex-col items-start justify-between gap-4">
                        <div className="flex-1 min-w-0">
                          <h4 className="font-medium text-gray-800 text-sm">{gap.title}</h4>
                          <p className="text-xs text-gray-500 mt-1 line-clamp-2">{gap.description}</p>
                          {gap.relevant_citations?.length > 0 && (
                            <div className="flex flex-wrap gap-1 mt-2">
                              {gap.relevant_citations.slice(0, 5).map((c, j) => (
                                <span key={j} className="text-[10px] px-1.5 py-0.5 bg-gray-100 text-gray-500 rounded">{c}</span>
                              ))}
                            </div>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 shrink-0">
                          <span className={`text-xs px-2 py-1 rounded-full font-medium ${scoreColor(gap.novelty_score)}`}>
                            创新性 {gap.novelty_score}
                          </span>
                          <span className={`text-xs px-2 py-1 rounded-full font-medium ${scoreColor(gap.feasibility_score)}`}>
                            可行性 {gap.feasibility_score}
                          </span>
                          <span className="text-[10px] text-gray-400">
                            综合 {Math.round(composite * 10)}%
                          </span>
                          {selectedGap?.title === gap.title && (
                            <span className="text-xs text-blue-600 font-medium">已选择</span>
                          )}
                        </div>
                      </div>
                    </div>

                    {/* Expand/collapse detail */}
                    <div className="border-t border-gray-100">
                      <button
                        onClick={(e) => { e.stopPropagation(); setExpandedGap(isExpanded ? null : gap.id) }}
                        className="w-full text-[10px] text-gray-400 hover:text-gray-600 py-2 px-4 flex items-center gap-1"
                      >
                        {isExpanded ? '收起详情 ▲' : '查看详情 ▼'}
                      </button>
                      {isExpanded && (
                        <div className="px-4 pb-4 space-y-2 text-xs text-gray-600">
                          <div>
                            <span className="text-gray-400">完整描述：</span>
                            <p className="mt-1 leading-relaxed">{gap.description}</p>
                          </div>
                          <div>
                            <span className="text-gray-400">相关论文：</span>
                            <ul className="mt-1 space-y-0.5">
                              {gap.relevant_citations?.map((c, j) => (
                                <li key={j} className="text-gray-600">[{j + 1}] {c}</li>
                              ))}
                            </ul>
                          </div>
                          <div className="flex gap-4">
                            <span>创新性评分：{gap.novelty_score}/10</span>
                            <span>可行性评分：{gap.feasibility_score}/10</span>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>

            {/* 确认选择按钮 */}
            {selectedGap && !ideasDone && (
              <div className="mt-4 p-4 bg-blue-50 border border-blue-200 rounded-xl flex items-center justify-between">
                <div>
                  <p className="text-sm font-medium text-blue-800">已选择研究方向：{selectedGap.title}</p>
                  <p className="text-xs text-blue-600 mt-0.5">点击确认后将基于此方向生成实验思路</p>
                </div>
                <button
                  onClick={handleConfirmGap}
                  disabled={!!loadingModule}
                  className="px-6 py-2.5 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 disabled:opacity-50 shrink-0"
                >
                  {loadingModule === 'ideas' ? '生成中...' : '确认选择，生成实验思路'}
                </button>
              </div>
            )}
          </>
        )}

        {!researchGaps.length && loadingModule !== 'gaps' && (
          <div className="text-center py-16 text-gray-400 bg-white border border-gray-200 rounded-xl">
            点击「识别研究空白」分析领域研究机会
          </div>
        )}
      </section>

      {/* 模块 2: 实验思路 */}
      {gapsDone && selectedGap && (
        <section id="module-ideas" className="border-t pt-6">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-semibold text-gray-800">
              2. 实验思路 —— {selectedGap.title}
            </h3>
            {ideasDone && experimentIdeas.length > 0 && !loadingModule && (
              <button onClick={handleRegenerateIdeas} disabled={!!loadingModule}
                className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                重新生成
              </button>
            )}
          </div>

          {loadingModule === 'ideas' && (
            <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-3">
              <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
              {loading}
            </div>
          )}

          {experimentIdeas.length > 0 && (
            <>
              <p className="text-xs text-amber-600 mb-3">带"推荐"标记的为可实现程度最高的实验方案</p>
              <div className="grid gap-3">
                {experimentIdeas.map((idea, i) => {
                  const feasScore = ideaFeasibilityScore(idea)
                  const isBest = feasScore === bestIdeaScore && bestIdeaScore > 0
                  const isExpanded = expandedIdea === idea.id

                  return (
                    <div key={i}
                      className={`bg-white border rounded-xl transition-all relative ${
                        selectedExperiment?.title === idea.title
                          ? 'border-blue-500 ring-2 ring-blue-100'
                          : 'border-gray-200 hover:border-blue-300 cursor-pointer'
                      }`}
                      onClick={() => handleSelectIdea(idea)}
                    >
                      {isBest && (
                        <span className="absolute -top-2 -right-2 text-[10px] px-2 py-0.5 bg-amber-400 text-white rounded-full font-bold shadow-sm z-10">
                          推荐
                        </span>
                      )}

                      <div className="p-4">
                        <div className="flex max-lg:flex-col items-start justify-between gap-4">
                          <div className="flex-1 min-w-0">
                            <h4 className="font-medium text-gray-800 text-sm">{idea.title}</h4>
                            <p className="text-xs text-gray-500 mt-1 line-clamp-2">{idea.algorithm_description}</p>
                            <div className="flex flex-wrap gap-2 mt-3">
                              {idea.recommended_dataset && (
                                <div className="w-full bg-purple-50 border border-purple-200 rounded-lg p-2.5 mt-1">
                                  <span className="text-[11px] font-semibold text-purple-700">数据集</span>
                                  <p className="text-xs text-purple-800 mt-0.5 leading-relaxed line-clamp-2">{idea.recommended_dataset}</p>
                                </div>
                              )}
                              <span className={`text-[10px] px-2 py-0.5 rounded-full ${
                                idea.feasibility_assessment?.includes('高') ? 'bg-green-50 text-green-600' : 'bg-yellow-50 text-yellow-600'
                              }`}>
                                可行度: {idea.feasibility_assessment}
                              </span>
                              <span className="text-[10px] px-2 py-0.5 bg-gray-100 text-gray-500 rounded-full">
                                {idea.computational_requirements}
                              </span>
                            </div>
                          </div>
                          {selectedExperiment?.title === idea.title && (
                            <span className="text-xs text-blue-600 font-medium shrink-0">已选择</span>
                          )}
                        </div>
                      </div>

                      {/* Expand/collapse detail */}
                      <div className="border-t border-gray-100">
                        <button
                          onClick={(e) => { e.stopPropagation(); setExpandedIdea(isExpanded ? null : idea.id) }}
                          className="w-full text-[10px] text-gray-400 hover:text-gray-600 py-2 px-4 flex items-center gap-1"
                        >
                          {isExpanded ? '收起详情 ▲' : '查看详情 ▼'}
                        </button>
                        {isExpanded && (
                          <div className="px-4 pb-4 space-y-2 text-xs text-gray-600">
                            <div>
                              <span className="text-gray-400">算法描述：</span>
                              <p className="mt-1 leading-relaxed">{idea.algorithm_description}</p>
                            </div>
                            <div>
                              <span className="text-gray-400">数据集详情：</span>
                              <p className="mt-1 leading-relaxed">{idea.recommended_dataset || '未指定'}</p>
                            </div>
                            <div>
                              <span className="text-gray-400">可实现程度：</span>
                              <p className="mt-1">{idea.feasibility_assessment}</p>
                            </div>
                            <div>
                              <span className="text-gray-400">计算资源需求：</span>
                              <span className="ml-2">{idea.computational_requirements}</span>
                            </div>
                            <div>
                              <span className="text-gray-400">预期结果：</span>
                              <p className="mt-1">{idea.expected_outcomes || '未指定'}</p>
                            </div>
                          </div>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>

              {/* 确认选择按钮 */}
              {selectedExperiment && !proposalDone && (
                <div className="mt-4 p-4 bg-blue-50 border border-blue-200 rounded-xl flex items-center justify-between">
                  <div>
                    <p className="text-sm font-medium text-blue-800">已选择实验方案：{selectedExperiment.title}</p>
                    <p className="text-xs text-blue-600 mt-0.5">点击确认后将基于此方案撰写完整研究方案</p>
                  </div>
                  <button
                    onClick={() => handleConfirmIdea()}
                    disabled={!!loadingModule}
                    className="px-6 py-2.5 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 disabled:opacity-50 shrink-0"
                  >
                    {loadingModule === 'proposal' ? '撰写中...' : '确认选择，撰写研究方案'}
                  </button>
                </div>
              )}
            </>
          )}
          {!experimentIdeas.length && loadingModule !== 'ideas' && (
            <div className="text-center py-12 text-gray-400 bg-white border border-gray-200 rounded-xl">
              选择上方的研究空白并点击确认以生成实验思路
            </div>
          )}
        </section>
      )}

      {/* 模块 3: 研究方案 */}
      {ideasDone && selectedExperiment && (
        <section id="module-proposal" className="border-t pt-6">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-semibold text-gray-800">
              3. 研究方案 —— {selectedExperiment.title}
            </h3>
            {proposalDone && proposalContent && !loadingModule && (
              <button onClick={handleRegenerateProposal} disabled={!!loadingModule}
                className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                重新生成
              </button>
            )}
          </div>

          {loadingModule === 'proposal' && (
            <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-3">
              <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
              {loading}
            </div>
          )}

          {proposalContent ? (
            <div className="space-y-4">
              {/* Dataset highlight card */}
              {selectedExperiment?.recommended_dataset && (
                <div className="bg-purple-50 border-2 border-purple-300 rounded-xl p-5">
                  <div className="flex items-center gap-2 mb-2">
                    <svg className="w-5 h-5 text-purple-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                        d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4" />
                    </svg>
                    <h4 className="text-sm font-semibold text-purple-800">实验数据集</h4>
                  </div>
                  <p className="text-sm text-purple-900 leading-relaxed">{selectedExperiment.recommended_dataset}</p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <span className="text-[10px] px-2 py-0.5 bg-purple-200 text-purple-700 rounded-full">
                      来源: {selectedExperiment.recommended_dataset?.includes('http') ? '可在线获取' : '学术数据集'}
                    </span>
                    <span className="text-[10px] px-2 py-0.5 bg-purple-200 text-purple-700 rounded-full">
                      计算需求: {selectedExperiment.computational_requirements}
                    </span>
                  </div>
                </div>
              )}
              <div className="bg-white border border-gray-200 rounded-xl p-6">
                <div className="prose prose-sm max-w-none text-gray-700 whitespace-pre-wrap">{proposalContent}</div>
                <div className="mt-4 pt-4 border-t border-gray-100 flex gap-3">
                  <button
                    onClick={async () => { try { await openOutputsFolder(sessionId!) } catch {} }}
                    className="text-xs px-4 py-2 bg-green-50 text-green-600 border border-green-200 rounded-lg hover:bg-green-100 transition-colors"
                  >
                    打开所在文件夹
                  </button>
                </div>
              </div>
              <div className="border border-gray-200 rounded-lg p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="text-sm text-gray-700">方案审批：{proposalApproved ? '已通过' : '待审批'}</p>
                  {!proposalApproved && <button onClick={handleApproveProposal} className="px-4 py-2 bg-green-600 text-white text-sm rounded-lg hover:bg-green-700">批准方案</button>}
                </div>
                {!proposalApproved && <div className="space-y-2">
                  <textarea value={revisionFeedback} onChange={(e) => setRevisionFeedback(e.target.value)} rows={3} placeholder="填写修改意见，要求 Agent 按反馈修订方案" className="w-full border border-gray-300 rounded-lg p-3 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
                  <button onClick={() => handleConfirmIdea(revisionFeedback)} disabled={!revisionFeedback.trim() || !!loadingModule} className="px-4 py-2 bg-white border border-gray-300 text-gray-700 text-sm rounded-lg hover:bg-gray-50 disabled:opacity-50">按反馈重新生成</button>
                </div>}
              </div>
            </div>
          ) : (
            <div className="text-center py-12 text-gray-400 bg-white border border-gray-200 rounded-xl">
              {loadingModule === 'proposal' ? '正在生成方案...' : '点击上方的实验思路卡片以生成研究方案'}
            </div>
          )}
        </section>
      )}

      {/* 进入下一阶段 */}
      {proposalDone && proposalApproved && (
        <div className="flex justify-end pt-4 border-t">
          <button
            onClick={handleNext}
            className="px-8 py-2.5 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700"
          >
            进入阶段四：实验 →
          </button>
        </div>
      )}

      <button
        onClick={() => { setChatContext(3, 'proposal'); toggleChat(!chatOpen) }}
        className="fixed bottom-6 right-20 text-xs px-3 py-1.5 bg-white border border-gray-200 rounded-full shadow-sm hover:bg-gray-50 z-40">
        不满意？点此反馈
      </button>
    </div>
  )
}
