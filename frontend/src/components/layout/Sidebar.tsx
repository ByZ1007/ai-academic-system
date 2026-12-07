import { useState } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { useWorkflowStore } from '../../store/workflowStore'
import StoragePanel from '../common/StoragePanel'

const STAGES = [
  { num: 1, label: '论文搜索与下载', short: '搜索', path: '/stage/1' },
  { num: 2, label: '论文分析与综述', short: '分析', path: '/stage/2' },
  { num: 3, label: '研究方案撰写', short: '方案', path: '/stage/3' },
  { num: 4, label: '实验', short: '实验', path: '/stage/4' },
  { num: 5, label: '论文撰写', short: '撰写', path: '/stage/5' },
]

export default function Sidebar() {
  const navigate = useNavigate()
  const location = useLocation()
  const stageStatus = useWorkflowStore((s) => s.stageStatus)
  const sessionId = useWorkflowStore((s) => s.sessionId)
  const projectName = useWorkflowStore((s) => s.projectName)
  const [collapsed, setCollapsed] = useState(false)

  const canAccess = (stageNum: number) => {
    if (stageNum === 1) return true
    return stageStatus[stageNum - 1] === 'completed'
  }

  return (
    <>
      {/* 移动端遮罩 */}
      <input type="checkbox" id="sidebar-toggle" className="hidden peer" />
      {!collapsed && (
        <label htmlFor="sidebar-toggle" className="hidden peer-checked:block fixed inset-0 bg-black/30 z-30 md:!hidden" />
      )}

      <aside className={`
        bg-white border-r border-gray-200 flex flex-col shrink-0 transition-all duration-200
        ${collapsed ? 'w-14' : 'w-56'}
        max-md:fixed max-md:left-0 max-md:top-0 max-md:bottom-0 max-md:z-40 max-md:shadow-xl
        max-md:hidden max-md:peer-checked:flex
      `}>
        <div className={`p-4 border-b border-gray-100 ${collapsed ? 'flex-col items-center gap-1' : ''}`}>
          <div className="flex items-center gap-2">
            {!collapsed && <h1 className="text-sm font-semibold text-gray-800 truncate">AI 科研助手</h1>}
            <button
              onClick={() => setCollapsed(!collapsed)}
              className="text-gray-400 hover:text-gray-600 text-xs shrink-0"
              title={collapsed ? '展开侧边栏' : '折叠侧边栏'}
            >
              {collapsed ? '▶' : '◀'}
            </button>
          </div>
          {!collapsed && projectName && (
            <div className="mt-1.5 px-2 py-1 bg-blue-50 rounded-md">
              <p className="text-[11px] text-blue-700 font-medium truncate" title={projectName}>
                {projectName}
              </p>
              <p className="text-[9px] text-blue-400 font-mono truncate" title={sessionId || ''}>
                {sessionId}
              </p>
            </div>
          )}
        </div>

        <nav className="flex-1 py-3 space-y-0.5 px-2">
          {STAGES.map((stage) => {
            const isActive = location.pathname === stage.path
            const accessible = canAccess(stage.num)
            const completed = stageStatus[stage.num] === 'completed'
            const inProgress = stageStatus[stage.num] === 'in_progress'

            return (
              <button
                key={stage.num}
                onClick={() => {
                  const toggle = document.getElementById('sidebar-toggle') as HTMLInputElement
                  toggle.checked = false
                  navigate(stage.path)
                }}
                disabled={!accessible}
                title={collapsed ? stage.label : undefined}
                className={`w-full text-left px-3 py-2 rounded-lg text-sm transition-colors
                  ${collapsed ? 'flex justify-center px-2' : ''}
                  ${isActive ? 'bg-blue-50 text-blue-700 font-medium' : ''}
                  ${!isActive && accessible ? 'text-gray-700 hover:bg-gray-50' : ''}
                  ${!accessible ? 'text-gray-300 cursor-not-allowed' : 'cursor-pointer'}
                `}
              >
                <div className="flex items-center gap-2">
                  <span className={`w-5 h-5 rounded-full flex items-center justify-center text-xs shrink-0
                    ${completed ? 'bg-green-100 text-green-600' : ''}
                    ${inProgress ? 'bg-blue-100 text-blue-600' : ''}
                    ${!completed && !inProgress ? 'bg-gray-100 text-gray-400' : ''}
                  `}>
                    {completed ? '✓' : stage.num}
                  </span>
                  {!collapsed && <span className="truncate">{stage.label}</span>}
                </div>
              </button>
            )
          })}
        </nav>

        <div className="border-t border-gray-100 px-2 py-2">
          <a href={`/api/projects/${sessionId}/export`} title="下载研究成果"
            className="block rounded-lg px-3 py-2 text-sm text-blue-700 hover:bg-blue-50">{collapsed ? '↓' : '下载研究成果 ZIP'}</a>
          <a href="/" title="返回项目列表" className="block rounded-lg px-3 py-2 text-sm text-gray-700 hover:bg-gray-50">{collapsed ? '←' : '← 返回项目列表'}</a>
          {!collapsed && <StoragePanel />}
        </div>
      </aside>
    </>
  )
}
