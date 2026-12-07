export interface TimelineEvent {
  type: string
  stage: number
  module: string
  message: string
  details?: Record<string, unknown>
}

export type ModuleStatus = 'running' | 'error' | 'completed'
export type Timeline = Record<number, Record<string, ModuleStatus>>

const aliases: Record<string, string> = {
  kg: 'knowledge_graph', review: 'literature_review', verify: 'metadata_correction',
}

export function advanceTimeline(previous: Timeline, event: TimelineEvent): Timeline {
  const modules = { ...previous[event.stage] }
  const module = aliases[event.module] || event.module
  const status = event.details?.status
  // Stage completion supersedes old failures; starting another module does not.
  const complete = event.type === 'stage_change' &&
    (event.details?.stage_completed === true || /阶段[一二三四五1-5].*完成/.test(event.message))
  if (complete) {
    Object.keys(modules).forEach((key) => { modules[key] = 'completed' })
    modules[module] = 'completed'
  } else if (event.type === 'error' || status === 'failed') {
    modules[module] = 'error'
  } else if (status === 'completed' || (event.type === 'text' && status !== 'running')) {
    modules[module] = 'completed'
  } else if (event.type === 'progress' || status === 'running') {
    modules[module] = 'running'
  }
  return { ...previous, [event.stage]: modules }
}

export function stageState(modules?: Record<string, ModuleStatus>) {
  const statuses = Object.values(modules || {})
  if (statuses.includes('error')) return 'error'
  if (statuses.includes('running')) return 'running'
  return statuses.length ? 'completed' : 'pending'
}
