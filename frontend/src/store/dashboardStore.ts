import { create } from 'zustand'
import { advanceTimeline } from './timeline'
import type { Timeline } from './timeline'

export interface DashboardEvent {
  type: 'progress' | 'text' | 'tool_call' | 'decision' | 'error' | 'stage_change' | 'paper_list' | 'paper_pdf' | 'paper_curation'
  timestamp: string
  stage: number
  module: string
  message: string
  details: Record<string, any>
}

interface DashboardState {
  events: DashboardEvent[]
  timeline: Timeline
  sessionId: string | null
  setSession: (id: string) => void
  isVisible: boolean
  addEvent: (event: DashboardEvent) => void
  clearEvents: () => void
  toggleVisibility: () => void
}

export const useDashboardStore = create<DashboardState>((set) => ({
  events: [],
  timeline: {},
  sessionId: null,
  setSession: (id) => set((s) => s.sessionId === id ? {} : { sessionId: id, events: [], timeline: {} }),
  isVisible: window.matchMedia('(min-width: 1200px)').matches,

  addEvent: (event) =>
    set((s) => ({
      events: [...s.events.slice(-199), event],
      timeline: advanceTimeline(s.timeline, event),
    })),

  clearEvents: () => set({ events: [], timeline: {} }),
  toggleVisibility: () => set((s) => ({ isVisible: !s.isVisible })),
}))
