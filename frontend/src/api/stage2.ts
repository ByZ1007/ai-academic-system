import apiClient from './client'

export async function triggerKG(sessionId: string) {
  const { data } = await apiClient.post(`/stage2/${sessionId}/knowledge-graph`, undefined, { timeout: 15000 })
  return data
}

export async function getKGStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage2/${sessionId}/knowledge-graph/${jobId}/status`, { timeout: 10000 })
  return data
}

export async function getKGResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage2/${sessionId}/knowledge-graph/${jobId}/result`, { timeout: 15000 })
  return data
}

export async function triggerReview(sessionId: string) {
  const { data } = await apiClient.post(`/stage2/${sessionId}/literature-review`, undefined, { timeout: 15000 })
  return data
}

export async function getReviewStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage2/${sessionId}/literature-review/${jobId}/status`, { timeout: 10000 })
  return data
}

export async function getReviewResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage2/${sessionId}/literature-review/${jobId}/result`, { timeout: 15000 })
  return data
}

export function getReviewDownloadUrl(sessionId: string) {
  return `/api/stage2/${sessionId}/literature-review/download`
}
