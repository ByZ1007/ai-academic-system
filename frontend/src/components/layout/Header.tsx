import { useWorkflowStore } from '../../store/workflowStore'
import { useDashboardStore } from '../../store/dashboardStore'

const STAGE_TITLES: Record<number, string> = {
  1: '阶段一：论文搜索与下载',
  2: '阶段二：论文分析与综述',
  3: '阶段三：研究方案撰写',
  4: '阶段四：实验',
  5: '阶段五：论文撰写',
}

export default function Header() {
  const currentStage = useWorkflowStore((s) => s.currentStage)
  const toggleDashboard = useDashboardStore((s) => s.toggleVisibility)
  const isVisible = useDashboardStore((s) => s.isVisible)

  return (
    <header className="h-12 bg-white border-b border-gray-200 flex items-center justify-between px-6 shrink-0">
      <label htmlFor="sidebar-toggle" className="md:hidden cursor-pointer px-2" aria-label="展开阶段导航">☰</label>
      <h2 className="text-sm font-medium text-gray-700">
        {STAGE_TITLES[currentStage] || 'AI 科研辅助系统'}
      </h2>
      <button
        onClick={toggleDashboard}
        className={`text-xs px-3 py-1 rounded-full border transition-colors
          ${isVisible
            ? 'border-blue-200 bg-blue-50 text-blue-600'
            : 'border-gray-200 text-gray-500 hover:bg-gray-50'
          }`}
      >
        {isVisible ? '隐藏仪表盘' : '显示仪表盘'}
      </button>
    </header>
  )
}
