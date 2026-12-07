import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import api from '../api/client'
import { openProject, type Project } from '../store/project'

const stages = ['论文检索', '文献综述', '研究方案', '实验设计与执行', '论文撰写']

export default function WelcomePage() {
  const navigate = useNavigate()
  const [projects, setProjects] = useState<Project[]>([])
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState('')
  const [modelReady, setModelReady] = useState(true)

  useEffect(() => {
    const controller = new AbortController()
    const options = { signal: controller.signal, timeout: 10000 }
    Promise.all([api.get('/projects', options), api.get('/health', options)])
      .then(([history, health]) => {
        setProjects(history.data)
        setModelReady(health.data.model_configured)
      })
      .catch(() => {
        if (!controller.signal.aborted) setError('无法连接本地服务。请运行 start.bat 后刷新。')
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [])

  async function enter(id?: string) {
    if (loading) return
    setLoading(true)
    setError('')
    try {
      const project = id || (await api.post('/session/create', { name: name.trim() })).data.session_id
      const stage = await openProject(project)
      navigate('/stage/' + stage, { replace: true })
    } catch {
      setError('项目打开失败，请检查服务状态并刷新项目列表。')
      setLoading(false)
    }
  }

  return (
    <div className="min-h-full bg-slate-50 px-5 py-12 sm:py-20">
      <div className="mx-auto max-w-3xl">
        <h1 className="text-3xl font-bold text-slate-900">AI 科研辅助系统</h1>
        <p className="mt-4 text-sm leading-7 text-slate-600">{stages.join('　→　')}</p>
        <form onSubmit={e => { e.preventDefault(); void enter() }}
          className="my-8 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <label className="font-medium" htmlFor="project-name">新建研究项目</label>
          <div className="mt-3 flex flex-wrap gap-3">
            <input id="project-name" value={name} onChange={e => setName(e.target.value)}
              placeholder="输入研究主题或项目名称（可选）" maxLength={50}
              className="min-w-0 flex-1 basis-64 rounded-lg border border-slate-300 px-4 py-3 text-sm" />
            <button disabled={loading} className="rounded-lg bg-blue-700 px-6 py-3 text-sm font-medium text-white disabled:opacity-50">
              新建项目
            </button>
          </div>
          {!modelReady && <p className="mt-3 text-sm text-amber-800">模型密钥尚未配置。可先上传和整理 PDF，使用 AI 功能前请填写 .env 并重启。</p>}
          {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
        </form>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">最近项目</h2>
          {projects.length > 0 && <input aria-label="搜索项目" placeholder="搜索项目" value={filter}
            onChange={e => setFilter(e.target.value)} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm" />}
        </div>
        <div className="mt-4 divide-y divide-slate-100 overflow-hidden rounded-xl border border-slate-200 bg-white">
          {loading && <p className="p-5 text-sm text-slate-500">正在读取项目…</p>}
          {!loading && !projects.length && <p className="p-5 text-sm text-slate-500">创建项目后，可从这里继续上次的研究。</p>}
          {projects.filter(p => p.name.toLowerCase().includes(filter.trim().toLowerCase())).map(p =>
            <div className="flex items-center gap-4 px-5 py-4 hover:bg-blue-50" key={p.id}>
              <button disabled={loading} onClick={() => enter(p.id)} className="min-w-0 flex-1 text-left">
                <span className="block truncate font-medium">{p.name}</span>
                <span className="mt-1 block text-xs text-slate-500">
                  {p.updated_at.slice(0, 16).replace('T', ' ')} · 上传 {p.paper_count} 篇 · {p.stage_status[5] === 'completed' ? '已完成' : stages[p.current_stage - 1]}
                </span>
              </button>
              <button className="text-sm text-blue-700" disabled={loading} onClick={() => enter(p.id)}>继续研究 →</button>
            </div>)}
        </div>
      </div>
    </div>
  )
}
