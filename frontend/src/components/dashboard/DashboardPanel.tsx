import { useEffect, useRef, useState } from 'react'
import { useDashboardStore } from '../../store/dashboardStore'
import type { DashboardEvent } from '../../store/dashboardStore'
import { stageState } from '../../store/timeline'

const TYPE_CONFIG: Record<string, { label: string; color: string; bg: string; icon: string }> = {
  progress: { label: '进度', color: 'text-blue-600', bg: 'bg-blue-50', icon: '●' },
  text: { label: '输出', color: 'text-gray-600', bg: 'bg-gray-100', icon: '¶' },
  tool_call: { label: '工具', color: 'text-purple-600', bg: 'bg-purple-50', icon: '⚙' },
  decision: { label: '决策', color: 'text-amber-600', bg: 'bg-amber-50', icon: '◈' },
  error: { label: '错误', color: 'text-red-600', bg: 'bg-red-50', icon: '✕' },
  stage_change: { label: '阶段', color: 'text-green-600', bg: 'bg-green-50', icon: '→' },
}

function EventRow({ event }: { event: DashboardEvent }) {
  const t = TYPE_CONFIG[event.type] || TYPE_CONFIG.text
  const details = event.details
  const hasDetails = details && Object.keys(details).length > 0

  return (
    <div className={`py-2.5 px-3 border-b border-gray-50 text-xs transition-colors hover:bg-gray-50`}>
      <div className="flex items-center gap-1.5 mb-1">
        <span className="text-[10px]" title={t.label}>{t.icon}</span>
        <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${t.color} ${t.bg}`}>
          {t.label}
        </span>
        <span className="text-gray-400 ml-auto">
          {new Date(event.timestamp).toLocaleTimeString()}
        </span>
      </div>
      <p className="text-gray-700 leading-relaxed">{event.message}</p>
      {hasDetails && (
        <div className="mt-1.5 flex flex-wrap gap-x-2 gap-y-0.5">
          {Object.entries(details).map(([k, v]) => {
            const displayVal = typeof v === 'object' ? JSON.stringify(v) : String(v)
            if (displayVal.length > 40 && k !== 'error') return null
            return (
              <span key={k} className="inline-flex items-center gap-0.5 text-[10px] text-gray-500 bg-gray-50 px-1.5 py-0.5 rounded">
                <span className="text-gray-400">{k}</span>
                <span className="text-gray-600 font-medium">{displayVal}</span>
              </span>
            )
          })}
        </div>
      )}
    </div>
  )
}

function TaskTimeline() {
  const timeline = useDashboardStore((s) => s.timeline)
  const stages = [1, 2, 3, 4, 5]
  const labels = { error: '调用失败，可重试', running: '进行中', completed: '已完成', pending: '未开始' }

  return (
    <div className="px-3 py-2 border-b border-gray-100">
      <h4 className="text-[10px] font-semibold text-gray-500 uppercase tracking-wider mb-2">任务时间线</h4>
      <div className="flex gap-1">
        {stages.map((stage) => {
          const status = stageState(timeline[stage])
          return (
            <div
              key={stage}
              className={`flex-1 h-1.5 rounded-full transition-colors ${
                status === 'error' ? 'bg-red-400' : status === 'running' ? 'bg-blue-500' : status === 'completed' ? 'bg-green-500' : 'bg-gray-200'
              }`}
              title={`阶段 ${stage}: ${labels[status]}`}
            />
          )
        })}
      </div>
      <div className="flex gap-1 mt-1">
        {stages.map((stage) => (
          <span key={stage} className="flex-1 text-center text-[9px] text-gray-400">
            S{stage}
          </span>
        ))}
      </div>
    </div>
  )
}

function ReasoningLog() {
  const events = useDashboardStore((s) => s.events)
  const decisions = events.filter((e) => e.type === 'decision')

  if (decisions.length === 0) return null

  return (
    <div className="px-3 py-2 border-b border-gray-100">
      <h4 className="text-[10px] font-semibold text-gray-500 uppercase tracking-wider mb-2">
        推理决策 ({decisions.length})
      </h4>
      <div className="space-y-1 max-h-32 overflow-auto">
        {decisions.slice(-8).map((e, i) => (
          <div key={i} className="text-[10px] text-gray-600 leading-relaxed">
            <span className="text-amber-500 mr-1">◈</span>
            {e.message}
          </div>
        ))}
      </div>
    </div>
  )
}

function StatsBar() {
  const events = useDashboardStore((s) => s.events)
  const counts: Record<string, number> = {}
  events.forEach((e) => {
    counts[e.type] = (counts[e.type] || 0) + 1
  })

  return (
    <div className="px-3 py-2 border-b border-gray-100">
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(TYPE_CONFIG).map(([type, t]) => {
          const count = counts[type] || 0
          if (count === 0) return null
          return (
            <span key={type} className={`text-[9px] px-1.5 py-0.5 rounded-full ${t.color} ${t.bg}`}>
              {t.label}: {count}
            </span>
          )
        })}
      </div>
    </div>
  )
}

export default function DashboardPanel() {
  const events = useDashboardStore((s) => s.events)
  const isVisible = useDashboardStore((s) => s.isVisible)
  const clearEvents = useDashboardStore((s) => s.clearEvents)
  const toggleVisibility = useDashboardStore((s) => s.toggleVisibility)
  const scrollRef = useRef<HTMLDivElement>(null)
  const [collapsed, setCollapsed] = useState(false)

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [events.length])

  if (!isVisible) {
    return (
      <button
        onClick={toggleVisibility}
        className="fixed right-4 bottom-4 z-50 px-3 py-2 bg-blue-600 text-white text-xs rounded-full shadow-lg hover:bg-blue-700"
      >
        显示仪表盘
      </button>
    )
  }

  if (collapsed) {
    return (
      <aside className="w-10 bg-white border-l border-gray-200 flex flex-col items-center py-3 shrink-0">
        <button onClick={() => setCollapsed(false)} className="text-gray-400 hover:text-gray-600 text-xs"
          title="展开仪表盘">◀</button>
        <div className="mt-3 flex flex-col gap-1 items-center">
          {Object.entries(TYPE_CONFIG).map(([type, t]) => {
            const count = events.filter((e) => e.type === type).length
            if (count === 0) return null
            return (
              <span key={type} className={`text-[9px] ${t.color}`} title={`${t.label}: ${count}`}>
                {count}
              </span>
            )
          })}
        </div>
      </aside>
    )
  }

  return (
    <aside className="w-80 max-w-full max-[1200px]:fixed max-[1200px]:inset-y-0 max-[1200px]:right-0 max-[1200px]:z-[60] max-[1200px]:shadow-xl bg-white border-l border-gray-200 flex flex-col shrink-0 overflow-hidden transition-all">
      <div className="p-3 border-b border-gray-100 flex items-center justify-between shrink-0">
        <h3 className="text-sm font-semibold text-gray-700">实时仪表盘</h3>
        <div className="flex items-center gap-2">
          <button onClick={clearEvents} className="text-[10px] text-gray-400 hover:text-gray-600">
            清空
          </button>
          <button onClick={() => setCollapsed(true)} className="text-gray-400 hover:text-gray-600 text-xs"
            title="折叠">▶</button>
          <button onClick={toggleVisibility} className="text-gray-400 hover:text-gray-600 text-xs"
            title="隐藏">✕</button>
        </div>
      </div>

      <TaskTimeline />
      <StatsBar />
      <ReasoningLog />

      <div ref={scrollRef} className="flex-1 overflow-auto">
        {events.length === 0 ? (
          <div className="p-6 text-center">
            <div className="text-3xl mb-2">📡</div>
            <p className="text-xs text-gray-400">等待任务开始...</p>
            <p className="text-[10px] text-gray-300 mt-1">后端事件将实时显示在此处</p>
          </div>
        ) : (
          events.map((event, i) => <EventRow key={i} event={event} />)
        )}
      </div>

      <div className="p-2 border-t border-gray-100 text-center text-[10px] text-gray-400 shrink-0">
        共 {events.length} 条事件 · 自动滚动
      </div>
    </aside>
  )
}
