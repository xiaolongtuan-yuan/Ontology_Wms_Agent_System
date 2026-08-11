# agent/tools.py
"""ReAct 工具层 — 将 TBox 元数据 + ABox 游走能力暴露给 LLM

设计约束（对应改造需求）：
- list_types 只返回「紧凑摘要」（类型+中文别名+出边），不把完整 TBox 邻接表加载进提示词
- 完整邻接按需通过 get_neighbors(type) 获取
- search_fuzzy 走低阈值子串/别名匹配（多召回，不用 embedding）
- 每个工具返回「文本 Observation」供 LLM 阅读，同时记录到轨迹
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional

from graph.tbox import TBoxLoader
from graph.traversal import TraversalEngine


# ==================== 工具 Schema（LLM function calling） ====================

TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_types",
            "description": "读取 TBox 元数据摘要：所有实体类型、中文别名、主要出边关系。"
                           "开始任何查询前先调用一次，了解可检索的对象类型。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_neighbors",
            "description": "按需获取某实体类型在 TBox 中的完整可达关系（正反向邻接），"
                           "用于判断下一步该沿哪些边游走。",
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_type": {"type": "string", "description": "TBox 实体类型名，如 Supplier / Product"},
                },
                "required": ["entity_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_entity",
            "description": "按 instance_key 精确获取单个实例的完整属性。"
                           "key 形如 'Supplier:1024'、'Product:88'、'Warehouse:1'。",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "实例键，格式 类型:ID"},
                },
                "required": ["key"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search",
            "description": "精确等值检索：按 实体类型+字段+值 过滤 ABox 实例。"
                           "例如 search(entity_type='Supplier', field='supplier_code', value='S-1024')。",
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_type": {"type": "string"},
                    "field": {"type": "string"},
                    "value": {"type": "string"},
                },
                "required": ["entity_type", "field", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_fuzzy",
            "description": "模糊/相似性检索（面向中文）：输入任意自然语言片段，返回相关实例。"
                           "支持：①中文别名命中类型（如'仓库'→Warehouse）②name/code 子串命中"
                           "③滑动窗口命中。低阈值多召回，返回按匹配质量排序的候选列表。",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "查询文本，如 '螺丝' / '华东五金' / '运单'"},
                    "topk": {"type": "integer", "description": "返回上限，默认 10", "default": 10},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "expand",
            "description": "扩散游走：从指定实例沿多条边同时向外扩展 depth 层，获取邻居子图。"
                           "可传 rels 过滤关系类型（如 ['STOCKS', 'STORED_AT']）。"
                           "每层扇出与深度受扩散预算约束（默认 每轮≤5节点 / 深度≤4）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "起点实例键，如 'Product:88'"},
                    "rels": {"type": "array", "items": {"type": "string"},
                             "description": "可选，只沿指定关系扩散"},
                    "depth": {"type": "integer", "description": "扩散层数，默认 1，最大 4", "default": 1},
                },
                "required": ["key"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect",
            "description": "查看当前推理状态：已访问节点、游走轨迹（步骤列表）。"
                           "用于在行动前确认已有证据是否足够。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "audit",
            "description": "审计当前证据完整性：对比 TBox 规划路径与实际游走覆盖，"
                           "返回缺失的关系/类型，辅助决定是否继续检索。证据充分时建议调用 finish。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "结束推理，给出最终答案。当已收集足够证据时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "answer": {"type": "string", "description": "面向用户的最终答案（中文）"},
                    "confidence": {"type": "number", "description": "置信度 0~1", "default": 0.8},
                },
                "required": ["answer"],
            },
        },
    },
    # ── Write / Execute 工具 ──
    {
        "type": "function",
        "function": {
            "name": "create_entity",
            "description": "创建新的领域实体实例。可创建的类型: Warehouse/Zone/Location/Product/Supplier/"
                           "InboundOrder/OutboundOrder/TransferOrder/InventoryCheck/Alert 等。"
                           "需提供 entity_type 和必要字段（如 name, supplier_code 等）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_type": {"type": "string", "description": "实体类型名，如 InboundOrder"},
                    "properties": {"type": "object", "description": "实体属性，如 {\"warehouse_id\":1, \"supplier_id\":1024, \"inbound_no\":\"IB-new\"}"},
                },
                "required": ["entity_type", "properties"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_entity",
            "description": "更新已有实体的属性。可修改状态、备注等字段。",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "实例键，如 'InboundOrder:1'"},
                    "properties": {"type": "object", "description": "要更新的字段，如 {\"status\":\"COMPLETED\"}"},
                },
                "required": ["key", "properties"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_action",
            "description": "在实体上执行操作（如取消订单、确认收货、预留库存、增加库存等）。"
                           "危险操作（取消/删除/关闭）需要先调用 propose_action 并得到用户确认。",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "实例键"},
                    "action": {"type": "string", "description": "操作名: cancel/confirm/close/resolve/get_status/is_low_stock/reserve/release/increase/decrease"},
                    "params": {"type": "object", "description": "操作参数，如 {\"qty\": 100}"},
                    "confirm": {"type": "boolean", "description": "危险操作必须设为 true 确认执行", "default": False},
                },
                "required": ["key", "action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_action",
            "description": "提议一个操作（不执行），生成操作描述供用户二次确认。"
                           "用于取消/删除/关闭等不可逆操作前获取用户授权。",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "实例键"},
                    "action": {"type": "string", "description": "操作名"},
                    "params": {"type": "object", "description": "操作参数"},
                },
                "required": ["key", "action"],
            },
        },
    },
]

TOOL_NAMES = [t["function"]["name"] for t in TOOL_SCHEMAS]


# ==================== Observation 格式化 ====================

def _fmt_instance(inst: Dict[str, Any]) -> str:
    """单实例紧凑格式化（token 友好）"""
    p = inst.get("properties", {})
    name = p.get("name") or p.get("warehouse_name") or p.get("product_name") or ""
    code = p.get("code") or p.get("warehouse_code") or p.get("product_code") or \
           p.get("supplier_code") or p.get("customer_code") or p.get("carrier_code") or ""
    bits = [f"key={inst.get('key')}", f"type={inst.get('entity_type')}"]
    if name:
        bits.append(f"name={name}")
    if code:
        bits.append(f"code={code}")
    if inst.get("match_type"):
        bits.append(f"match={inst['match_type']}")
    if inst.get("matched_alias"):
        bits.append(f"via_alias={inst['matched_alias']}")
    return "{" + ", ".join(bits) + "}"


def _fmt_entity(node: Dict[str, Any], max_props: int = 14) -> str:
    """实例全属性格式化（get_entity 用，截断避免超长）"""
    p = node.get("properties", {})
    items = []
    for k, v in list(p.items())[:max_props]:
        items.append(f"{k}={v}")
    return f"{node['key']} [{node['entity_type']}] {{" + ", ".join(items) + "}"


# ==================== 工具注册表 ====================

class ToolRegistry:
    """ReAct 工具执行器：name → 执行函数，统一返回文本 Observation"""

    def __init__(self, tbox: TBoxLoader, traversal: TraversalEngine):
        self.tbox = tbox
        self.traversal = traversal
        self._auditor = None  # 惰性注入，避免循环导入
        from agent.actions import ActionRegistry
        self.actions = ActionRegistry(traversal.store)

    # ── 工具实现 ──

    def list_types(self, **_kw) -> str:
        summary = self.tbox.meta_summary(with_relations=True, max_out=5)
        return ("【TBox 元数据摘要】共 %d 类实体。格式: 类型(中文别名) 出边: 关系→目标。\n"
                "提示: 用 get_neighbors(类型) 查看某类型的完整可达关系。\n%s"
                % (len(self.tbox.get_type_aliases()), summary))

    def get_neighbors(self, entity_type: str = "", **_kw) -> str:
        edges = self.tbox.get_neighbors(entity_type)
        if not edges:
            return f"类型 {entity_type} 无已知邻接关系，或类型不存在。可用 list_types 查看全部类型。"
        lines = []
        for e in edges:
            direction = "←" if e.get("reverse") else "→"
            lines.append(f"{entity_type} {direction} {e['rel']} {e['target']}")
        return f"【{entity_type} 完整邻接】共 {len(edges)} 条:\n" + "\n".join(lines)

    def get_entity(self, key: str = "", **_kw) -> str:
        node = self.traversal.get_entity(key)
        if not node:
            return f"未找到实例 {key}。可先用 search_fuzzy 检索。"
        self.traversal._log("get_entity", {"key": key}, f"读取 {key}")
        return _fmt_entity(node)

    def search(self, entity_type: str = "", field: str = "", value: str = "", **_kw) -> str:
        if value in ("", None):
            # 未指定值 → 枚举该类型全部实例
            insts = self.traversal.get_type_instances(entity_type)
            obs = f"【{entity_type} 共 {len(insts)} 个实例】\n" + \
                  "\n".join(_fmt_instance(i) for i in insts[:20])
            self.traversal._log("search", {"entity_type": entity_type, "field": field},
                                f"枚举 {entity_type} {len(insts)} 个")
            return obs
        insts = self.traversal.search_instances(entity_type, field, value)
        obs = f"【{entity_type} 按 {field}={value} 检索】命中 {len(insts)} 个:\n" + \
              "\n".join(_fmt_instance(i) for i in insts[:10])
        self.traversal._log("search", {"entity_type": entity_type, "field": field, "value": value},
                            f"命中 {len(insts)} 个")
        return obs

    def search_fuzzy(self, text: str = "", topk: int = 10, **_kw) -> str:
        insts = self.traversal.search_fuzzy(text, topk=int(topk))
        if not insts:
            return f"模糊检索「{text}」无命中。可尝试更短的关键词，或 list_types 看有哪些类型。"
        obs = f"【模糊检索「{text}」】命中 {len(insts)} 个候选（按匹配质量排序）:\n" + \
              "\n".join(f"{i + 1}. {_fmt_instance(x)}" for i, x in enumerate(insts))
        self.traversal._log("search_fuzzy", {"text": text, "topk": topk}, f"候选 {len(insts)} 个")
        return obs

    def expand(self, key: str = "", rels: Optional[List[str]] = None, depth: int = 1, **_kw) -> str:
        rels = [r for r in (rels or []) if r]
        sub = self.traversal.expand(key, rels=rels or None, depth=int(depth))
        if not sub["nodes"]:
            return f"扩散失败：{key} 不存在或无邻居。"
        lines = [f"【扩散 {key} 深度 {sub['depth']}】共 {len(sub['nodes'])} 节点 / {len(sub['edges'])} 边:"]
        for e in sub["edges"]:
            lines.append(f"  {e['from']} --[{e['rel']}]--> {e['to']}")
        for n in sub["nodes"][:15]:
            lines.append("  · " + _fmt_instance(n))
        self.traversal._log("expand", {"key": key, "rels": rels, "depth": depth},
                            f"{len(sub['nodes'])} 节点 / {len(sub['edges'])} 边"
                            + (f"，关系: {','.join(sorted({e['rel'] for e in sub['edges']}))}"
                               if sub["edges"] else ""))
        return "\n".join(lines)

    def inspect(self, **_kw) -> str:
        lines = [f"【当前状态】已访问 {len(self.traversal.visited)} 节点, 轨迹 {len(self.traversal.trajectory)} 步"]
        for t in self.traversal.trajectory[-8:]:
            lines.append(f"  #{t['step']} {t['tool']}({t['args']}) → {t['summary']}")
        return "\n".join(lines)

    def audit(self, plan: Optional[Dict[str, Any]] = None, **_kw) -> str:
        if not plan:
            return "审计失败：未提供 TBox 规划上下文。"
        if self._auditor is None:
            from agent.auditor import EvidenceAuditor
            self._auditor = EvidenceAuditor(self.tbox, self.traversal)
        result = self._auditor.audit(plan)
        self.traversal._log("audit", {},
                             f"完整性 {result['completeness']:.0%}, 停={result['should_stop']}")
        return result["audit_text"]

    def finish(self, answer: str = "", confidence: float = 0.8, **_kw) -> str:
        return f"<FINISHED> {answer} (confidence={confidence})"

    # ── Write / Execute ──

    def create_entity(self, entity_type: str = "", properties: Optional[Dict] = None, **_kw) -> str:
        if not entity_type:
            return "创建失败：请提供 entity_type。"
        props = properties or {}
        result = self.actions.create_entity(entity_type, **props)
        self.traversal._log("create_entity", {"entity_type": entity_type, "props": props},
                             result[:60])
        return result

    def update_entity(self, key: str = "", properties: Optional[Dict] = None, **_kw) -> str:
        if not key:
            return "更新失败：请提供实例 key。"
        props = properties or {}
        result = self.actions.update_entity(key, **props)
        self.traversal._log("update_entity", {"key": key, "props": props},
                             result[:60])
        return result

    def execute_action(self, key: str = "", action: str = "",
                       params: Optional[Dict] = None, confirm: bool = False, **_kw) -> str:
        if not key or not action:
            return "执行失败：请提供 key 和 action。"
        result = self.actions.execute_action(key, action, params, confirm)
        self.traversal._log("execute_action", {"key": key, "action": action},
                             result[:80])
        return result

    def propose_action(self, key: str = "", action: str = "",
                       params: Optional[Dict] = None, **_kw) -> str:
        if not key or not action:
            return "提议失败：请提供 key 和 action。"
        result = self.actions.propose_action(key, action, params)
        self.traversal._log("propose_action", {"key": key, "action": action},
                             "操作提议")
        return result

    # ── 分发 ──

    def execute(self, name: str, **args) -> str:
        fn = getattr(self, name, None)
        if fn is None:
            return f"未知工具 {name}。可用: {', '.join(TOOL_NAMES)}"
        try:
            return fn(**args)
        except Exception as e:  # 工具执行异常 → 作为 Observation 返回，不中断循环
            return f"工具 {name} 执行异常: {e}"

    @staticmethod
    def schemas() -> List[Dict[str, Any]]:
        return TOOL_SCHEMAS
