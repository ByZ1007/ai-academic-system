import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useWorkflowStore } from '../store/workflowStore'
import type { TopicCluster } from '../store/workflowStore'
import { useChatStore } from '../store/chatStore'
import { useDashboardStore } from '../store/dashboardStore'
import { useRegenerationHighlight } from '../hooks/useRegenerationHighlight'
import FileUploadZone from '../components/common/FileUploadZone'
import PaperCard from '../components/common/PaperCard'
import PaperDetailModal from '../components/common/PaperDetailModal'
import TopicCard from '../components/common/TopicCard'
import {
  uploadPapers, triggerClustering, getClusterStatus, getClusterResult,
  triggerSearch, getSearchStatus, getSearchResult, selectFinalPapers,
  triggerVerify, getVerifyStatus, getVerifyResult, downloadSinglePaper,
  getDownloadFolderInfo, openDownloadFolder,
} from '../api/stage1'

type Step = 'upload' | 'clustering' | 'topics' | 'search' | 'select'

export default function Stage1Page() {
  const navigate = useNavigate()
  const sessionId = useWorkflowStore((s) => s.sessionId)
  const stageStatus = useWorkflowStore((s) => s.stageStatus)
  const uploadedPapers = useWorkflowStore((s) => Array.isArray(s.uploadedPapers) ? s.uploadedPapers : [])
  const topicClusters = useWorkflowStore((s) => s.topicClusters)
  const selectedTopic = useWorkflowStore((s) => s.selectedTopic)
  const downloadedPapers = useWorkflowStore((s) => s.downloadedPapers)
  const setUploadedPapers = useWorkflowStore((s) => s.setUploadedPapers)
  const setTopicClusters = useWorkflowStore((s) => s.setTopicClusters)
  const setSelectedTopic = useWorkflowStore((s) => s.setSelectedTopic)
  const finalPapers = useWorkflowStore((s) => s.finalPapers)
  const setDownloadedPapers = useWorkflowStore((s) => s.setDownloadedPapers)
  const setFinalPapers = useWorkflowStore((s) => s.setFinalPapers)
  const setStageStatus = useWorkflowStore((s) => s.setStageStatus)

  useRegenerationHighlight(1, {
    cluster: 'module-clustering',
    clustering: 'module-clustering',
    search: 'module-search',
    topic_selection: 'module-search',
    upload: 'module-upload',
    metadata_correction: 'module-upload',
  })
  const regeneratedModule = useWorkflowStore((s) => s.regeneratedModule)
  const setCurrentStage = useWorkflowStore((s) => s.setCurrentStage)
  const stage1Step = useWorkflowStore((s) => s.stage1Step)
  const setStage1Step = useWorkflowStore((s) => s.setStage1Step)

  const chatOpen = useChatStore((s) => s.isOpen)
  const toggleChat = useChatStore((s) => s.setIsOpen)
  const setChatContext = useChatStore((s) => s.setContext)
  const dashboardEvents = useDashboardStore((s) => s.events)

  const [loading, setLoading] = useState(false)
  const [loadingMsg, setLoadingMsg] = useState('')
  const [loadingModule, setLoadingModule] = useState('')
  const [error, setError] = useState('')
  const [selectedIds, setSelectedIds] = useState<Set<string>>(
    () => new Set(finalPapers.map((p: any) => p.id))
  )
  const [detailPaper, setDetailPaper] = useState<any>(null)
  const [curation, setCuration] = useState<{
    classics: any[]; recent_breakthroughs: any[]; review_papers: any[]; key_scholars: any[]; overall_assessment: string;
  } | null>(null)
  const [downloadingId, setDownloadingId] = useState<string | null>(null)
  const [downloadFolderPath, setDownloadFolderPath] = useState('')
  const [folderPdfCount, setFolderPdfCount] = useState(0)
  const [uploadedPdfCount, setUploadedPdfCount] = useState(0)
  const [downloadedPdfCount, setDownloadedPdfCount] = useState(0)
  const verificationTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const verificationRun = useRef(0)

  useEffect(() => () => {
    verificationRun.current += 1
    if (verificationTimer.current) clearTimeout(verificationTimer.current)
  }, [sessionId])

  // Active job tracking
  const activeJobs = useWorkflowStore((s) => s.activeJobs)
  const setActiveJob = useWorkflowStore((s) => s.setActiveJob)

  // Per-paper verification: button shown when any paper is unverified
  const papersArr = Array.isArray(uploadedPapers) ? uploadedPapers : []
  const allVerified = papersArr.length > 0 && papersArr.every((p: any) => p.metadata_verified)

  useEffect(() => {
    if (sessionId && stageStatus[1] !== 'completed') setStageStatus(1, 'in_progress')
  }, [sessionId, setStageStatus, stageStatus[1]])

  // Restore stage1Step from existing data on mount (survives SPA navigation)
  useEffect(() => {
    if (stage1Step !== 'upload') return
    if (finalPapers.length > 0) { setStage1Step('select'); return }
    if (downloadedPapers.length > 0) { setStage1Step('search'); return }
    if (selectedTopic) { setStage1Step('search'); return }
    if (topicClusters.length > 0) { setStage1Step('topics'); return }
    if (uploadedPapers.length >= 2) { setStage1Step('clustering'); return }
  }, [])

  // Auto-resume active job on mount
  useEffect(() => {
    const job = activeJobs[1]
    if (!job || !sessionId) return
    if (job.type === 'cluster') {
      setStage1Step('clustering')
      setLoading(true); setLoadingModule('cluster')
      setLoadingMsg('恢复聚类任务...')
      pollClusterStatus(job.job_id)
    } else if (job.type === 'search') {
      setStage1Step('search')
      setLoading(true); setLoadingModule('search')
      setLoadingMsg('恢复检索任务...')
      pollSearchStatus(job.job_id)
    }
  }, [activeJobs[1]])

  // 监听 WebSocket 事件，实时接收搜索到的论文
  useEffect(() => {
    if (!dashboardEvents.length) return
    const latest = dashboardEvents[dashboardEvents.length - 1]

    // 收到统一论文列表（含已上传 + 检索到的，均已编号并计算匹配度）
    if (latest.type === 'paper_list' && latest.stage === 1 && Array.isArray(latest.details?.papers)) {
      const unified = latest.details.papers.map((p: any) => ({ ...p, selected: false }))
      const uploadedWithScores = unified.filter((p: any) => p.source === 'uploaded')
      const downloadedOnly = unified.filter((p: any) => p.source !== 'uploaded')
      if (uploadedWithScores.length > 0) {
        setUploadedPapers((prev: any[]) =>
          prev.map((p: any) => {
            const scored = uploadedWithScores.find((u: any) => u.id === p.id)
            return scored ? { ...p, match_score: scored.match_score, display_index: scored.display_index } : p
          })
        )
      }
      setDownloadedPapers(downloadedOnly)
      setStage1Step('search')
    }

    // 收到单篇论文 PDF 下载完成（按需下载）
    if (latest.type === 'paper_pdf' && latest.stage === 1) {
      const { paper_title, pdf_path, ok } = latest.details || {}
      if (ok && pdf_path) {
        // 同时更新 uploaded 和 downloaded papers
        setDownloadedPapers((prev: any[]) =>
          prev.map((p: any) => p.title === paper_title ? { ...p, pdf_path } : p)
        )
        setUploadedPapers((prev: any[]) =>
          prev.map((p: any) => p.title === paper_title ? { ...p, pdf_path } : p)
        )
      }
    }

    // 收到 LLM 论文策展结果（分类：经典/突破/综述/学者）
    if (latest.type === 'paper_curation' && latest.stage === 1 && latest.details) {
      const d = latest.details
      setCuration({
        classics: Array.isArray(d.classics) ? d.classics : [],
        recent_breakthroughs: Array.isArray(d.recent_breakthroughs) ? d.recent_breakthroughs : [],
        review_papers: Array.isArray(d.review_papers) ? d.review_papers : [],
        key_scholars: Array.isArray(d.key_scholars) ? d.key_scholars : [],
        overall_assessment: typeof d.overall_assessment === 'string' ? d.overall_assessment : '',
      })
    }
  }, [dashboardEvents])

  // Load download folder info when entering search/select step
  useEffect(() => {
    if (!sessionId || (stage1Step !== 'search' && stage1Step !== 'select')) return
    getDownloadFolderInfo(sessionId).then((info) => {
      setDownloadFolderPath(info.path || '')
      setFolderPdfCount(info.pdf_count || 0)
      setUploadedPdfCount(info.uploaded_count || 0)
      setDownloadedPdfCount(info.downloaded_count || 0)
    }).catch(() => {})
  }, [sessionId, stage1Step, downloadedPapers.length])

  // When chat regenerates a module, skip to that step
  useEffect(() => {
    if (!regeneratedModule || regeneratedModule.stage !== 1) return
    const stepMap: Record<string, Step> = {
      upload: 'clustering', metadata_correction: 'clustering',
      cluster: 'topics', clustering: 'topics',
      search: 'select', topic_selection: 'select',
    }
    const target = stepMap[regeneratedModule.module]
    if (target) setStage1Step(target)
  }, [regeneratedModule])

  const handleUpload = async (files: File[]) => {
    if (!sessionId) return
    setError('')
    try {
      const result = await uploadPapers(sessionId, files)
      const newPapers = result.papers.map((p: any) => ({ ...p, selected: false }))
      const prevCount = uploadedPapers.length
      setUploadedPapers([...uploadedPapers, ...newPapers])
      // 首次上传达到 2 篇时进入聚类步骤；补充上传时不改变当前步骤
      if (prevCount < 2 && prevCount + newPapers.length >= 2) {
        setStage1Step('clustering')
      }
      if (result.rejected?.length) {
        setError('以下文件未能解析，请检查格式、加密状态及 50 MB 大小限制：' + result.rejected.join('、'))
      }
    } catch (e: any) {
      const detail = e?.response?.data?.error || e.message
      setError(`上传失败: ${detail}`)
    }
  }

  const handleVerifyMetadata = async () => {
    if (!sessionId) return
    const unverifiedIds = uploadedPapers
      .filter((p: any) => !p.metadata_verified)
      .map((p: any) => p.id)
    if (unverifiedIds.length === 0) return
    const run = ++verificationRun.current
    if (verificationTimer.current) clearTimeout(verificationTimer.current)

    setLoading(true); setLoadingModule('verify')
    setLoadingMsg(`AI 正在检验矫正元数据 (${unverifiedIds.length} 篇)...`)
    setError('')
    try {
      const { job_id } = await triggerVerify(sessionId, unverifiedIds)
      const poll = async () => {
        if (verificationRun.current !== run) return
        try {
          const status = await getVerifyStatus(sessionId!, job_id)
          if (verificationRun.current !== run) return
          if (status.status === 'completed') {
            const result = await getVerifyResult(sessionId!, job_id)
            if (verificationRun.current !== run) return
            const correctedMap = new Map((result.papers || []).map((p: any) => [p.id, p]))
            setUploadedPapers((prev: any[]) => prev.map(p => correctedMap.get(p.id) || p))
            const failed = (result.papers || []).filter((p: any) => !p.metadata_verified)
            if (failed.length) {
              setError(`${failed.length} 篇未完成矫正，已保留原数据，可重试。${failed[0].metadata_error || ''}`)
            }
            setLoading(false); setLoadingModule('')
          } else if (['failed', 'cancelled', 'not_found'].includes(status.status)) {
            setError('元数据矫正未完成，请重试: ' + (status.message || ''))
            setLoading(false); setLoadingModule('')
          } else {
            setLoadingMsg(`${status.message || '矫正中...'} · ${status.progress || 0}%`)
            verificationTimer.current = setTimeout(poll, 2000)
          }
        } catch (e: any) {
          if (verificationRun.current !== run) return
          setError(`无法获取矫正结果，请重试（已保存的矫正结果会保留）：${e.message}`)
          setLoading(false); setLoadingModule('')
        }
      }
      poll()
    } catch (e: any) {
      if (verificationRun.current !== run) return
      setError(`矫正失败: ${e.message}`)
      setLoading(false); setLoadingModule('')
    }
  }

  const handleCluster = async () => {
    if (!sessionId) return
    setLoading(true); setLoadingModule('cluster')
    setLoadingMsg('聚类分析中...')
    setError('')
    try {
      const { job_id } = await triggerClustering(sessionId)
      setActiveJob(1, { job_id, module: 'clustering', type: 'cluster' })
      await pollClusterStatus(job_id)
    } catch (e: any) {
      setError(`聚类失败: ${e.message}`)
      setLoading(false); setLoadingModule('')
      setActiveJob(1, null)
    }
  }

  const pollClusterStatus = async (jid: string) => {
    const poll = async () => {
      const status = await getClusterStatus(sessionId!, jid)
      if (status.status === 'completed') {
        const result = await getClusterResult(sessionId!, jid)
        setTopicClusters(result.clusters || [])
        setLoading(false); setLoadingModule('')
        setActiveJob(1, null)
        setStage1Step('topics')
      } else if (status.status === 'failed') {
        setError(`聚类失败: ${status.message}`)
        setLoading(false); setLoadingModule('')
        setActiveJob(1, null)
      } else {
        setLoadingMsg(status.message || '聚类分析中...')
        setTimeout(poll, 2000)
      }
    }
    poll()
  }

  const handleRecluster = () => {
    setSelectedTopic(null)
    setDownloadedPapers([])
    setFinalPapers([])
    setCuration(null)
    setStage1Step('clustering')
    handleCluster()
  }

  const handleSelectTopic = async (topic: TopicCluster) => {
    setSelectedTopic(topic)
    setChatContext(1, 'topic_selection')
    setLoading(true); setLoadingModule('search')
    setLoadingMsg(`正在检索「${topic.name}」相关论文...`)
    setError('')
    setCuration(null)
    // 立即切换到搜索阶段，展示已上传论文（不等到搜索完成）
    setStage1Step('search')

    try {
      const { job_id } = await triggerSearch(sessionId!, topic)
      setActiveJob(1, { job_id, module: 'search', type: 'search' })
      await pollSearchStatus(job_id)
    } catch (e: any) {
      setError(`检索失败: ${e.message}`)
      // 保持在 search 步骤，不隐藏模块 3
      setLoading(false); setLoadingModule('')
      setActiveJob(1, null)
    }
  }

  const pollSearchStatus = async (jid: string) => {
    const poll = async () => {
      const status = await getSearchStatus(sessionId!, jid)
      if (status.status === 'completed') {
        const result = await getSearchResult(sessionId!, jid)
        const unified = (result.papers || []).map((p: any) => ({ ...p, selected: false }))
        // 分离上传论文（已含匹配度）和下载论文
        const uploadedWithScores = unified.filter((p: any) => p.source === 'uploaded')
        const downloadedOnly = unified.filter((p: any) => p.source !== 'uploaded')
        // 更新上传论文的匹配度
        if (uploadedWithScores.length > 0) {
          setUploadedPapers((prev: any[]) =>
            prev.map((p: any) => {
              const scored = uploadedWithScores.find((u: any) => u.id === p.id)
              return scored ? { ...p, match_score: scored.match_score, display_index: scored.display_index } : p
            })
          )
        }
        setDownloadedPapers(downloadedOnly)
        setLoading(false); setLoadingModule('')
        setActiveJob(1, null)
        setStage1Step('select')
        if (unified.length === 0) {
          setError('检索未找到相关论文，请尝试选择其他主题或使用智能对话框反馈。')
        }
      } else if (status.status === 'failed') {
        setError(`检索失败: ${status.message || '未知错误'}`)
        // 保持在 search 步骤，模块 3 不消失，显示错误供用户重试
        setLoading(false); setLoadingModule('')
        setActiveJob(1, null)
      } else {
        setLoadingMsg(status.message || '检索中...')
        setTimeout(poll, 2000)
      }
    }
    poll()
  }

  const handleDownloadPaper = async (paper: any) => {
    if (!sessionId) return
    if (!paper.pdf_url) {
      alert(`该论文无可下载 PDF 链接（来源：${paper.data_source || '未知'}），请尝试通过源链接获取。`)
      return
    }
    setDownloadingId(paper.id)
    try {
      const result = await downloadSinglePaper(sessionId, paper.pdf_url, paper.title)
      if (result.ok && result.pdf_path) {
        setDownloadedPapers((prev: any[]) =>
          prev.map((p: any) => p.id === paper.id ? { ...p, pdf_path: result.pdf_path } : p)
        )
      } else {
        alert(result.error || '下载失败，请尝试通过源链接手动下载')
      }
    } catch (e: any) {
      alert(`下载失败: ${e.message || '未知错误'}`)
    } finally {
      setDownloadingId(null)
    }
  }

  const handleOpenFolder = async (paper: any) => {
    if (!sessionId) return
    const subfolder = paper.source === 'uploaded' ? 'uploaded_papers' : 'downloaded_papers'
    try {
      await openDownloadFolder(sessionId, subfolder)
    } catch (e: any) {
      alert(`打开文件夹失败: ${e.message || '未知错误'}`)
    }
  }

  const togglePaperSelection = (paperId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      next.has(paperId) ? next.delete(paperId) : next.add(paperId)
      return next
    })
  }

  const handleConfirmSelection = async () => {
    if (!sessionId || selectedIds.size === 0) return
    const changed = finalPapers.length !== selectedIds.size || finalPapers.some(p => !selectedIds.has(p.id))
    if (changed && finalPapers.length && !window.confirm('更换论文后将重新生成后续阶段内容。请先导出需要保留的成果。继续吗？')) return
    setLoading(true); setLoadingModule('select')
    setLoadingMsg('提交选择...')
    try {
      const result = await selectFinalPapers(sessionId, Array.from(selectedIds))
      if (result.changed) {
        useWorkflowStore.setState({
          ...useWorkflowStore.getInitialState(),
          sessionId, projectName: useWorkflowStore.getState().projectName,
          uploadedPapers, downloadedPapers, topicClusters, selectedTopic, stage1Step: 'select',
        })
      }
      setFinalPapers(result.final_papers)
      setStageStatus(1, 'completed')
      setCurrentStage(2)
      navigate('/stage/2')
    } catch (e: any) {
      setError(`提交失败: ${e.message}`)
    } finally {
      setLoading(false); setLoadingModule('')
    }
  }

  // Unified paper list: uploaded first, then downloaded (both have match scores from backend)
  const allPapers = [...uploadedPapers, ...downloadedPapers]

  const STEPS = ['upload', 'clustering', 'topics', 'search', 'select'] as Step[]
  const currentIdx = STEPS.indexOf(stage1Step)

  return (
    <div className="max-w-5xl mx-auto p-6 space-y-6">
      {/* 进度条 */}
      <div className="flex items-center gap-2 mb-6">
        {STEPS.map((step, i) => (
          <div key={step} className="flex items-center gap-2">
            <div className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-medium
              ${i < currentIdx ? 'bg-green-100 text-green-600' : ''}
              ${i === currentIdx ? 'bg-blue-600 text-white' : ''}
              ${i > currentIdx ? 'bg-gray-100 text-gray-400' : ''}
            `}>
              {i < currentIdx ? '✓' : i + 1}
            </div>
            {i < 4 && <div className="w-8 h-px bg-gray-200" />}
          </div>
        ))}
      </div>

      {error && <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg p-3">{error}</div>}

      {/* 模块 1: 上传本地论文 */}
      <section id="module-upload">
        <h3 className="text-base font-semibold text-gray-800 mb-3">1. 上传本地论文</h3>
        <FileUploadZone onUpload={handleUpload} disabled={loading && loadingModule !== 'verify'} />

        {loadingModule === 'verify' && (
          <div className="flex items-center gap-3 text-sm text-purple-600 bg-purple-50 border border-purple-100 rounded-lg p-3 mt-3">
            <div className="animate-spin w-4 h-4 border-2 border-purple-600 border-t-transparent rounded-full" />
            {loadingMsg}
          </div>
        )}
        {uploadedPapers.length > 0 && (
          <div className="mt-4">
            <div className="flex items-center justify-between mb-3">
              <p className="text-sm text-gray-500">已上传 {uploadedPapers.length} 篇论文</p>
              {stage1Step !== 'select' && stage1Step !== 'search' && (
                <button disabled={!!loadingModule} className="text-sm text-blue-700" onClick={() => {
                  setSelectedIds(new Set(uploadedPapers.map(p => p.id)))
                  setStage1Step('select')
                }}>直接选择本地论文</button>
              )}
              <button
                onClick={handleVerifyMetadata}
                disabled={!!loadingModule || allVerified}
                className={`text-xs px-3 py-1.5 rounded-lg transition-colors ${
                  allVerified
                    ? 'bg-gray-200 text-gray-400 cursor-not-allowed'
                    : 'bg-purple-600 text-white hover:bg-purple-700 disabled:opacity-50'
                }`}
              >
                {allVerified ? 'AI 已验证' : 'AI 矫正元数据'}
              </button>
            </div>
            <p className="text-xs text-gray-400 mb-3">
              点击论文卡片查看完整信息，点击「AI 矫正元数据」自动检验并修正标题/摘要/关键词
            </p>
            {/* Only show paper cards here when NOT in the merged Module 3 (avoids duplication) */}
            {(stage1Step !== 'search' && stage1Step !== 'select') && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {uploadedPapers.map((p) => (
                <PaperCard key={p.id} paper={p} onDetail={setDetailPaper} />
              ))}
            </div>
            )}
            {(stage1Step === 'search' || stage1Step === 'select') && (
              <p className="text-xs text-gray-400">论文卡片已在下方「3. 论文查看与选择」中展示</p>
            )}
          </div>
        )}
      </section>

      {/* 模块 2: 主题聚类与研究方向选择 —— 完成后保持可见 */}
      {(stage1Step === 'clustering' || stage1Step === 'topics' || stage1Step === 'search' || stage1Step === 'select') && uploadedPapers.length >= 2 && (
        <section className="border-t pt-6" id="module-clustering">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-semibold text-gray-800">2. 主题聚类与研究方向选择</h3>
            {topicClusters.length > 0 && stage1Step !== 'clustering' && (
              <button
                onClick={handleRecluster}
                disabled={!!loadingModule}
                className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50"
              >
                重新聚类
              </button>
            )}
          </div>
          <p className="text-sm text-gray-500 mb-4">
            基于 {uploadedPapers.length} 篇论文，AI 将识别 3-5 个研究方向。
            {topicClusters.length > 0 && (
              <span className="text-green-600"> 已完成聚类，共 {topicClusters.length} 个方向。</span>
            )}
          </p>

          {/* 聚类操作区 */}
          {stage1Step === 'clustering' && (
            <>
              {loadingModule === 'cluster' && (
                <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-3">
                  <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
                  {loadingMsg}
                </div>
              )}
              <button onClick={handleCluster} disabled={!!loadingModule}
                className="px-6 py-2.5 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 disabled:opacity-50 mb-4">
                {loadingModule === 'cluster' ? '聚类分析中...' : '开始主题聚类'}
              </button>
            </>
          )}

          {/* 聚类结果：主题卡片（聚类完成后一直显示） */}
          {topicClusters.length > 0 && (
            <>
              <div className="flex items-center gap-2 mb-3">
                <span className="text-xs text-gray-500">
                  {stage1Step === 'topics'
                    ? '请选择一个研究方向（系统将自动检索并下载相关论文）：'
                    : selectedTopic
                      ? `已选择「${selectedTopic.name}」，可对照参考其他方向：`
                      : '研究方向列表：'}
                </span>
                {stage1Step === 'topics' && (
                  <button
                    onClick={() => { setChatContext(1, 'clustering'); toggleChat(!chatOpen) }}
                    className="text-xs px-2 py-1 text-gray-400 hover:text-gray-600"
                  >
                    不满意？反馈重新聚类
                  </button>
                )}
                <span className="text-amber-500 text-xs ml-auto">带"推荐"标记的为综合评分最高的主题</span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {(() => {
                  const bestScore = topicClusters.length > 0
                    ? Math.max(...topicClusters.map(t => (t.coherence_score + t.distinctiveness_score + t.coverage_score) / 3))
                    : 0
                  return topicClusters.map((t) => {
                    const composite = (t.coherence_score + t.distinctiveness_score + t.coverage_score) / 3
                    return (
                      <TopicCard
                        key={t.id}
                        topic={t}
                        selected={selectedTopic?.id === t.id}
                        recommended={composite === bestScore}
                        papers={uploadedPapers}
                        onSelect={() => {
                          if (stage1Step === 'topics') handleSelectTopic(t)
                        }}
                      />
                    )
                  })
                })()}
              </div>
            </>
          )}
        </section>
      )}

      {/* 模块 3: 论文查看与选择 —— 含勾选、全选/取消全选、确认提交 */}
      {(stage1Step === 'search' || stage1Step === 'select') && (
        <section className="border-t pt-6" id="module-papers">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-semibold text-gray-800">3. 论文查看与选择</h3>
            <div className="flex gap-3 text-xs items-center">
              <span className="text-green-600">已上传 {uploadedPapers.length} 篇</span>
              <span className="text-blue-600">检索结果 {downloadedPapers.length} 篇</span>
              {stage1Step === 'select' && selectedTopic && (
                <button
                  onClick={() => handleSelectTopic(selectedTopic)}
                  disabled={!!loadingModule}
                  className="text-xs px-3 py-1 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 disabled:opacity-50"
                >
                  重新检索
                </button>
              )}
              {loadingModule === 'search' && (
                <span className="text-amber-500">检索中...</span>
              )}
            </div>
          </div>

          {/* Download folder info bar */}
          {downloadFolderPath && (
            <div className="mb-4 bg-white border border-gray-200 rounded-lg p-3 flex items-center justify-between">
              <div className="flex-1 min-w-0">
                <p className="text-xs text-gray-500 mb-1">论文存储位置</p>
                <p className="text-[11px] font-mono text-gray-600 truncate" title={downloadFolderPath}>
                  {downloadFolderPath}
                </p>
                {folderPdfCount > 0 && (
                  <p className="text-[10px] text-gray-400 mt-1">
                    共 {folderPdfCount} 篇 PDF（上传 {uploadedPdfCount} 篇 + 下载 {downloadedPdfCount} 篇）
                    <span className="text-gray-300 ml-1">— uploaded_papers / downloaded_papers</span>
                  </p>
                )}
              </div>
              <button
                onClick={async () => {
                  try { await openDownloadFolder(sessionId!) } catch {}
                }}
                className="shrink-0 text-xs px-3 py-1.5 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200 transition-colors ml-3"
              >
                打开文件夹
              </button>
            </div>
          )}

          {/* 快捷选择操作 */}
          <div className="flex items-center gap-3 mb-4 text-xs">
            <button onClick={() => setSelectedIds(new Set(allPapers.map(p => p.id)))}
              className="px-3 py-1.5 bg-blue-50 text-blue-600 rounded-lg hover:bg-blue-100">
              全选所有论文
            </button>
            <button onClick={() => setSelectedIds(new Set())}
              className="px-3 py-1.5 bg-gray-50 text-gray-500 rounded-lg hover:bg-gray-100">
              取消全选
            </button>
            <span className="text-gray-400">
              已勾选 <span className="font-semibold text-blue-600">{selectedIds.size}</span> / {allPapers.length} 篇
            </span>
          </div>

          {/* 已选主题速览（对照参考） */}
          {selectedTopic && (
            <div className="mb-4 bg-blue-50 border border-blue-200 rounded-xl p-3">
              <p className="text-xs text-gray-500 mb-1">对照参考：已选研究方向</p>
              <div className="flex items-center gap-2 mb-2">
                <span className="text-xs font-semibold text-blue-700">{selectedTopic.name}</span>
                <span className="text-[10px] px-1.5 py-0.5 bg-blue-200 text-blue-700 rounded">
                  一致性 {Math.round(selectedTopic.coherence_score * 100)}%
                </span>
                <span className="text-[10px] px-1.5 py-0.5 bg-blue-200 text-blue-700 rounded">
                  区分度 {Math.round(selectedTopic.distinctiveness_score * 100)}%
                </span>
              </div>
              <p className="text-xs text-blue-600 mb-2">{selectedTopic.description}</p>
              <div className="flex flex-wrap gap-1">
                {(selectedTopic.keywords || []).map((kw: string) => (
                  <span key={kw} className="text-[10px] bg-white text-blue-600 px-1.5 py-0.5 rounded border border-blue-100">
                    {kw}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* 搜索中的进度提示 */}
          {loadingModule === 'search' && (
            <div className="flex items-center gap-3 text-sm text-blue-600 bg-blue-50 border border-blue-100 rounded-lg p-3 mb-4">
              <div className="animate-spin w-4 h-4 border-2 border-blue-600 border-t-transparent rounded-full" />
              <span>{loadingMsg}</span>
              {downloadedPapers.length > 0 && (
                <span className="text-xs text-gray-500 ml-auto">
                  已获取 {downloadedPapers.length} 篇
                </span>
              )}
            </div>
          )}

          {/* 已上传论文（选择方向后始终显示，含匹配度） */}
          {uploadedPapers.length > 0 ? (
            <div className="mb-4">
              <p className="text-xs text-gray-400 mb-2">
                ▸ 本地上传论文 {uploadedPapers.filter((p: any) => p.match_score != null).length > 0 && (
                  <span className="text-amber-500">（匹配度基于「{selectedTopic?.name}」关键词计算）</span>
                )}
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {uploadedPapers.map((p) => (
                  <PaperCard
                    key={p.id}
                    paper={{ ...p, selected: selectedIds.has(p.id) }}
                    showSelect={true}
                    onToggleSelect={togglePaperSelection}
                    onDetail={setDetailPaper}
                    onDownload={handleDownloadPaper}
                    onOpenFolder={handleOpenFolder}
                    downloadingId={downloadingId}
                    sessionId={sessionId!}
                  />
                ))}
              </div>
            </div>
          ) : (
            <div className="mb-4 bg-gray-50 border border-dashed border-gray-200 rounded-lg p-4 text-center">
              <p className="text-xs text-gray-400">暂未上传论文</p>
            </div>
          )}

          {/* LLM 策展：分类展示 */}
          {curation && (curation.classics.length > 0 || curation.recent_breakthroughs.length > 0 || curation.review_papers.length > 0) && (
            <div className="mb-4 bg-gradient-to-r from-amber-50 to-blue-50 border border-amber-200 rounded-xl p-4">
              <p className="text-xs font-semibold text-gray-700 mb-3">
                AI 文献策展
                {curation.overall_assessment && <span className="text-gray-500 font-normal ml-2">— {curation.overall_assessment}</span>}
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {curation.classics.length > 0 && (
                  <div className="bg-white/80 rounded-lg p-3 border border-yellow-200">
                    <p className="text-xs font-semibold text-yellow-700 mb-1">经典论文 ({curation.classics.length})</p>
                    {curation.classics.map((c: any, i: number) => (
                      <p key={i} className="text-[11px] text-gray-600 leading-relaxed">
                        <span className="font-medium">{c.title || `#${c.paper_index + 1}`}</span>
                        {c.core_contribution && <span className="text-gray-400"> — {c.core_contribution}</span>}
                      </p>
                    ))}
                  </div>
                )}
                {curation.recent_breakthroughs.length > 0 && (
                  <div className="bg-white/80 rounded-lg p-3 border border-red-200">
                    <p className="text-xs font-semibold text-red-600 mb-1">最新突破 ({curation.recent_breakthroughs.length})</p>
                    {curation.recent_breakthroughs.map((c: any, i: number) => (
                      <p key={i} className="text-[11px] text-gray-600 leading-relaxed">
                        <span className="font-medium">{c.title || `#${c.paper_index + 1}`}</span>
                        {c.core_contribution && <span className="text-gray-400"> — {c.core_contribution}</span>}
                      </p>
                    ))}
                  </div>
                )}
                {curation.review_papers.length > 0 && (
                  <div className="bg-white/80 rounded-lg p-3 border border-purple-200">
                    <p className="text-xs font-semibold text-purple-600 mb-1">综述论文 ({curation.review_papers.length})</p>
                    {curation.review_papers.map((c: any, i: number) => (
                      <p key={i} className="text-[11px] text-gray-600 leading-relaxed">
                        <span className="font-medium">{c.title || `#${c.paper_index + 1}`}</span>
                        {c.coverage && <span className="text-gray-400"> — {c.coverage}</span>}
                      </p>
                    ))}
                  </div>
                )}
                {curation.key_scholars.length > 0 && (
                  <div className="bg-white/80 rounded-lg p-3 border border-indigo-200">
                    <p className="text-xs font-semibold text-indigo-600 mb-1">关键学者 ({curation.key_scholars.length})</p>
                    {curation.key_scholars.map((s: any, i: number) => (
                      <p key={i} className="text-[11px] text-gray-600 leading-relaxed">
                        <span className="font-medium">{s.name}</span>
                        {s.research_focus && <span className="text-gray-400"> — {s.research_focus}</span>}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* 检索到的论文（搜索完成后追加显示，含下载按钮） */}
          {downloadedPapers.length > 0 && (
            <div className="mb-4">
              <p className="text-xs text-gray-400 mb-2">
                ▸ 检索到的论文（按匹配度排序，共 {downloadedPapers.length} 篇，点击「下载PDF」获取全文）
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {downloadedPapers.map((p) => (
                  <PaperCard
                    key={p.id}
                    paper={{ ...p, selected: selectedIds.has(p.id) }}
                    showSelect={true}
                    onToggleSelect={togglePaperSelection}
                    onDetail={setDetailPaper}
                    onDownload={handleDownloadPaper}
                    onOpenFolder={handleOpenFolder}
                    downloadingId={downloadingId}
                    sessionId={sessionId!}
                  />
                ))}
              </div>
            </div>
          )}

          {/* 搜索中且无下载论文时：等待提示 */}
          {loadingModule === 'search' && downloadedPapers.length === 0 && (
            <div className="text-center py-8 bg-gray-50 border border-dashed border-gray-200 rounded-lg">
              <div className="animate-spin w-6 h-6 border-2 border-blue-300 border-t-blue-500 rounded-full mx-auto mb-3" />
              <p className="text-sm text-gray-500">正在从 5 个学术数据源检索论文（可选择下载）...</p>
              <p className="text-xs text-gray-400 mt-1">arXiv · Semantic Scholar · OpenAlex · CrossRef · DBLP</p>
            </div>
          )}

          {/* 搜索失败：显示错误 + 重试/返回 */}
          {!loadingModule && error && downloadedPapers.length === 0 && (
            <div className="bg-white border border-red-200 rounded-xl p-8 text-center">
              <p className="text-sm text-red-700 mb-2">检索失败</p>
              <p className="text-xs text-red-600 mb-3">{error}</p>
              <div className="flex gap-3 justify-center">
                <button
                  onClick={() => selectedTopic && handleSelectTopic(selectedTopic)}
                  className="px-4 py-2 bg-red-100 text-red-700 text-xs rounded-lg hover:bg-red-200"
                >
                  重新检索
                </button>
                <button
                  onClick={() => { setError(''); setStage1Step('topics') }}
                  className="px-4 py-2 bg-gray-100 text-gray-600 text-xs rounded-lg hover:bg-gray-200"
                >
                  返回选择其他方向
                </button>
              </div>
            </div>
          )}

          {/* 全部无结果（无错误） */}
          {!loadingModule && !error && allPapers.length === 0 && (
            <div className="bg-white border border-yellow-200 rounded-xl p-8 text-center">
              <p className="text-sm text-yellow-700 mb-2">未获取到任何论文</p>
              <p className="text-xs text-yellow-600">请返回选择其他主题，或使用智能对话框反馈</p>
              <button
                onClick={() => setStage1Step('topics')}
                className="mt-3 text-xs px-4 py-2 bg-yellow-100 text-yellow-700 rounded-lg hover:bg-yellow-200"
              >
                返回选择主题
              </button>
            </div>
          )}
          {/* 确认按钮 */}
          {allPapers.length > 0 && (
            <div className="mt-6 flex justify-end border-t pt-4">
              <button
                onClick={handleConfirmSelection}
                disabled={selectedIds.size === 0 || !!loadingModule}
                className="px-8 py-2.5 bg-green-600 text-white text-sm rounded-lg hover:bg-green-700 disabled:opacity-50 transition-colors">
                确认选择，进入阶段二 →
              </button>
            </div>
          )}
        </section>
      )}

      {/* 论文详情弹窗 */}
      <PaperDetailModal paper={detailPaper} onClose={() => setDetailPaper(null)} sessionId={sessionId!} />

      {/* 对话框入口 */}
      <button
        onClick={() => { setChatContext(1, stage1Step); toggleChat(!chatOpen) }}
        className="fixed bottom-6 right-20 text-xs px-3 py-1.5 bg-white border border-gray-200 rounded-full shadow-sm hover:bg-gray-50 z-40">
        不满意？点此反馈
      </button>
    </div>
  )
}
