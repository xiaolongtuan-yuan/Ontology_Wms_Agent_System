import { useState } from 'react'
import { Button, Input, Tag, Progress, Empty, Spin, Alert } from 'antd'
import { SendOutlined, ThunderboltOutlined } from '@ant-design/icons'
import { queryAgent } from '../api'

const QUICK_QUERIES = [
  'S-1024 的物料延迟了，会影响生产吗？要不要切换供应商？',
  'P-88 还有多少库存？',
  'PP-001 的生产状态是什么？',
]

// 推理步骤 → 颜色分类
function stepClass(step) {
  if (step.includes('意图')) return 'step-intent'
  if (step.includes('实体')) return 'step-entity'
  if (step.includes('路径')) return 'step-plan'
  if (step.includes('查询')) return 'step-exec'
  return 'step-synth'
}

export default function QueryPanel() {
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)

  async function runQuery(text) {
    const q = (text ?? query).trim()
    if (!q) return
    setLoading(true)
    setError(null)
    try {
      const data = await queryAgent(q)
      setResult(data)
    } catch (e) {
      setError(e?.response?.status === 404
        ? 'API 服务未启动，请先运行: python api/server.py'
        : `查询失败: ${e.message}`)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="panel-card">
      <div className="panel-title">🔍 智能查询</div>

      <Input.TextArea
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="例如: 供应商 S-1024 的物料延迟了，会影响下周生产吗？要不要切换供应商？"
        autoSize={{ minRows: 3, maxRows: 5 }}
        onPressEnter={(e) => { if (e.ctrlKey || e.metaKey) runQuery() }}
      />

      <Button
        type="primary"
        icon={<SendOutlined />}
        block
        style={{ marginTop: 8 }}
        loading={loading}
        onClick={() => runQuery()}
      >
        执行查询
      </Button>

      <div className="quick-btn-row">
        {QUICK_QUERIES.map((qq) => (
          <Button
            key={qq}
            size="small"
            icon={<ThunderboltOutlined />}
            onClick={() => { setQuery(qq); runQuery(qq) }}
          >
            {qq}
          </Button>
        ))}
      </div>

      <div style={{ marginTop: 16, overflowY: 'auto', flex: 1 }}>
        {error && <Alert type="warning" message={error} showIcon />}

        {loading && !result && (
          <div style={{ textAlign: 'center', padding: 40 }}>
            <Spin size="large" />
            <div style={{ color: '#94a3b8', marginTop: 12 }}>Agent 推理中...</div>
          </div>
        )}

        {!loading && !result && !error && (
          <Empty description="输入问题开始推理" style={{ marginTop: 40 }} />
        )}

        {result && (
          <>
            {/* 推理步骤 */}
            <div style={{ fontWeight: 600, color: '#e2e8f0', margin: '10px 0 6px' }}>
              📋 推理过程
            </div>
            {result.reasoning_steps?.map((step, i) => (
              <div key={i} className={`reasoning-step ${stepClass(step)}`}>
                {step}
              </div>
            ))}

            {/* 答案 */}
            <div style={{ fontWeight: 600, color: '#e2e8f0', margin: '10px 0 6px' }}>
              💡 分析结果
            </div>
            <div className="answer-box">{result.final_answer}</div>

            {/* 置信度 */}
            <div style={{ margin: '8px 0' }}>
              <Progress
                percent={Math.round((result.confidence || 0) * 100)}
                size="small"
                format={(p) => `置信度: ${p}%`}
              />
            </div>

            {/* 建议 */}
            {result.recommendations?.length > 0 && (
              <>
                <div style={{ fontWeight: 600, color: '#e2e8f0', margin: '6px 0' }}>
                  📌 建议
                </div>
                {result.recommendations.map((rec, i) => (
                  <Tag key={i} color="gold" style={{ marginBottom: 4 }}>
                    {rec}
                  </Tag>
                ))}
              </>
            )}

            {/* 路径详情 */}
            {result.path_description && (
              <details style={{ marginTop: 12 }}>
                <summary style={{ cursor: 'pointer', color: '#94a3b8' }}>
                  🗺️ 推理路径详情
                </summary>
                <pre style={{
                  background: '#0b1220', color: '#a5f3fc',
                  padding: 10, borderRadius: 6, fontSize: 12,
                  overflowX: 'auto', marginTop: 8,
                }}>
                  {result.path_description}
                </pre>
              </details>
            )}
          </>
        )}
      </div>
    </div>
  )
}
