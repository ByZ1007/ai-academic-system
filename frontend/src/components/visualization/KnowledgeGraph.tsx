import { useEffect, useRef, useState, useCallback } from 'react'
import * as d3 from 'd3'

interface GraphNode {
  id: string
  label: string
  type: string
  paper_ids: string[]
}

interface GraphEdge {
  source: string
  target: string
  relation: string
  label: string
}

interface Props {
  data: { nodes: GraphNode[]; edges: GraphEdge[] }
  papers?: { id: string; title: string }[]
}

const TYPE_COLORS: Record<string, string> = {
  method: '#3b82f6',
  dataset: '#10b981',
  metric: '#f59e0b',
  concept: '#8b5cf6',
  system: '#ef4444',
}

const TYPE_ZH: Record<string, string> = {
  method: '方法',
  dataset: '数据集',
  metric: '指标',
  concept: '概念',
  system: '系统',
}

interface DetailItem {
  type: 'node' | 'edge'
  data: any
  x: number
  y: number
}

export default function KnowledgeGraph({ data, papers }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const [dimensions, setDimensions] = useState({ width: 800, height: 550 })
  const [detail, setDetail] = useState<DetailItem | null>(null)

  const closeDetail = useCallback(() => setDetail(null), [])

  // Build paper ID → title lookup map
  const paperMap = new Map<string, string>()
  if (papers) {
    for (const p of papers) {
      if (p.id && p.title) paperMap.set(p.id, p.title)
    }
  }

  // Responsive sizing
  useEffect(() => {
    const updateSize = () => {
      if (containerRef.current) {
        const rect = containerRef.current.getBoundingClientRect()
        setDimensions({ width: Math.max(rect.width, 600), height: Math.max(550, window.innerHeight * 0.55) })
      }
    }
    updateSize()
    window.addEventListener('resize', updateSize)
    return () => window.removeEventListener('resize', updateSize)
  }, [])

  // Close detail on Escape key
  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') setDetail(null) }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [])

  useEffect(() => {
    if (!svgRef.current || !data.nodes.length) return

    const { width, height } = dimensions
    const svg = d3.select(svgRef.current)
    svg.selectAll('*').remove()

    svg.attr('viewBox', `0 0 ${width} ${height}`)

    const g = svg.append('g')

    const zoom = d3.zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.2, 4])
      .on('zoom', (event) => { g.attr('transform', event.transform) })

    svg.call(zoom)

    // Filter valid edges — must reference existing nodes
    const nodeIds = new Set(data.nodes.map((n) => n.id))
    const edges = data.edges.filter(
      (e) => nodeIds.has(e.source) && nodeIds.has(e.target)
    )

    const getRadius = (d: GraphNode) => Math.min(5 + d.paper_ids.length * 1.5, 20)

    // Deep-clone nodes/edges so D3 mutation doesn't corrupt source data
    const nodes: any[] = data.nodes.map((n) => ({ ...n }))
    const links: any[] = edges.map((e) => ({ ...e }))

    // Color edges by relation type
    const getEdgeColor = (d: any): string => {
      const rel = (d.label || d.relation || '').toLowerCase()
      if (rel.includes('引用') || rel.includes('cite')) return '#93c5fd'
      if (rel.includes('对比') || rel.includes('compare') || rel.includes('不同')) return '#fbbf24'
      if (rel.includes('改进') || rel.includes('improve')) return '#86efac'
      if (rel.includes('结合') || rel.includes('组合') || rel.includes('集成')) return '#d8b4fe'
      if (rel.includes('用于') || rel.includes('use') || rel.includes('评估')) return '#fde68a'
      return '#cbd5e1'
    }

    const simulation = d3.forceSimulation(nodes)
      .force('link', d3.forceLink(links).id((d: any) => d.id).distance(110))
      .force('charge', d3.forceManyBody().strength(-600))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collision', d3.forceCollide((d: any) => getRadius(d) + 12))
      .force('x', d3.forceX(width / 2).strength(0.02))
      .force('y', d3.forceY(height / 2).strength(0.02))

    // Draw edges: wide invisible hit area for clicks + visible line
    const linkGroup = g.append('g')

    // Invisible wide hit area for edge clicks
    const linkHit = linkGroup
      .selectAll('line.edge-hit')
      .data(links)
      .join('line')
      .attr('class', 'edge-hit')
      .attr('stroke', 'transparent')
      .attr('stroke-width', 12)
      .style('cursor', 'pointer')
      .on('click', (event: MouseEvent, d: any) => {
        event.stopPropagation()
        const rect = (svgRef.current as SVGSVGElement).getBoundingClientRect()
        setDetail({ type: 'edge', data: d, x: event.clientX - rect.left, y: event.clientY - rect.top })
      })

    const link = linkGroup
      .selectAll('line.edge-vis')
      .data(links)
      .join('line')
      .attr('class', 'edge-vis')
      .attr('stroke', (d: any) => getEdgeColor(d))
      .attr('stroke-width', 1.5)
      .attr('stroke-opacity', 0.7)
      .style('pointer-events', 'none')

    // Edge tooltips (hover to see full relation)
    linkHit.append('title')
      .text((d: any) => d.label || d.relation || '')

    // Edge labels with outline stroke for readability (max 6 chars)
    const linkLabel = linkGroup
      .selectAll('text')
      .data(links)
      .join('text')
      .text((d: any) => {
        const rel = d.label || d.relation || ''
        return rel.length > 6 ? rel.slice(0, 5) + '…' : rel
      })
      .attr('font-size', '8px')
      .attr('fill', '#374151')
      .attr('text-anchor', 'middle')
      .attr('dy', '-5')
      .attr('stroke', '#ffffff')
      .attr('stroke-width', '2')
      .attr('paint-order', 'stroke')
      .style('pointer-events', 'none')
      .style('user-select', 'none')

    // Draw nodes
    const node = g.append('g')
      .selectAll('g')
      .data(nodes)
      .join('g')
      .attr('cursor', 'pointer')

    const dragHandler = d3.drag<any, any>()
      .on('start', (_event, d) => {
        if (!_event.active) simulation.alphaTarget(0.3).restart()
        d.fx = d.x; d.fy = d.y
      })
      .on('drag', (event, d) => {
        d.fx = event.x; d.fy = event.y
      })
      .on('end', (_event, d) => {
        if (!_event.active) simulation.alphaTarget(0)
        d.fx = null; d.fy = null
      })

    node.call(dragHandler)

    // Node click → show detail popup
    node.on('click', (event: MouseEvent, d: any) => {
      event.stopPropagation()
      const rect = (svgRef.current as SVGSVGElement).getBoundingClientRect()
      setDetail({ type: 'node', data: d, x: event.clientX - rect.left, y: event.clientY - rect.top })
    })

    node.append('circle')
      .attr('r', (d) => getRadius(d))
      .attr('fill', (d) => TYPE_COLORS[d.type] || '#6b7280')
      .attr('stroke', '#fff')
      .attr('stroke-width', 1.5)
      .attr('opacity', 0.9)

    node.append('text')
      .text((d) => d.label.length > 18 ? d.label.slice(0, 16) + '..' : d.label)
      .attr('x', (d) => getRadius(d) + 4)
      .attr('y', 3)
      .attr('font-size', '10px')
      .attr('fill', '#374151')
      .attr('font-weight', 500)

    node.append('title')
      .text((d) => `${d.label}\n类型: ${TYPE_ZH[d.type] || d.type}\n关联论文: ${d.paper_ids.length} 篇`)

    // Click on empty area to close detail
    svg.on('click', () => setDetail(null))

    // Legend
    const legend = svg.append('g').attr('transform', 'translate(12, 12)')
    const typeEntries = Object.entries(TYPE_COLORS)
    legend.append('rect')
      .attr('x', -6).attr('y', -6)
      .attr('width', 80).attr('height', typeEntries.length * 20 + 8)
      .attr('fill', 'white').attr('fill-opacity', 0.85)
      .attr('rx', 6).attr('stroke', '#e5e7eb').attr('stroke-width', 1)

    typeEntries.forEach(([type, color], i) => {
      const row = legend.append('g').attr('transform', `translate(0, ${i * 20})`)
      row.append('circle').attr('r', 5).attr('fill', color)
      row.append('text').text(TYPE_ZH[type] || type)
        .attr('x', 12).attr('y', 4)
        .attr('font-size', '10px').attr('fill', '#6b7280')
    })

    // Node/edge counts
    svg.append('text')
      .attr('x', width - 10).attr('y', 18)
      .attr('text-anchor', 'end')
      .attr('font-size', '10px').attr('fill', '#9ca3af')
      .text(`${nodes.length} 实体 · ${links.length} 关系`)

    // Hint text
    svg.append('text')
      .attr('x', width - 10).attr('y', 36)
      .attr('text-anchor', 'end')
      .attr('font-size', '9px').attr('fill', '#cbd5e1')
      .text('点击节点/连线查看详情')

    // Tick: update positions
    simulation.on('tick', () => {
      link
        .attr('x1', (d: any) => d.source.x)
        .attr('y1', (d: any) => d.source.y)
        .attr('x2', (d: any) => d.target.x)
        .attr('y2', (d: any) => d.target.y)

      linkHit
        .attr('x1', (d: any) => d.source.x)
        .attr('y1', (d: any) => d.source.y)
        .attr('x2', (d: any) => d.target.x)
        .attr('y2', (d: any) => d.target.y)

      // Position edge labels at midpoints between source and target
      linkLabel
        .attr('x', (d: any) => (d.source.x + d.target.x) / 2)
        .attr('y', (d: any) => (d.source.y + d.target.y) / 2)

      node.attr('transform', (d: any) => `translate(${d.x},${d.y})`)
    })

    return () => {
      simulation.stop()
    }
  }, [data, dimensions])

  if (!data.nodes.length) {
    return <div className="text-center py-20 text-gray-400">暂无知识图谱数据</div>
  }

  return (
    <div ref={containerRef} className="relative bg-white border border-gray-200 rounded-xl overflow-hidden w-full">
      <svg ref={svgRef} width="100%" height={dimensions.height} />

      {/* Detail popup */}
      {detail && (
        <div
          className="absolute z-10 bg-white border border-gray-300 rounded-lg shadow-lg p-3 max-w-[280px] text-xs"
          style={{
            left: Math.min(detail.x + 12, dimensions.width - 290),
            top: Math.min(detail.y + 12, dimensions.height - 160),
          }}
        >
          <button
            onClick={closeDetail}
            className="absolute top-1 right-1.5 text-gray-400 hover:text-gray-600 text-sm leading-none"
          >
            ×
          </button>

          {detail.type === 'node' ? (
            <>
              <div className="flex items-center gap-2 mb-2">
                <span
                  className="w-3 h-3 rounded-full shrink-0"
                  style={{ background: TYPE_COLORS[detail.data.type] || '#6b7280' }}
                />
                <span className="font-semibold text-gray-800">{detail.data.label}</span>
              </div>
              <div className="space-y-1 text-gray-600">
                <p>
                  <span className="text-gray-400">类型：</span>
                  {TYPE_ZH[detail.data.type] || detail.data.type}
                </p>
                <p>
                  <span className="text-gray-400">关联论文数：</span>
                  {detail.data.paper_ids.length} 篇
                </p>
                <div>
                  <span className="text-gray-400">关联论文：</span>
                  <ul className="mt-1 space-y-0.5 ml-2">
                    {detail.data.paper_ids.slice(0, 10).map((pid: string) => {
                      const title = paperMap.get(pid) || pid
                      return (
                        <li key={pid} className="text-gray-600 leading-relaxed">
                          · {title.length > 60 ? title.slice(0, 58) + '…' : title}
                        </li>
                      )
                    })}
                    {detail.data.paper_ids.length > 10 && (
                      <li className="text-gray-400">...共 {detail.data.paper_ids.length} 篇</li>
                    )}
                  </ul>
                </div>
              </div>
            </>
          ) : (
            <>
              <p className="font-semibold text-gray-800 mb-2">
                {detail.data.label || detail.data.relation || '关系'}
              </p>
              <div className="space-y-1 text-gray-600">
                <p>
                  <span className="text-gray-400">源节点：</span>
                  {(typeof detail.data.source === 'object' ? detail.data.source.label : detail.data.source) || detail.data.source}
                </p>
                <p>
                  <span className="text-gray-400">目标节点：</span>
                  {(typeof detail.data.target === 'object' ? detail.data.target.label : detail.data.target) || detail.data.target}
                </p>
                <p>
                  <span className="text-gray-400">关系类型：</span>
                  {detail.data.relation || detail.data.label || '未标注'}
                </p>
              </div>
            </>
          )}
          <p className="text-[10px] text-gray-400 mt-2">按 ESC 关闭</p>
        </div>
      )}
    </div>
  )
}
