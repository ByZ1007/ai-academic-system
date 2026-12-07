interface Paper {
  id: string
  title: string
  authors: string[]
  abstract: string
  year: number | null
  source: 'uploaded' | 'downloaded'
  data_source?: string
  source_id?: string | null
  keywords: string[]
  citation_count: number
  selected?: boolean
  metadata_verified?: boolean
  pdf_path?: string | null
  pdf_url?: string
  match_score?: number
  display_index?: number
  curation_tags?: string[]
  core_contribution?: string
  curation_reason?: string
  key_scholar?: { name: string; research_focus: string }
}

const DATA_SOURCE_LABELS: Record<string, string> = {
  arxiv: 'arXiv',
  semantic_scholar: 'Semantic Scholar',
  openalex: 'OpenAlex',
  crossref: 'CrossRef',
  dblp: 'DBLP',
  fallback: '备用数据',
}

interface Props {
  paper: Paper
  showSelect?: boolean
  onToggleSelect?: (id: string) => void
  onDetail?: (paper: Paper) => void
  onDownload?: (paper: Paper) => void
  onOpenFolder?: (paper: Paper) => void
  downloadingId?: string | null
  sessionId?: string
}

export default function PaperCard({ paper, showSelect, onToggleSelect, onDetail, onDownload, onOpenFolder, downloadingId, sessionId }: Props) {
  const matchScore = paper.match_score
  const matchColor = matchScore != null
    ? matchScore >= 70 ? 'text-green-600 bg-green-50' : matchScore >= 40 ? 'text-amber-600 bg-amber-50' : 'text-gray-500 bg-gray-100'
    : ''

  // Build PDF preview URL if paper has a local file path
  const getPdfUrl = (): string | null => {
    if (!paper.pdf_path || !sessionId) return null
    const parts = paper.pdf_path.replace(/\\/g, '/').split('/')
    const sessionsIdx = parts.indexOf('sessions')
    if (sessionsIdx < 0 || sessionsIdx + 3 >= parts.length) return null
    const kind = parts[sessionsIdx + 2] // uploaded_papers or downloaded_papers
    const filename = parts[parts.length - 1]
    return `/api/sessions/${sessionId}/files/${kind}/${encodeURIComponent(filename)}`
  }

  const pdfUrl = getPdfUrl()
  const fileName = paper.pdf_path ? paper.pdf_path.replace(/\\/g, '/').split('/').pop() : ''
  const hasExternalPdf = !paper.pdf_path && paper.pdf_url
  const isDownloading = downloadingId === paper.id

  const getSourceUrl = (): string | null => {
    if (paper.pdf_url) {
      const arxivPdf = paper.pdf_url.match(/arxiv\.org\/pdf\/(.+?)(\.pdf)?$/i)
      if (arxivPdf) return `https://arxiv.org/abs/${arxivPdf[1]}`
    }
    if (paper.source_id && /^https?:\/\//.test(paper.source_id)) return paper.source_id
    return null
  }
  const sourceUrl = getSourceUrl()

  return (
    <div
      onClick={() => onDetail?.(paper)}
      className="bg-white border border-gray-200 rounded-lg p-4 hover:shadow-md hover:border-blue-300 transition-all cursor-pointer group"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            {paper.display_index != null && (
              <span className="text-[10px] font-mono font-semibold text-gray-400 bg-gray-100 px-1.5 py-0.5 rounded min-w-[24px] text-center">
                #{paper.display_index}
              </span>
            )}
            <h4 className="text-sm font-semibold text-gray-800 line-clamp-2 group-hover:text-blue-700 transition-colors">
              {paper.title}
            </h4>
          </div>
          <div className="flex items-center gap-2 mb-2">
            <p className="text-xs text-gray-500">
              {(paper.authors || []).slice(0, 3).join(', ')}
              {(paper.authors || []).length > 3 && ' 等'}
              {paper.year && <span> · {paper.year}</span>}
            </p>
            {matchScore != null && (
              <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${matchColor}`}
                title={`与所选研究方向的匹配度`}>
                匹配 {matchScore}%
              </span>
            )}
          </div>
          <p className="text-xs text-gray-600 line-clamp-3 mb-2">{paper.abstract}</p>
          {paper.core_contribution && (
            <p className="text-[11px] text-gray-500 italic mb-2 line-clamp-2">
              <span className="font-medium text-gray-600">核心贡献：</span>{paper.core_contribution}
            </p>
          )}
          {paper.key_scholar && (
            <p className="text-[11px] text-indigo-600 mb-2">
              <span className="font-medium">学者：</span>{paper.key_scholar.name}
              <span className="text-gray-400 ml-1">· {paper.key_scholar.research_focus}</span>
            </p>
          )}
          <div className="flex items-center gap-2 flex-wrap">
            <span className={`text-[10px] px-1.5 py-0.5 rounded-full
              ${paper.source === 'uploaded'
                ? 'bg-green-50 text-green-600'
                : 'bg-blue-50 text-blue-600'
              }`}
            >
              {paper.source === 'uploaded'
                ? '已上传'
                : DATA_SOURCE_LABELS[paper.data_source || ''] || '已下载'}
            </span>
            {paper.curation_tags?.includes('classic') && (
              <span className="text-[10px] px-1.5 py-0.5 bg-yellow-50 text-yellow-700 rounded-full font-medium" title={paper.curation_reason}>
                经典
              </span>
            )}
            {paper.curation_tags?.includes('recent_breakthrough') && (
              <span className="text-[10px] px-1.5 py-0.5 bg-red-50 text-red-600 rounded-full font-medium" title={paper.curation_reason}>
                突破
              </span>
            )}
            {paper.curation_tags?.includes('review') && (
              <span className="text-[10px] px-1.5 py-0.5 bg-purple-50 text-purple-600 rounded-full font-medium" title={paper.curation_reason}>
                综述
              </span>
            )}
            {paper.curation_tags?.includes('key_scholar_work') && (
              <span className="text-[10px] px-1.5 py-0.5 bg-indigo-50 text-indigo-600 rounded-full font-medium">
                学者代表作
              </span>
            )}
            {paper.metadata_verified && (
              <span className="text-[10px] px-1.5 py-0.5 bg-purple-50 text-purple-500 rounded-full">
                AI 已验证
              </span>
            )}
            {(paper.keywords || []).slice(0, 4).map((kw) => (
              <span key={kw} className="text-[10px] text-gray-400 bg-gray-50 px-1.5 py-0.5 rounded">
                {kw}
              </span>
            ))}
            {paper.citation_count > 0 && (
              <span className="text-[10px] text-gray-400">
                被引 {paper.citation_count} 次
              </span>
            )}
          </div>

          {/* PDF actions */}
          {(pdfUrl || hasExternalPdf) && (
            <div className="mt-2 pt-2 border-t border-gray-100 flex items-center justify-between gap-2">
              {pdfUrl ? (
                <>
                  <span className="text-[10px] text-gray-400 font-mono truncate max-w-[100px]" title={paper.pdf_path ?? undefined}>
                    {fileName}
                  </span>
                  <div className="flex gap-1 shrink-0">
                    {sourceUrl && (
                      <a href={sourceUrl} target="_blank" rel="noopener noreferrer"
                         onClick={(e) => e.stopPropagation()}
                         className="text-[10px] px-2 py-1 bg-gray-50 text-gray-500 rounded-md hover:bg-gray-100 transition-colors no-underline">
                        源链接
                      </a>
                    )}
                    <a href={pdfUrl}
                       target="_blank" rel="noopener noreferrer"
                       onClick={(e) => e.stopPropagation()}
                       className="text-[10px] px-2 py-1 bg-blue-50 text-blue-600 rounded-md hover:bg-blue-100 transition-colors no-underline">
                      查看
                    </a>
                    {onOpenFolder && (
                      <button
                        onClick={(e) => { e.stopPropagation(); onOpenFolder(paper) }}
                        className="text-[10px] px-2 py-1 bg-green-50 text-green-600 rounded-md hover:bg-green-100 transition-colors">
                        打开所在文件夹
                      </button>
                    )}
                  </div>
                </>
              ) : (
                <div className="flex gap-1 shrink-0 ml-auto">
                  {sourceUrl && (
                    <a href={sourceUrl} target="_blank" rel="noopener noreferrer"
                       onClick={(e) => e.stopPropagation()}
                       className="text-[10px] px-2 py-1 bg-gray-50 text-gray-500 rounded-md hover:bg-gray-100 transition-colors no-underline">
                      源链接
                    </a>
                  )}
                  <button
                    onClick={(e) => { e.stopPropagation(); onDownload?.(paper) }}
                    disabled={isDownloading}
                    className={`text-[10px] px-2 py-1 rounded-md shrink-0 transition-colors ${
                      isDownloading
                        ? 'bg-gray-100 text-gray-400 cursor-wait'
                        : 'bg-green-50 text-green-600 hover:bg-green-100'
                    }`}
                  >
                    {isDownloading ? '下载中...' : '下载PDF'}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {showSelect && onToggleSelect && (
          <label className="shrink-0 flex items-center cursor-pointer" onClick={(e) => e.stopPropagation()}>
            <input
              type="checkbox"
              checked={paper.selected || false}
              onChange={() => onToggleSelect(paper.id)}
              className="w-4 h-4 text-blue-600 rounded border-gray-300 focus:ring-blue-500"
            />
          </label>
        )}
      </div>
    </div>
  )
}
