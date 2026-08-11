import axios from 'axios'

// 统一 API 客户端 — 通过 Vite 代理访问后端 8501
const http = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// Agent 查询专用客户端（更长超时，因为 ReAct 多轮推理耗时长）
const queryHttp = axios.create({
  baseURL: '/api',
  timeout: 120000,
})

// ── 健康检查 ──
export async function fetchHealth() {
  const { data } = await http.get('/health')
  return data
}

// ── TBox 本体结构（邻接表）──
export async function fetchTBox() {
  const { data } = await http.get('/tbox')
  return data
}

// ── ABox 实例图 ──
export async function fetchGraph() {
  const { data } = await http.get('/graph')
  return data
}

// ── 实例列表（可按类型过滤）──
export async function fetchInstances(type = '') {
  const { data } = await http.get('/instances', { params: type ? { type } : {} })
  return data
}

// ── 单实例详情 ──
export async function fetchInstance(key) {
  const { data } = await http.get(`/instance/${encodeURIComponent(key)}`)
  return data
}

// ── Agent 多跳推理查询 ──
export async function queryAgent(query) {
  const { data } = await queryHttp.post('/query', { query })
  return data
}
