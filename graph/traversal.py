# graph/traversal.py
"""ABox 游走引擎 — ReAct Agent 的检索 / 扩散 / 轨迹记录层

设计目标（对应 ReAct 改造需求）：
1. 模糊检索：TBox 中文别名 → 类型级命中 + 实例 name/code 子串匹配（低阈值多召回，不用 embedding）
2. 扩散游走：从起点沿多条边同时向外扩散（不是单链游走），受深度/扇出预算约束
3. 轨迹记录：每一步检索/扩散都写入 trajectory，供前端按时序着色渲染推理图
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional

from .tbox import TBoxLoader, ALIAS_TO_TYPE, TYPE_ALIASES
from .graph_store import GraphStore


class TraversalEngine:
    """ABox 游走引擎"""

    def __init__(self, tbox: TBoxLoader, store: GraphStore,
                 max_depth: int = 4, max_expand: int = 5):
        self.tbox = tbox
        self.store = store
        # ── 扩散预算参数（可调整，先保留默认值） ──
        self.max_depth: int = max_depth     # 扩散深度上限：游走最多向外扩几层
        self.max_expand: int = max_expand   # 每轮扇出上限：单节点最多扩展几个邻居
        self.trajectory: List[dict] = []    # 游走轨迹（时序步骤）
        self.visited: set = set()           # 已访问节点集合

    # ==================== 轨迹 ====================

    def reset_trajectory(self):
        self.trajectory.clear()
        self.visited.clear()

    def _log(self, tool: str, args: dict, summary: str, nodes: int = 0, edges: int = 0):
        self.trajectory.append({
            "step": len(self.trajectory) + 1,
            "tool": tool,
            "args": args,
            "summary": summary,
            "nodes_added": nodes,
            "edges_added": edges,
        })

    # ==================== 基础检索 ====================

    def _node_to_dict(self, key: str) -> Optional[Dict[str, Any]]:
        """将图中节点转成可序列化 dict"""
        g = self.store.get_graph()
        if not g.has_node(key):
            return None
        attrs = dict(g.nodes[key])
        return {
            "key": attrs.get("instance_key", key),
            "entity_type": attrs.get("entity_type", "Unknown"),
            "properties": attrs,
        }

    def get_entity(self, key: str) -> Optional[Dict[str, Any]]:
        """精确取点：按 instance_key 获取单实例"""
        node = self._node_to_dict(key)
        if node:
            self.visited.add(key)
        return node

    def get_type_instances(self, entity_type: str) -> List[Dict[str, Any]]:
        """按 TBox 类型枚举 ABox 全部实例（O(1) 类型索引）"""
        results = []
        keys = self.store.get_keys_by_type(entity_type)
        for key in keys:
            self.visited.add(key)
            attrs = dict(self.store.get_graph().nodes[key])
            results.append({
                "key": key,
                "entity_type": entity_type,
                "properties": attrs,
            })
        return results

    def search_instances(self, entity_type: str, field: str,
                         value: Any) -> List[Dict[str, Any]]:
        """精确等值检索：按类型+字段过滤（O(1) 类型索引）"""
        results = []
        keys = self.store.get_keys_by_type(entity_type)
        g = self.store.get_graph()
        for key in keys:
            attrs = dict(g.nodes[key])
            stored = attrs.get(field)
            if stored is None:
                continue
            if self._values_match(stored, value):
                results.append({
                    "key": key,
                    "entity_type": entity_type,
                    "properties": attrs,
                })
        return results

    @staticmethod
    def _values_match(stored: Any, query: Any) -> bool:
        """宽松匹配：支持 LLM 字符串与图中 int/float 的自动类型转换"""
        if stored == query:
            return True
        if isinstance(query, str):
            try:
                if isinstance(stored, bool):
                    return query.lower() in ("true", "1") if stored else query.lower() in ("false", "0")
                if isinstance(stored, int) and int(query) == stored:
                    return True
                if isinstance(stored, float) and float(query) == stored:
                    return True
            except (ValueError, TypeError):
                pass
            return str(stored) == query or str(stored).lower() == query.lower()
        return False

    # ==================== 模糊 / 相似性检索 ====================

    def _query_windows(self, text: str, min_len: int = 2, max_len: int = 8) -> List[str]:
        """对查询文本切滑动窗口（用于实例级子串匹配，低阈值多召回）"""
        text = text.strip()
        if not text:
            return []
        windows = []
        for L in range(min(min_len, len(text)), min(max_len, len(text)) + 1):
            for i in range(0, len(text) - L + 1):
                windows.append(text[i:i + L])
        return windows

    def search_fuzzy(self, text: str, topk: int = 10) -> List[Dict[str, Any]]:
        """
        模糊 / 相似性检索（低阈值、多召回，面向中文用户）：
        1. 类型级命中：查询文本包含 TBox 中文别名 → 返回该类型全部实例
        2. 实例级命中：实例 name/code 作为子串出现在查询文本中
        3. 实例级命中：查询文本的滑动窗口命中实例 name（2~8 字窗口）
        返回按「匹配质量」排序的去重结果。
        """
        text = text.strip()
        if not text:
            return []
        text_lower = text.lower()
        results: List[Dict[str, Any]] = []
        seen_keys = set()

        # ── ① 类型级命中（别名反向索引） ──
        hit_types = []
        for alias, etype in ALIAS_TO_TYPE.items():
            if alias and alias in text:
                hit_types.append(etype)
        for etype in dict.fromkeys(hit_types):
            for inst in self.get_type_instances(etype):
                if inst["key"] in seen_keys:
                    continue
                seen_keys.add(inst["key"])
                inst["match_type"] = "alias"
                inst["matched_alias"] = etype
                inst["score"] = 0.9
                results.append(inst)

        # ── ② 实例级：name/code 子串出现在查询文本中（完整包含） ──
        g = self.store.get_graph()
        for node, attrs in g.nodes(data=True):
            key = attrs.get("instance_key", node)
            if key in seen_keys:
                continue
            name = str(attrs.get("name", "")).strip()
            code = str(attrs.get("instance_key", node))
            if name and name in text:
                seen_keys.add(key)
                results.append({
                    "key": key,
                    "entity_type": attrs.get("entity_type", "Unknown"),
                    "properties": dict(attrs),
                    "match_type": "name_substr",
                    "matched_name": name,
                    "score": 0.8 + min(len(name), 10) * 0.01,
                })
            elif code and code in text_lower:
                seen_keys.add(key)
                results.append({
                    "key": key,
                    "entity_type": attrs.get("entity_type", "Unknown"),
                    "properties": dict(attrs),
                    "match_type": "code_substr",
                    "matched_code": code,
                    "score": 0.85,
                })

        # ── ③ 实例级：查询文本滑动窗口命中实例 name（低阈值多召回） ──
        if len(results) < topk:
            windows = self._query_windows(text)
            # 按窗口长度降序（长窗口匹配更精确），且排除纯别名/噪声词
            windows.sort(key=len, reverse=True)
            for w in windows:
                if len(results) >= topk:
                    break
                if w in TYPE_ALIASES.get("Inventory", []) or w in ALIAS_TO_TYPE:
                    continue  # 跳过别名词本身（如"库存"），避免噪声命中
                for node, attrs in g.nodes(data=True):
                    if len(results) >= topk:
                        break
                    key = attrs.get("instance_key", node)
                    if key in seen_keys:
                        continue
                    name = str(attrs.get("name", ""))
                    if w and w in name:
                        seen_keys.add(key)
                        results.append({
                            "key": key,
                            "entity_type": attrs.get("entity_type", "Unknown"),
                            "properties": dict(attrs),
                            "match_type": "window_substr",
                            "matched_window": w,
                            "score": 0.5 + len(w) * 0.05,
                        })

        results.sort(key=lambda r: r.get("score", 0), reverse=True)
        return results[:topk]

    # ==================== 邻居 / 扩散 ====================

    def neighbors_of(self, key: str, rels: Optional[List[str]] = None,
                     direction: str = "both") -> List[Dict[str, Any]]:
        """获取单节点的邻居（含边信息），rels 过滤关系类型"""
        g = self.store.get_graph()
        if not g.has_node(key):
            return []
        out = []
        seen = set()

        def _scan(cands, direction_flag):
            for n in cands:
                if n in seen:
                    continue
                if direction_flag == "out":
                    edge_data = dict(g.edges[key, n]) if g.has_edge(key, n) else {}
                else:
                    edge_data = dict(g.edges[n, key]) if g.has_edge(n, key) else {}
                ed_rel = edge_data.get("rel_type") or ""
                if rels and ed_rel not in rels:
                    continue
                seen.add(n)
                attrs = dict(g.nodes[n])
                out.append({
                    "key": attrs.get("instance_key", n),
                    "entity_type": attrs.get("entity_type", "Unknown"),
                    "node": {
                        "key": attrs.get("instance_key", n),
                        "entity_type": attrs.get("entity_type", "Unknown"),
                        "properties": attrs,
                    },
                    "rel": ed_rel,
                    "direction": direction_flag,
                })

        if direction in ("out", "both"):
            _scan(list(g.successors(key)), "out")
        if direction in ("in", "both"):
            _scan(list(g.predecessors(key)), "in")
        return out

    def expand(self, key: str, rels: Optional[List[str]] = None,
               depth: int = 1) -> Dict[str, Any]:
        """
        扩散游走：从 key 出发，沿多条边同时向外扩散 depth 层。
        - 每层从当前波前节点的所有邻居中扩展，扇出上限 self.max_expand
        - 深度上限 self.max_depth（预算参数）
        - 返回 {root, nodes, edges, depth} 扩散子图
        """
        depth = max(1, min(int(depth), self.max_depth))
        if not self.store.get_graph().has_node(key):
            return {"root": key, "nodes": [], "edges": [], "depth": 0}

        nodes: Dict[str, Dict[str, Any]] = {key: self._node_to_dict(key)}
        edges: List[Dict[str, Any]] = []
        visited = {key}
        wave = [key]

        for _d in range(depth):
            next_wave = []
            for k in wave:
                nbs = self.neighbors_of(k, rels)
                for nb in nbs[:self.max_expand]:
                    eid = f"{k}|{nb['key']}|{nb['rel']}"
                    if eid in {e["id"] for e in edges}:
                        continue
                    edges.append({
                        "id": eid,
                        "from": k,
                        "to": nb["key"],
                        "rel": nb["rel"],
                        "label": nb["rel"],
                        "direction": nb["direction"],
                    })
                    nodes.setdefault(nb["key"], nb["node"])
                    if nb["key"] not in visited:
                        visited.add(nb["key"])
                        next_wave.append(nb["key"])
            wave = next_wave
            if not wave:
                break

        self.visited.update(visited)
        return {
            "root": key,
            "nodes": list(nodes.values()),
            "edges": edges,
            "depth": depth,
        }

    # ==================== 顶层语义封装 ====================

    def anchor_search(self, text: str) -> List[Dict[str, Any]]:
        """锚点检索：先类型级（别名），再实例级（模糊），返回候选锚点"""
        hits = self.search_fuzzy(text, topk=5)
        self._log("anchor_search", {"text": text},
                  f"锚点候选 {len(hits)} 个: " +
                  ", ".join(h.get("key", "?") for h in hits[:5]))
        return hits
