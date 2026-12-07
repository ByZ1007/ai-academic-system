import { useState } from 'react'
import apiClient from '../../api/client'

interface SessionStats {
  session_id: string
  project_name: string
  created_at: string
  current_stage: number
  path: string
  size: number
  size_fmt: string
  uploaded_papers: number
  downloaded_papers: number
}

interface StatsResponse {
  base_path: string
  total_size: number
  total_size_fmt: string
  session_count: number
  sessions: SessionStats[]
}

export default function StoragePanel() {
  const [open, setOpen] = useState(false)
  const [stats, setStats] = useState<StatsResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [deleting, setDeleting] = useState<string[]>([])

  const fetchStats = async () => {
    setLoading(true)
    setError('')
    try {
      const { data } = await apiClient.get('/sessions/stats')
      setStats(data)
    } catch (e: any) {
      setError(e.message || '获取失败')
    }
    setLoading(false)
  }

  const handleOpen = () => {
    setOpen(true)
    fetchStats()
  }

  const handleDelete = async (sid: string) => {
    if (!window.confirm('确认删除该项目的全部论文、对话和研究成果？此操作无法撤销。')) return
    setDeleting((prev) => [...prev, sid])
    try {
      await apiClient.post('/sessions/cleanup', { session_ids: [sid] })
      if (sessionStorage.getItem('research-project') === sid) {
        sessionStorage.removeItem('research-project')
        window.location.replace('/')
        return
      }
      setStats((prev) =>
        prev
          ? {
              ...prev,
              sessions: prev.sessions.filter((s) => s.session_id !== sid),
              session_count: prev.session_count - 1,
              total_size: prev.total_size - (prev.sessions.find((s) => s.session_id === sid)?.size || 0),
            }
          : null,
      )
    } catch (e: any) {
      setError(e.message || '删除失败')
    }
    setDeleting((prev) => prev.filter((id) => id !== sid))
  }

  return (
    <>
      <button
        onClick={handleOpen}
        className="w-full text-left px-3 py-2 rounded-lg text-sm text-gray-500 hover:bg-gray-50 transition-colors"
        title="数据管理"
      >
        <div className="flex items-center gap-2">
          <span className="w-5 h-5 flex items-center justify-center text-xs">📁</span>
          <span>数据管理</span>
        </div>
      </button>

      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
          <div className="bg-white rounded-2xl shadow-xl w-full max-w-lg max-h-[80vh] flex flex-col m-4">
            <div className="flex items-center justify-between p-5 border-b border-gray-100">
              <h3 className="text-base font-semibold text-gray-800">数据管理</h3>
              <button
                onClick={() => setOpen(false)}
                className="text-gray-400 hover:text-gray-600 text-lg"
              >
                ×
              </button>
            </div>

            <div className="flex-1 overflow-auto p-5 space-y-4">
              {loading && <p className="text-sm text-gray-500">加载中...</p>}

              {error && (
                <p className="text-sm text-red-600 bg-red-50 rounded-lg p-3">
                  {error}
                  <button onClick={() => setError('')} className="ml-2 text-red-400">×</button>
                </p>
              )}

              {stats && (
                <>
                  {/* Summary */}
                  <div className="bg-gray-50 rounded-xl p-4 space-y-2 text-sm">
                    <div className="flex justify-between">
                      <span className="text-gray-500">数据根目录</span>
                      <span className="text-gray-700 font-mono text-xs max-w-[320px] truncate" title={stats.base_path}>
                        {stats.base_path}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-500">会话总数</span>
                      <span className="text-gray-700">{stats.session_count}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-500">总磁盘占用</span>
                      <span className="text-gray-700 font-medium">{stats.total_size_fmt}</span>
                    </div>
                  </div>

                  {/* Session list */}
                  {stats.sessions.length === 0 ? (
                    <p className="text-sm text-gray-400 text-center py-8">暂无会话数据</p>
                  ) : (
                    <div className="space-y-2">
                      <p className="text-xs text-gray-400 font-medium">会话列表</p>
                      {stats.sessions.map((sess) => (
                        <div
                          key={sess.session_id}
                          className="border border-gray-200 rounded-xl p-3 space-y-2"
                        >
                          <div className="flex items-start justify-between">
                            <div className="space-y-0.5 min-w-0">
                              {sess.project_name && (
                                <p className="text-xs font-semibold text-gray-700 truncate">{sess.project_name}</p>
                              )}
                              <p className="text-[10px] font-mono text-gray-400 truncate" title={sess.session_id}>
                                {sess.session_id}
                              </p>
                              <p className="text-[10px] text-gray-400">
                                {sess.created_at} · 阶段 {sess.current_stage}
                              </p>
                            </div>
                            <span className="text-xs text-gray-500 shrink-0 ml-3">
                              {sess.size_fmt}
                            </span>
                          </div>
                          <div className="flex items-center gap-3 text-[10px] text-gray-400">
                            <span>📄 上传 {sess.uploaded_papers}</span>
                            <span>⬇ 下载 {sess.downloaded_papers}</span>
                          </div>
                          <div className="flex items-center justify-between">
                            <span
                              className="text-[10px] text-gray-400 font-mono truncate max-w-[260px]"
                              title={sess.path}
                            >
                              {sess.path}
                            </span>
                            <button
                              onClick={() => handleDelete(sess.session_id)}
                              disabled={deleting.includes(sess.session_id)}
                              className="text-[10px] px-2 py-1 bg-red-50 text-red-500 rounded-md hover:bg-red-100 disabled:opacity-50 shrink-0"
                            >
                              {deleting.includes(sess.session_id) ? '删除中...' : '删除'}
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>

            <div className="p-4 border-t border-gray-100 flex justify-between">
              <button
                onClick={fetchStats}
                disabled={loading}
                className="text-xs px-3 py-1.5 text-gray-500 hover:text-gray-700 disabled:opacity-50"
              >
                刷新
              </button>
              <button
                onClick={() => setOpen(false)}
                className="text-xs px-4 py-1.5 bg-gray-100 text-gray-600 rounded-lg hover:bg-gray-200"
              >
                关闭
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
