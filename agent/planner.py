# agent/planner.py
"""TBox 预规划引擎 — 查询前基于 TBox 元数据计算推理导航地图

设计目标：
1. 从用户查询中提取锚点类型（Anchor Types）和目标类型（Goal Types）
2. 利用 TBox BFS/all_paths 计算从锚点到目标的所有候选路径
3. 生成紧凑的「推理导航地图」注入 LLM 上下文，引导游走方向
4. 地图不含具体实例键——只告诉 LLM "从 Supplier 出发，沿 SUPPLIES/STOCKS → Product → Inventory 走"
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional, Set
from graph.tbox import TBoxLoader, ALIAS_TO_TYPE


class TBoxPlanner:
    """TBox 规划器：基于查询意图计算相关子图作为 Agent 导航地图"""

    def __init__(self, tbox: TBoxLoader):
        self.tbox = tbox
        self._all_types = set(tbox.entity_types())

    def plan(self, user_query: str, max_depth: int = 5) -> Dict[str, Any]:
        """
        对用户查询进行 TBox 预规划。

        返回:
        {
            "anchors": ["Supplier", "Product"],       # 锚点类型
            "goals": ["Inventory", "ProductionPlan"],  # 目标类型
            "paths": [...],                            # TBox 候选路径
            "map_text": str,                           # 紧凑导航文本（注入 LLM 上下文）
            "relations_of_interest": ["SUPPLIES", "STOCKS"],  # 关键关系
        }
        """
        anchors = self._extract_anchors(user_query)
        goals = self._extract_goals(user_query)
        paths = self._compute_paths(anchors, goals, max_depth)
        map_text = self._render_map(anchors, goals, paths)
        relations_of_interest = self._collect_relations(paths)

        return {
            "anchors": list(anchors),
            "goals": list(goals),
            "paths": paths,
            "map_text": map_text,
            "relations_of_interest": relations_of_interest,
        }

    def _extract_anchors(self, query: str) -> Set[str]:
        """从查询中提取锚点类型（规则：中文别名命中 + 常见锚点模式）"""
        anchors = set()
        for alias, etype in ALIAS_TO_TYPE.items():
            if alias and alias in query:
                anchors.add(etype)
        if not anchors:
            anchors.add("Product")
        return anchors

    def _extract_goals(self, query: str) -> Set[str]:
        """从查询提取目标类型（启发式：库存/生产/物流关键词）"""
        goals = set()

        GOL_KEYWORDS = {
            "库存": ["Inventory", "Location", "Batch"],
            "存放": ["Inventory", "Location"],
            "位置": ["Location", "Zone", "Warehouse"],
            "生产": ["ProductionPlan", "MaterialRequirement", "BOM"],
            "出货": ["OutboundOrder", "Shipment"],
            "发货": ["OutboundOrder", "Shipment"],
            "入库": ["InboundOrder", "PurchaseOrder"],
            "延迟": ["InboundOrder", "ProductionPlan", "Alert"],
            "影响": ["ProductionPlan", "Alert"],
            "质检": ["QualityInspection"],
            "物流": ["Shipment", "Carrier"],
            "运输": ["Shipment", "Carrier"],
            "供应商": ["Supplier", "Product"],
            "订单": ["SalesOrder", "PurchaseOrder", "OutboundOrder", "InboundOrder"],
        }

        for kw, types in GOL_KEYWORDS.items():
            if kw in query:
                goals.update(types)
        if not goals:
            goals.add("Inventory")
        return goals & self._all_types or {"Product"}

    def _compute_paths(self, anchors: Set[str], goals: Set[str],
                       max_depth: int) -> List[Dict[str, Any]]:
        """为每一对 (anchor, goal) 计算 TBox 路径"""
        all_paths = []
        seen = set()
        for anchor in anchors:
            for goal in goals:
                if anchor == goal:
                    continue
                key = f"{anchor}→{goal}"
                if key in seen:
                    continue
                seen.add(key)
                paths = self.tbox.all_paths(anchor, [goal], max_depth=max_depth, max_paths=3)
                best = self.tbox.best_path(anchor, [goal], max_depth=max_depth)
                if best:
                    all_paths.append({
                        "anchor": anchor,
                        "goal": goal,
                        "best_path": best,
                        "desc": self.tbox.describe_path(best),
                        "all_paths_count": len(paths),
                    })
        return all_paths

    def _collect_relations(self, paths: List[Dict]) -> List[str]:
        relations = set()
        for p in paths:
            for step in p.get("best_path", []):
                relations.add(step["rel"])
        return sorted(relations)

    def _render_map(self, anchors: Set[str], goals: Set[str],
                    paths: List[Dict]) -> str:
        """生成紧凑导航地图文本（注入 LLM 上下文）"""
        lines = ["【TBox 导航地图 — 推理路径指南】"]
        lines.append(f"锚点类型: {', '.join(sorted(anchors))}")
        lines.append(f"目标类型: {', '.join(sorted(goals))}")
        lines.append("")

        if not paths:
            lines.append("⚠️ TBox 中未找到锚点到目标的直接路径，请自由检索。")
        else:
            lines.append("候选推理路径:")
            for i, p in enumerate(paths[:6]):
                lines.append(f"  路径{i + 1} ({p['anchor']} → {p['goal']}, {len(p['best_path'])}跳): {p['desc']}")

        relations = self._collect_relations(paths)
        if relations:
            lines.append(f"\n关键关系: {', '.join(relations[:12])}")

        lines.append("\n提示: 沿上述路径扩散游走，优先使用列表中的关键关系。")
        return "\n".join(lines)

    def generate_context_injection(self, user_query: str) -> str:
        """生成注入 LLM 系统 prompt 的规划上下文字段"""
        plan = self.plan(user_query)
        return plan["map_text"]
