import apiClient from './client'

export async function triggerExperimentPlan(sessionId: string) {
  const { data } = await apiClient.post(`/stage4/${sessionId}/experiment-plan`)
  return data
}

export async function getPlanStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage4/${sessionId}/experiment-plan/${jobId}/status`)
  return data
}

export async function getPlanResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage4/${sessionId}/experiment-plan/${jobId}/result`)
  return data
}

export async function getPlanApproval(sessionId: string) {
  const { data } = await apiClient.get(`/stage4/${sessionId}/experiment-plan/approval`)
  return data
}

export async function approveExperimentPlan(sessionId: string) {
  const { data } = await apiClient.post(`/stage4/${sessionId}/experiment-plan/approval`)
  return data
}

export async function cancelExperimentPlan(sessionId: string, jobId: string) {
  const { data } = await apiClient.post(`/stage4/${sessionId}/experiment-plan/${jobId}/cancel`)
  return data
}

export async function runExperiment(sessionId: string, mode: 'auto' | 'manual' = 'auto', autoFix = true) {
  const { data } = await apiClient.post(`/stage4/${sessionId}/run-experiment`, { mode, auto_fix: autoFix })
  return data
}

export async function getRunStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage4/${sessionId}/run-experiment/${jobId}/status`)
  return data
}

export async function cancelExperimentRun(sessionId: string, jobId: string) {
  const { data } = await apiClient.post(`/stage4/${sessionId}/run-experiment/${jobId}/cancel`)
  return data
}

export async function getRunResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage4/${sessionId}/run-experiment/${jobId}/result`)
  return data
}

// 实验设计文档
export async function triggerExperimentDesign(sessionId: string) {
  const { data } = await apiClient.post(`/stage4/${sessionId}/experiment-design`)
  return data
}

export async function getDesignStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage4/${sessionId}/experiment-design/${jobId}/status`)
  return data
}

export async function getDesignResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage4/${sessionId}/experiment-design/${jobId}/result`)
  return data
}

export async function cancelExperimentDesign(sessionId: string, jobId: string) {
  const { data } = await apiClient.post(`/stage4/${sessionId}/experiment-design/${jobId}/cancel`)
  return data
}

export function getDesignDownloadUrl(sessionId: string) {
  return `/api/stage4/${sessionId}/experiment-design/download`
}
