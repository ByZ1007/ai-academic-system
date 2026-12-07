import { useEffect } from 'react'
import { Outlet, useNavigate, useLocation } from 'react-router-dom'
import { openProject, projectKey } from '../../store/project'
import Sidebar from './Sidebar'
import Header from './Header'
import DashboardPanel from '../dashboard/DashboardPanel'
import ChatDialog from '../chat/ChatDialog'
import ErrorBoundary from '../common/ErrorBoundary'
import { useWorkflowStore } from '../../store/workflowStore'
import { useDashboardStore } from '../../store/dashboardStore'
import { useChatStore } from '../../store/chatStore'
import { useWebSocket } from '../../hooks/useWebSocket'

// Route → stage mapping for auto context sync
const ROUTE_STAGE: Record<string, number> = {
  '/stage/1': 1,
  '/stage/2': 2,
  '/stage/3': 3,
  '/stage/4': 4,
  '/stage/5': 5,
}

export default function AppLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const sessionId = useWorkflowStore((s) => s.sessionId)
  const isDashboardVisible = useDashboardStore((s) => s.isVisible)
  const setChatContext = useChatStore((s) => s.setContext)

  // WebSocket 全生命周期连接
  useWebSocket(sessionId)

  // Auto-sync chat context with current route so the chat always knows
  // which stage the user is viewing (without needing to click "不满意？点此反馈")
  useEffect(() => {
    const stage = ROUTE_STAGE[location.pathname]
    if (stage) {
      const chatState = useChatStore.getState()
      // Only update if the stage actually changed (preserves module context
      // if user clicked "不满意" which sets a specific module)
      if (chatState.currentStage !== stage) {
        setChatContext(stage, '')
      }
    }
  }, [location.pathname, setChatContext])

  useEffect(() => {
    const stage = ROUTE_STAGE[location.pathname]
    if (!stage) return
    if (sessionId) {
      useWorkflowStore.getState().setCurrentStage(stage)
      return
    }
    const id = sessionStorage.getItem(projectKey)
    if (!id) {
      navigate('/', { replace: true })
      return
    }
    const controller = new AbortController()
    openProject(id, stage, controller.signal).then(current => {
      if (current && current !== stage) navigate('/stage/' + current, { replace: true })
    }).catch(() => {
      if (!controller.signal.aborted) navigate('/', { replace: true })
    })
    return () => controller.abort()
  }, [sessionId, location.pathname, navigate])

  if (location.pathname === '/') return <Outlet />
  if (!sessionId) return <p className="p-8">正在恢复项目…</p>

  return (
    <div className="flex h-screen bg-gray-50">
      {sessionId && <Sidebar />}
      <div className="flex flex-col flex-1 overflow-hidden">
        {sessionId && <Header />}
        <main className="flex-1 overflow-auto">
          <ErrorBoundary>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>
      {sessionId && isDashboardVisible && <DashboardPanel />}
      <ChatDialog />
    </div>
  )
}
