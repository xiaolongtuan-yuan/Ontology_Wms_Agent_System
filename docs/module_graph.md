# 模块 3：graph — 图数据库层

## 概述

图数据库层是 TBox（术语）与 ABox（实例）的桥梁。它包含三个核心组件：
1. **TBoxLoader**：从 UML 类图元数据构建邻接表，支撑 Agent 的 BFS 路径规划
2. **GraphStore**：NetworkX 图存储（Neo4j 轻量替代），支持实例同步与 Cypher 风格查询
3. **Seed Generator**：生成完整仓储物流场景数据（42 实体 + 47 关系）

## 文件结构

```
graph/
├── __init__.py       # 模块导出
├── tbox.py           # TBox 邻接表 + BFS 路径规划引擎
├── graph_store.py    # NetworkX 图存储（模拟 Neo4j）
└── seed.py           # 种子数据生成器
```

## TBoxLoader — 路径规划引擎

### 邻接表定义（50+ 条边）

邻接表直接来源于 UML v2 类图中的每一条关联线：

```
Supplier ──SUPPLIES──▶ Product
Supplier ←FROM_SUPPLIER── InboundOrder
InboundOrder ──CONTAINS──▶ InboundItem
InboundItem ──OF_PRODUCT──▶ Product
Product ←BOM_PARENT── Product        ← 自反关系
Product ←REQUIRES── MaterialRequirement
MaterialRequirement ←HAS_REQUIREMENT── ProductionPlan
...
```

### 三种路径搜索策略

| 方法 | 策略 | 用途 |
|------|------|------|
| `bfs_path()` | 最短路径，提前终止 | 快速查询 |
| `all_paths()` | 收集所有路径（≤max_depth） | 分析所有可能性 |
| `best_path()` | 按偏好节点评分，选最佳 | Agent 推理用 |

### best_path 工作示例

输入：`start=Supplier, goal=ProductionPlan, prefer_through=[InboundOrder, BOM]`

结果（20 条候选路径中评出最佳）：
```
Supplier ←FROM_SUPPLIER── InboundOrder ──CONTAINS──▶ InboundItem 
  ──OF_PRODUCT──▶ Product ←REQUIRES── MaterialRequirement 
  ←HAS_REQUIREMENT── ProductionPlan
```

5 跳路径，经过 InboundOrder 和 MaterialRequirement，完整覆盖延迟→缺料→产能的推理链。

## GraphStore — 图存储

### 核心 API

```python
store = GraphStore()

# 同步（CDC 风格）
store.sync_entity(entity)
store.sync_relation(src, tgt, "SUPPLIES")
store.bulk_sync(entities, relations)

# 查询
store.query("Supplier", {"supplier_code": "S-1024"})  # 属性过滤
store.get_related("Supplier:1024", "FROM_SUPPLIER")   # 关系查询

# 多跳路径匹配
results = store.match_path(tbox_path, "Supplier:1024")  # TBox路径→ABox查询
```

### match_path 算法

对 TBox 路径的每一跳，在 ABox 中查找匹配的边：
1. 从 `current_key` 出发查找 `out_edges`，匹配 `rel_type`
2. 若正向无边，尝试 `in_edges`（反向匹配）
3. 找不到匹配边时标记 `no_match`（路径断裂）

## Seed Data — 种子数据

生成完整的 "供应商延迟影响生产" 场景：

| 实体类型 | 数量 | 示例 |
|----------|------|------|
| Warehouse | 1 | 华东中心仓 |
| Product | 3 | P-88（螺丝）, P-100（成品X） |
| Supplier | 3 | S-1024（华东五金）, S-2056（备用） |
| InboundOrder | 1 | IB-001，DELAYED，延迟 3 天 |
| ProductionPlan | 1 | PP-001，8月11日启动 |
| MaterialRequirement | 1 | 需要 P-88 × 500，已满足 350 |
| BOM | 1 | P-100 : P-88 = 1 : 5 |

## 测试结果

```
测试结果: 30/30 通过, 0 失败
🎉 graph 模块全部通过！
```

关键验证：
- BFS 最短路径（2 跳：Supplier→Product→ProductionPlan）
- all_paths 找到 20 条候选路径
- best_path 正确选择了经过 InboundOrder 的 5 跳路径
- ABox 查询成功追踪到 ProductionPlan PP-001
