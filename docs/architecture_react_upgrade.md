# WMS Agent 架构升级方案：从"固定流水线"到"图驱动 ReAct Agent"

> 版本：v0.1（设计稿）
> 日期：2026-08-07
> 状态：待评审

---

## 1. 背景与目标

当前 Agent 是 **5 节点固定流水线**（意图识别 → 实体抽取 → 路径规划 → 查询执行 → 结果综合），存在三个结构性局限：

1. **控制流单一**：一次跑完，无法根据中间结果调整策略；
2. **检索能力弱**：只支持"锚点驱动单路径"查询，实体抽取失败即全链路失败；
3. **输出是文字**：返回的是答案字符串，没有可复用的结构化推理轨迹。

目标架构：**图驱动的 ReAct Agent**

- 通过 **TBox 元数据**（实体类型/关系类型/邻接结构）自由检索 ABox 全部节点（模糊 + 准确）；
- 获取系统运行态数据与对象，**观察与思考**后根据目标制定下一步计划并执行；
- 在 ABox 图谱上**扩散式游走**：多起点、沿多条边并行扩展；
- 最终返回**有轨迹的推理图**（nodes + edges + 动作时序 + 证据链）。

---

## 2. 现状 vs 目标：四层差距

| 维度 | 现状（固定流水线） | 目标（图驱动 ReAct） |
|------|-------------------|---------------------|
| 控制流 | 单向 5 节点线性流水线，一次跑完 | Thought → Action → Observation 循环，可多轮迭代 |
| 检索方式 | 正则/关键词 → 单锚点 → 单路径 match_path | 基于 TBox 元数据自由检索（精确 + 模糊），访问任意节点 |
| 推理形态 | 单链路（锚点出发一条路径） | 多起点、多边并行扩散，返回推理图 |
| 输出 | 文字答案 + 文字步骤 | 文字答案 + 结构化轨迹图（节点/边/时序/动作标注） |

---

## 3. 目标架构总览

```
                    ┌────────────────────────────────────────────┐
                    │           ReAct 主循环 (LangGraph)           │
                    │                                              │
  user_query ──►    │  Thought → Action → Observation → ...        │──► final_answer
                    │      ↑                        │              │      + trajectory_graph
                    │      └────────────◄───────────┘              │
                    └──────────────────────┬───────────────────────┘
                                           │ 调用（工具执行）
                                           ▼
                    ┌────────────────────────────────────────────┐
                    │           ABox 游走引擎 (Traversal)          │
                    │  · 精确检索  get_entity / search(字段==值)   │
                    │  · 模糊检索  search_fuzzy(name/code 子串)     │
                    │  · 扩散遍历  expand(key, rels, depth) 多边扇出 │
                    │  · 轨迹记录  visited / 每步动作 / 时序 / 证据   │
                    └────────────────────────────────────────────┘
                                           ▲
                    TBox 元数据（26类型/30关系/邻接表）→ 工具 Schema
```

四个新增/改造层次：

### 3.1 TBox 元数据 → 工具 Schema（Agent 的"工具箱说明书"）

把 TBox 的 26 实体类型、30 关系类型、邻接表转成 ReAct 工具描述（tool schema），Agent 第一步读取后就知道"我能查什么、怎么走"：

```json
{
  "types": ["Supplier", "Product", "InboundOrder", "ProductionPlan", "..."],
  "relations": ["SUPPLIES", "RECEIVED_AT", "HAS_REQUIREMENT", "..."],
  "adjacency": {"Supplier": [{"to": "Product", "rel": "SUPPLIES"}, "..."], "..."}
}
```

### 3.2 ABox 游走引擎（新增 `graph/traversal.py`）

| 工具 | 语义 | 说明 |
|------|------|------|
| `list_types()` | 读 TBox | 返回全部实体类型/关系类型/邻接（元数据） |
| `get_entity(key)` | 精确取点 | 按 instance_key 取节点属性（含枚举状态） |
| `search_instances(type, field, value)` | 精确检索 | 属性等值过滤（如 status=延迟） |
| `search_fuzzy(text)` | 模糊检索 | name/code 子串 + 相似度匹配，多类型召回 |
| `expand(key, rels?, depth=1)` | 扩散游走 | 从节点沿指定关系集合向外扩展 1 跳，返回邻居+边 |
| `inspect()` | 证据汇总 | 查看已访问节点/边/证据，辅助思考 |

### 3.3 ReAct 循环（重构 `agent/`）

LangGraph 循环边承载：`thought → action → observe → (条件) → end`。

**AgentState（扩展）**：

```python
class AgentState(TypedDict):
    user_query: str
    goal: str                        # 解析后的目标描述
    tbox_meta: dict                  # 元数据（只读）
    visited_nodes: set               # 已访问节点（防环）
    visited_edges: set               # 已访问边
    frontier: list                   # 扩散边界队列（支持多起点）
    evidence: list                   # 已收集事实（含来源动作）
    trajectory: dict                 # 轨迹图 {nodes, edges, steps}
    steps: list                      # 每步 {thought, action, observation}
    step_budget: int                 # 最大步数预算
    final_answer: str
    confidence: float
```

**循环规则**：
- **Thought**：LLM 或规则引擎根据 evidence + tbox_meta 决定下一步动作；
- **Action**：调用工具（function calling / 规则引擎）；
- **Observation**：工具返回的结构化结果，追加到 evidence，更新轨迹图；
- **终止**：目标证据齐（如已定位 ProductionPlan 且 status=延迟）→ `finish(answer, confidence)`；或 frontier 耗尽 / 步数预算耗尽。

**无 Key 降级**：规则引擎版 ReAct——用意图关键词驱动启发式动作序列（先 list_types → 再按目标扩散），同样能完成多轮循环，保证系统无 LLM Key 也能全功能运行。

### 3.4 轨迹图（Trajectory Graph）

每次工具调用都记录：动作类型、输入节点、输出节点/边、时间步、观察摘要。返回结构：

```json
{
  "nodes": [
    {"key": "Supplier:1024", "type": "Supplier", "visit_step": 0, "role": "start"},
    {"key": "Product:88", "type": "Product", "visit_step": 1, "role": "expanded"}
  ],
  "edges": [
    {"from": "Supplier:1024", "to": "Product:88", "rel": "SUPPLIES", "step": 1}
  ],
  "steps": [
    {"step": 1, "thought": "…", "action": "expand(Supplier:1024, [SUPPLIES])",
     "observation": "发现 2 个产品：P-88, P-99"}
  ],
  "answer": "…", "confidence": 0.85
}
```

前端 Cytoscape 渲染：节点按访问时序着色（起点→第1轮→第2轮…），边标注动作序号，侧栏步骤时间线。

---

## 4. 扩散式推理设计（核心）

### 4.1 为什么扩散优于单链路

- 单链路 `match_path` 只**验证一条**假设路径：如果偏好设置不当（如带 InboundOrder 偏好），简单查询也会走偏甚至断裂；
- 扩散式从**多起点并行扇出**，能发现**多重影响**：例如 S-1024 → SUPPLIES → {P-88, P-99} → 各自影响 {PP-001, PP-002}，信息完整、可交叉验证；
- 轨迹图天然是扩散过程的产物，前端可视化价值更高。

### 4.2 扩散算法骨架

```
frontier = 初始锚点集合（可多个）
visited = set(frontier)
trajectory = {nodes: frontier, edges: [], steps: []}
while frontier 非空 and step < budget:
    node = frontier.pop(0)                    # BFS 风格，或按 Agent 思考选取
    rels  = Agent 思考选定的关系集合（或全部出边）
    neighbors = graph_store.expand(node, rels)
    for nb in neighbors:
        if nb.key not in visited:
            visited.add(nb.key)
            frontier.append(nb)
            记录 trajectory.nodes / trajectory.edges / steps
```

### 4.3 防搜索爆炸（关键约束）

| 约束 | 默认值 | 说明 |
|------|--------|------|
| 最大步数预算 | 8 | 每步 = 一次工具调用 |
| 扩散深度上限 | 4 | 防止无限游走 |
| 每轮扩展节点上限 | 5 | 限制单轮扇出量 |
| 关系类型过滤 | Agent 选定 | 不全扇出，只走目标方向 |
| visited 去重 | 必须 | 防环 |

### 4.4 ReAct 示例（"供应商 S-1024 延迟影响生产吗"）

```
Thought 1: 目标是判断 S-1024 延迟对生产的影响。先看 TBox 元数据。
Action 1: list_types()
Observe 1: 26 类型；Supplier─SUPPLIES→Product；Product─…→ProductionPlan

Thought 2: 从 S-1024 沿 SUPPLIES 扩散，找它供应的产品。
Action 2: expand(Supplier:1024, [SUPPLIES])
Observe 2: → Product:88, Product:99

Thought 3: 检查这些产品的入库与生产计划关联（含延迟状态）。
Action 3: expand(Product:88, [OF_PRODUCT, REQUIRES, HAS_REQUIREMENT], depth=2)
Observe 3: → InboundItem(status=延迟) → InboundOrder(status=延迟)
           → MaterialRequirement(缺料150) → ProductionPlan(PP-001)

Thought 4: 证据齐：延迟→缺料→影响 PP-001。作答。
Action 4: finish("供应商 S-1024 延迟导致 PP-001 缺料风险…", confidence=0.85)
```

---

## 5. 实施阶段

| 阶段 | 内容 | 产出 |
|------|------|------|
| **Phase 1** | `graph/traversal.py` 游走引擎：精确/模糊检索 + 扩散遍历 + 轨迹记录 | 模块 + 单测（~15 用例） |
| **Phase 2** | `agent/tools.py` 工具层：tool schema + 执行器（对接 traversal + tbox） | 模块 + 单测（~10 用例） |
| **Phase 3** | 重构 `agent/` 为 ReAct 循环：LangGraph 条件循环 + 规则引擎降级；保留旧流水线接口兼容 | agent 测试升级（含扩散场景） |
| **Phase 4** | API 返回 trajectory_graph；前端 Cytoscape 轨迹渲染（时序着色 + 步骤时间线） | API/前端测试 |
| **Phase 5** | 全量回归（199+）+ 新增扩散场景用例 | 全绿 |

---

## 6. 待决策项（需用户确认）

1. **兼容策略**：旧 5 节点流水线是保留为"快速路径"（简单查询走聚合，复杂走 ReAct），还是全部统一到 ReAct？
2. **扩散预算**：默认 8 步 / 深度 4 / 每轮 5 节点是否合适？（影响搜索成本与回答质量）
3. **模糊检索强度**：子串匹配（零依赖）还是引入向量相似度（需 embedding 依赖）？
4. **LLM 与规则引擎分工**：Thought 决策用 LLM（function calling），无 Key 时规则引擎启发式；是否需要前端切换开关？
