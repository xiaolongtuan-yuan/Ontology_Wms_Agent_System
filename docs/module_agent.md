# 模块 4：agent — LangGraph 推理引擎

## 概述

Agent 模块是整个系统的智能核心，基于 LangGraph 构建 5 节点流水线，实现从自然语言查询到多跳推理结果的全链路自动化。

## 文件结构

```
agent/
├── __init__.py   # 模块导出
├── state.py      # AgentState 类型定义
├── nodes.py      # 5 个 LangGraph 节点实现
└── graph.py      # StateGraph 组装 + WMSAgent 封装
```

## 5 节点流水线

```
用户查询
  │
  ▼
┌──────────────────────┐
│ Node 1: 意图识别      │  关键词规则 + DeepSeek 分类
│ → intent, goals      │  映射到 TBox 实体类型
└──────┬───────────────┘
       ▼
┌──────────────────────┐
│ Node 2: 实体抽取      │  正则匹配 (S-\d+, P-\d+, PP-\d+)
│ → anchor_entity      │  ABox 验证实体存在
└──────┬───────────────┘
       ▼
┌──────────────────────┐
│ Node 3: 路径规划      │  TBoxLoader.best_path()
│ → planned_path       │  偏好经过 InboundOrder/BOM
└──────┬───────────────┘
       ▼
┌──────────────────────┐
│ Node 4: 查询执行      │  GraphStore.match_path()
│ → query_results      │  逐跳 ABox 查询
└──────┬───────────────┘
       ▼
┌──────────────────────┐
│ Node 5: 结果综合      │  规则引擎 + DeepSeek
│ → final_answer       │  生成答案与建议
└──────────────────────┘
```

## WMSAgent API

```python
agent = WMSAgent()  # 自动初始化 tbox + graph_store + seed data

# 查询
result = agent.query("供应商 S-1024 的物料延迟了，会影响下周生产吗？")

# 结果结构
{
    "intent": "查询生产计划与物料需求 | 影响分析",
    "goal_keywords": ["ProductionPlan", "MaterialRequirement", ...],
    "anchor_entity_type": "Supplier",
    "anchor_entity_key": "Supplier:1024",
    "planned_path": [...],      # TBox 规划的路径步骤
    "path_description": "Supplier → ... → ProductionPlan",
    "query_results": [...],     # ABox 逐跳查询结果
    "path_status": "complete",
    "final_answer": "检测到...",
    "recommendations": ["建议1", "建议2"],
    "confidence": 0.85,
    "reasoning_steps": [...]    # 完整推理追踪
}
```

## 关键设计决策

### 1. 规则优先 + LLM 兜底
意图识别使用关键词规则（延迟→ProductionPlan+InboundOrder），规则覆盖不到时调用 DeepSeek。结果综合同样：规则引擎生成基线答案，LLM 增强。

### 2. 推理追踪
每一步节点都追加 `reasoning_steps`，方便前端实时展示推理过程。使用 `Annotated[List[str], operator.add]` 实现自动累加。

### 3. 无 LLM 可用时降级
如果 DEEPSEEK_API_KEY 未设置，Agent 使用纯规则引擎工作，仍然可以完成基本的查询和推荐。

## 测试结果

```
测试结果: 17/17 通过, 0 失败
🎉 agent 模块全部通过！
```

验证场景：
- 供应商延迟影响生产（完整 5 跳推理）
- 库存查询
- 信息查询（跳过路径规划）
- 生产计划查询

## 依赖

| 依赖 | 用途 |
|------|------|
| langgraph | StateGraph 流水线编排 |
| openai | DeepSeek API 调用 |
| graph.tbox | TBox 路径规划 |
| graph.graph_store | ABox 查询 |
| domain.models | 种子数据生成 |
