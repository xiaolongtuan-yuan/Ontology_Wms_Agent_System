# graph/tbox.py
"""TBox 术语层加载器 — 从 UML 类图元数据构建邻接表，支撑 Agent 的 BFS 路径规划"""
from typing import Dict, List, TypedDict, Optional


class Edge(TypedDict):
    target: str
    rel: str
    reverse: bool
    label: str


# ==================== TBox 邻接表定义 ====================
# 
# 来源于 WMS_Ontology_UML_v2.drawio 中的每一条关联线。
# 每个条目：{ "源类 → 目标类", 关系名, 反向标记 }
# 
# 示例:
#   (Supplier, Product, "SUPPLIES", False)  →  Supplier ──SUPPLIES──▶ Product
#   (Product, Product, "BOM_PARENT", True)  →  Product ──▶ Product（自反，反向标记）
#
# 反向标记的语义：
#   reverse=False: 正向关系（Supplier 供应 Product）
#   reverse=True:  反向关系（Product 是 BOM 的子件，反向走是父件）

TBOX_EDGES = [
    # ── 基础数据层 ──
    ("Warehouse",       "Zone",            "HAS_ZONE",           False),
    ("Zone",            "Location",        "HAS_LOCATION",       False),
    ("ProductCategory", "ProductCategory", "HAS_SUBCATEGORY",    False),
    ("Product",         "ProductCategory", "BELONGS_TO_CATEGORY",False),
    
    # ── 供应商/客户/承运商 ──
    ("Supplier",        "Product",         "SUPPLIES",           False),
    ("Supplier",        "InboundOrder",    "FROM_SUPPLIER",      True),  # InboundOrder → Supplier
    ("Supplier",        "PurchaseOrder",   "HAS_PO",             False),
    ("Customer",        "OutboundOrder",   "PLACES",             True),  # OutboundOrder → Customer
    ("Customer",        "SalesOrder",      "PLACES_SO",          False),
    ("Carrier",         "Shipment",        "HANDLES",            False),
    
    # ── 入库管理 ──
    ("InboundOrder",    "PurchaseOrder",   "REFERENCES_PO",      False),
    ("InboundOrder",    "InboundItem",     "CONTAINS",           False),
    ("InboundOrder",    "Warehouse",       "RECEIVED_AT",        False),
    ("InboundItem",     "Product",         "OF_PRODUCT",         False),
    ("InboundItem",     "QualityInspection","INSPECTED_BY",      False),
    
    # ── 库存管理 ──
    ("Inventory",       "Product",         "STOCKS",             False),
    ("Inventory",       "Location",        "STORED_AT",          False),
    ("Inventory",       "Batch",           "BELONGS_TO_BATCH",   False),
    ("Batch",           "Product",         "BATCH_OF",           False),
    ("Pallet",          "Location",        "PLACED_AT",          False),
    
    # ── 出库管理 ──
    ("OutboundOrder",   "SalesOrder",      "REFERENCES_SO",      False),
    ("OutboundOrder",   "OutboundItem",    "CONTAINS",           False),
    ("OutboundOrder",   "Warehouse",       "SHIPPED_FROM",       False),
    ("OutboundItem",    "Product",         "OF_PRODUCT",         False),
    ("OutboundItem",    "Inventory",       "RESERVES",           False),
    
    # ── 库内作业 ──
    ("TransferOrder",   "TransferItem",    "CONTAINS",           False),
    ("TransferOrder",   "Location",        "FROM_LOCATION",      False),
    ("TransferOrder",   "Location",        "TO_LOCATION",        True),  # 反向标记
    ("TransferItem",    "Product",         "OF_PRODUCT",         False),
    ("InventoryCheck",  "CheckItem",       "CONTAINS",           False),
    ("InventoryCheck",  "Warehouse",       "CHECKED_IN",         False),
    ("CheckItem",       "Location",        "CHECKED_AT",         False),
    ("CheckItem",       "Product",         "OF_PRODUCT",         False),
    
    # ── 物流 ──
    ("Shipment",        "OutboundOrder",   "SHIPS",              False),
    ("Shipment",        "InboundOrder",    "SHIPS_INBOUND",      False),
    ("Equipment",       "Warehouse",       "LOCATED_AT",         False),
    
    # ── 生产管理（v2 新增） ──
    ("ProductionLine",  "Warehouse",       "LOCATED_AT",         False),
    ("ProductionPlan",  "ProductionLine",  "EXECUTED_ON",        False),
    ("ProductionPlan",  "Product",         "PRODUCES",           False),
    ("ProductionPlan",  "MaterialRequirement","HAS_REQUIREMENT", False),
    ("MaterialRequirement","Product",      "REQUIRES",           True),  # Product ← MaterialReq
    ("Product",         "Product",         "BOM_PARENT",         True),  # 自反关系！
    
    # ── 监控告警 → 所有实体 ──
    ("StatusLog",       "*",               "LOGS_STATUS_OF",     False),
    ("Alert",           "*",               "ALERTS_ON",          False),
    ("User",            "*",               "OPERATES_ON",        False),
]

# ==================== 实体类型中文别名 ====================
# 面向中文用户的模糊检索映射：中文词/别名 → TBox 实体类型。
# search_fuzzy 通过此表将自然语言命中为「类型级检索」目标。
TYPE_ALIASES: Dict[str, List[str]] = {
    "Warehouse":           ["仓库", "库房", "仓储", "仓"],
    "Zone":                ["库区", "区域", "分区", "存储区"],
    "Location":            ["库位", "货位", "储位", "仓位"],
    "ProductCategory":     ["品类", "商品分类", "类别", "分类"],
    "Product":             ["产品", "货品", "物料", "商品", "SKU", "货物", "料"],
    "Supplier":            ["供应商", "供货商", "厂商", "供方", "卖方"],
    "Customer":            ["客户", "顾客", "买方", "买家"],
    "Carrier":             ["承运商", "物流商", "承运人", "快递", "物流公司", "快递公司"],
    "User":                ["用户", "员工", "操作员", "账号"],
    "ProductionLine":      ["产线", "生产线", "生产车间", "流水线"],
    "ProductionPlan":      ["生产计划", "排产计划", "生产排程", "工单", "生产单"],
    "MaterialRequirement": ["物料需求", "缺料", "用料需求", "物料需求计划"],
    "BOM":                 ["物料清单", "配方", "产品结构", "BOM表"],
    "PurchaseOrder":       ["采购单", "采购订单", "采购", "PO单"],
    "InboundOrder":        ["入库单", "收货单", "到货单", "入库"],
    "InboundItem":         ["入库明细", "收货明细", "入库项"],
    "QualityInspection":   ["质检", "质量检验", "验收", "检验"],
    "Inventory":           ["库存", "库存记录", "库存台账", "余量"],
    "Batch":               ["批次", "批号", "生产批次", "批"],
    "Pallet":              ["托盘", "货盘", "栈板"],
    "SalesOrder":          ["销售单", "销售订单", "销售", "SO单"],
    "OutboundOrder":       ["出库单", "发货单", "拣货单", "出库"],
    "OutboundItem":        ["出库明细", "发货明细", "出库项"],
    "TransferOrder":       ["移库单", "调拨单", "转库单", "移库"],
    "TransferItem":        ["移库明细", "调拨明细"],
    "InventoryCheck":      ["盘点单", "库存盘点", "盘点"],
    "CheckItem":           ["盘点明细", "盘点项"],
    "Shipment":            ["物流单", "运单", "运输单", "货运", "物流"],
    "Equipment":           ["设备", "仓储设备", "叉车"],
    "StatusLog":           ["状态日志", "日志", "操作日志"],
    "Alert":               ["告警", "警报", "预警", "异常"],
}

# 别名反向索引：中文别名 → 实体类型（供模糊检索快速定位类型）
ALIAS_TO_TYPE: Dict[str, str] = {}
for _t, _aliases in TYPE_ALIASES.items():
    for _a in _aliases:
        ALIAS_TO_TYPE.setdefault(_a, _t)


class TBoxLoader:
    """TBox 加载器：构建邻接表、解析关系元数据"""

    def __init__(self):
        self._adjacency: Dict[str, List[Edge]] = {}
        self._reverse_index: Dict[str, List[Edge]] = {}
        self._build()

    def _build(self):
        """从 TBOX_EDGES 构建邻接表"""
        self._adjacency.clear()
        self._reverse_index.clear()

        for src, tgt, rel, reverse in TBOX_EDGES:
            edge = Edge(target=tgt, rel=rel, reverse=reverse, label=rel)
            
            # 正向邻接
            self._adjacency.setdefault(src, []).append(edge)
            
            # 反向索引（用于 BFS 反向搜索）
            if tgt != "*":
                rev_edge = Edge(target=src, rel=rel, reverse=not reverse, label=f"←{rel}")
                self._reverse_index.setdefault(tgt, []).append(rev_edge)

    @property
    def adjacency(self) -> Dict[str, List[Edge]]:
        return self._adjacency

    def get_neighbors(self, entity_type: str) -> List[Edge]:
        """获取某类型实体的所有可达邻居"""
        forward = self._adjacency.get(entity_type, [])
        backward = self._reverse_index.get(entity_type, [])
        return forward + backward

    def get_edges_from(self, entity_type: str) -> List[Edge]:
        """获取从某类型出发的正向边"""
        return self._adjacency.get(entity_type, [])

    def get_edges_to(self, entity_type: str) -> List[Edge]:
        """获取指向某类型的反向边"""
        return self._reverse_index.get(entity_type, [])

    def bfs_path(self, start: str, goal_keywords: List[str], max_depth: int = 8) -> List[dict]:
        """
        BFS 路径规划：从 start 出发，找到包含 goal_keywords 的最短路径。
        返回路径步骤列表: [{from, to, rel, label}, ...]
        """
        from collections import deque
        
        queue = deque([(start, [])])
        visited = {start}
        
        while queue:
            current, path = queue.popleft()
            
            if len(path) > max_depth:
                continue
            
            # 检查是否命中目标
            if any(kw.lower() in current.lower() for kw in goal_keywords):
                if path:
                    return path
            
            # 扩展邻居
            for edge in self.get_neighbors(current):
                target = edge["target"]
                if target == "*":
                    continue
                if target not in visited:
                    visited.add(target)
                    queue.append((
                        target,
                        path + [{
                            "from": current,
                            "to": target,
                            "rel": edge["rel"],
                            "label": edge["label"],
                            "reverse": edge["reverse"],
                        }]
                    ))
        
        return []  # 未找到路径

    def all_paths(self, start: str, goal_keywords: List[str],
                  max_depth: int = 8, max_paths: int = 20) -> List[List[dict]]:
        """
        收集从 start 到 goal 的所有路径（BFS 变体，不提前终止）。
        用于 Agent 从多条路径中选择最信息丰富的路径。
        """
        from collections import deque

        all_found = []
        queue = deque([(start, [])])

        while queue and len(all_found) < max_paths:
            current, path = queue.popleft()

            if len(path) > max_depth:
                continue

            if any(kw.lower() in current.lower() for kw in goal_keywords):
                if path:
                    all_found.append(list(path))
                    continue

            for edge in self.get_neighbors(current):
                target = edge["target"]
                if target == "*":
                    continue
                already_in_path = any(p["from"] == target for p in path)
                if already_in_path:
                    continue
                if edge["rel"] == "BOM_PARENT":
                    bom_count = sum(1 for p in path if p["rel"] == "BOM_PARENT")
                    if bom_count >= 2:
                        continue

                queue.append((
                    target,
                    path + [{
                        "from": current, "to": target,
                        "rel": edge["rel"], "label": edge["label"],
                        "reverse": edge["reverse"],
                    }]
                ))

        return all_found

    def best_path(self, start: str, goal_keywords: List[str],
                  prefer_through: List[str] = None,
                  max_depth: int = 8) -> List[dict]:
        """
        从多条路径中选出最佳路径（经过 prefer_through 节点越多越好）。
        """
        paths = self.all_paths(start, goal_keywords, max_depth)
        if not paths:
            return []
        if not prefer_through:
            return max(paths, key=len)

        def score(p):
            types = {s["from"] for s in p} | {s["to"] for s in p}
            return len(types & set(prefer_through))

        scored = sorted(paths, key=score, reverse=True)
        return scored[0]

    def describe_path(self, path: List[dict]) -> str:
        """将路径描述为人类可读字符串"""
        parts = [path[0]["from"]]
        for step in path:
            arrow = "←" if step.get("reverse") else "→"
            parts.append(f"─[{step['rel']}]{arrow}")
            parts.append(step["to"])
        return "".join(parts)

    # ==================== 中文别名 / 元数据摘要 ====================

    @staticmethod
    def get_aliases(entity_type: str) -> List[str]:
        """获取某实体类型的中文别名列表"""
        return TYPE_ALIASES.get(entity_type, [])

    @staticmethod
    def get_type_aliases() -> Dict[str, List[str]]:
        """获取全量 类型→中文别名 映射"""
        return dict(TYPE_ALIASES)

    @staticmethod
    def resolve_alias(token: str) -> Optional[str]:
        """将中文别名/类型名解析为 TBox 实体类型名（无命中返回 None）"""
        if token in TYPE_ALIASES:
            return token
        return ALIAS_TO_TYPE.get(token)

    @staticmethod
    def entity_types() -> List[str]:
        """所有已定义的实体类型名（含通配符 * 的源头类）"""
        return sorted(set(TYPE_ALIASES.keys()) | set(ALIAS_TO_TYPE.values()))

    def meta_summary(self, with_relations: bool = True, max_out: int = 5) -> str:
        """
        紧凑 TBox 元数据摘要（供 ReAct 提示词使用）。
        【设计约束】不把完整邻接表/反向索引加载进提示词——
        每类仅一行：类型名(中文别名) + 最多 max_out 条正向出边。
        完整邻接按需通过 get_neighbors(type) 工具获取。
        """
        lines = []
        for t in sorted(TYPE_ALIASES.keys()):
            aliases = "、".join(self.get_aliases(t))
            head = f"{t}({aliases})" if aliases else t
            if with_relations:
                outs = [f"{e['rel']}→{e['target']}" for e in self._adjacency.get(t, [])
                        if e["target"] != "*"]
                if outs:
                    head += " 出边: " + ", ".join(outs[:max_out])
                    if len(outs) > max_out:
                        head += f" …(+{len(outs) - max_out})"
            lines.append(head)
        return "\n".join(lines)
