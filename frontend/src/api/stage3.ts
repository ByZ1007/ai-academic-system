import apiClient from './client'

export async function triggerGaps(sessionId: string) {
  const { data } = await apiClient.post(`/stage3/${sessionId}/research-gaps`)
  return data
}

export async function getGapsStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage3/${sessionId}/research-gaps/${jobId}/status`)
  return data
}

export async function getGapsResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage3/${sessionId}/research-gaps/${jobId}/result`)
  return data
}

export async function triggerIdeas(sessionId: string, gap: any) {
  const { data } = await apiClient.post(`/stage3/${sessionId}/experiment-ideas`, { gap })
  return data
}

export async function getIdeasStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage3/${sessionId}/experiment-ideas/${jobId}/status`)
  return data
}

export async function getIdeasResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage3/${sessionId}/experiment-ideas/${jobId}/result`)
  return data
}

export async function triggerProposal(sessionId: string, idea: any, revisionFeedback = '') {
  const { data } = await apiClient.post(`/stage3/${sessionId}/research-proposal`, { idea, revision_feedback: revisionFeedback })
  return data
}

export async function getProposalApproval(sessionId: string) {
  const { data } = await apiClient.get(`/stage3/${sessionId}/research-proposal/approval`)
  return data
}

export async function approveProposal(sessionId: string) {
  const { data } = await apiClient.post(`/stage3/${sessionId}/research-proposal/approval`)
  return data
}

export async function getProposalStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage3/${sessionId}/research-proposal/${jobId}/status`)
  return data
}

export async function getProposalResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage3/${sessionId}/research-proposal/${jobId}/result`)
  return data
}

export function getProposalDownloadUrl(sessionId: string) {
  return `/api/stage3/${sessionId}/research-proposal/download`
}
