# agent/graph.py
"""WMSAgent 封装 — 统一使用 ReAct 循环（全部查询走 Thought/Action/Observation）

架构说明（ReAct 升级后）：
- 旧 5 节点固定流水线（nodes.py 的 identify_intent → extract_entities → plan_path
  → execute_query → synthesize）已不再作为 WMSAgent 的查询路径。
- WMSAgent.query() 内部调用 ReActAgent：以 TBox 元数据为地图，自由检索 ABox 图谱，
  多起点/多边扩散游走，返回带轨迹的推理图。
- 必须配置 LLM Key（DEEPSEEK_API_KEY），无 Key 时给出明确配置错误，不做规则降级。
"""
from __future__ import annotations
from typing import Any, Dict, Optional


class WMSAgent:
    """
    WMS Agent 封装 — 初始化 tbox + graph_store + ReAct Agent。

    用法:
        agent = WMSAgent()                      # 需配置 DEEPSEEK_API_KEY
        result = agent.query("供应商 S-1024 延迟会影响生产吗？")
        print(result["final_answer"])
        print(result["trajectory"])             # 推理图轨迹（时序）
    """

    def __init__(self, tbox=None, graph_store=None, auto_seed=True,
                 llm=None, budget=None, max_depth=None, max_expand=None,
                 raise_on_no_key: bool = False):
        from graph.tbox import TBoxLoader
        from graph.graph_store import GraphStore
        from graph.traversal import TraversalEngine
        from agent.react import ReActAgent, get_llm_client

        self.tbox = tbox or TBoxLoader()
        self.graph_store = graph_store or GraphStore()

        if auto_seed and self.graph_store.node_count() == 0:
            from graph.seed import generate_seed_data
            data = generate_seed_data()
            all_entities = []
            for coll in data["entities"].values():
                all_entities.extend(coll)
            self.graph_store.bulk_sync(all_entities, data["relations"])

        self.traversal = TraversalEngine(self.tbox, self.graph_store)

        # ── 扩散预算参数（可调整，默认 8步/深度4/每轮5节点） ──
        kw = {}
        if budget is not None:
            kw["budget"] = budget
        if max_depth is not None:
            kw["max_depth"] = max_depth
        if max_expand is not None:
            kw["max_expand"] = max_expand

        self._react_error = None
        try:
            self.react = ReActAgent(self.tbox, self.traversal, llm=llm, **kw)
        except RuntimeError as e:
            self.react = None
            self._react_error = str(e)
            if raise_on_no_key:
                raise

    @property
    def ready(self) -> bool:
        """Agent 是否可推理（已配置 LLM Key）"""
        return self.react is not None

    def query(self, user_query: str) -> dict:
        """执行一次 ReAct 推理查询"""
        if self.react is None:
            return {
                "intent": "error",
                "goal_keywords": [],
                "anchor_entity_type": "",
                "anchor_entity_key": "",
                "path_description": "",
                "path_status": "config_error",
                "final_answer": f"⚠️ 配置错误：{self._react_error}",
                "recommendations": ["请设置 DEEPSEEK_API_KEY 环境变量后重启服务。"],
                "confidence": 0.0,
                "reasoning_steps": [],
                "query_results": [],
                "trajectory": [],
                "visited": [],
            }
        return self.react.query(user_query)

    def get_reasoning_trace(self, result: dict) -> str:
        """获取完整的推理追踪"""
        steps = result.get("reasoning_steps", [])
        return "\n".join(steps)
