# graph/graph_store.py
"""图存储层 — NetworkX 轻量实现（Neo4j 替代），支持实例同步与 Cypher 风格查询"""
import networkx as nx
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass


@dataclass
class NodeData:
    entity_type: str
    instance_key: str
    properties: Dict[str, Any]


class GraphStore:
    """
    基于 NetworkX 的图存储，模拟 Neo4j 的核心能力：
    - add_node / add_edge：同步领域实体
    - match_path：沿指定关系路径查询节点
    - query：简单属性过滤查询
    """

    def __init__(self):
        self._g = nx.DiGraph()
        self._type_index: Dict[str, set] = {}  # entity_type → {node_key, ...}

    # ── 写操作 ──

    def sync_entity(self, entity) -> str:
        """将领域实体同步到图中（CDC 风格）"""
        key = entity.instance_key
        entity_type = entity.entity_type
        props = entity.to_dict()
        props["entity_type"] = entity_type
        props["instance_key"] = key

        # 维护类型索引
        old_type = None
        if self._g.has_node(key):
            old_type = self._g.nodes[key].get("entity_type")
            if old_type and old_type in self._type_index:
                self._type_index[old_type].discard(key)
            for k, v in props.items():
                self._g.nodes[key][k] = v
        else:
            self._g.add_node(key, **props)

        self._type_index.setdefault(entity_type, set()).add(key)
        return key

    def sync_relation(self, from_entity, to_entity, rel_type: str, **props):
        """同步实体间关系"""
        from_key = from_entity.instance_key
        to_key = to_entity.instance_key

        # 确保两个节点存在
        self.sync_entity(from_entity)
        self.sync_entity(to_entity)

        # 添加或更新边
        if self._g.has_edge(from_key, to_key):
            self._g.edges[from_key, to_key]["rel_type"] = rel_type
            for k, v in props.items():
                self._g.edges[from_key, to_key][k] = v
        else:
            self._g.add_edge(from_key, to_key, rel_type=rel_type, **props)

    def bulk_sync(self, entities: List, relations: List[Tuple[Any, Any, str, dict]] = None):
        """批量同步实体与关系"""
        self._type_index.clear()
        for e in entities:
            self.sync_entity(e)
        if relations:
            for src, tgt, rel, props in relations:
                self.sync_relation(src, tgt, rel, **(props or {}))

    def get_keys_by_type(self, entity_type: str) -> list:
        """O(1) 获取某类型的所有实例键"""
        return list(self._type_index.get(entity_type, set()))

    # ── 读操作 ──

    def match_path(self, path_steps: List[dict], start_key: str) -> List[Dict[str, Any]]:
        """
        沿 TBox 规划的路径，在 ABox 中逐跳查询。
        
        path_steps: TBoxLoader.bfs_path() 的输出
        start_key: 起始节点 instance_key
        
        返回每跳的结果: [{step_index, rel, from_node, to_node}, ...]
        """
        results = []
        current_key = start_key

        for i, step in enumerate(path_steps):
            rel = step["rel"]
            
            # 在图中查找从 current_key 出发、关系为 rel 的边
            candidates = []
            for _, neighbor in self._g.out_edges(current_key):
                edge_data = self._g.edges[current_key, neighbor]
                if edge_data.get("rel_type") == rel:
                    candidates.append({
                        "step": i + 1,
                        "rel": rel,
                        "from_key": current_key,
                        "to_key": neighbor,
                        "to_node": dict(self._g.nodes[neighbor]),
                        "edge_data": dict(edge_data),
                    })
            
            # 也尝试反向边
            if not candidates:
                for pred, _ in self._g.in_edges(current_key):
                    edge_data = self._g.edges[pred, current_key]
                    if edge_data.get("rel_type") == rel:
                        candidates.append({
                            "step": i + 1,
                            "rel": rel,
                            "from_key": current_key,
                            "to_key": pred,
                            "to_node": dict(self._g.nodes[pred]),
                            "edge_data": dict(edge_data),
                        })

            if not candidates:
                # 这跳找不到结果，路径断裂
                results.append({"step": i + 1, "rel": rel, "error": "no_match", "from_key": current_key})
                break

            results.extend(candidates)
            current_key = candidates[0]["to_key"]

        return results

    def query(self, entity_type: str = None, filters: Dict[str, Any] = None) -> List[NodeData]:
        """按类型和属性过滤查询（O(1) 类型索引，仅遍历匹配类型的节点）"""
        results = []
        if entity_type:
            candidates = self._type_index.get(entity_type, set())
        else:
            candidates = list(self._g.nodes())
        for key in candidates:
            attrs = dict(self._g.nodes[key])
            if filters:
                match = all(attrs.get(k) == v for k, v in filters.items())
                if not match:
                    continue
            results.append(NodeData(
                entity_type=attrs.get("entity_type", "Unknown"),
                instance_key=attrs.get("instance_key", key),
                properties=attrs,
            ))
        return results

    def get_related(self, key: str, rel_type: str = None, direction: str = "both") -> List[NodeData]:
        """获取与指定节点相关的邻居节点"""
        results = []
        nodes_to_check = []

        if direction in ("out", "both"):
            for _, neighbor in self._g.out_edges(key):
                if rel_type is None or self._g.edges[key, neighbor].get("rel_type") == rel_type:
                    nodes_to_check.append(neighbor)

        if direction in ("in", "both"):
            for pred, _ in self._g.in_edges(key):
                if rel_type is None or self._g.edges[pred, key].get("rel_type") == rel_type:
                    nodes_to_check.append(pred)

        for n in set(nodes_to_check):
            attrs = self._g.nodes[n]
            results.append(NodeData(
                entity_type=attrs.get("entity_type", "Unknown"),
                instance_key=attrs.get("instance_key", n),
                properties=dict(attrs),
            ))
        return results

    # ── 管理 ──

    def node_count(self) -> int:
        return self._g.number_of_nodes()

    def edge_count(self) -> int:
        return self._g.number_of_edges()

    def clear(self):
        self._g.clear()
        self._type_index.clear()

    def get_graph(self) -> nx.DiGraph:
        return self._g
