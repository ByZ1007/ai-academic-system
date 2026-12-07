import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useChatStore } from '../../store/chatStore'
import { useWorkflowStore } from '../../store/workflowStore'
import apiClient from '../../api/client'

// Human-readable module names for display
const MODULE_NAMES: Record<string, string> = {
  cluster: '主题聚类', clustering: '主题聚类',
  search: '论文检索', topic_selection: '论文检索',
  upload: '论文上传', metadata_correction: '元数据矫正',
  kg: '知识图谱', knowledge_graph: '知识图谱',
  review: '文献综述', literature_review: '文献综述',
  gaps: '研究空白', research_gaps: '研究空白',
  ideas: '实验思路', experiment_ideas: '实验思路',
  proposal: '研究方案', research_proposal: '研究方案',
  experiment: '实验计划', experiment_plan: '实验计划',
  experiment_results: '实验运行',
  outline: '论文大纲',
  writing: '论文撰写', write_paper: '论文撰写',
  peer_review: '同行评审',
}

// Map stage+module to store update action
function applyRegenerationResult(
  stage: number, module: string, result: any,
  store: ReturnType<typeof useWorkflowStore.getState>,
) {
  if (!result) return

  const update: Record<string, any> = {}

  switch (stage) {
    case 1:
      if (module === 'cluster' || module === 'clustering') {
        if (Array.isArray(result.clusters)) update.topicClusters = result.clusters
      } else if (module === 'search' || module === 'topic_selection') {
        const papers = result.downloaded_papers || result.papers
        if (Array.isArray(papers)) update.downloadedPapers = papers
      } else if (module === 'upload' || module === 'metadata_correction') {
        if (Array.isArray(result.papers)) update.uploadedPapers = result.papers
      }
      break
    case 2:
      if (module === 'kg' || module === 'knowledge_graph') {
        update.knowledgeGraph = result
      } else if (module === 'review' || module === 'literature_review') {
        update.literatureReviewContent = typeof result === 'string' ? result : (result.content || '')
      }
      break
    case 3:
      if (module === 'gaps' || module === 'research_gaps') {
        if (result.gaps) update.researchGaps = result.gaps
      } else if (module === 'ideas' || module === 'experiment_ideas') {
        if (result.ideas) update.experimentIdeas = result.ideas
      } else if (module === 'proposal' || module === 'research_proposal') {
        update.researchProposalContent = typeof result === 'string' ? result : (result.content || '')
      }
      break
    case 4:
      if (module === 'experiment' || module === 'experiment_plan') {
        update.experimentPlan = result
      } else if (module === 'experiment_results') {
        if (result.experiment_plan) update.experimentPlan = result.experiment_plan
      }
      break
    case 5:
      if (module === 'outline') {
        update.paperOutline = result
      } else if (module === 'writing' || module === 'write_paper') {
        if (typeof result === 'object' && !Array.isArray(result)) {
          update.paperContent = result
        }
      } else if (module === 'peer_review') {
        update.peerReview = result
      }
      break
  }

  // Apply updates via individual setters to preserve updater-function support
  if (update.topicClusters) store.setTopicClusters(update.topicClusters)
  if (update.downloadedPapers) store.setDownloadedPapers(update.downloadedPapers)
  if (update.uploadedPapers) store.setUploadedPapers(update.uploadedPapers)
  if (update.knowledgeGraph !== undefined) store.setKnowledgeGraph(update.knowledgeGraph)
  if (update.literatureReviewContent !== undefined) store.setLiteratureReview(update.literatureReviewContent, null)
  if (update.researchGaps) store.setResearchGaps(update.researchGaps)
  if (update.experimentIdeas) store.setExperimentIdeas(update.experimentIdeas)
  if (update.researchProposalContent !== undefined) store.setResearchProposal(update.researchProposalContent)
  if (update.experimentPlan !== undefined) store.setExperimentPlan(update.experimentPlan)
  if (update.paperOutline !== undefined) store.setPaperOutline(update.paperOutline)
  if (update.paperContent) store.setPaperContent(update.paperContent)
  if (update.peerReview !== undefined) store.setPeerReview(update.peerReview)
}

export default function ChatDialog() {
  const navigate = useNavigate()
  const { messages, isOpen, setIsOpen, currentStage, currentModule, isLoading, setIsLoading, addMessage, setMessages } = useChatStore()
  const sessionId = useWorkflowStore((s) => s.sessionId)
  const [input, setInput] = useState('')

  // 多轮对话历史由后端持久化，切换会话或刷新页面时重新载入
  useEffect(() => {
    setMessages([])
    if (!sessionId) return
    let cancelled = false
    apiClient.get(`/chat/${sessionId}/history`)
      .then(({ data }) => {
        if (cancelled || !Array.isArray(data.messages)) return
        setMessages(data.messages.map((m: any) => ({
          role: m.role === 'assistant' ? 'assistant' as const : 'user' as const,
          content: String(m.content ?? ''),
          timestamp: m.timestamp || new Date().toISOString(),
        })))
      })
      .catch(() => {})
    return () => { cancelled = true }
  }, [sessionId, setMessages])

  const handleSend = async () => {
    if (!input.trim() || isLoading || !sessionId) return

    const userMsg = { role: 'user' as const, content: input, timestamp: new Date().toISOString() }
    addMessage(userMsg)
    setInput('')
    setIsLoading(true)

    try {
      const { data } = await apiClient.post('/chat/message', {
        session_id: sessionId,
        message: userMsg.content,
        stage: currentStage,
        module: currentModule,
      })

      if (data.job_id) {
        const regStage: number = data.stage || currentStage
        const regModule: string = data.module || currentModule
        const routed: boolean = data.routed || false
        const needsReset: boolean = data.reset_downstream || false
        const moduleLabel: string = data.module_label || MODULE_NAMES[regModule] || regModule

        const store = useWorkflowStore.getState()

        // CORE FIX: Always reset downstream data and stage status when regeneration targets
        // any stage (not just backward jumps). This ensures the frontend store's stageStatus
        // and data fields stay synced with the backend after every regeneration.
        store.resetDownstream(regStage)
        store.setCurrentStage(regStage)

        // Show routing decision with clear action description
        const actionVerb = needsReset && regStage < currentStage
          ? `已回到阶段${regStage}`
          : needsReset
            ? `正在重新生成`
            : routed
              ? `已定位到阶段${regStage}`
              : `正在重新生成`

        addMessage({
          role: 'assistant',
          content: `${actionVerb}「${moduleLabel}」${needsReset && regStage < currentStage ? `，已清除阶段${regStage + 1}-5 的数据` : ''}。请稍候...`,
          timestamp: new Date().toISOString(),
        })

        // IMMEDIATE navigation: jump to target stage page right away so the user
        // sees the correct page and sidebar updates instantly
        if (regStage !== currentStage || routed) {
          navigate(`/stage/${regStage}`, { replace: false })
        }

        // Poll for completion
        let attempts = 0
        while (attempts < 180) {
          await new Promise((r) => setTimeout(r, 2000))
          attempts++
          try {
            const pollRes = await apiClient.get(`/chat/message/${data.job_id}/status`)
            if (pollRes.data.status === 'completed') {
              const resultRes = await apiClient.get(`/chat/message/${data.job_id}/result`)
              const result = resultRes.data

              // Update the workflow store with regenerated content
              const latestStore = useWorkflowStore.getState()
              applyRegenerationResult(regStage, regModule, result, latestStore)

              // Set regenerated module for auto-scroll/highlight on the target page
              latestStore.setRegeneratedModule({
                stage: regStage,
                module: regModule,
                timestamp: Date.now(),
              })

              // Navigate/refresh the target page to show new content
              navigate(`/stage/${regStage}`, { replace: true })

              addMessage({
                role: 'assistant',
                content: `✅ 已完成阶段${regStage}「${moduleLabel}」的重新生成。请查看页面中的最新内容。`,
                timestamp: new Date().toISOString(),
              })
              break
            } else if (pollRes.data.status === 'failed') {
              addMessage({
                role: 'assistant',
                content: `❌ 重新生成失败: ${pollRes.data.message || '请稍后重试'}`,
                timestamp: new Date().toISOString(),
              })
              break
            }
          } catch {
            addMessage({
              role: 'assistant',
              content: '⚠️ 轮询状态失败，请检查后端服务是否正常运行。',
              timestamp: new Date().toISOString(),
            })
            break
          }
        }
        if (attempts >= 180) {
          addMessage({
            role: 'assistant',
            content: '⏰ 重新生成超时，请检查后端日志或重试。',
            timestamp: new Date().toISOString(),
          })
        }
      } else {
        // Generic LLM reply (no regeneration job)
        addMessage({
          role: 'assistant',
          content: data.reply || '已收到反馈，正在处理...',
          timestamp: new Date().toISOString(),
        })
      }
    } catch {
      addMessage({
        role: 'assistant',
        content: '抱歉，处理请求时出错，请稍后重试。',
        timestamp: new Date().toISOString(),
      })
    } finally {
      setIsLoading(false)
    }
  }

  if (!isOpen) {
    return (
      <button
        onClick={() => setIsOpen(true)}
        className="fixed bottom-6 right-6 w-12 h-12 bg-blue-600 text-white rounded-full shadow-lg hover:bg-blue-700 transition-colors flex items-center justify-center z-50"
        title="智能对话"
      >
        <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" />
        </svg>
      </button>
    )
  }

  return (
    <div className="fixed bottom-6 right-6 w-96 max-w-[calc(100vw-3rem)] h-[500px] max-h-[calc(100dvh-3rem)] bg-white rounded-xl shadow-2xl border border-gray-200 flex flex-col z-50">
      <div className="p-3 border-b border-gray-100 flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-gray-700">智能对话</h3>
          <p className="text-[10px] text-gray-400 mt-0.5">
            当前：阶段{currentStage} · {MODULE_NAMES[currentModule] || '未指定模块'}
          </p>
        </div>
        <button onClick={() => setIsOpen(false)} className="text-gray-400 hover:text-gray-600">
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>

      <div className="flex-1 overflow-auto p-3 space-y-3">
        {messages.length === 0 && (
          <div className="text-center text-sm text-gray-400 mt-4 space-y-2">
            <p>对当前模块的输出不满意？</p>
            <p className="text-xs text-gray-300">
              试着说：<br />
              "回到阶段2重新生成综述"<br />
              "研究方案写得太差了"<br />
              "重新跑一下实验"
            </p>
          </div>
        )}
        {messages.map((msg, i) => (
          <div key={i} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div className={`max-w-[80%] rounded-lg px-3 py-2 text-sm whitespace-pre-wrap
              ${msg.role === 'user'
                ? 'bg-blue-600 text-white'
                : 'bg-gray-100 text-gray-800'
              }`}
            >
              {msg.content}
            </div>
          </div>
        ))}
        {isLoading && (
          <div className="flex justify-start">
            <div className="bg-gray-100 rounded-lg px-3 py-2 text-sm text-gray-400">
              思考中...
            </div>
          </div>
        )}
      </div>

      <div className="p-3 border-t border-gray-100 flex gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleSend()}
          placeholder="描述您的问题或需求..."
          className="flex-1 text-sm border border-gray-200 rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-blue-200"
        />
        <button
          onClick={handleSend}
          disabled={isLoading || !input.trim()}
          className="px-4 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 disabled:opacity-50 transition-colors"
        >
          发送
        </button>
      </div>
    </div>
  )
}
