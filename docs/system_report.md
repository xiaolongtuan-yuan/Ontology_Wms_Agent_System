# WMS 语义化智能仓储系统 — 技术汇报报告

> 版本：v4.0 ｜ 日期：2026-08-10

---

## 一、系统概述

本系统是一套**基于知识图谱与大语言模型的语义化智能仓储管理平台**，以 TBox（术语本体）+ ABox（实例图谱）双层知识图谱为核心，以 DeepSeek LLM 驱动的 ReAct Agent 为推理引擎，实现对仓储业务数据的**开放式自然语言查询**和**自主化业务操作**。

核心能力可概括为三个层面：

| 层次 | 能力 | 说明 |
|------|------|------|
| **感知层** | 自然语言理解 | 用户用中文自然语言提问，无需学习查询语法 |
| **推理层** | 多跳因果推理 | Agent 在知识图谱中游走，串接 Supply Chain → Delay → BOM → Production 因果链 |
| **执行层** | 自主业务操作 | Agent 可创建订单、修改状态、预留库存，危险操作二次确认 |

---

## 二、系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                     前端 (React + vis-network)               │
│   Dark Theme ｜ Markdown 渲染 ｜ TBox/ABox 图拓扑切换 ｜ 对话侧栏  │
└─────────────────────────────┬───────────────────────────────┘
                              │ REST + WebSocket
┌─────────────────────────────▼───────────────────────────────┐
│                   API 网关 (FastAPI :8501)                   │
│           /api/query ｜ /api/graph ｜ /api/tbox ｜ /ws        │
└─────────────────────────────┬───────────────────────────────┘
                              │
┌─────────────────────────────▼───────────────────────────────┐
│               ReAct Agent (DeepSeek v4-flash)                │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────────┐  │
│  │TBoxPlanner│ │Evidence  │ │Parallel  │ │Write/Execute  │  │
│  │ 预规划引擎 │ │Auditor   │ │Tool Calls│ │工具族         │  │
│  │          │ │证据审计器 │ │并行调用   │ │(创建/更新/操作)│  │
│  └────┬─────┘ └────┬─────┘ └────┬─────┘ └───────┬───────┘  │
│       │             │            │               │          │
│       ▼             ▼            ▼               ▼          │
│  ┌───────────────────────────────────────────────────────┐  │
│  │            ToolRegistry (11 工具)                      │  │
│  │  list_types ｜ get_neighbors ｜ get_entity ｜ search    │  │
│  │  search_fuzzy ｜ expand ｜ inspect ｜ audit ｜ finish   │  │
│  │  create_entity ｜ update_entity ｜ execute_action       │  │
│  └───────────────────────────────────────────────────────┘  │
└─────────────────────────────┬───────────────────────────────┘
                              │
┌─────────────────────────────▼───────────────────────────────┐
│                     双层知识图谱                              │
│  ┌─────────────────────┐  ┌─────────────────────────────┐   │
│  │   TBox 术语本体       │  │   ABox 实例图谱              │   │
│  │   26 实体类型         │  │   41+ 运行时实例              │   │
│  │   30+ 关系定义        │  │   47+ 关系边                 │   │
│  │   126 中文别名        │  │   NetworkX 有向图存储         │   │
│  └─────────────────────┘  └─────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

---

## 三、核心特性

### 3.1 TBox 预规划引擎 — "先看地图再出发"

传统 ReAct Agent 每步"凭感觉"选择下一个工具。本系统在每次查询前**自动运行 TBox 预规划**：

1. 从用户查询中提取**锚点类型**（如 `"供应商延迟"` → Supplier, InboundOrder）
2. 利用 TBox BFS/all_paths 算法计算从锚点到目标的所有候选路径
3. 生成紧凑的**"导航地图"**注入 LLM 上下文

**效果**：Agent 不再盲目试探，而是沿着预计算的供应链路径（Supplier → InboundOrder → Product → BOM → ProductionPlan）定向游走，步骤减少约 30%，置信度提升至 0.90+。

```
示例导航地图：
锚点类型: Supplier, Product
目标类型: ProductionPlan, MaterialRequirement, BOM, InboundOrder

候选推理路径:
  路径1 (Supplier→ProductionPlan, 2跳): Supplier─[SUPPLIES]→Product─[PRODUCES]←ProductionPlan
  路径2 (Supplier→ProductionPlan, 4跳): Supplier←[FROM_SUPPLIER]InboundOrder─[CONTAINS]→InboundItem─[OF_PRODUCT]→Product─[PRODUCES]←ProductionPlan
  ...

关键关系: FROM_SUPPLIER, SUPPLIES, CONTAINS, OF_PRODUCT, PRODUCES, REQUIRES, BOM_PARENT
```

### 3.2 证据完整性审计器 — "客观判断何时停止"

LLM 自主判断"证据充分"是不可靠的。本系统引入**证据审计器**，基于 TBox 计划 vs ABox 实际游走做客观对账：

| 维度 | 权重 | 计算方式 |
|------|------|----------|
| 关系覆盖率 | 50% | 已遍历的关系边 / TBox 规划的必经关系 |
| 类型覆盖率 | 30% | 已命中的目标类型 / 预期目标类型 |
| 访问广度 | 20% | 已访问节点类型数 / 规划类型数 |

完整性 ≥ 0.75 且无缺失关键边时，审计器主动建议 Agent 调用 `finish` 结束推理。同时，`audit` 工具开放给 LLM 主动调用，使停止决策**有据可依**。

### 3.3 并行 Function Calling — "一步走多步的路"

传统 ReAct 每轮只能调用一个工具。本系统启用**并行 function calling**，LLM 可在同一 Thought 下同时执行多个独立操作：

```
#3 [Thought] 需要核实入库单、入库明细、物料需求
  [Action] get_entity("InboundOrder:1")       ← 并行
  [Action] get_entity("InboundItem:1")        ← 并行
  [Action] get_entity("MaterialRequirement:1") ← 并行
  [Action] get_entity("Product:88")           ← 并行
  [Observation] 一步拿到 4 个实体详情
```

**效果**：多锚点查询的推理步数减少 40-60%。

### 3.4 Write / Execute 工具族 — "从看图到动手"

系统支持 Agent 自主执行业务操作，分三个危险等级：

| 等级 | 操作示例 | 行为 |
|------|----------|------|
| Safe | `get_status`, `is_low_stock` | 自动执行，无需确认 |
| Caution | `reserve`, `increase`, `update_entity` | 自动执行，记录审计日志 |
| Dangerous | `cancel`, `close`, `delete` | 先生成 `propose_action`，用户确认后才执行 |

操作审计日志自动记录所有写操作的 timestamp、operation、detail。

### 3.5 双层知识图谱 + O(1) 类型索引

**TBox 层**：26 种仓储实体类型、30+ 关系、126 中文别名，支持从自然语言到图查询的自动映射。

**ABox 层**：NetworkX 有向图存储运行时实例，支持：
- **类型索引**：`entity_type → {node_keys}` O(1) 检索
- **模糊搜索**：中文别名命中 + 子串匹配 + 滑动窗口，低阈值多召回
- **扩散游走**：多边同时扩展，受深度/扇出预算约束

### 3.6 前端可视化

- **vis-network** 图拓扑，TBox/ABox 一键切换
- 节点悬停展示**属性**（name/status/quantity 等）+ **方法**（reserve/cancel/confirm 等）
- Ant Design 暗色主题 + `react-markdown` 渲染 Agent 答案
- 置信度进度条 + 彩色推理步骤时间线

---

## 四、实现原理

### 4.1 ReAct 循环

```
while step <= budget (12):
    ① Thought:  LLM 根据上下文决定下一步（function calling）
    ② Action:   调用 1 个或多个工具（并行执行）
    ③ Observation: 工具返回文本证据，追加到对话历史

    每 4 步注入一次证据审计报告
    倒数第 2 步注入预算警告，强制 LLM 综合证据 finish
```

关键参数：`budget=12`（最大循环步数）、`max_depth=4`（最大扩散深度）、`max_expand=5`（每轮最大扇出）。

### 4.2 工具体系（11 工具）

| 类别 | 工具 | 功能 |
|------|------|------|
| TBox 导航 | `list_types`, `get_neighbors` | 读取术语层元数据 |
| ABox 检索 | `get_entity`, `search`, `search_fuzzy`, `expand` | 模糊搜索、精确查询、扩散游走 |
| 元认知 | `inspect`, `audit` | 查看当前状态、证据完整性审计 |
| 控制 | `finish` | 结束推理，输出答案 |
| 执行 | `create_entity`, `update_entity`, `execute_action` | 创建/更新实体、执行业务操作 |

### 4.3 类型安全搜索

LLM 传入的搜索值始终为字符串，但图中字段可能是 int/float。`search_instances` 内置 `_values_match()` 宽松匹配引擎，自动进行 str ↔ int/float 双向类型转换，消除 0 命中的假阴性。

### 4.4 数据流

```
用户输入 "S-1024 物料延迟会影响生产吗？"
    │
    ▼
TBoxPlanner → 锚点: Supplier/Product  目标: ProductionPlan/MaterialRequirement
    │          候选路径: 8 条，注入导航地图
    ▼
ReAct 循环 (12 步内)
    ├─ Step 1: search(Supplier, supplier_code=S-1024) → Supplier:1024
    ├─ Step 2: expand(Supplier:1024, depth=2) → 发现 SUPPLIES/HAS_PO/FROM_SUPPLIER
    ├─ Step 3: 并行 get_entity(InboundOrder:1, InboundItem:1, MaterialReq:1, Product:88, Product:100, PurchaseOrder:1)
    ├─ Step 4: get_entity(ProductionPlan:1) + expand(ProductionPlan:1) + 审计注入
    ├─ Step 5: search_fuzzy + get_neighbors(Inventory) + expand(Product:88)
    └─ Step 6: finish → 综合分析，置信度 0.92
    │
    ▼
输出: 推理步骤 + 最终答案(中文 Markdown) + 轨迹推理图(vis-network) + 置信度
```

---

## 五、技术栈

| 层次 | 技术 | 说明 |
|------|------|------|
| 语言 | Python 3.14 | 后端核心语言 |
| LLM | DeepSeek v4-flash (OpenAI 兼容) | ReAct 推理决策 |
| Agent 框架 | 自研 ReAct + OpenAI function calling | Thought→Action→Observation |
| 图存储 | NetworkX DiGraph | ABox 实例图 |
| API | FastAPI + WebSocket | REST 接口 + 实时推送 |
| 前端 | React 18 + Vite 5 | SPA 单页应用 |
| 图可视化 | vis-network 9 + vis-data 7 | 悬停属性/方法展示 |
| UI | Ant Design 5 + react-markdown | 暗色主题 + Markdown 渲染 |
| 测试 | 自研 ScriptedLLM 测试替身 | 211 项全通过 |

---

## 六、关键性能指标

| 指标 | 数值 |
|------|------|
| 知识图谱实体类型 | 26 种 |
| 关系定义数 | 30+ |
| 中文别名覆盖 | 126 条 |
| ReAct 最大推理步数 | 12 步 |
| 推理置信度（复杂查询） | 0.85-0.92 |
| 前端构建后体积 | JS 1.2MB, CSS 4.6KB |
| API 查询超时 | 120s |
| 测试覆盖率 | 211/211 全通过 |

---

## 七、后续演进方向

1. **流式推理推送**：WebSocket 实时推送每个 ReAct 步骤，前端逐步渲染推理过程
2. **多轮对话记忆**：保持会话上下文，支持追问 "那供应商 S-2056 呢？"
3. **规则引擎混合**：高频简单查询（如 "列出所有仓库"）走规则引擎直出，跳过 LLM
4. **Embedding 语义检索**：seed_fuzzy 当前用子串匹配，接入 embedding 提升召回精度
5. **TBox 自动发现**：从数据库 schema 自动生成 TBox 邻接表，无需手工编码
