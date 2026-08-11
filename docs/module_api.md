# 模块 5：api — FastAPI 服务层

## 概述

FastAPI 服务层提供 REST API 和 WebSocket，是前端与 Agent 引擎之间的桥梁。

## 文件结构

```
api/
├── __init__.py   # 模块导出
└── server.py     # FastAPI 应用 + 路由
```

## 端点一览

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/health` | 健康检查 |
| GET | `/api/graph` | 获取完整图数据（节点+边） |
| GET | `/api/tbox` | 获取 TBox 邻接表 |
| GET | `/api/instances` | 列出 ABox 实例（支持 `?entity_type=Supplier` 过滤） |
| GET | `/api/instance/{key}` | 单实例详情 |
| POST | `/api/query` | 执行 Agent 查询 |
| WS | `/ws` | WebSocket 实时推理 |

## 数据流

```
前端 (Streamlit)
  │
  ├── HTTP GET /api/graph ──▶ GraphStore.get_graph() ──▶ 可视化 TBox/ABox
  ├── HTTP GET /api/tbox ───▶ TBoxLoader.adjacency ──▶ 可视化本体
  ├── HTTP POST /api/query ──▶ WMSAgent.query() ────▶ 推理结果
  └── WebSocket /ws ─────────▶ 实时推理流
```

## 关键设计

### 1. 延迟初始化
Agent 实例使用懒加载（`get_agent()`），首次请求时才初始化，避免启动时的冷启动延迟。

### 2. CORS 全开放
开发阶段允许所有来源访问，生产环境应限制域名。

### 3. WebSocket 双向通信
支持 `action: query` 查询和 `action: ping` 心跳，可用于实时推理步骤推送。

## 测试结果

```
测试结果: 25/25 通过, 0 失败
🎉 api 模块全部通过！
```

验证端点：
- 健康检查
- TBox 26 种实体类型
- 图数据 41 节点 + 47 边
- 实例列表 + 类型过滤
- 单实例详情 + 404 处理
- Agent 完整查询（5 推理步骤）
