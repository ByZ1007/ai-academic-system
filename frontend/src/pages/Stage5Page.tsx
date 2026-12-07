import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useWorkflowStore } from '../store/workflowStore'
import { useChatStore } from '../store/chatStore'
import { useRegenerationHighlight } from '../hooks/useRegenerationHighlight'
import {
  triggerOutline, getOutlineStatus, getOutlineResult,
  triggerWritePaper, getWriteStatus, getWriteResult,
  triggerPeerReview, getReviewStatus, getReviewResult,
  triggerRewriteSection, getRewriteSectionStatus, getRewriteSectionResult,
  getPaperDownloadUrl,
} from '../api/stage5'
import { openOutputsFolder } from '../api/stage1'

export default function Stage5Page() {
  const navigate = useNavigate()
  const sessionId = useWorkflowStore((s) => s.sessionId)
  const stageStatus = useWorkflowStore((s) => s.stageStatus)
  const experimentResults = useWorkflowStore((s) => s.experimentResults)
  const paperOutline = useWorkflowStore((s) => s.paperOutline)
  const paperContent = useWorkflowStore((s) => s.paperContent)
  const peerReview = useWorkflowStore((s) => s.peerReview)
  const setPaperOutline = useWorkflowStore((s) => s.setPaperOutline)
  const setPaperContent = useWorkflowStore((s) => s.setPaperContent)
  const setPeerReview = useWorkflowStore((s) => s.setPeerReview)
  const setStageStatus = useWorkflowStore((s) => s.setStageStatus)
  const chatOpen = useChatStore((s) => s.isOpen)
  const toggleChat = useChatStore((s) => s.setIsOpen)
  const setChatContext = useChatStore((s) => s.setContext)

  const [loading, setLoading] = useState('')
  const [loadingModule, setLoadingModule] = useState('')
  const [error, setError] = useState('')
  const [outlineDone, setOutlineDone] = useState(false)
  const [paperDone, setPaperDone] = useState(false)
  const [reviewDone, setReviewDone] = useState(false)
  const [activeSection, setActiveSection] = useState<string>(Object.keys(paperContent)[0] || '')
  const [rewritingSection, setRewritingSection] = useState<string | null>(null)

  // Active job tracking
  const activeJobs = useWorkflowStore((s) => s.activeJobs)
  const setActiveJob = useWorkflowStore((s) => s.setActiveJob)

  useRegenerationHighlight(5, {
    outline: 'module-outline',
    writing: 'module-writing',
    write_paper: 'module-writing',
    peer_review: 'module-review',
  })
  const regeneratedModule = useWorkflowStore((s) => s.regeneratedModule)

  useEffect(() => {
    if (stageStatus[5] !== 'completed') setStageStatus(5, 'in_progress')
    if (!experimentResults || experimentResults.success === false) {
      navigate('/stage/4', { replace: true })
      return
    }
  }, [])

  // React to store data changes (from regeneration)
  useEffect(() => { if (paperOutline) setOutlineDone(true) }, [paperOutline])
  useEffect(() => { if (Object.keys(paperContent).length > 0) setPaperDone(true) }, [paperContent])
  useEffect(() => { if (peerReview) setReviewDone(true) }, [peerReview])

  // Auto-complete: if peer review exists (e.g. after chat regeneration), mark as completed
  useEffect(() => {
    if (peerReview && stageStatus[5] !== 'completed') {
      setStageStatus(5, 'completed')
    }
  }, [peerReview, stageStatus])

  // When chat regenerates a module, skip to that module
  useEffect(() => {
    if (!regeneratedModule || regeneratedModule.stage !== 5) return
    const m = regeneratedModule.module
    if (m === 'peer_review') {
      setOutlineDone(true); setPaperDone(true); setReviewDone(true)
    } else if (m === 'writing' || m === 'write_paper') {
      setOutlineDone(true); setPaperDone(true)
    } else {
      setOutlineDone(true)
    }
  }, [regeneratedModule])

  // Auto-resume active job after navigation
  useEffect(() => {
    const job = activeJobs[5]
    if (!job) return
    const pollOutline = async () => {
      const s = await getOutlineStatus(sessionId!, job.job_id)
      if (s.status === 'completed') {
        const r = await getOutlineResult(sessionId!, job.job_id)
        setPaperOutline(r)
        setOutlineDone(true)
        setLoading(''); setLoadingModule('')
        setActiveJob(5, null)
      } else if (s.status === 'failed') {
        setError('大纲生成失败: ' + (s.message || ''))
        setLoading(''); setLoadingModule('')
        setActiveJob(5, null)
      } else {
        setLoading(s.message || '生成大纲中...'); setLoadingModule('outline')
        setTimeout(pollOutline, 2000)
      }
    }
    const pollWrite = async () => {
      const s = await getWriteStatus(sessionId!, job.job_id)
      if (s.status === 'completed') {
        const r = await getWriteResult(sessionId!, job.job_id)
        setPaperContent(r || {})
        setPaperDone(true)
        setLoading(''); setLoadingModule('')
        setActiveJob(5, null)
        const keys = Object.keys(r || {})
        if (keys.length > 0) setActiveSection(keys[0])
      } else if (s.status === 'failed') {
        setError('论文撰写失败: ' + (s.message || ''))
        setLoading(''); setLoadingModule('')
        setActiveJob(5, null)
      } else {
        setLoading(s.message || '撰写中...'); setLoadingModule('writing')
        setTimeout(pollWrite, 2000)
      }
    }
    const pollReview = async () => {
      const s = await getReviewStatus(sessionId!, job.job_id)
      if (s.status === 'completed') {
        const r = await getReviewResult(sessionId!, job.job_id)
        setPeerReview(r)
        setReviewDone(true)
        setStageStatus(5, 'completed')
        setLoading(''); setLoadingModule('')
        setActiveJob(5, null)
      } else if (s.status === 'failed') {
        setError('同行评审失败: ' + (s.message || ''))
        setLoading(''); setLoadingModule('')
        setActiveJob(5, null)
      } else {
        setLoading(s.message || '评审中...'); setLoadingModule('peer_review')
        setTimeout(pollReview, 2000)
      }
    }
    if (job.module === 'outline') pollOutline()
    else if (job.module === 'writing') pollWrite()
    else if (job.module === 'peer_review') pollReview()
  }, [activeJobs])

  // ─── Outline ───────────────────────────────────────────

  const handleGenerateOutline = async () => {
    setLoading('正在生成论文大纲...'); setLoadingModule('outline')
    setError('')
    try {
      const { job_id } = await triggerOutline(sessionId!)
      setActiveJob(5, { job_id, module: 'outline', type: 'generate_outline' })
      const poll = async () => {
        const s = await getOutlineStatus(sessionId!, job_id)
        if (s.status === 'completed') {
          const r = await getOutlineResult(sessionId!, job_id)
          setPaperOutline(r)
          setOutlineDone(true)
          setLoading(''); setLoadingModule('')
          setActiveJob(5, null)
        } else if (s.status === 'failed') {
          setError('大纲生成失败: ' + (s.message || ''))
          setLoading(''); setLoadingModule('')
          setActiveJob(5, null)
        } else {
          setLoading(s.message || '生成大纲中...')
          setTimeout(poll, 2000)
        }
      }
      poll()
    } catch (e: any) { setError(e.message); setLoading(''); setLoadingModule('') }
  }

  // ─── Write Full Paper ──────────────────────────────────

  const handleWritePaper = async () => {
    setLoading('正在撰写论文（按模块有序生成 + 整理论证）...'); setLoadingModule('writing')
    setError('')
    try {
      const { job_id } = await triggerWritePaper(sessionId!)
      setActiveJob(5, { job_id, module: 'writing', type: 'write_paper' })
      const poll = async () => {
        const s = await getWriteStatus(sessionId!, job_id)
        if (s.status === 'completed') {
          const r = await getWriteResult(sessionId!, job_id)
          setPaperContent(r || {})
          setPaperDone(true)
          setLoading(''); setLoadingModule('')
          setActiveJob(5, null)
          const keys = Object.keys(r || {})
          if (keys.length > 0) setActiveSection(keys[0])
        } else if (s.status === 'failed') {
          setError('论文撰写失败: ' + (s.message || ''))
          setLoading(''); setLoadingModule('')
          setActiveJob(5, null)
        } else {
          setLoading(s.message || '撰写中...')
          setTimeout(poll, 2000)
        }
      }
      poll()
    } catch (e: any) { setError(e.message); setLoading(''); setLoadingModule('') }
  }

  // ─── Rewrite Single Section ────────────────────────────

  const handleRewriteSection = async (heading: string) => {
    setRewritingSection(heading)
    setError('')
    try {
      const { job_id } = await triggerRewriteSection(sessionId!, heading)
      const poll = async () => {
        const s = await getRewriteSectionStatus(sessionId!, job_id)
        if (s.status === 'completed') {
          const r = await getRewriteSectionResult(sessionId!, job_id)
          if (r && r[heading]) {
            setPaperContent({ ...useWorkflowStore.getState().paperContent, [heading]: r[heading] })
            setPeerReview(null)
            setReviewDone(false)
            setStageStatus(5, 'in_progress')
          }
          setRewritingSection(null)
        } else if (s.status === 'failed') {
          setError(`重写「${heading}」失败: ${s.message || ''}`)
          setRewritingSection(null)
        } else {
          setTimeout(poll, 2000)
        }
      }
      poll()
    } catch (e: any) {
      setError(e.message)
      setRewritingSection(null)
    }
  }

  // ─── Peer Review ───────────────────────────────────────

  const handlePeerReview = async () => {
    setLoading('正在进行同行评审...'); setLoadingModule('peer_review')
    setError('')
    try {
      const { job_id } = await triggerPeerReview(sessionId!)
      setActiveJob(5, { job_id, module: 'peer_review', type: 'peer_review' })
      const poll = async () => {
        const s = await getReviewStatus(sessionId!, job_id)
        if (s.status === 'completed') {
          const r = await getReviewResult(sessionId!, job_id)
          setPeerReview(r)
          setReviewDone(true)
          setStageStatus(5, 'completed')
          setLoading(''); setLoadingModule('')
          setActiveJob(5, null)
        } else if (s.status === 'failed') {
          setError('同行评审失败: ' + (s.message || ''))
          setLoading(''); setLoadingModule('')
          setActiveJob(5, null)
        } else {
          setLoading(s.message || '评审中...')
          setTimeout(poll, 2000)
        }
      }
      poll()
    } catch (e: any) { setError(e.message); setLoading(''); setLoadingModule('') }
  }

  // ─── Regenerate handlers ───────────────────────────────

  const handleRegenerateOutline = () => {
    setPaperOutline(null)
    setPaperContent({})
    setPeerReview(null)
    setOutlineDone(false)
    setPaperDone(false)
    setReviewDone(false)
    handleGenerateOutline()
  }

  const handleRegeneratePaper = () => {
    setPaperContent({})
    setPeerReview(null)
    setPaperDone(false)
    setReviewDone(false)
    handleWritePaper()
  }

  const handleRegenerateReview = () => {
    setPeerReview(null)
    setReviewDone(false)
    setStageStatus(5, 'in_progress')
    handlePeerReview()
  }

  // ─── Helpers ───────────────────────────────────────────

  const ratingColor = (rating: string) => {
    if (rating?.includes('接收')) return 'text-green-600 bg-green-50 border-green-200'
    if (rating?.includes('小修')) return 'text-blue-600 bg-blue-50 border-blue-200'
    if (rating?.includes('大修')) return 'text-yellow-600 bg-yellow-50 border-yellow-200'
    return 'text-red-600 bg-red-50 border-red-200'
  }

  const sections = paperOutline?.sections || []
  const sectionKeys = Object.keys(paperContent)
  const DISPLAY_ORDER = ['摘要', '引言', '相关工作', '方法', '实验', '结果与讨论', '结论', '参考文献']
  const SECTION_NUMBERS: Record<string, string> = {
    '摘要': '', '引言': '1', '相关工作': '2', '方法': '3',
    '实验': '4', '结果与讨论': '5', '结论': '6', '参考文献': '',
  }
  const orderedKeys = DISPLAY_ORDER.filter(k => sectionKeys.includes(k))
  const sectionLabel = (key: string) => SECTION_NUMBERS[key] ? `${SECTION_NUMBERS[key]} ${key}` : key

  return (
    <div className="max-w-6xl mx-auto p-6 space-y-6">
      <h2 className="text-lg font-semibold text-gray-800">阶段五：论文撰写</h2>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg p-3 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError('')} className="text-red-400 hover:text-red-600 ml-3">&times;</button>
        </div>
      )}

      {/* 模块 1: 论文大纲 */}
      <section id="module-outline">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-base font-semibold text-gray-800">1. 论文大纲</h3>
          <div className="flex items-center gap-2">
            {outlineDone && paperOutline && !loadingModule && (
              <button onClick={handleRegenerateOutline} className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                重新生成
              </button>
            )}
            {!outlineDone && !loadingModule && (
              <button onClick={handleGenerateOutline} className="text-xs px-3 py-1 bg-blue-600 text-white rounded-lg hover:bg-blue-700">
                生成大纲
              </button>
            )}
          </div>
        </div>

        {loadingModule === 'outline' && (
          <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-3">
            <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
            {loading}
          </div>
        )}

        {paperOutline && (
          <div className="bg-white border border-gray-200 rounded-xl p-4">
            {paperOutline.title && (
              <h4 className="text-base font-bold text-gray-800 mb-4 text-center">{paperOutline.title}</h4>
            )}
            <div className="space-y-2">
              {sections.map((sec: any, i: number) => (
                <div key={i} className="border border-gray-100 rounded-lg p-3">
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] text-gray-400 w-6">{i + 1}</span>
                    <span className="text-sm font-medium text-gray-700">{sec.heading}</span>
                  </div>
                  {sec.key_points?.length > 0 && (
                    <div className="ml-8 mt-1 flex flex-wrap gap-1">
                      {sec.key_points.map((kp: string, j: number) => (
                        <span key={j} className="text-[10px] px-1.5 py-0.5 bg-gray-100 text-gray-500 rounded">
                          {kp}
                        </span>
                      ))}
                    </div>
                  )}
                  {sec.sub_sections?.length > 0 && (
                    <div className="ml-10 mt-2 space-y-1.5 border-l-2 border-blue-200 pl-3">
                      {sec.sub_sections.map((sub: any, j: number) => (
                        <div key={j}>
                          <span className="text-[11px] font-medium text-blue-700">{sub.sub_heading}</span>
                          {sub.key_points?.length > 0 && (
                            <div className="mt-0.5 flex flex-wrap gap-1">
                              {sub.key_points.map((kp: string, k: number) => (
                                <span key={k} className="text-[10px] px-1.5 py-0.5 bg-blue-50 text-blue-600 rounded">
                                  {kp}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {!paperOutline && loadingModule !== 'outline' && (
          <div className="text-center py-16 text-gray-400 bg-white border border-gray-200 rounded-xl">
            点击「生成大纲」创建 IMRaD 结构的论文大纲
          </div>
        )}
      </section>

      {/* 模块 2: 撰写论文 */}
      {outlineDone && (
        <section id="module-writing" className="border-t pt-6">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h3 className="text-base font-semibold text-gray-800">2. 撰写论文全文</h3>
              {loadingModule === 'writing' && (
                <p className="text-xs text-gray-400 mt-1">按 相关工作→方法→实验→结果与讨论→结论→引言→摘要 顺序生成，最后整理论证</p>
              )}
            </div>
            <div className="flex items-center gap-2">
              {paperDone && orderedKeys.length > 0 && !loadingModule && (
                <button onClick={handleRegeneratePaper} className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                  重新撰写全文
                </button>
              )}
              {!paperDone && !loadingModule && (
                <button onClick={handleWritePaper} className="text-xs px-3 py-1 bg-blue-600 text-white rounded-lg hover:bg-blue-700">
                  撰写全文
                </button>
              )}
            </div>
          </div>

          {loadingModule === 'writing' && (
            <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-3">
              <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
              {loading}
            </div>
          )}

          {/* Per-section rewrite loading */}
          {rewritingSection && (
            <div className="flex items-center gap-3 text-sm text-amber-600 bg-amber-50 border border-amber-100 rounded-lg p-3 mb-3">
              <div className="animate-spin w-4 h-4 border-2 border-amber-600 border-t-transparent rounded-full" />
              正在重新撰写「{rewritingSection}」...
            </div>
          )}

          {orderedKeys.length > 0 && (
            <div className="flex gap-4">
              {/* Section Tabs */}
              <div className="w-48 shrink-0 space-y-1">
                {orderedKeys.map((key) => (
                  <button
                    key={key}
                    onClick={() => setActiveSection(key)}
                    className={`w-full text-left text-xs px-3 py-2 rounded-lg transition-all ${
                      activeSection === key
                        ? 'bg-blue-600 text-white'
                        : 'bg-white border border-gray-200 text-gray-600 hover:bg-gray-50'
                    }`}
                  >
                    {sectionLabel(key)}
                  </button>
                ))}
              </div>

              {/* Content + per-section rewrite */}
              <div className="flex-1 min-w-0 bg-white border border-gray-200 rounded-xl p-6">
                <div className="flex items-center justify-between mb-3">
                  <span className="text-xs text-gray-400 font-medium">{sectionLabel(activeSection)}</span>
                  {activeSection && paperContent[activeSection] && !loadingModule && (
                    <button
                      onClick={() => handleRewriteSection(activeSection)}
                      disabled={!!rewritingSection}
                      className="text-xs px-2.5 py-1 bg-amber-50 text-amber-600 rounded-md hover:bg-amber-100 disabled:opacity-50 transition-colors"
                    >
                      {rewritingSection === activeSection ? '重写中...' : '重新生成此节'}
                    </button>
                  )}
                </div>
                {activeSection && paperContent[activeSection] ? (
                  <div className="prose prose-sm max-w-none text-gray-700 whitespace-pre-wrap">{paperContent[activeSection]}</div>
                ) : (
                  <div className="text-center py-16 text-gray-400">选择左侧章节查看内容</div>
                )}
              </div>
            </div>
          )}

          {!orderedKeys.length && loadingModule !== 'writing' && (
            <div className="text-center py-12 text-gray-400 bg-white border border-gray-200 rounded-xl">
              点击「撰写全文」生成完整的学术论文。
            </div>
          )}
        </section>
      )}

      {/* Download Paper */}
      {paperDone && (
        <div className="flex justify-end gap-3">
          <button
            onClick={async () => { try { await openOutputsFolder(sessionId!) } catch {} }}
            className="text-xs px-4 py-2 bg-green-50 text-green-600 border border-green-200 rounded-lg hover:bg-green-100 transition-colors"
          >
            打开所在文件夹
          </button>
          <a
            href={getPaperDownloadUrl(sessionId!)}
            className="text-xs px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors inline-flex items-center"
            download
          >
            确定终稿
          </a>
        </div>
      )}

      {/* 模块 3: 同行评审 */}
      {paperDone && (
        <section id="module-review" className="border-t pt-6">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-semibold text-gray-800">3. 同行评审</h3>
            <div className="flex items-center gap-2">
              {reviewDone && peerReview && !loadingModule && (
                <button onClick={handleRegenerateReview} className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50">
                  重新评审
                </button>
              )}
              {!reviewDone && !loadingModule && (
                <button onClick={handlePeerReview} className="text-xs px-3 py-1 bg-blue-600 text-white rounded-lg hover:bg-blue-700">
                  开始评审
                </button>
              )}
            </div>
          </div>

          {loadingModule === 'peer_review' && (
            <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-3">
              <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
              {loading}
            </div>
          )}

          {peerReview && (
            <div className="bg-white border border-gray-200 rounded-xl p-6 space-y-4">
              {/* Overall Rating */}
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium text-gray-700">总体评价</span>
                <span className={`text-xs px-3 py-1 rounded-full border font-medium ${ratingColor(peerReview.overall_rating)}`}>
                  {peerReview.overall_rating}
                </span>
              </div>

              {/* Detailed reviews */}
              <div className="grid grid-cols-2 gap-3">
                {[
                  ['方法论', peerReview.methodology],
                  ['表达清晰度', peerReview.clarity],
                  ['创新性', peerReview.novelty],
                  ['完整性', peerReview.completeness],
                ].map(([label, value]) => (
                  <div key={label as string} className="border border-gray-100 rounded-lg p-3">
                    <h4 className="text-xs font-medium text-gray-500 mb-1">{label}</h4>
                    <p className="text-xs text-gray-700">{value || '未评价'}</p>
                  </div>
                ))}
              </div>

              {/* Suggestions */}
              {peerReview.suggestions?.length > 0 && (
                <div>
                  <h4 className="text-sm font-medium text-gray-700 mb-2">修改建议</h4>
                  <ul className="space-y-1">
                    {peerReview.suggestions.map((s: string, i: number) => (
                      <li key={i} className="text-xs text-gray-600 flex gap-2">
                        <span className="text-blue-400">{i + 1}.</span>
                        {s}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {!peerReview && loadingModule !== 'peer_review' && (
            <div className="text-center py-12 text-gray-400 bg-white border border-gray-200 rounded-xl">
              点击「开始评审」对论文进行自动化同行评审
            </div>
          )}
        </section>
      )}

      <button
        onClick={() => { setChatContext(5, 'writing'); toggleChat(!chatOpen) }}
        className="fixed bottom-6 right-20 text-xs px-3 py-1.5 bg-white border border-gray-200 rounded-full shadow-sm hover:bg-gray-50 z-40">
        不满意？点此反馈
      </button>
    </div>
  )
}
