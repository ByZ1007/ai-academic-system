import apiClient from './client'

export async function uploadPapers(sessionId: string, files: File[]) {
  const formData = new FormData()
  files.forEach((f) => formData.append('files', f))
  const { data } = await apiClient.post(`/stage1/${sessionId}/upload`, formData)
  return data
}

export async function triggerClustering(sessionId: string) {
  const { data } = await apiClient.post(`/stage1/${sessionId}/cluster`)
  return data
}

export async function getClusterStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage1/${sessionId}/cluster/${jobId}/status`)
  return data
}

export async function getClusterResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage1/${sessionId}/cluster/${jobId}/result`)
  return data
}

export async function triggerSearch(sessionId: string, topic: any, maxResults = 20) {
  const { data } = await apiClient.post(`/stage1/${sessionId}/search`, { topic, max_results: maxResults })
  return data
}

export async function getSearchStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage1/${sessionId}/search/${jobId}/status`)
  return data
}

export async function getSearchResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage1/${sessionId}/search/${jobId}/result`)
  return data
}

export async function selectFinalPapers(sessionId: string, paperIds: string[]) {
  const { data } = await apiClient.post(`/stage1/${sessionId}/select-papers`, { paper_ids: paperIds })
  return data
}

export async function triggerVerify(sessionId: string, paperIds?: string[]) {
  const { data } = await apiClient.post(`/stage1/${sessionId}/verify-metadata`,
    paperIds && paperIds.length > 0 ? { paper_ids: paperIds } : {}, { timeout: 10000 })
  return data
}

export async function getVerifyStatus(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage1/${sessionId}/verify-metadata/${jobId}/status`, { timeout: 10000 })
  return data
}

export async function getVerifyResult(sessionId: string, jobId: string) {
  const { data } = await apiClient.get(`/stage1/${sessionId}/verify-metadata/${jobId}/result`, { timeout: 10000 })
  return data
}

export async function downloadSinglePaper(sessionId: string, pdfUrl: string, title: string) {
  const { data } = await apiClient.post(`/stage1/${sessionId}/download-paper`, {
    pdf_url: pdfUrl,
    title,
  })
  return data
}

export async function getDownloadFolderInfo(sessionId: string) {
  const { data } = await apiClient.get(`/stage1/${sessionId}/download-folder`)
  return data
}

export async function openDownloadFolder(sessionId: string, subfolder?: string) {
  const { data } = await apiClient.post(`/stage1/${sessionId}/open-download-folder`,
    subfolder ? { subfolder } : {})
  return data
}

// Shared across stages: open the session's outputs folder in Explorer
export async function openOutputsFolder(sessionId: string) {
  const { data } = await apiClient.post(`/sessions/${sessionId}/open-outputs`)
  return data
}
