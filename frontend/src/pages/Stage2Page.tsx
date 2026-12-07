import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useWorkflowStore } from '../store/workflowStore'
import { useDashboardStore } from '../store/dashboardStore'
import { useChatStore } from '../store/chatStore'
import { useRegenerationHighlight } from '../hooks/useRegenerationHighlight'
import KnowledgeGraph from '../components/visualization/KnowledgeGraph'
import { triggerKG, getKGStatus, getKGResult, triggerReview, getReviewStatus, getReviewResult } from '../api/stage2'
import { openOutputsFolder } from '../api/stage1'

export default function Stage2Page() {
  const navigate = useNavigate()
  const sessionId = useWorkflowStore((s) => s.sessionId)
  const finalPapers = useWorkflowStore((s) => s.finalPapers)
  const knowledgeGraph = useWorkflowStore((s) => s.knowledgeGraph)
  const reviewContent = useWorkflowStore((s) => s.literatureReviewContent)
  const setKnowledgeGraph = useWorkflowStore((s) => s.setKnowledgeGraph)
  const setLiteratureReview = useWorkflowStore((s) => s.setLiteratureReview)
  const setStageStatus = useWorkflowStore((s) => s.setStageStatus)
  const setCurrentStage = useWorkflowStore((s) => s.setCurrentStage)
  const resetDownstream = useWorkflowStore((s) => s.resetDownstream)
  const activeJobs = useWorkflowStore((s) => s.activeJobs)
  const setActiveJob = useWorkflowStore((s) => s.setActiveJob)

  const chatOpen = useChatStore((s) => s.isOpen)
  const toggleChat = useChatStore((s) => s.setIsOpen)
  const setChatContext = useChatStore((s) => s.setContext)

  const [loading, setLoading] = useState('')
  const [loadingModule, setLoadingModule] = useState('')
  const [error, setError] = useState('')
  const kgDone = !!knowledgeGraph?.nodes?.length
  const reviewDone = reviewContent.trim().length >= 100 && !/^(错误|无法生成)/.test(reviewContent.trim())
  const starting = useRef(false)
  const autoStarted = useRef<string | null>(null)
  const job = activeJobs[2]

  useRegenerationHighlight(2, {
    kg: 'module-kg',
    knowledge_graph: 'module-kg',
    review: 'module-review',
    literature_review: 'module-review',
  })
  useEffect(() => {
    if (!sessionId) return
    if (finalPapers.length === 0) {
      navigate('/stage/1', { replace: true })
      return
    }
    if (!kgDone && !job && autoStarted.current !== sessionId) {
      autoStarted.current = sessionId
      void handleExtractKG()
    }
  }, [sessionId, finalPapers.length, kgDone, job])

  useEffect(() => {
    setStageStatus(2, kgDone && reviewDone && !job && !loadingModule ? 'completed' : 'in_progress')
  }, [kgDone, reviewDone, job, loadingModule, setStageStatus])

  // One polling loop per job; navigation/session changes dispose stale requests.
  useEffect(() => {
    if (!sessionId || !job) return
    let disposed = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let failures = 0
    const started = Date.now()
    const isKG = job.module === 'kg'
    const current = () => !disposed && useWorkflowStore.getState().sessionId === sessionId &&
      useWorkflowStore.getState().activeJobs[2]?.job_id === job.job_id
    setError('')
    setLoadingModule(isKG ? 'kg' : 'review')
    setLoading(isKG ? '正在提取知识图谱...' : '正在撰写文献综述...')
    const finish = (message = '') => {
      if (!current()) return
      const state = useWorkflowStore.getState()
      const completed = !message && !!state.knowledgeGraph?.nodes?.length &&
        state.literatureReviewContent.trim().length >= 100 && !/^(错误|无法生成)/.test(state.literatureReviewContent.trim())
      useDashboardStore.getState().addEvent({
        type: message ? 'error' : completed ? 'stage_change' : 'text', stage: 2,
        module: isKG ? 'knowledge_graph' : 'literature_review', timestamp: new Date().toISOString(),
        message: message || '任务结果已加载', details: { status: message ? 'failed' : 'completed', stage_completed: completed },
      })
      setError(message)
      setLoading('')
      setLoadingModule('')
      setActiveJob(2, null)
    }
    const poll = async () => {
      try {
        const status = await (isKG ? getKGStatus : getReviewStatus)(sessionId, job.job_id)
        if (!current()) return
        if (status.status === 'completed') {
          const result = await (isKG ? getKGResult : getReviewResult)(sessionId, job.job_id)
          if (!current()) return
          if (isKG) {
            if (!result.nodes?.length || !Array.isArray(result.edges)) throw new Error('知识图谱为空或格式无效，请重试')
            setKnowledgeGraph(result)
          } else {
            if (!result.content || result.content.trim().length < 100 || /^(错误|无法生成)/.test(result.content.trim())) throw new Error('综述内容无效，请重试')
            setLiteratureReview(result.content, null)
          }
          finish()
          return
        }
        if (['failed', 'cancelled', 'not_found'].includes(status.status)) {
          finish(status.status === 'not_found' ? '任务已失效（服务可能已重启），请重新生成。' : status.message || '任务失败，请重试')
          return
        }
        setLoading(status.message || '正在等待模型输出...')
        failures = 0
      } catch (e: any) {
        if (!current()) return
        failures += 1
        if (failures >= 3 || e.message?.includes('无效')) {
          finish(e.response?.data?.error || e.message || '无法获取任务状态，请重试')
          return
        }
        setLoading('状态查询暂时失败，正在重新连接...')
      }
      if (current()) {
        if (Date.now() - started > 150000) {
          finish('等待结果超时，请重试；正在执行的任务会自动复用。')
        } else timer = setTimeout(poll, 2000)
      }
    }
    void poll()
    return () => { disposed = true; clearTimeout(timer) }
  }, [sessionId, job?.job_id, job?.module, setActiveJob, setKnowledgeGraph, setLiteratureReview])

  const startGeneration = async (module: 'kg' | 'review') => {
    if (!sessionId || starting.current || useWorkflowStore.getState().activeJobs[2]) return
    starting.current = true
    setError('')
    setLoading(module === 'kg' ? '正在提取知识图谱...' : '正在撰写文献综述...')
    setLoadingModule(module)
    useDashboardStore.getState().addEvent({
      type: 'progress', stage: 2, module, timestamp: new Date().toISOString(),
      message: '正在提交生成任务', details: { status: 'running' },
    })
    try {
      const { job_id } = await (module === 'kg' ? triggerKG : triggerReview)(sessionId)
      if (useWorkflowStore.getState().sessionId !== sessionId) return
      setActiveJob(2, { job_id, module, type: module === 'kg' ? 'extract_kg' : 'generate_review' })
    } catch (e: any) {
      if (useWorkflowStore.getState().sessionId !== sessionId) return
      setError(e.response?.data?.error || e.message)
      useDashboardStore.getState().addEvent({
        type: 'error', stage: 2, module, timestamp: new Date().toISOString(),
        message: e.response?.data?.error || e.message, details: { status: 'failed' },
      })
      setLoading('')
      setLoadingModule('')
    } finally { starting.current = false }
  }
  const handleExtractKG = () => startGeneration('kg')
  const handleGenerateReview = () => startGeneration('review')

  const handleNext = () => {
    setCurrentStage(3)
    navigate('/stage/3')
  }

  const handleRegenerateKG = () => {
    resetDownstream(2)
    handleExtractKG()
  }

  const handleRegenerateReview = () => {
    resetDownstream(2)
    handleGenerateReview()
  }

  return (
    <div className="max-w-6xl mx-auto p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-gray-800">阶段二：论文分析与综述</h2>
        <span className="text-xs text-gray-500">基于 {finalPapers.length} 篇论文</span>
      </div>

      {error && <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg p-3">{error}</div>}

      {/* 模块 1: 知识图谱 */}
      <section id="module-kg">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-base font-semibold text-gray-800">1. 领域知识图谱</h3>
          <div className="flex items-center gap-2">
            {kgDone && knowledgeGraph && !loadingModule && (
              <button onClick={handleRegenerateKG} className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                重新生成
              </button>
            )}
            {!kgDone && !loadingModule && (
              <button onClick={handleExtractKG} className="text-xs px-3 py-1 bg-blue-600 text-white rounded-lg hover:bg-blue-700">
                生成知识图谱
              </button>
            )}
          </div>
        </div>

        {loadingModule === 'kg' && (
          <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-3">
            <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
            {loading}
          </div>
        )}

        {knowledgeGraph && <KnowledgeGraph data={knowledgeGraph} papers={finalPapers} />}
        {!knowledgeGraph && loadingModule !== 'kg' && (
          <div className="text-center py-16 text-gray-400 bg-white border border-gray-200 rounded-xl">
            点击「生成知识图谱」提取领域实体和关系
          </div>
        )}
      </section>

      {/* 模块 2: 文献综述 */}
      {kgDone && (
        <section id="module-review" className="border-t pt-6">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-semibold text-gray-800">2. 文献综述</h3>
            <div className="flex items-center gap-2">
              {reviewDone && reviewContent && !loadingModule && (
                <button onClick={handleRegenerateReview} className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                  重新生成
                </button>
              )}
              {!reviewDone && !loadingModule && (
                <button onClick={handleGenerateReview} className="text-xs px-3 py-1 bg-blue-600 text-white rounded-lg hover:bg-blue-700">
                  生成文献综述
                </button>
              )}
            </div>
          </div>

          {loadingModule === 'review' && (
            <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-3">
              <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
              {loading}
            </div>
          )}

          {reviewContent ? (
            <div className="bg-white border border-gray-200 rounded-xl p-6">
              <div className="prose prose-sm max-w-none text-gray-700 whitespace-pre-wrap">{reviewContent}</div>
              <div className="mt-4 pt-4 border-t border-gray-100 flex gap-3">
                <button
                  onClick={async () => {
                    try { await openOutputsFolder(sessionId!) } catch {}
                  }}
                  className="text-xs px-4 py-2 bg-green-50 text-green-600 border border-green-200 rounded-lg hover:bg-green-100 transition-colors"
                >
                  打开所在文件夹
                </button>
              </div>
            </div>
          ) : loadingModule !== 'review' && (
            <div className="text-center py-12 text-gray-400 bg-white border border-gray-200 rounded-xl">
              点击「生成文献综述」撰写结构化综述
            </div>
          )}
        </section>
      )}

      {/* 进入下一阶段 */}
      {kgDone && reviewDone && !loadingModule && (
        <div className="flex justify-end pt-4 border-t">
          <button
            onClick={handleNext}
            className="px-8 py-2.5 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700"
          >
            进入阶段三：研究方案 →
          </button>
        </div>
      )}

      <button
        onClick={() => { setChatContext(2, 'review'); toggleChat(!chatOpen) }}
        className="fixed bottom-6 right-20 text-xs px-3 py-1.5 bg-white border border-gray-200 rounded-full shadow-sm hover:bg-gray-50 z-40">
        不满意？点此反馈
      </button>
    </div>
  )
}
