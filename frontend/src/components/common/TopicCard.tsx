import { useState } from 'react'

interface Topic {
  id: string
  name: string
  description: string
  keywords: string[]
  paper_ids: string[]
  coherence_score: number
  distinctiveness_score: number
  coverage_score: number
}

interface Paper {
  id: string
  title: string
}

interface Props {
  topic: Topic
  selected: boolean
  recommended: boolean
  papers: Paper[]
  onSelect: () => void
}

export default function TopicCard({ topic, selected, recommended, papers, onSelect }: Props) {
  const [expanded, setExpanded] = useState(false)

  const scoreColor = (s: number) => {
    if (s >= 0.8) return 'text-green-600 bg-green-50'
    if (s >= 0.6) return 'text-amber-600 bg-amber-50'
    return 'text-red-600 bg-red-50'
  }

  const composite = (topic.coherence_score + topic.distinctiveness_score + topic.coverage_score) / 3

  return (
    <div
      className={`border-2 rounded-xl transition-all relative ${
        selected
          ? 'border-blue-400 bg-blue-50 shadow-md'
          : 'border-gray-200 bg-white hover:border-gray-300 hover:shadow-sm'
      }`}
    >
      {recommended && (
        <span className="absolute -top-2 -right-2 text-[10px] px-2 py-0.5 bg-amber-400 text-white rounded-full font-bold shadow-sm z-10">
          推荐
        </span>
      )}

      <button onClick={onSelect} className="w-full text-left p-5">
        <h4 className="text-sm font-semibold text-gray-800 mb-1">{topic.name}</h4>
        <p className="text-xs text-gray-500 mb-3 line-clamp-2">{topic.description}</p>

        <div className="flex items-center gap-2 mb-3">
          {(topic.keywords || []).slice(0, 5).map((kw) => (
            <span key={kw} className="text-[10px] bg-gray-100 text-gray-600 px-1.5 py-0.5 rounded">
              {kw}
            </span>
          ))}
        </div>

        <div className="flex items-center gap-3">
          <span className={`text-[10px] px-1.5 py-0.5 rounded ${scoreColor(topic.coherence_score)}`}>
            一致性 {Math.round(topic.coherence_score * 100)}%
          </span>
          <span className={`text-[10px] px-1.5 py-0.5 rounded ${scoreColor(topic.distinctiveness_score)}`}>
            区分度 {Math.round(topic.distinctiveness_score * 100)}%
          </span>
          <span className="text-[10px] text-gray-400">
            {(topic.paper_ids || []).length} 篇论文
          </span>
          <span className="text-[10px] text-gray-400 ml-auto">
            综合 {Math.round(composite * 100)}%
          </span>
        </div>
      </button>

      {/* Expand/collapse detail */}
      <div className="border-t border-gray-100">
        <button
          onClick={(e) => { e.stopPropagation(); setExpanded(!expanded) }}
          className="w-full text-[10px] text-gray-400 hover:text-gray-600 py-2 px-5 flex items-center gap-1"
        >
          {expanded ? '收起详情 ▲' : '查看详情 ▼'}
        </button>
        {expanded && (
          <div className="px-5 pb-4 space-y-2 text-xs text-gray-600">
            <div>
              <span className="text-gray-400">主题描述：</span>
              <p className="mt-1 leading-relaxed">{topic.description}</p>
            </div>
            <div>
              <span className="text-gray-400">全部关键词：</span>
              <div className="flex flex-wrap gap-1 mt-1">
                {(topic.keywords || []).map((kw) => (
                  <span key={kw} className="text-[10px] bg-gray-100 text-gray-600 px-1.5 py-0.5 rounded">{kw}</span>
                ))}
              </div>
            </div>
            <div>
              <span className="text-gray-400">覆盖论文（{(topic.paper_ids || []).length} 篇）：</span>
              <ul className="mt-1 space-y-0.5">
                {(topic.paper_ids || []).map((pid) => {
                  const p = papers.find((pp) => pp.id === pid)
                  return (
                    <li key={pid} className="text-gray-600 flex gap-1">
                      <span className="text-blue-400 shrink-0">·</span>
                      <span className="line-clamp-2">{p?.title || pid}</span>
                    </li>
                  )
                })}
              </ul>
            </div>
            <div className="flex gap-3">
              <span>一致性：{Math.round(topic.coherence_score * 100)}%</span>
              <span>区分度：{Math.round(topic.distinctiveness_score * 100)}%</span>
              <span>覆盖度：{Math.round(topic.coverage_score * 100)}%</span>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
