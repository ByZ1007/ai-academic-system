import apiClient from './client'

export async function triggerOutline(sessionId: string) {
  const { data } = await apiClient.post(`/stage5/${sessionId}/outline`)
  return data
}

export async function getOutlineStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage5/${sessionId}/outline/${jobId}/status`)
  return data
}

export async function getOutlineResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage5/${sessionId}/outline/${jobId}/result`)
  return data
}

export async function triggerWritePaper(sessionId: string) {
  const { data } = await apiClient.post(`/stage5/${sessionId}/write-paper`)
  return data
}

export async function getWriteStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage5/${sessionId}/write-paper/${jobId}/status`)
  return data
}

export async function getWriteResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage5/${sessionId}/write-paper/${jobId}/result`)
  return data
}

export function getPaperDownloadUrl(sessionId: string) {
  return `/api/stage5/${sessionId}/write-paper/download`
}

export async function triggerPeerReview(sessionId: string) {
  const { data } = await apiClient.post(`/stage5/${sessionId}/peer-review`)
  return data
}

export async function getReviewStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage5/${sessionId}/peer-review/${jobId}/status`)
  return data
}

export async function getReviewResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage5/${sessionId}/peer-review/${jobId}/result`)
  return data
}

export async function triggerRewriteSection(sessionId: string, sectionHeading: string) {
  const { data } = await apiClient.post(`/stage5/${sessionId}/rewrite-section`, { section_heading: sectionHeading })
  return data
}

export async function getRewriteSectionStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage5/${sessionId}/rewrite-section/${jobId}/status`)
  return data
}

export async function getRewriteSectionResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage5/${sessionId}/rewrite-section/${jobId}/result`)
  return data
}

export async function backtrack(sessionId: string, stage: number) {
  const { data } = await apiClient.post(`/stage5/${sessionId}/backtrack`, { stage })
  return data
}
