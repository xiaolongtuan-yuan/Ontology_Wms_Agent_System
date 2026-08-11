import { useEffect, useRef, useState, useCallback } from 'react'
import { Network } from 'vis-network'
import { DataSet } from 'vis-data'

const NODE_COLORS = {
  TBox: '#3b82f6',
  ABox: '#22c55e',
}

/**
 * 基于 vis-network 的图拓扑可视化组件
 *
 * props:
 *  - elements: [{ data: { id, label, source?, target?, entity_type?, properties? } }]
 *  - viewMode: 'TBox' | 'ABox'
 *  - height: 容器高度
 *  - onNodeHover(nodeData): 悬停回调
 */
export default function GraphView({ elements, viewMode = 'ABox', height = 520 }) {
  const containerRef = useRef(null)
  const networkRef = useRef(null)
  const [selectedNode, setSelectedNode] = useState(null)

  const buildGraph = useCallback(() => {
    if (!containerRef.current || !elements?.length) return

    const nodesArr = []
    const edgesArr = []
    const nodeIds = new Set()

    for (const el of elements) {
      const d = el.data || el
      if (d.source && d.target) {
        edgesArr.push({
          id: d.id || `${d.source}__${d.label || ''}__${d.target}`,
          from: d.source,
          to: d.target,
          label: d.label || d.rel_type || '',
          arrows: 'to',
          color: { color: '#475569', highlight: '#3b82f6' },
          font: { size: 9, color: '#94a3b8', strokeWidth: 0 },
          width: 1.5,
        })
      } else {
        if (!nodeIds.has(d.id)) {
          nodeIds.add(d.id)
          const isTBox = viewMode === 'TBox'
          const shade = isTBox ? NODE_COLORS.TBox : NODE_COLORS.ABox
          nodesArr.push({
            id: d.id,
            label: d.label || d.name || d.entity_type || d.id,
            color: {
              background: shade,
              border: '#0b1220',
              highlight: { background: '#6366f1', border: '#818cf8' },
            },
            font: { size: 12, color: '#ffffff', strokeWidth: 0 },
            shape: isTBox ? 'box' : 'dot',
            size: isTBox ? 20 : 14,
            entity_type: d.entity_type || '',
            properties: d.properties || {},
            methods: d.methods || [],
            group: d.entity_type || '',
          })
        }
      }
    }

    const nodes = new DataSet(nodesArr)
    const edges = new DataSet(edgesArr)
    const data = { nodes, edges }

    const options = {
      nodes: {
        borderWidth: 2,
        shadow: { enabled: true, color: 'rgba(0,0,0,0.3)', size: 6 },
      },
      edges: {
        smooth: { type: 'continuous', roundness: 0.4 },
        font: { align: 'middle' },
      },
      physics: {
        enabled: true,
        solver: 'forceAtlas2Based',
        forceAtlas2Based: {
          gravitationalConstant: -50,
          centralGravity: 0.015,
          springLength: 120,
          springConstant: 0.08,
          damping: 0.4,
        },
        stabilization: { iterations: 200 },
      },
      interaction: {
        hover: true,
        tooltipDelay: 150,
        zoomView: true,
        dragView: true,
      },
      layout: { improvedLayout: true },
    }

    const network = new Network(containerRef.current, data, options)

    // ── 悬停事件 → 显示 Tooltip ──
    network.on('hoverNode', (params) => {
      const nodeId = params.node
      const node = nodes.get(nodeId)
      if (node) {
        setSelectedNode(node)
      }
    })
    network.on('blurNode', () => {
      setSelectedNode(null)
    })

    // ── 点击事件 → 居中聚焦 ──
    network.on('click', (params) => {
      if (params.nodes?.length) {
        const nodeId = params.nodes[0]
        network.focus(nodeId, { scale: 1.3, animation: { duration: 400, easingFunction: 'easeInOutQuad' } })
      }
    })

    networkRef.current = network
    return () => {
      network.destroy()
      networkRef.current = null
    }
  }, [elements, viewMode])

  useEffect(() => {
    const cleanup = buildGraph()
    return () => { if (cleanup) cleanup() }
  }, [buildGraph])

  const renderTooltip = () => {
    if (!selectedNode) return null
    const n = selectedNode
    return (
      <div className="graph-tooltip">
        <div className="tooltip-header">{n.label}</div>
        <div className="tooltip-type">{n.entity_type || viewMode === 'TBox' ? '类型节点' : '实例节点'}</div>
        {Object.keys(n.properties || {}).length > 0 && (
          <div className="tooltip-section">
            <div className="tooltip-section-title">属性</div>
            {Object.entries(n.properties).slice(0, 10).map(([k, v]) => (
              <div key={k} className="tooltip-row">
                <span className="tooltip-key">{k}</span>
                <span className="tooltip-val">{String(v)}</span>
              </div>
            ))}
          </div>
        )}
        {(n.methods || []).length > 0 && (
          <div className="tooltip-section">
            <div className="tooltip-section-title">方法</div>
            {n.methods.map((m, i) => (
              <div key={i} className="tooltip-method">{m}</div>
            ))}
          </div>
        )}
      </div>
    )
  }

  return (
    <div style={{ position: 'relative', width: '100%', height }}>
      <div ref={containerRef} style={{ width: '100%', height: '100%', background: '#0b1220', borderRadius: 8 }} />
      {renderTooltip()}
    </div>
  )
}
