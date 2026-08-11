import { useEffect, useMemo, useState, useRef, useCallback } from 'react'
import { Alert, Button, Input, Progress, Segmented, Space, Spin, Tag, Typography, message } from 'antd'
import { ApiOutlined, BulbOutlined, ClearOutlined, DatabaseOutlined, NodeIndexOutlined, PlayCircleOutlined, ReloadOutlined } from '@ant-design/icons'
import ReactMarkdown from 'react-markdown'
import GraphView from './components/GraphView'
import { fetchGraph, fetchTBox } from './api'

const { Text, Paragraph } = Typography
const QUICK_QUERIES = [
  'S-1024 的物料延迟了，会影响生产吗？',
  'P-88 还有多少库存？',
  'PP-001 的生产状态是什么？',
]

function stepClass(step) {
  if (step.includes('意图')) return 'step-intent'
  if (step.includes('实体')) return 'step-entity'
  if (step.includes('路径')) return 'step-plan'
  if (step.includes('查询')) return 'step-exec'
  return 'step-synth'
}

export default function App() {
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [tbox, setTbox] = useState(null)
  const [graph, setGraph] = useState(null)
  const [apiUp, setApiUp] = useState(false)
  const [viewMode, setViewMode] = useState('ABox')
  const [sessionId, setSessionId] = useState(null)

  // ── 流式推理状态 ──
  const [streamThought, setStreamThought] = useState('')
  const [streamSteps, setStreamSteps] = useState([])
  const wsRef = useRef(null)
  const streamFinishedRef = useRef(false)
  const timeoutRef = useRef(null)

  const loadGraphData = async () => {
    try {
      const [t, g] = await Promise.all([fetchTBox(), fetchGraph()])
      setTbox(t)
      setGraph(g)
      setApiUp(true)
    } catch (e) {
      setApiUp(false)
      message.error('无法连接后端 API')
    }
  }

  // ── WebSocket 连接 ──
  const connectWs = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${window.location.hostname}:8501/ws`)
    wsRef.current = ws
    console.log('[WS] connecting...')

    ws.onopen = () => {
      console.log('[WS] connected')
      setApiUp(true)
    }
    ws.onclose = (e) => {
      console.log('[WS] closed code=' + e.code + ' reason=' + e.reason)
      wsRef.current = null
      // 2 秒后自动重连
      setTimeout(() => {
        if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
          console.log('[WS] reconnecting...')
          connectWs()
        }
      }, 2000)
    }
    ws.onerror = (e) => console.log('[WS] error', e)

    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data)
      console.log('[WS] recv', msg.type)
      if (msg.type === 'connected') {
        setSessionId(msg.data.session_id)
      } else if (msg.type === 'session') {
        setSessionId(msg.data.session_id)
      } else if (msg.type === 'start') {
        setStreamThought('')
        setStreamSteps([])
        streamFinishedRef.current = false
      } else if (msg.type === 'thought') {
        setStreamThought(msg.data.thought || '')
      } else if (msg.type === 'action') {
        setStreamSteps(prev => [...prev, msg.data])
      } else if (msg.type === 'done') {
        console.log('[WS] stream done, confidence=' + msg.data.confidence)
        if (timeoutRef.current) { clearTimeout(timeoutRef.current); timeoutRef.current = null }
        setResult(msg.data)
        setLoading(false)
        streamFinishedRef.current = true
      } else if (msg.type === 'error') {
        console.error('[WS] stream error', msg.data)
        if (timeoutRef.current) { clearTimeout(timeoutRef.current); timeoutRef.current = null }
        message.error(msg.data)
        setLoading(false)
        streamFinishedRef.current = true
      }
    }
  }, [])

  useEffect(() => {
    loadGraphData()
    fetch('/health').then(r => r.json()).then(() => setApiUp(true)).catch(() => setApiUp(false))
    connectWs()
  }, [])

    // ── 流式查询 ──
  const runQuery = async (q) => {
    const text = (q ?? query).trim()
    if (!text) { message.warning('请输入查询内容'); return }
    setQuery(text)
    setLoading(true)
    setResult(null)
    setStreamThought('')
    setStreamSteps([])
    streamFinishedRef.current = false

    // 120 秒超时兜底
    timeoutRef.current = setTimeout(() => {
      if (streamFinishedRef.current) return
      setLoading(false)
      setStreamThought('')
      message.warning('查询超时，请重试')
    }, 120000)

    // 确保 WebSocket 已连接
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      console.log('[WS] not open, calling connectWs, state=' + (wsRef.current?.readyState ?? 'null'))
      connectWs()
      await new Promise((resolve) => {
        const check = setInterval(() => {
          if (wsRef.current?.readyState === WebSocket.OPEN) { clearInterval(check); resolve() }
        }, 100)
        setTimeout(() => { clearInterval(check); resolve() }, 3000)
      })
      console.log('[WS] after wait, state=' + (wsRef.current?.readyState ?? 'null'))
    }

    try {
      console.log('[WS] sending query:', text)
      wsRef.current.send(JSON.stringify({
        action: 'query',
        query: text,
        session_id: sessionId,
      }))
      console.log('[WS] query sent ok')
    } catch (e) {
      console.error('[WS] send failed:', e)
      try {
        const { queryAgent } = await import('./api')
        const data = await queryAgent(text)
        setResult(data)
      } catch (e2) {
        message.error('查询失败，请检查后端服务')
      }
      setLoading(false)
    }
  }

  const newSession = () => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ action: 'new_session' }))
    }
    setResult(null)
    setStreamThought('')
    setStreamSteps([])
    setQuery('')
  }

  // ── TBox 元素 ──
  const tboxElements = useMemo(() => {
    if (!tbox?.adjacency) return []
    const elements = []
    const seen = new Set()
    for (const [src, edges] of Object.entries(tbox.adjacency)) {
      if (!seen.has(src)) {
        seen.add(src)
        elements.push({ data: { id: src, label: src, entity_type: src,
          properties: { out_edges: edges.length },
          methods: edges.map(e => `${e.rel} → ${e.target}`) } })
      }
      for (const edge of edges) {
        if (edge.target === '*') continue
        if (!seen.has(edge.target)) {
          seen.add(edge.target)
          elements.push({ data: { id: edge.target, label: edge.target, entity_type: edge.target,
            properties: {}, methods: [] } })
        }
        elements.push({ data: { id: `${src}__${edge.rel}__${edge.target}`,
          source: src, target: edge.target, label: edge.rel } })
      }
    }
    return elements
  }, [tbox])

  const aboxElements = useMemo(() => {
    if (!graph) return []
    const elements = []
    for (const n of graph.nodes || []) {
      elements.push({ data: {
        id: n.id || n.instance_key || n.key,
        label: n.name || n.label || n.entity_type || n.id,
        entity_type: n.entity_type || '',
        properties: n.properties || n,
        methods: getDomainMethods(n.entity_type || ''),
      }})
    }
    for (const e of graph.edges || []) {
      elements.push({ data: { id: `${e.source}__${e.rel_type || ''}__${e.target}`,
        source: e.source, target: e.target, label: e.rel_type || '' } })
    }
    return elements
  }, [graph])

  // ── 流式步骤渲染 ──
  const renderStreamSteps = () => {
    return streamSteps.map((s, i) => (
      <div key={i} className={`reasoning-step ${stepClass('')}`}>
        <span className="step-num">#{s.step}</span>
        <span className="step-action-tag">{s.action}</span>
        <span className="step-obs">{String(s.observation).slice(0, 120)}</span>
      </div>
    ))
  }

  return (
    <div className="app-root">
      <div className="app-header">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <h1>WMS 语义化智能仓储 Agent</h1>
            <div className="subtitle">
              流式推理 ｜ 多轮对话 ｜ vis-network 拓扑 ｜ ReAct Agent
            </div>
          </div>
          <Space>
            <Tag color={apiUp ? 'success' : 'error'} icon={<ApiOutlined />}>
              {apiUp ? '已连接' : '未连接'}
            </Tag>
            {sessionId && <Tag color="blue">会话: {sessionId}</Tag>}
            <Button size="small" onClick={newSession} icon={<ClearOutlined />}>新对话</Button>
            <Button size="small" icon={<ReloadOutlined />} onClick={loadGraphData}>刷新</Button>
          </Space>
        </div>
      </div>

      <div className="two-panel">
        {/* ── 左侧：Agent 对话 ── */}
        <div className="chat-sidebar">
          <div className="panel-title">
            <PlayCircleOutlined style={{ color: '#3b82f6' }} /> Agent 对话
          </div>

          <Input.TextArea
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="输入问题，Agent 多跳推理..."
            autoSize={{ minRows: 2, maxRows: 5 }}
            onPressEnter={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) runQuery() }}
          />
          <Space style={{ marginTop: 8 }}>
            <Button type="primary" icon={<PlayCircleOutlined />} loading={loading} onClick={() => runQuery()}>
              执行查询
            </Button>
            <Button onClick={() => { setQuery(''); setResult(null); setStreamSteps([]) }}>清空</Button>
          </Space>

          <div className="quick-btn-row">
            <Text type="secondary" style={{ fontSize: 12 }}>快捷查询</Text>
            {QUICK_QUERIES.map((qq) => (
              <Button key={qq} size="small" block onClick={() => runQuery(qq)}>{qq}</Button>
            ))}
          </div>

          <div className="chat-result-area">
            {loading && (
              <div>
                {/* 流式状态 */}
                {streamThought && (
                  <div className="stream-thought">
                    <Spin size="small" /> <span>{streamThought}</span>
                  </div>
                )}
                {streamSteps.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    <Text strong style={{ color: '#e2e8f0' }}>推理过程（实时）</Text>
                    {renderStreamSteps()}
                  </div>
                )}
                {!streamThought && streamSteps.length === 0 && (
                  <div style={{ textAlign: 'center', padding: 30 }}>
                    <Spin size="large" />
                    <div style={{ marginTop: 8, color: '#94a3b8' }}>Agent 推理中...</div>
                  </div>
                )}
              </div>
            )}

            {result && !loading && (
              <>
                <Text strong style={{ color: '#e2e8f0' }}>分析结果</Text>
                <div className="answer-box markdown-body">
                  <ReactMarkdown>{result.final_answer || ''}</ReactMarkdown>
                </div>

                <div style={{ margin: '8px 0' }}>
                  <Progress percent={Math.round((result.confidence || 0) * 100)}
                    size="small" format={(p) => `置信度 ${p}%`} />
                </div>

                {(result.recommendations || []).length > 0 && (
                  <>
                    <Text strong style={{ color: '#e2e8f0' }}>建议</Text>
                    <ul style={{ margin: '8px 0 0 18px', color: '#e2e8f0' }}>
                      {result.recommendations.map((r, i) => (<li key={i}>{r}</li>))}
                    </ul>
                  </>
                )}

                <Text strong style={{ color: '#e2e8f0' }}>推理过程</Text>
                <div style={{ marginTop: 6 }}>
                  {(result.reasoning_steps || []).map((step, i) => (
                    <div key={i} className={`reasoning-step ${stepClass(step)}`}>{step}</div>
                  ))}
                </div>
              </>
            )}

            {!result && !loading && (
              <div style={{ color: '#64748b', textAlign: 'center', padding: '40px 0' }}>
                <BulbOutlined style={{ fontSize: 32, color: '#475569' }} />
                <div style={{ marginTop: 8, fontSize: 13 }}>
                  Ctrl+Enter 发送，Agent 将逐步推理并流式展示
                </div>
              </div>
            )}
          </div>
        </div>

        {/* ── 右侧：图可视化 ── */}
        <div className="graph-panel">
          <div className="panel-title" style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span>
              {viewMode === 'TBox' ? <NodeIndexOutlined style={{ color: '#3b82f6' }} />
                : <DatabaseOutlined style={{ color: '#22c55e' }} />}
              {' '}图拓扑可视化
            </span>
            <Segmented size="small" value={viewMode} onChange={setViewMode}
              options={[
                { label: 'TBox 本体', value: 'TBox', icon: <NodeIndexOutlined /> },
                { label: 'ABox 实例', value: 'ABox', icon: <DatabaseOutlined /> },
              ]}
              style={{ background: '#1e293b' }} />
          </div>

          <GraphView elements={viewMode === 'TBox' ? tboxElements : aboxElements}
            viewMode={viewMode} height={560} />

          <div className="graph-stats">
            <Tag color={viewMode === 'TBox' ? 'blue' : 'green'}>
              {viewMode === 'TBox' ? '本体类型' : '实例'}
              {' '}{viewMode === 'TBox' ? tbox?.entity_types?.length ?? 0 : graph?.node_count ?? 0}
            </Tag>
            <Tag color="purple">关系 {viewMode === 'TBox'
              ? (tbox ? Object.values(tbox.adjacency || {}).reduce((s, v) => s + v.length, 0) : 0)
              : graph?.edge_count ?? 0}</Tag>
            <span style={{ color: '#64748b', fontSize: 12 }}>悬停节点查看属性 | 滚轮缩放 | 新对话按钮开始新会话</span>
          </div>
        </div>
      </div>
    </div>
  )
}

function getDomainMethods(entityType) {
  const map = {
    Warehouse: ['get_total_capacity', 'get_utilization_rate'],
    Zone: ['is_full'],
    Location: ['is_available', 'lock', 'unlock'],
    Product: ['is_low_stock'],
    ProductionPlan: ['is_affected_by'],
    MaterialRequirement: ['get_shortage', 'is_urgent'],
    InboundOrder: ['confirm', 'close'],
    InboundItem: ['validate_qty'],
    Inventory: ['reserve', 'release', 'increase', 'decrease'],
    Batch: ['is_expired', 'get_remaining_days'],
    OutboundOrder: ['confirm'],
    OutboundItem: ['pick', 'ship'],
    TransferOrder: ['execute'],
    CheckItem: ['confirm_diff'],
    Shipment: ['confirm_delivery'],
    Alert: ['resolve'],
    User: ['has_permission'],
    ProductCategory: ['get_full_path'],
  }
  return map[entityType] || []
}
