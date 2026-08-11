# agent/auditor.py
"""证据完整性检查器 — 基于 TBox 计划客观评估 Agent 是否收集了足够证据

设计目标：
1. 对比 TBox 规划路径 vs ABox 实际游走轨迹
2. 计算证据完整性分数 (0.0 ~ 1.0)
3. 识别缺失的关键证据（未覆盖的关系/节点类型）
4. 输出审计报告注入 LLM 上下文，辅助停止决策
"""
from __future__ import annotations
from typing import Any, Dict, List, Set
from graph.tbox import TBoxLoader
from graph.traversal import TraversalEngine


class EvidenceAuditor:
    """证据审计器"""

    def __init__(self, tbox: TBoxLoader, traversal: TraversalEngine):
        self.tbox = tbox
        self.traversal = traversal

    def audit(self, plan: Dict[str, Any]) -> Dict[str, Any]:
        """
        审计当前证据状态。

        返回:
        {
            "completeness": 0.0~1.0,
            "covered_relations": [...],
            "missing_relations": [...],
            "covered_types": [...],
            "missing_types": [...],
            "visited_count": int,
            "audit_text": str,           # 注入 LLM 上下文的审计报告
            "should_stop": bool,
        }
        """
        traj = self.traversal.trajectory
        visited = self.traversal.visited
        paths = plan.get("paths", [])
        anchors = set(plan.get("anchors", []))
        goals = set(plan.get("goals", []))

        # 从 trajectory 中提取已覆盖的关系和节点类型
        covered_relations: Set[str] = set()
        covered_types: Set[str] = set()
        visited_types: Dict[str, int] = {}  # type → count

        for step in traj:
            tool = step.get("tool", "")
            if tool == "expand":
                summary = step.get("summary", "")
                if "关系:" in summary:
                    rels_str = summary.split("关系:")[-1].strip()
                    for r in rels_str.split(","):
                        covered_relations.add(r.strip())

        # 从 visited 节点中提取类型
        g = self.traversal.store.get_graph()
        for key in visited:
            if g.has_node(key):
                etype = g.nodes[key].get("entity_type", "Unknown")
                covered_types.add(etype)
                visited_types[etype] = visited_types.get(etype, 0) + 1

        # 计算缺失
        planned_relations = set()
        planned_types = set()
        for p in paths:
            for step in p.get("best_path", []):
                planned_relations.add(step["rel"])
                planned_types.update([step.get("from", ""), step.get("to", "")])
        planned_types.discard("*")
        planned_types.discard("")

        missing_relations = planned_relations - covered_relations
        missing_types = (goals - covered_types) & planned_types

        # 完整性分数
        rel_score = 1.0 if not planned_relations else \
            len(covered_relations & planned_relations) / len(planned_relations)
        type_score = 1.0 if not planned_types else \
            len(covered_types & planned_types) / len(planned_types)
        visit_bonus = min(len(visited_types) / max(len(planned_types), 1), 1.0) * 0.2
        completeness = min(0.5 * rel_score + 0.3 * type_score + visit_bonus, 1.0)

        should_stop = completeness >= 0.75 and not missing_relations

        audit_text = self._render(
            completeness, covered_relations, missing_relations,
            covered_types, missing_types, visited, should_stop
        )

        return {
            "completeness": round(completeness, 3),
            "covered_relations": sorted(covered_relations),
            "missing_relations": sorted(missing_relations),
            "covered_types": sorted(covered_types),
            "missing_types": sorted(missing_types),
            "visited_count": len(visited),
            "audit_text": audit_text,
            "should_stop": should_stop,
        }

    def _render(self, completeness, covered_rels, missing_rels,
                covered_types, missing_types, visited, should_stop) -> str:
        lines = [f"【证据审计】完整性: {completeness:.0%}"]
        if should_stop:
            lines.append("✅ 证据充分，建议调用 finish 结束。")
        else:
            lines.append("⚠️ 证据不足，建议继续检索。")
        covered_rels_sorted = sorted(covered_rels) if isinstance(covered_rels, set) else covered_rels
        missing_rels_sorted = sorted(missing_rels) if isinstance(missing_rels, set) else missing_rels
        covered_types_sorted = sorted(covered_types) if isinstance(covered_types, set) else covered_types
        missing_types_sorted = sorted(missing_types) if isinstance(missing_types, set) else missing_types
        if covered_rels_sorted:
            lines.append(f"  已覆盖关系: {', '.join(covered_rels_sorted[:8])}")
        if missing_rels_sorted:
            lines.append(f"  ⚠ 缺失关系: {', '.join(missing_rels_sorted)}")
        if covered_types_sorted:
            lines.append(f"  已命中类型: {', '.join(covered_types_sorted[:8])}")
        if missing_types_sorted:
            lines.append(f"  ⚠ 未命中目标类型: {', '.join(missing_types_sorted)}")
        lines.append(f"  已访问节点: {len(visited)}")
        return "\n".join(lines)
