# ReAct Agent 改造说明（v3）

> 版本：v3.0 ｜ 日期：2026-08-07
> 状态：✅ 已实现并测试通过（231/231 全绿）

## 1. 改造目标

将原「5 节点固定流水线」Agent 升级为 **ReAct Agent**（Thought → Action → Observation 循环），
以 TBox 元数据为「地图」，自由检索 ABox 图谱，多起点/多边扩散游走，返回带轨迹的推理图。

## 2. 架构变化

| 维度 | 旧（v2） | 新（v3 ReAct） |
|------|----------|----------------|
| 推理方式 | 固定流水线：意图→实体→路径→执行→综合 | LLM 驱动的 Thought→Action→Observation 循环 |
| 无 Key 行为 | 规则引擎降级 | **必须 LLM Key，直接报错（删除降级）** |
| TBox 加载 | 部分关键词硬编码 | 紧凑摘要进 prompt（不完整加载），完整邻接按需 `get_neighbors` |
| 检索能力 | 硬编码正则匹配编码 | `search_fuzzy` 中文别名 + 子串模糊检索（低阈值多召回） |
| 游走方式 | 单链 BFS 路径 | 多起点、多边同时扩散（`expand`），带预算约束 |
| 输出 | 路径 + 结论 | 答案 + **时序轨迹推理图**（前端可着色渲染） |

## 3. 新增/修改文件

| 文件 | 说明 |
|------|------|
| `graph/tbox.py` | **新增** 31 类实体中文别名（`TYPE_ALIASES`）+ 反向索引 `ALIAS_TO_TYPE` + `meta_summary()` 紧凑摘要 |
| `graph/traversal.py` | **新增** ABox 游走引擎：`get_entity` / `get_type_instances` / `search_instances` / `search_fuzzy` / `expand` / 轨迹记录 |
| `agent/tools.py` | **新增** ReAct 工具层：8 个工具（list_types/get_neighbors/get_entity/search/search_fuzzy/expand/inspect/finish）+ function calling schema |
| `agent/react.py` | **新增** ReAct 循环：`ReActAgent`，必须 LLM Key（无 Key 抛错），扩散预算参数化 |
| `agent/graph.py` | **改造** `WMSAgent` 统一走 ReAct，无 Key 返回 config_error |
| `api/server.py` | **改造** `QueryResponse` 增加 `trajectory`/`visited`，query 端点透传 |
| `tests/fake_llm.py` | **新增** 测试替身 LLM（仅测试用，非产品降级） |
| `tests/test_agent.py` | **重写** 为 ReAct 测试（40 项） |
| `tests/test_react_api.py` | **新增** API 层 3 用例测试（20 项） |

## 4. ReAct 循环设计

```
用户问题 + TBox 元数据摘要（紧凑，非完整加载）
        │
        ▼
┌─────────────────────────────────────────┐
│  Thought: LLM 根据目标选择下一步行动      │
│  Action:  调用工具（function calling）    │
│  Observation: 工具返回结果（文本证据）     │
│  ── 证据充分？── 是 ──▶ finish(答案,置信度)│
│        │ 否                            │
│        └── 循环（预算内）                │
└─────────────────────────────────────────┘
        │
        ▼
  最终答案 + reasoning_steps + trajectory(推理图)
```

### 扩散预算参数（可调整，已注释）

```python
DEFAULT_BUDGET = 8      # 最大 ReAct 循环步数（含 finish）
DEFAULT_MAX_DEPTH = 4   # 扩散深度上限：游走最多向外扩几层
DEFAULT_MAX_EXPAND = 5  # 每轮扇出上限：单节点最多扩展几个邻居
```

可通过 `WMSAgent(budget=..., max_depth=..., max_expand=...)` 调整。

## 5. 模糊检索（search_fuzzy）

三级匹配，低阈值多召回（不用 embedding）：
1. **类型级**：查询文本包含 TBox 中文别名（`仓库`→Warehouse、`运单`→Shipment、`螺丝`→Product）
2. **实例级 name/code**：实例名称/编码作为子串出现在查询文本中
3. **滑动窗口**：查询文本 2~8 字窗口命中实例 name

返回按匹配质量排序的候选列表，供 LLM 决策。

## 6. 工具清单（function calling schema）

| 工具 | 作用 |
|------|------|
| `list_types()` | 读取 TBox 元数据摘要（类型+中文别名+出边，不完整加载） |
| `get_neighbors(type)` | 按需获取某类型完整可达关系 |
| `get_entity(key)` | 按 instance_key 精确取点 |
| `search(type, field, value)` | 精确等值检索 / 类型枚举 |
| `search_fuzzy(text)` | 模糊/相似性检索（中文别名+子串） |
| `expand(key, rels, depth)` | 多边扩散游走（深度/扇出预算内） |
| `inspect()` | 查看当前证据与轨迹 |
| `finish(answer, confidence)` | 结束推理 |

## 7. API 测试（3 用例）

通过 FastAPI `/api/query` 验证（注入测试替身 LLM，真实 Key 配置后无需改代码）：

| 用例 | 查询 | 验证点 |
|------|------|--------|
| 1 | 供应商 S-1024 的物料延迟会影响生产吗？ | 多起点/多边扩散（SUPPLIES→InboundOrder→BOM），6 步推理，轨迹含 expand |
| 2 | 有哪些仓库？ | 中文别名"仓库"→Warehouse 类型级命中 → 枚举 |
| 3 | 螺丝还有多少库存？ | 模糊"螺丝"→Product:88 → STOCKS 关系过滤扩散 → 库存 |

## 8. 使用要求

**必须配置 LLM Key**（无 Key 时所有查询返回明确配置错误，不做任何降级）：

```bash
export DEEPSEEK_API_KEY=sk-xxxx
export DEEPSEEK_BASE_URL=https://api.deepseek.com/v1   # 可选，默认值
python run.py --api
```

## 9. 前端配合（后续）

`trajectory` 字段为时序推理图数据（tool/summary/nodes_added/edges_added），
前端 Cytoscape.js 可按时序着色节点与边，展示 ReAct 游走扩散过程（本次未改动前端）。
