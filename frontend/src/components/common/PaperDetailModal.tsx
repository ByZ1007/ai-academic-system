interface Paper {
  id: string
  title: string
  authors: string[]
  abstract: string
  year: number | null
  source: 'uploaded' | 'downloaded'
  data_source?: string
  keywords: string[]
  citation_count: number
  metadata_verified?: boolean
  pdf_path?: string
  pdf_url?: string
  display_index?: number
  match_score?: number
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
  paper: Paper | null
  onClose: () => void
  sessionId?: string
}

export default function PaperDetailModal({ paper, onClose, sessionId }: Props) {
  if (!paper) return null

  const getPdfUrl = (): string | null => {
    if (!paper.pdf_path || !sessionId) return null
    const parts = paper.pdf_path.replace(/\\/g, '/').split('/')
    const sessionsIdx = parts.indexOf('sessions')
    if (sessionsIdx < 0 || sessionsIdx + 3 >= parts.length) return null
    const kind = parts[sessionsIdx + 2]
    const filename = parts[parts.length - 1]
    return `/api/sessions/${sessionId}/files/${kind}/${encodeURIComponent(filename)}`
  }

  const pdfUrl = getPdfUrl()

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40" onClick={onClose}>
      <div
        className="bg-white rounded-2xl shadow-2xl max-w-2xl w-full mx-4 max-h-[85vh] overflow-auto"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="sticky top-0 bg-white border-b border-gray-100 px-6 py-4 flex items-start justify-between gap-4 rounded-t-2xl">
          <div className="flex-1">
            <h2 className="text-lg font-bold text-gray-900 leading-snug">{paper.title}</h2>
            {!paper.metadata_verified && paper.source === 'uploaded' && (
              <span className="inline-block mt-1 text-[10px] px-2 py-0.5 bg-yellow-50 text-yellow-600 rounded-full">
                元数据待 AI 矫正
              </span>
            )}
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl leading-none">&times;</button>
        </div>

        {/* Body */}
        <div className="px-6 py-4 space-y-4">
          {/* Authors */}
          <div>
            <h3 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">作者</h3>
            <p className="text-sm text-gray-700">
              {paper.authors?.length > 0 ? paper.authors.join(', ') : '未知'}
            </p>
          </div>

          {/* Year & Source */}
          <div className="flex gap-4">
            <div>
              <h3 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">年份</h3>
              <p className="text-sm text-gray-700">{paper.year || '未知'}</p>
            </div>
            <div>
              <h3 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">来源</h3>
              <span className={`text-xs px-2 py-0.5 rounded-full ${
                paper.source === 'uploaded' ? 'bg-green-50 text-green-600' : 'bg-blue-50 text-blue-600'
              }`}>
                {paper.source === 'uploaded'
                  ? '已上传'
                  : DATA_SOURCE_LABELS[paper.data_source || ''] || '已下载'}
              </span>
            </div>
            {paper.citation_count > 0 && (
              <div>
                <h3 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">被引</h3>
                <p className="text-sm text-gray-700">{paper.citation_count} 次</p>
              </div>
            )}
          </div>

          {/* Abstract */}
          <div>
            <h3 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">摘要</h3>
            <p className="text-sm text-gray-700 leading-relaxed whitespace-pre-wrap">
              {paper.abstract || '无摘要'}
            </p>
          </div>

          {/* Keywords */}
          {paper.keywords?.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-2">关键词</h3>
              <div className="flex flex-wrap gap-1.5">
                {paper.keywords.map((kw) => (
                  <span key={kw} className="text-xs px-2.5 py-1 bg-gray-100 text-gray-600 rounded-full">
                    {kw}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

          {/* PDF File */}
          {paper.pdf_path && (
            <div>
              <h3 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-2">文件位置</h3>
              <div className="bg-gray-50 rounded-lg p-3 space-y-2">
                <code className="block text-[10px] text-gray-500 font-mono break-all leading-relaxed">
                  {paper.pdf_path}
                </code>
                <div className="flex gap-2">
                  {pdfUrl && (
                    <a
                      href={pdfUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-xs px-3 py-1.5 bg-blue-600 text-white rounded-lg hover:bg-blue-700 no-underline inline-block"
                    >
                      在新标签页查看 PDF
                    </a>
                  )}
                  <button
                    onClick={() => {
                      navigator.clipboard.writeText(paper.pdf_path || '')
                      alert('路径已复制')
                    }}
                    className="text-xs px-3 py-1.5 bg-white border border-gray-300 text-gray-600 rounded-lg hover:bg-gray-100"
                  >
                    复制路径
                  </button>
                </div>
              </div>
            </div>
          )}


        {/* Footer */}
        <div className="sticky bottom-0 bg-gray-50 border-t border-gray-100 px-6 py-3 rounded-b-2xl">
          <button
            onClick={onClose}
            className="w-full text-sm py-2 bg-white border border-gray-200 rounded-lg text-gray-600 hover:bg-gray-100 transition-colors"
          >
            关闭
          </button>
        </div>
      </div>
    </div>
  )
}
