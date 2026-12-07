import { useState, useEffect } from 'react'
import api from '../api/client'
import { useNavigate } from 'react-router-dom'
import { useWorkflowStore } from '../store/workflowStore'
import { useChatStore } from '../store/chatStore'
import { useRegenerationHighlight } from '../hooks/useRegenerationHighlight'
import { openOutputsFolder } from '../api/stage1'
import {
  triggerExperimentPlan, getPlanStatus, getPlanResult, getPlanApproval, approveExperimentPlan,
  cancelExperimentPlan,
  runExperiment, getRunStatus, getRunResult,
  cancelExperimentRun,
  triggerExperimentDesign, getDesignStatus, getDesignResult,
  cancelExperimentDesign, getDesignDownloadUrl,
} from '../api/stage4'

function renderMarkdown(md: string): string {
  let html = md.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
  // Code blocks
  html = html.replace(/```(\w*)\n([\s\S]*?)```/g, '<pre class="bg-gray-900 text-gray-100 text-xs rounded-lg p-4 overflow-auto my-3"><code>$2</code></pre>')
  // Inline code
  html = html.replace(/`([^`]+)`/g, '<code class="bg-gray-100 text-red-600 text-xs px-1 py-0.5 rounded">$1</code>')
  // Headings
  html = html.replace(/^#### (.+)$/gm, '<h4 class="text-sm font-semibold text-gray-700 mt-4 mb-2">$1</h4>')
  html = html.replace(/^### (.+)$/gm, '<h4 class="text-sm font-semibold text-gray-800 mt-5 mb-2">$1</h4>')
  html = html.replace(/^## (.+)$/gm, '<h3 class="text-base font-bold text-gray-800 mt-6 mb-3 pb-1 border-b border-gray-200">$1</h3>')
  html = html.replace(/^# (.+)$/gm, '<h2 class="text-lg font-bold text-gray-900 mt-6 mb-3">$1</h2>')
  // Bold and italic
  html = html.replace(/\*\*\*(.+?)\*\*\*/g, '<strong><em>$1</em></strong>')
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>')
  // Unordered lists
  html = html.replace(/^[\t ]*[-*] (.+)$/gm, '<li class="ml-4 list-disc text-sm text-gray-700">$1</li>')
  // Ordered lists
  html = html.replace(/^[\t ]*\d+\. (.+)$/gm, '<li class="ml-4 list-decimal text-sm text-gray-700">$1</li>')
  // LaTeX
  html = html.replace(/\$\$(.+?)\$\$/g, '<div class="text-center my-2 font-mono text-sm text-gray-700">$1</div>')
  html = html.replace(/\$(.+?)\$/g, '<span class="font-mono text-sm text-gray-700">$1</span>')
  // Horizontal rule
  html = html.replace(/^---$/gm, '<hr class="my-4 border-gray-200" />')
  // Blockquote
  html = html.replace(/^&gt; (.+)$/gm, '<blockquote class="border-l-4 border-gray-300 pl-4 my-2 text-sm text-gray-600 italic">$1</blockquote>')
  // Tables (simple: split by | and wrap)
  html = html.replace(/^\|(.+)\|[\s]*$/gm, (line: string) => {
    const cells = line.split('|').filter(c => c.trim()).map(c => c.trim())
    if (cells.every(c => /^[-:]+$/.test(c))) return '' // separator row
    const td = cells.map(c => `<td class="border border-gray-300 px-3 py-1 text-xs text-gray-700">${c}</td>`).join('')
    return `<tr>${td}</tr>`
  })
  // Wrap consecutive <tr> in <table>
  html = html.replace(/(<tr>[\s\S]*?<\/tr>)+/g, (match: string) => {
    // Don't wrap if already inside a table
    if (match.includes('<table')) return match
    return `<table class="border-collapse border border-gray-300 my-3 w-full"><tbody>${match}</tbody></table>`
  })
  // Paragraphs: wrap consecutive non-tag text blocks
  const lines = html.split('\n')
  const result: string[] = []
  let inList = false
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    if (line.startsWith('<li')) {
      if (!inList) { result.push('<ul class="my-2">'); inList = true }
      result.push(line)
    } else {
      if (inList) { result.push('</ul>'); inList = false }
      if (line.trim() === '') {
        result.push('<br/>')
      } else if (!line.startsWith('<')) {
        result.push(`<p class="text-sm text-gray-700 my-1">${line}</p>`)
      } else {
        result.push(line)
      }
    }
  }
  if (inList) result.push('</ul>')
  return result.join('\n')
}

export default function Stage4Page() {
  const navigate = useNavigate()
  const sessionId = useWorkflowStore((s) => s.sessionId)
  const stageStatus = useWorkflowStore((s) => s.stageStatus)
  const proposalContent = useWorkflowStore((s) => s.researchProposalContent)
  const experimentPlan = useWorkflowStore((s) => s.experimentPlan)
  const experimentDesignContent = useWorkflowStore((s) => s.experimentDesignContent)
  const experimentDesignPath = useWorkflowStore((s) => s.experimentDesignPath)
  const experimentResults = useWorkflowStore((s) => s.experimentResults)
  const setExperimentPlan = useWorkflowStore((s) => s.setExperimentPlan)
  const setExperimentDesign = useWorkflowStore((s) => s.setExperimentDesign)
  const setExperimentResults = useWorkflowStore((s) => s.setExperimentResults)
  const setStageStatus = useWorkflowStore((s) => s.setStageStatus)
  const setCurrentStage = useWorkflowStore((s) => s.setCurrentStage)
  const resetDownstream = useWorkflowStore((s) => s.resetDownstream)

  const chatOpen = useChatStore((s) => s.isOpen)
  const toggleChat = useChatStore((s) => s.setIsOpen)
  const setChatContext = useChatStore((s) => s.setContext)

  const [loading, setLoading] = useState('')
  const [loadingModule, setLoadingModule] = useState('')
  const [error, setError] = useState('')
  const [planDone, setPlanDone] = useState(false)
  const [planApproved, setPlanApproved] = useState(false)
  const [runDone, setRunDone] = useState(false)
  const [runMode, setRunMode] = useState<'auto' | 'manual' | null>(null)
  const [manualOutput, setManualOutput] = useState('')
  const [manualInfo, setManualInfo] = useState<any>(null)
  const [activeTab, setActiveTab] = useState<'plan' | 'results' | 'log'>('results')
  const [fixAttempts, setFixAttempts] = useState<any[]>([])
  const [planJobId, setPlanJobId] = useState('')
  const [runJobId, setRunJobId] = useState('')
  const [designJobId, setDesignJobId] = useState('')
  const [designDone, setDesignDone] = useState(false)
  const [progress, setProgress] = useState(0)

  // Active job tracking
  const activeJobs = useWorkflowStore((s) => s.activeJobs)
  const setActiveJob = useWorkflowStore((s) => s.setActiveJob)

  useRegenerationHighlight(4, {
    experiment: 'module-plan',
    experiment_plan: 'module-plan',
    experiment_design: 'module-design',
    experiment_results: 'module-results',
  })
  const regeneratedModule = useWorkflowStore((s) => s.regeneratedModule)

  useEffect(() => {
    if (stageStatus[4] !== 'completed') setStageStatus(4, 'in_progress')
    if (!proposalContent) {
      navigate('/stage/3', { replace: true })
      return
    }
  }, [])

  // React to store data changes (from regeneration)
  useEffect(() => { if (experimentPlan) setPlanDone(true) }, [experimentPlan])
  useEffect(() => {
    if (!sessionId || !experimentPlan) return
    getPlanApproval(sessionId).then((result) => setPlanApproved(result.approved)).catch(() => {})
  }, [sessionId, experimentPlan])
  useEffect(() => { if (experimentDesignContent) setDesignDone(true) }, [experimentDesignContent])
  useEffect(() => {
    if (experimentResults) {
      setRunDone(true)
      if (experimentResults.attempts) setFixAttempts(experimentResults.attempts)
    }
  }, [experimentResults])

  // Auto-complete: if results exist (e.g. after chat backtrack + regeneration), mark as completed
  useEffect(() => {
    if (experimentResults && experimentResults.success !== false && stageStatus[4] !== 'completed') {
      setStageStatus(4, 'completed')
    }
  }, [experimentResults, stageStatus])

  // When chat regenerates a module, skip to that module
  useEffect(() => {
    if (!regeneratedModule || regeneratedModule.stage !== 4) return
    if (regeneratedModule.module === 'experiment_results') {
      setPlanDone(true); setRunDone(true); setActiveTab('results')
    } else if (regeneratedModule.module === 'experiment_design') {
      setPlanDone(true); setDesignDone(true)
    } else {
      setPlanDone(true)
    }
  }, [regeneratedModule])

  // Auto-resume active job on mount
  useEffect(() => {
    const job = activeJobs[4]
    if (!job || !sessionId) return
    if (job.type === 'plan') {
      setLoading('恢复实验计划生成任务...'); setLoadingModule('plan')
      setPlanJobId(job.job_id)
      pollPlanStatus(job.job_id)
    } else if (job.type === 'design') {
      setPlanDone(true)
      setLoading('恢复实验设计文档生成任务...'); setLoadingModule('design')
      setDesignJobId(job.job_id)
      pollDesignStatus(job.job_id)
    } else if (job.type === 'run') {
      setPlanDone(true)
      setLoading('恢复实验运行任务...'); setLoadingModule('run')
      setRunJobId(job.job_id)
      pollRunStatus(job.job_id)
    }
  }, [activeJobs[4]])

  const pollPlanStatus = (jid: string) => {
    const poll = async () => {
      const s = await getPlanStatus(sessionId!, jid)
      if (s.status === 'completed') {
        const r = await getPlanResult(sessionId!, jid)
        setExperimentPlan(r)
        setPlanDone(true)
        setLoading(''); setLoadingModule('')
        setProgress(100)
        setPlanJobId('')
        setActiveJob(4, null)
      } else if (s.status === 'failed') {
        setError('实验计划生成失败: ' + (s.message || ''))
        setLoading(''); setLoadingModule('')
        setPlanJobId('')
        setActiveJob(4, null)
      } else if (s.status === 'cancelled') {
        setLoading(''); setLoadingModule('')
        setPlanJobId('')
        setProgress(0)
        setActiveJob(4, null)
      } else {
        setProgress(s.progress || 0)
        setLoading(s.message || '生成中...')
        setTimeout(poll, 2000)
      }
    }
    poll()
  }

  const pollRunStatus = (jid: string) => {
    const poll = async () => {
      const s = await getRunStatus(sessionId!, jid)
      if (s.status === 'completed') {
        const r = await getRunResult(sessionId!, jid)
        setExperimentResults(r)
        setRunDone(true)
        setLoading(''); setLoadingModule('')
        setProgress(100)
        setRunJobId('')
        setActiveJob(4, null)
        setStageStatus(4, r.success ? 'completed' : 'in_progress')
        setActiveTab('results')
        if (r.attempts) setFixAttempts(r.attempts)
      } else if (s.status === 'failed') {
        setError('实验运行失败: ' + (s.message || ''))
        setLoading(''); setLoadingModule('')
        setRunJobId('')
        setActiveJob(4, null)
      } else if (s.status === 'cancelled') {
        setLoading(''); setLoadingModule('')
        setRunJobId('')
        setProgress(0)
        setActiveJob(4, null)
      } else {
        setProgress(s.progress || 0)
        const msg = s.message || ''
        if (msg.includes('修复') || msg.includes('auto_fix') || msg.includes('自动修复')) {
          setLoading('🔄 ' + msg)
        } else if (msg.includes('运行') || msg.includes('run_experiment') || msg.includes('尝试')) {
          setLoading('▶️ ' + msg)
        } else {
          setLoading(msg || '运行中...')
        }
        setTimeout(poll, 2000)
      }
    }
    poll()
  }

  const handleGeneratePlan = async () => {
    setLoading('正在生成实验计划...'); setLoadingModule('plan')
    setError('')
    setProgress(0)
    try {
      const { job_id } = await triggerExperimentPlan(sessionId!)
      setPlanApproved(false)
      setPlanJobId(job_id)
      setActiveJob(4, { job_id, module: 'plan', type: 'plan' })
      pollPlanStatus(job_id)
    } catch (e: any) { setError(e.message); setLoading(''); setLoadingModule(''); setPlanJobId(''); setActiveJob(4, null) }
  }

  const handleCancelPlan = async () => {
    if (!planJobId) return
    try {
      await cancelExperimentPlan(sessionId!, planJobId)
      setLoading(''); setLoadingModule('')
      setPlanJobId('')
      setProgress(0)
    } catch (e: any) { setError(e.message) }
  }

  const handleApprovePlan = async () => {
    try {
      await approveExperimentPlan(sessionId!)
      setPlanApproved(true)
      setError('')
    } catch (e: any) { setError(e.message) }
  }

  const handleRun = async (mode: 'auto' | 'manual') => {
    setManualInfo(null)
    setRunMode(mode)
    setError('')
    setFixAttempts([])
    setProgress(0)
    try {
      const response = await runExperiment(sessionId!, mode, true)
      const { job_id } = response
      if (mode === 'manual') {
        setManualInfo(response)
        return
      }
      setRunJobId(job_id)
      setActiveJob(4, { job_id, module: 'run', type: 'run' })
      setLoading('正在运行实验（自动纠错已启用）...'); setLoadingModule('run')
      pollRunStatus(job_id)
    } catch (e: any) { setRunMode(null); setError(e.response?.data?.error || e.message); setLoading(''); setLoadingModule(''); setRunJobId(''); setActiveJob(4, null) }
  }

  const saveManualResult = async () => {
    if (!manualOutput.trim() || loadingModule) return
    setLoadingModule('manual')
    setError('')
    try {
      const { data } = await api.post(`/stage4/${sessionId}/manual-result`, { output: manualOutput })
      resetDownstream(4)
      setExperimentResults(data)
      setStageStatus(4, 'completed')
      setActiveTab('results')
      setRunDone(true)
    } catch {
      setError('结果保存失败，请检查项目连接和代码审批状态。已保留输入内容。')
    } finally {
      setLoadingModule('')
    }
  }

  const handleCancelRun = async () => {
    if (!runJobId) return
    try {
      await cancelExperimentRun(sessionId!, runJobId)
      setLoading(''); setLoadingModule('')
      setRunJobId('')
      setProgress(0)
    } catch (e: any) { setError(e.message) }
  }

  const handleNext = () => {
    setCurrentStage(5)
    navigate('/stage/5')
  }

  const pollDesignStatus = (jid: string) => {
    const poll = async () => {
      const s = await getDesignStatus(sessionId!, jid)
      if (s.status === 'completed') {
        const r = await getDesignResult(sessionId!, jid)
        setExperimentDesign(r.content || '', r.path || '')
        setDesignDone(true)
        setLoading(''); setLoadingModule('')
        setProgress(100)
        setDesignJobId('')
        setActiveJob(4, null)
      } else if (s.status === 'failed') {
        setError('实验设计文档生成失败: ' + (s.message || ''))
        setLoading(''); setLoadingModule('')
        setDesignJobId('')
        setActiveJob(4, null)
      } else if (s.status === 'cancelled') {
        setLoading(''); setLoadingModule('')
        setDesignJobId('')
        setProgress(0)
        setActiveJob(4, null)
      } else {
        setProgress(s.progress || 0)
        setLoading(s.message || '生成中...')
        setTimeout(poll, 2000)
      }
    }
    poll()
  }

  const handleGenerateDesign = async () => {
    setLoading('正在生成实验设计文档...'); setLoadingModule('design')
    setError('')
    setProgress(0)
    try {
      const { job_id } = await triggerExperimentDesign(sessionId!)
      setDesignJobId(job_id)
      setActiveJob(4, { job_id, module: 'design', type: 'design' })
      pollDesignStatus(job_id)
    } catch (e: any) { setError(e.message); setLoading(''); setLoadingModule(''); setDesignJobId(''); setActiveJob(4, null) }
  }

  const handleCancelDesign = async () => {
    if (!designJobId) return
    try {
      await cancelExperimentDesign(sessionId!, designJobId)
      setLoading(''); setLoadingModule('')
      setDesignJobId('')
      setProgress(0)
    } catch (e: any) { setError(e.message) }
  }

  const handleRegenerateDesign = () => {
    setExperimentDesign('', null)
    setDesignDone(false)
    setDesignJobId('')
    handleGenerateDesign()
  }

  const designDownloadUrl = experimentDesignContent
    ? getDesignDownloadUrl(sessionId!)
    : ''

  const handleRegeneratePlan = () => {
    setExperimentDesign('', null)
    setDesignDone(false)
    setExperimentPlan(null)
    setExperimentResults(null)
    setPlanDone(false)
    setRunDone(false)
    setRunMode(null)
    setManualInfo(null)
    setFixAttempts([])
    resetDownstream(4)
    handleGeneratePlan()
  }

  const handleRerunExperiment = () => {
    setExperimentResults(null)
    setRunDone(false)
    setRunMode(null)
    setManualInfo(null)
    setFixAttempts([])
    resetDownstream(4)
  }

  const code = experimentPlan?.code || ''

  return (
    <div className="max-w-6xl mx-auto p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-gray-800">阶段四：实验</h2>
        <span className="text-xs text-gray-500">代码生成 + 本地运行</span>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg p-3 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError('')} className="text-red-400 hover:text-red-600 ml-3">&times;</button>
        </div>
      )}

      {/* 模块 1: 实验计划 + 代码 */}
      <section id="module-plan">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-base font-semibold text-gray-800">1. 实验计划与代码</h3>
          <div className="flex items-center gap-2">
            {planDone && experimentPlan && !loadingModule && (
              <button onClick={handleRegeneratePlan} className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                重新生成
              </button>
            )}
            {!planDone && !loadingModule && (
              <button onClick={handleGeneratePlan} className="text-xs px-3 py-1 bg-blue-600 text-white rounded-lg hover:bg-blue-700">
                生成实验计划
              </button>
            )}
          </div>
        </div>

        {loadingModule === 'plan' && (
          <div className="bg-blue-50 border border-blue-200 rounded-xl p-4 space-y-3 mb-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3 text-sm text-gray-600">
                <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
                {loading}
              </div>
              <div className="flex items-center gap-3">
                {progress > 0 && (
                  <span className="text-xs font-mono text-blue-600 font-medium">{progress}%</span>
                )}
                {planJobId && (
                  <button
                    onClick={handleCancelPlan}
                    className="text-xs px-3 py-1 bg-red-100 text-red-600 rounded-lg hover:bg-red-200 transition-colors font-medium"
                  >
                    中止
                  </button>
                )}
              </div>
            </div>
            {progress > 0 && (
              <div className="w-full bg-blue-200 rounded-full h-1.5 overflow-hidden">
                <div className="bg-blue-600 h-full rounded-full transition-all duration-700 ease-out"
                  style={{ width: `${Math.min(progress, 100)}%` }} />
              </div>
            )}
          </div>
        )}

        {experimentPlan && (
          <div className="bg-white border border-gray-200 rounded-xl overflow-hidden">
            {/* 元数据 */}
            {experimentPlan.metadata && (
              <div className="p-4 bg-gray-50 border-b border-gray-100">
                <div className="flex flex-wrap gap-3 text-xs">
                  {experimentPlan.metadata.dataset && (
                    <span className="px-2 py-1 bg-purple-50 text-purple-600 rounded-full">
                      数据集: {experimentPlan.metadata.dataset}
                    </span>
                  )}
                  {experimentPlan.metadata.platform && (
                    <span className="px-2 py-1 bg-blue-50 text-blue-600 rounded-full">
                      平台: {experimentPlan.metadata.platform}
                    </span>
                  )}
                  {experimentPlan.metadata.dependencies?.map((d: string) => (
                    <span key={d} className="px-2 py-1 bg-gray-100 text-gray-500 rounded-full">{d}</span>
                  ))}
                </div>
              </div>
            )}
            {/* 代码 */}
            <div className="p-4">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-medium text-gray-500">experiment.py</span>
                <span className="text-[10px] text-gray-400">{code.split('\n').length} 行</span>
              </div>
              <pre className="bg-gray-900 text-gray-100 text-xs rounded-lg p-4 overflow-auto max-h-96 whitespace-pre-wrap font-mono">
                {code}
              </pre>
              <div className="mt-4 border-t border-gray-100 pt-4 flex flex-wrap items-center justify-between gap-3">
                <p className="text-sm text-gray-700">代码审批：{planApproved ? '已通过，可以运行' : '待审批'}</p>
                {!planApproved && <button onClick={handleApprovePlan} className="px-4 py-2 bg-green-600 text-white text-sm rounded-lg hover:bg-green-700">批准并允许运行</button>}
              </div>
            </div>
          </div>
        )}

        {!experimentPlan && loadingModule !== 'plan' && (
          <div className="text-center py-16 text-gray-400 bg-white border border-gray-200 rounded-xl">
            点击「生成实验计划」根据研究方案生成完整的 Python 实验代码
          </div>
        )}
      </section>

      {/* 模块 2: 实验设计文档 */}
      {planDone && (
        <section id="module-design" className="border-t pt-6">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-semibold text-gray-800">2. 实验设计文档</h3>
            <div className="flex items-center gap-2">
              {designDone && experimentDesignContent && !loadingModule && (
                <>
                  {designDownloadUrl && (
                    <a href={designDownloadUrl} download
                      className="text-xs px-3 py-1 bg-green-50 text-green-600 border border-green-200 rounded-lg hover:bg-green-100 transition-colors">
                      下载文档
                    </a>
                  )}
                  <button onClick={handleRegenerateDesign} className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                    重新生成
                  </button>
                </>
              )}
              {!designDone && !loadingModule && (
                <button onClick={handleGenerateDesign} className="text-xs px-3 py-1 bg-blue-600 text-white rounded-lg hover:bg-blue-700">
                  生成实验设计文档
                </button>
              )}
            </div>
          </div>

          {loadingModule === 'design' && (
            <div className="bg-blue-50 border border-blue-200 rounded-xl p-4 space-y-3 mb-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3 text-sm text-gray-600">
                  <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
                  {loading}
                </div>
                <div className="flex items-center gap-3">
                  {progress > 0 && (
                    <span className="text-xs font-mono text-blue-600 font-medium">{progress}%</span>
                  )}
                  {designJobId && (
                    <button
                      onClick={handleCancelDesign}
                      className="text-xs px-3 py-1 bg-red-100 text-red-600 rounded-lg hover:bg-red-200 transition-colors font-medium"
                    >
                      中止
                    </button>
                  )}
                </div>
              </div>
              {progress > 0 && (
                <div className="w-full bg-blue-200 rounded-full h-1.5 overflow-hidden">
                  <div className="bg-blue-600 h-full rounded-full transition-all duration-700 ease-out"
                    style={{ width: `${Math.min(progress, 100)}%` }} />
                </div>
              )}
            </div>
          )}

          {experimentDesignContent && (
            <div className="bg-white border border-gray-200 rounded-xl overflow-hidden">
              <div className="p-4 bg-gray-50 border-b border-gray-100 flex items-center justify-between">
                <span className="text-xs font-medium text-gray-500">
                  实验设计文档.md
                  {experimentDesignPath && (
                    <span className="ml-2 text-gray-400 font-normal">已自动保存到 outputs/ 目录</span>
                  )}
                </span>
              </div>
              <div className="p-6 prose prose-sm max-w-none text-gray-700 markdown-content"
                dangerouslySetInnerHTML={{ __html: renderMarkdown(experimentDesignContent) }} />
            </div>
          )}

          {!experimentDesignContent && loadingModule !== 'design' && (
            <div className="text-center py-16 text-gray-400 bg-white border border-gray-200 rounded-xl">
              点击「生成实验设计文档」根据研究方案和实验计划撰写结构化的实验设计文档
            </div>
          )}
        </section>
      )}

      {/* 模块 3: 运行实验 */}
      {planDone && (
        <section className="border-t pt-6">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-semibold text-gray-800">2. 运行实验</h3>
            {runDone && experimentResults && !loadingModule && (
              <button onClick={handleRerunExperiment} className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                重新运行
              </button>
            )}
          </div>

          {loadingModule === 'run' && (
            <div className="bg-blue-50 border border-blue-200 rounded-xl p-4 space-y-3 mb-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3 text-sm text-gray-600">
                  <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
                  {loading}
                </div>
                <div className="flex items-center gap-3">
                  {progress > 0 && (
                    <span className="text-xs font-mono text-blue-600 font-medium">{progress}%</span>
                  )}
                  {runJobId && (
                    <button
                      onClick={handleCancelRun}
                      className="text-xs px-3 py-1 bg-red-100 text-red-600 rounded-lg hover:bg-red-200 transition-colors font-medium"
                    >
                      中止
                    </button>
                  )}
                </div>
              </div>
              {progress > 0 && (
                <div className="w-full bg-blue-200 rounded-full h-1.5 overflow-hidden">
                  <div className="bg-blue-600 h-full rounded-full transition-all duration-700 ease-out"
                    style={{ width: `${Math.min(progress, 100)}%` }} />
                </div>
              )}
            </div>
          )}

          {!runDone && (
            <div className="bg-white border border-gray-200 rounded-xl p-6">
              <p className="text-sm text-gray-600 mb-4">选择实验运行模式：</p>
              <div className="flex gap-4">
                <button
                  onClick={() => handleRun('auto')}
                  disabled={!!loadingModule || !planApproved}
                  className="flex-1 p-4 border-2 border-gray-200 rounded-xl hover:border-blue-400 hover:bg-blue-50 transition-all disabled:opacity-50 text-left"
                >
                  <div className="font-medium text-sm text-gray-800">模式 A：自动执行</div>
                  <div className="text-xs text-gray-500 mt-1">后端通过 subprocess 在本地运行代码，自动捕获输出结果</div>
                </button>
                <button
                  onClick={() => handleRun('manual')}
                  disabled={!!loadingModule || !planApproved}
                  className="flex-1 p-4 border-2 border-gray-200 rounded-xl hover:border-blue-400 hover:bg-blue-50 transition-all disabled:opacity-50 text-left"
                >
                  <div className="font-medium text-sm text-gray-800">模式 B：手动执行</div>
                  <div className="text-xs text-gray-500 mt-1">在 VSCode 终端中手动运行，适合需要交互调试的场景</div>
                </button>
              </div>

              {runMode === 'manual' && manualInfo && (
                <div className="mt-4 p-4 bg-gray-50 rounded-lg border border-gray-200">
                  <p className="text-sm text-gray-700 mb-2">请在 VSCode 终端中执行以下命令：</p>
                  <code className="block bg-gray-900 text-green-400 text-xs p-3 rounded font-mono">
                    python &quot;{manualInfo.code_path}&quot;
                  </code>
                  <label className="block mt-4 text-sm">实验结果
                    <textarea value={manualOutput} maxLength={100000} rows={6}
                      onChange={e => setManualOutput(e.target.value)}
                      placeholder="粘贴实际运行的指标、终端输出或 JSON 内容"
                      className="mt-2 w-full rounded-lg border border-gray-300 p-3 font-mono text-sm" />
                  </label>
                  <button disabled={!manualOutput.trim() || !!loadingModule} onClick={saveManualResult}
                    className="mt-2 rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50">
                    确认结果并保存
                  </button>
                </div>
              )}
            </div>
          )}

          {/* 实验状态标记 */}
          {runMode === 'manual' && !runDone && !manualInfo && (
            <div className="mt-3 p-3 bg-yellow-50 border border-yellow-200 rounded-lg text-sm text-yellow-700">
              正在获取实验脚本路径。
            </div>
          )}
        </section>
      )}

      {/* 模块 4: 实验结果 */}
      {runDone && experimentResults && (
        <section id="module-results" className="border-t pt-6">
          <h3 className="text-base font-semibold text-gray-800 mb-3">4. 实验结果</h3>

          {/* Auto-fix summary banner */}
          {fixAttempts.length > 1 && (
            <div className={`mb-4 p-4 rounded-xl border-2 ${
              experimentResults.success
                ? 'bg-green-50 border-green-300'
                : 'bg-yellow-50 border-yellow-300'
            }`}>
              <div className="flex items-center gap-2 mb-2">
                <svg className={`w-5 h-5 ${experimentResults.success ? 'text-green-600' : 'text-yellow-600'}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                    d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                <h4 className="text-sm font-semibold text-gray-800">
                  自动纠错报告
                  {experimentResults.auto_fixed && ' —— 已自动修复'}
                </h4>
              </div>
              <p className="text-xs text-gray-600 mb-3">
                共运行 <strong>{fixAttempts.length}</strong> 次
                {experimentResults.auto_fixed && (
                  <>，其中自动修复 <strong>{fixAttempts.length - 1}</strong> 次</>
                )}
                ，最终状态：{experimentResults.success ? '✅ 成功' : '❌ 失败'}
              </p>
              {/* Attempt timeline */}
              <div className="space-y-2">
                {fixAttempts.map((att: any, i: number) => (
                  <div key={i} className={`flex items-start gap-3 p-2.5 rounded-lg text-xs ${
                    att.success ? 'bg-green-100/50' : 'bg-red-100/50'
                  }`}>
                    <span className={`shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-bold ${
                      att.success ? 'bg-green-500 text-white' : 'bg-red-500 text-white'
                    }`}>
                      {att.attempt || i + 1}
                    </span>
                    <div className="flex-1 min-w-0">
                      <span className={`font-medium ${att.success ? 'text-green-700' : 'text-red-700'}`}>
                        第 {att.attempt || i + 1} 次运行 —
                        {att.success ? '成功' : `失败 (exit code: ${att.returncode})`}
                      </span>
                      {att.stderr && (
                        <p className="text-[10px] mt-1 text-red-500 truncate">{att.stderr.slice(0, 150)}</p>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 标签切换 */}
          <div className="flex gap-1 mb-4 bg-gray-100 rounded-lg p-1 w-fit">
            {(['results', 'log'] as const).map((tab) => (
              <button
                key={tab}
                onClick={() => setActiveTab(tab)}
                className={`text-xs px-3 py-1.5 rounded-md transition-all ${
                  activeTab === tab ? 'bg-white text-gray-800 shadow-sm' : 'text-gray-500 hover:text-gray-700'
                }`}
              >
                {tab === 'results' ? '运行结果' : '运行日志'}
              </button>
            ))}
          </div>

          {activeTab === 'results' && (
            <div className="space-y-4">
              {/* 成功/失败状态 */}
              <div className={`p-3 rounded-lg text-sm ${
                experimentResults.success
                  ? 'bg-green-50 border border-green-200 text-green-700'
                  : 'bg-red-50 border border-red-200 text-red-700'
              }`}>
                状态: {experimentResults.mode === 'manual' ? '手动录入' : experimentResults.success ? '运行成功' : '运行失败'}
                {experimentResults.returncode !== undefined && (
                  <span className="ml-2">(exit code: {experimentResults.returncode})</span>
                )}
                {experimentResults.auto_fixed && (
                  <span className="ml-2 text-blue-600">| 经过自动修复</span>
                )}
              </div>

              {/* stdout */}
              {experimentResults.stdout && (
                <div>
                  <h4 className="text-xs font-medium text-gray-500 mb-1">标准输出 (stdout)</h4>
                  <pre className="bg-gray-900 text-gray-100 text-xs rounded-lg p-4 overflow-auto max-h-64 whitespace-pre-wrap font-mono">
                    {experimentResults.stdout}
                  </pre>
                </div>
              )}

              {/* stderr — only show as warning when experiment succeeded, as error when failed */}
              {experimentResults.stderr && (
                <div>
                  <h4 className={`text-xs font-medium mb-1 ${
                    experimentResults.success ? 'text-yellow-600' : 'text-red-500'
                  }`}>
                    {experimentResults.success ? '库警告/信息输出 (stderr)' : '错误输出 (stderr)'}
                  </h4>
                  <pre className={`text-xs rounded-lg p-4 overflow-auto max-h-48 whitespace-pre-wrap font-mono border ${
                    experimentResults.success
                      ? 'bg-yellow-50 text-yellow-700 border-yellow-200'
                      : 'bg-red-900/20 text-red-700 border-red-200'
                  }`}>
                    {experimentResults.stderr}
                  </pre>
                </div>
              )}

              {/* error message */}
              {experimentResults.error && !experimentResults.stdout && !experimentResults.stderr && (
                <div className="p-4 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
                  {experimentResults.error}
                </div>
              )}
            </div>
          )}

          {activeTab === 'log' && (
            <div>
              <h4 className="text-xs font-medium text-gray-500 mb-1">完整运行日志</h4>
              <pre className="bg-gray-900 text-gray-100 text-xs rounded-lg p-4 overflow-auto max-h-96 whitespace-pre-wrap font-mono">
                {[
                  experimentResults.stdout && `=== STDOUT ===\n${experimentResults.stdout}`,
                  experimentResults.stderr && `=== STDERR ===\n${experimentResults.stderr}`,
                  experimentResults.error && `=== ERROR ===\n${experimentResults.error}`,
                ].filter(Boolean).join('\n\n') || '无日志'}
              </pre>
            </div>
          )}

          <div className="flex justify-end mt-4">
            <button
              onClick={async () => { try { await openOutputsFolder(sessionId!) } catch {} }}
              className="text-xs px-4 py-2 bg-green-50 text-green-600 border border-green-200 rounded-lg hover:bg-green-100 transition-colors"
            >
              打开所在文件夹
            </button>
          </div>
        </section>
      )}

      {/* 进入下一阶段 */}
      {runDone && experimentResults?.success !== false && (
        <div className="flex justify-end pt-4 border-t">
          <button
            onClick={handleNext}
            className="px-8 py-2.5 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700"
          >
            进入阶段五：论文撰写 →
          </button>
        </div>
      )}

      <button
        onClick={() => { setChatContext(4, 'experiment'); toggleChat(!chatOpen) }}
        className="fixed bottom-6 right-20 text-xs px-3 py-1.5 bg-white border border-gray-200 rounded-full shadow-sm hover:bg-gray-50 z-40">
        不满意？点此反馈
      </button>
    </div>
  )
}
