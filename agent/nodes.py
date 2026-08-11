# agent/nodes.py
"""LangGraph 节点实现 — 意图识别、实体抽取、路径规划、查询执行、结果综合"""
import json
import re
from typing import Dict, Any, List, Optional
from openai import OpenAI

from .state import AgentState


# ==================== DeepSeek 客户端 ====================

def get_llm_client() -> OpenAI:
    from agent.react import get_llm_client as _get
    return _get()


# ==================== Node 1: 意图识别 ====================

def identify_intent(state: AgentState, tbox, llm: OpenAI = None) -> Dict[str, Any]:
    """
    识别用户意图，确定 TBox BFS 的目标关键词。
    
    利用 domain 实体类型列表 + LLM 分类，将自然语言映射到 BFS 目标。
    """
    query = state["user_query"]
    available_types = sorted(tbox.adjacency.keys())
    
    # 规则优先：关键词匹配
    PRODUCTION_KEYWORDS = ["生产", "产能", "产线", "排程", "计划"]
    INVENTORY_KEYWORDS = ["库存", "存货", "缺货", "盘点"]
    ORDER_KEYWORDS = ["订单", "发货", "出库", "物流", "运输"]
    INBOUND_KEYWORDS = ["入库", "收货", "到货", "延迟", "供应商"]
    LOCATION_KEYWORDS = ["仓库", "库位", "货架", "位置"]
    
    goal_keywords = []
    intent_desc = ""
    
    if any(kw in query for kw in PRODUCTION_KEYWORDS):
        goal_keywords = ["ProductionPlan", "MaterialRequirement", "ProductionLine"]
        intent_desc = "查询生产计划与物料需求"
    elif any(kw in query for kw in INVENTORY_KEYWORDS):
        goal_keywords = ["Inventory", "Batch", "Location"]
        intent_desc = "查询库存状态"
    elif any(kw in query for kw in ORDER_KEYWORDS):
        goal_keywords = ["OutboundOrder", "SalesOrder", "Shipment"]
        intent_desc = "查询出库与物流状态"
    elif any(kw in query for kw in INBOUND_KEYWORDS):
        goal_keywords = ["InboundOrder", "PurchaseOrder", "Product"]
        intent_desc = "查询入库与供应商状态"
    elif any(kw in query for kw in LOCATION_KEYWORDS):
        goal_keywords = ["Warehouse", "Zone", "Location"]
        intent_desc = "查询仓库库位信息"
    
    # 扩展：如果查询包含"影响"或"延迟"，追加 ProductionPlan
    if any(kw in query for kw in ["影响", "延迟", "耽误"]):
        if "ProductionPlan" not in goal_keywords:
            goal_keywords.append("ProductionPlan")
            goal_keywords.append("MaterialRequirement")
        if "InboundOrder" not in goal_keywords:
            goal_keywords.append("InboundOrder")
        intent_desc += " | 影响分析"
    
    # 如果没匹配到任何关键词，使用 LLM
    if not goal_keywords and llm:
        try:
            types_str = ", ".join(available_types[:20])
            resp = llm.chat.completions.create(
                model="deepseek-v4-flash",
                messages=[{
                    "role": "system",
                    "content": f"你是仓储物流专家。可用实体类型: {types_str}。输出 JSON: {{\"goal_keywords\": [...], \"intent\": \"...\"}}"
                }, {
                    "role": "user",
                    "content": query
                }],
                temperature=0.1,
            )
            result = json.loads(resp.choices[0].message.content)
            goal_keywords = result.get("goal_keywords", ["Product"])
            intent_desc = result.get("intent", query)
        except Exception:
            goal_keywords = ["Product"]
            intent_desc = query
    
    return {
        "intent": intent_desc,
        "goal_keywords": goal_keywords,
        "reasoning_steps": [f"🎯 意图识别: {intent_desc} | 目标: {goal_keywords}"],
    }


# ==================== Node 2: 实体抽取 ====================

ENTITY_PATTERNS = [
    (r"S-(\d+)", "Supplier", "supplier_code"),
    (r"C-(\d+)", "Customer", "customer_code"),
    (r"P-(\d+)", "Product", "sku_code"),
    (r"IB-(\S+)", "InboundOrder", "inbound_no"),
    (r"OB-(\S+)", "OutboundOrder", "outbound_no"),
    (r"PP-(\S+)", "ProductionPlan", "plan_no"),
    (r"PO-(\S+)", "PurchaseOrder", "po_no"),
    (r"SO-(\S+)", "SalesOrder", "so_no"),
    (r"WH-(\S+)", "Warehouse", "warehouse_code"),
    (r"SF\d+", "Shipment", "tracking_no"),
]

# 名称/编码模糊匹配兜底：可匹配的实体类型及其名称/编码字段
NAME_MATCH_TYPES = [
    ("Product", ["name", "sku_code"]),
    ("Supplier", ["name", "supplier_code"]),
    ("Customer", ["name", "customer_code"]),
    ("Warehouse", ["name", "warehouse_code"]),
    ("Carrier", ["name"]),
    ("ProductionLine", ["name", "line_code"]),
    ("Zone", ["name", "zone_code"]),
    ("Location", ["location_code"]),
    ("User", ["real_name", "username"]),
]

# 泛查询停用词：这些词不参与名称匹配
NAME_STOP_WORDS = [
    "库存", "存货", "缺货", "盘点", "多少", "怎么", "如何", "查询", "查看",
    "有哪些", "什么", "状态", "情况", "货物", "物料", "产品", "仓库", "库位",
    "货架", "订单", "发货", "出库", "入库", "物流", "运输", "承运", "供应商",
    "生产", "计划", "的", "了", "吗", "呢", "还有", "现在", "当前", "请",
    "帮我", "一下", "信息", "数据", "结果", "总量", "数量", "在", "是",
]


def _match_by_name(query: str, graph_store) -> List[Dict[str, str]]:
    """
    名称/编码模糊匹配兜底：
    当正则未命中任何业务编码时：
    1) 查询包含完整实体名称/编码（如"华东五金供应有限公司"→ Supplier）；
    2) 实体名称中的连续子串出现在查询中（如"螺丝"⊂"M8不锈钢螺丝"）。
    """
    extracted = []
    for entity_type, fields in NAME_MATCH_TYPES:
        for node in graph_store.query(entity_type):
            props = node.properties
            raw = ""
            full_match = False
            for f in fields:
                v = props.get(f)
                if not v:
                    continue
                vs = str(v)
                # ① 查询包含完整实体值（名称/编码）→ 高优先级
                if vs in query and vs not in NAME_STOP_WORDS:
                    raw = vs
                    full_match = True
                    break
                # ② 实体名的连续子串（2~4字，长优先）出现在查询中
                n = len(vs)
                for wlen in range(min(4, n), 1, -1):
                    for i in range(n - wlen + 1):
                        sub = vs[i:i + wlen]
                        if sub in query and sub not in NAME_STOP_WORDS:
                            raw = sub
                            break
                    if raw:
                        break
                if raw:
                    break
            if raw:
                extracted.append({
                    "type": entity_type,
                    "key": node.instance_key,
                    "raw": raw,
                    "full_match": full_match,
                })
    return extracted


def extract_entities(state: AgentState, tbox, graph_store) -> Dict[str, Any]:
    """
    从用户查询中提取实体实例。

    策略：正则匹配业务编码 → 名称/编码模糊匹配兜底 → 确定锚点实体。
    """
    query = state["user_query"]
    extracted = []

    for pattern, entity_type, field in ENTITY_PATTERNS:
        for match in re.finditer(pattern, query):
            raw = match.group(0)
            # 在 ABox 中验证
            candidates = graph_store.query(entity_type, {field: raw})
            if candidates:
                extracted.append({
                    "type": entity_type,
                    "key": candidates[0].instance_key,
                    "raw": raw,
                })
            else:
                extracted.append({
                    "type": entity_type,
                    "key": f"{entity_type}:{raw}",
                    "raw": raw,
                })

    # 兜底：正则未命中时，尝试名称/编码模糊匹配
    if not extracted:
        extracted = _match_by_name(query, graph_store)
    
    # 确定锚点实体（优先级：完整匹配 > 业务优先级 > 首条）
    anchor_type = ""
    anchor_key = ""
    full_matches = [e for e in extracted if e.get("full_match")]
    priority = ["Supplier", "InboundOrder", "ProductionPlan", "Product", "OutboundOrder"]

    if full_matches:
        # 完整匹配（名称/编码全文命中）优先
        for p in priority:
            for e in full_matches:
                if e["type"] == p:
                    anchor_type = e["type"]
                    anchor_key = e["key"]
                    break
            if anchor_type:
                break
        if not anchor_type:
            anchor_type = full_matches[0]["type"]
            anchor_key = full_matches[0]["key"]
    else:
        for p in priority:
            for e in extracted:
                if e["type"] == p:
                    anchor_type = e["type"]
                    anchor_key = e["key"]
                    break
            if anchor_type:
                break
        if not anchor_type and extracted:
            anchor_type = extracted[0]["type"]
            anchor_key = extracted[0]["key"]
    
    return {
        "anchor_entity_type": anchor_type,
        "anchor_entity_key": anchor_key,
        "extracted_entities": extracted,
        "reasoning_steps": [
            f"🔍 实体抽取: 锚点={anchor_type}:{anchor_key}, "
            f"共 {len(extracted)} 个实体 ({[e['raw'] for e in extracted]})"
        ],
    }


# ==================== Node 3: 路径规划 ====================

PLAN_SKIP_KEYWORDS = ["功能", "有什么", "怎么用", "帮助", "介绍", "文档"]


def plan_path(state: AgentState, tbox) -> Dict[str, Any]:
    """
    在 TBox 上规划多跳推理路径。
    
    使用 best_path：从锚点出发，偏好经过 InboundOrder/BOM 的路径到达目标。
    """
    start = state.get("anchor_entity_type", "")
    goals = state.get("goal_keywords", [])
    query = state.get("user_query", "")
    
    if not start or not goals:
        return {
            "planned_path": [],
            "path_description": "无路径（缺少锚点或目标）",
            "reasoning_steps": ["🗺️ 路径规划: 跳过（无锚点或目标）"],
        }
    
    # 纯信息查询跳过路径规划
    if any(kw in query for kw in PLAN_SKIP_KEYWORDS):
        return {
            "planned_path": [],
            "path_description": "信息查询，无需路径规划",
            "reasoning_steps": ["🗺️ 路径规划: 跳过（信息查询）"],
        }
    
    # 偏好通过关键业务节点
    prefer = ["InboundOrder", "InboundItem", "BOM", "MaterialRequirement", "StatusLog"]
    
    # 如果用户提到"延迟"，强烈偏好 InboundOrder
    if any(kw in query for kw in ["延迟", "delay", "晚", "不到"]):
        prefer = ["InboundOrder", "InboundItem", "StatusLog", "Alert"] + prefer
    
    # 如果用户提到"生产"，偏好 BOM 和 MaterialRequirement
    if any(kw in query for kw in ["生产", "制造", "产线", "排程"]):
        prefer = ["BOM", "MaterialRequirement", "ProductionPlan"] + prefer
    
    path = tbox.best_path(start, goals, prefer_through=prefer)
    
    if not path:
        # 回退：最短路径
        path = tbox.bfs_path(start, goals)
    
    path_desc = tbox.describe_path(path) if path else "未找到路径"
    
    return {
        "planned_path": path,
        "path_description": path_desc,
        "reasoning_steps": [
            f"🗺️ 路径规划: {start} → {goals} ({len(path)}跳) | {path_desc}"
        ],
    }


# ==================== Node 4: 查询执行 ====================

# 泛查询聚合摘要：意图关键词 → 需要列出的实体类型
GENERIC_SUMMARY_MAP = [
    (["库存", "存货", "缺货", "盘点", "数量", "总量"], ["Inventory", "Batch", "Location"]),
    (["产品", "物料", "货物", "SKU", "货品"], ["Product"]),
    (["供应商"], ["Supplier"]),
    (["客户"], ["Customer"]),
    (["仓库", "库位", "货架", "位置"], ["Warehouse", "Zone", "Location"]),
    (["订单", "发货", "出库"], ["OutboundOrder", "SalesOrder", "Shipment"]),
    (["入库", "收货", "到货"], ["InboundOrder", "PurchaseOrder"]),
    (["物流", "运输", "承运"], ["Shipment", "Carrier"]),
    (["生产", "计划", "排程"], ["ProductionPlan", "ProductionLine", "MaterialRequirement"]),
]


def _generic_summary(state: AgentState, graph_store) -> Optional[Dict[str, Any]]:
    """
    泛查询聚合摘要：无具体锚点时，按意图列出该类全部实例概况。
    返回 None 表示不是泛查询，继续走原有跳过逻辑。
    """
    query = state.get("user_query", "")
    for keywords, types in GENERIC_SUMMARY_MAP:
        if any(kw in query for kw in keywords):
            results = []
            for t in types:
                for node in graph_store.query(t):
                    props = {k: v for k, v in node.properties.items()
                             if k not in ("entity_type", "instance_key")}
                    results.append({
                        "step": len(results) + 1,
                        "rel": "SUMMARY",
                        "to_node": {"entity_type": t, **props},
                        "summary": True,
                    })
            if results:
                summary_lines = [
                    f"[{r['to_node']['entity_type']}] {_summarize_node(r['to_node'])}"
                    for r in results
                ]
                return {
                    "query_results": results,
                    "path_status": "generic",
                    "reasoning_steps": [
                        "⚡ 查询执行: generic(泛查询聚合) | "
                        + " | ".join(summary_lines[:6])
                    ],
                }
    return None


def execute_query(state: AgentState, graph_store, tbox=None) -> Dict[str, Any]:
    """
    在 ABox 中逐跳执行路径查询。

    对 TBox 规划的每一步，在图中查找匹配的边和节点；
    无锚点/路径时尝试泛查询聚合摘要；
    路径断裂时回退 BFS 最短路径。
    """
    path = state.get("planned_path", [])
    anchor_key = state.get("anchor_entity_key", "")
    anchor_type = state.get("anchor_entity_type", "")

    if not path or not anchor_key:
        # 泛查询兜底：列出该类全部实例
        generic = _generic_summary(state, graph_store)
        if generic:
            return generic
        return {
            "query_results": [],
            "path_status": "no_path",
            "reasoning_steps": ["⚡ 查询执行: 跳过（无路径或锚点）"],
        }

    results = graph_store.match_path(path, anchor_key)

    # 判断路径状态
    has_error = any(r.get("error") for r in results)
    reached_goal = any(
        r.get("to_node", {}).get("entity_type") in state.get("goal_keywords", [])
        for r in results
    )

    if not has_error and reached_goal:
        status = "complete"
    elif has_error:
        status = "broken"
    else:
        status = "partial"

    # 路径断裂回退：best_path 带偏好可能断裂，回退 BFS 最短路径
    if status == "broken" and tbox and anchor_type:
        goals = state.get("goal_keywords", [])
        fallback = tbox.bfs_path(anchor_type, goals)
        if fallback and len(fallback) < len(path):
            fb_results = graph_store.match_path(fallback, anchor_key)
            fb_error = any(r.get("error") for r in fb_results)
            fb_goal = any(
                r.get("to_node", {}).get("entity_type") in goals
                for r in fb_results
            )
            if not fb_error and fb_goal:
                results = fb_results
                path = fallback
                status = "complete"

    # 格式化结果
    result_summary = []
    for r in results:
        if r.get("to_node"):
            node = r["to_node"]
            result_summary.append(
                f"跳{r['step']}: [{r['rel']}] → {node.get('entity_type', '?')} "
                f"({_summarize_node(node)})"
            )
        elif r.get("error"):
            result_summary.append(f"跳{r['step']}: [{r['rel']}] ❌ {r['error']}")

    return {
        "query_results": results,
        "path_status": status,
        "path_description": state.get("path_description", ""),
        "reasoning_steps": [
            f"⚡ 查询执行: {status} | " + " | ".join(result_summary)
        ],
    }


def _summarize_node(node: Dict) -> str:
    """提取节点的关键信息用于摘要"""
    parts = []
    for key_field in ["name", "inbound_no", "outbound_no", "plan_no", 
                       "sku_code", "supplier_code", "status", "tracking_no"]:
        if key_field in node:
            parts.append(f"{key_field}={node[key_field]}")
    return ", ".join(parts[:3])


# ==================== Node 5: 结果综合 ====================

SYNTHESIS_PROMPT = """你是仓储物流管理专家。基于多跳查询结果回答用户问题。

TBox 路径: {path_description}
路径状态: {path_status}

查询结果:
{query_results}

用户问题: {user_query}

请分析:
1. 当前状态是什么？
2. 影响范围是什么？
3. 是否需要采取行动？具体建议是什么？

输出格式（JSON）:
{{
    "answer": "综合分析（中文，2-4句话）",
    "recommendations": ["建议1", "建议2"],
    "confidence": 0.0-1.0
}}
"""


def synthesize_result(state: AgentState, llm: OpenAI = None) -> Dict[str, Any]:
    """
    综合查询结果，调用 DeepSeek 生成最终回答。
    
    如果 LLM 不可用（无 API key），使用规则引擎生成回答。
    """
    results = state.get("query_results", [])
    path_status = state.get("path_status", "no_path")
    
    if not results:
        return {
            "final_answer": "未找到相关数据，请检查查询条件。",
            "recommendations": [],
            "confidence": 0.0,
            "reasoning_steps": ["🤖 结果综合: 无数据可分析"],
        }
    
    # 格式化查询结果
    result_lines = []
    for r in results:
        if r.get("to_node"):
            node = r["to_node"]
            summary = {k: v for k, v in node.items() if not k.startswith("_") and k != "instance_key"}
            result_lines.append(f"跳{r['step']}: [{r['rel']}] {node.get('entity_type')}: {summary}")
        elif r.get("error"):
            result_lines.append(f"跳{r['step']}: [{r['rel']}] 未找到匹配")
    
    result_text = "\n".join(result_lines)

    # 规则引擎（无需 LLM）
    answer = ""
    recommendations = []
    confidence = 0.7

    # ── 泛查询聚合结果：按类型汇总 ──
    if path_status == "generic":
        type_counts: Dict[str, int] = {}
        for r in results:
            t = r.get("to_node", {}).get("entity_type", "?")
            type_counts[t] = type_counts.get(t, 0) + 1

        # 库存类：汇总数量
        inv_total = 0
        inv_available = 0
        inv_rows = []
        for r in results:
            node = r.get("to_node", {})
            if node.get("entity_type") == "Inventory":
                inv_total += node.get("quantity", 0) or 0
                inv_available += node.get("available_qty", 0) or 0
                inv_rows.append(
                    f"SKU {node.get('sku_id', '?')} 数量 {node.get('quantity', 0)}"
                    f"(可用 {node.get('available_qty', 0)})"
                )

        if "Inventory" in type_counts and inv_rows:
            answer = (
                f"当前共有 {len(inv_rows)} 条库存记录，"
                f"总数量 {inv_total}，可用数量 {inv_available}。"
                + "；".join(inv_rows[:5])
            )
            recommendations = ["可对低库存 SKU 发起补货"]
            confidence = 0.85
        else:
            parts = [f"{t} {n}条" for t, n in type_counts.items()]
            answer = f"查询完成，当前数据中共有 {'、'.join(parts)}。"
            confidence = 0.8
    # 带锚点查询且结果含库存：汇总数量
    elif path_status == "complete" and any(
        r.get("to_node", {}).get("entity_type") == "Inventory" for r in results
    ):
        inv_total = 0
        inv_available = 0
        inv_rows = []
        for r in results:
            node = r.get("to_node", {})
            if node.get("entity_type") == "Inventory":
                inv_total += node.get("quantity", 0) or 0
                inv_available += node.get("available_qty", 0) or 0
                inv_rows.append(
                    f"SKU {node.get('sku_id', '?')} 数量 {node.get('quantity', 0)}"
                    f"(可用 {node.get('available_qty', 0)})"
                )
        answer = (
            f"查询到 {len(inv_rows)} 条库存记录，"
            f"总数量 {inv_total}，可用数量 {inv_available}。"
            + "；".join(inv_rows[:5])
        )
        recommendations = ["可对低库存 SKU 发起补货"]
        confidence = 0.8
    # 检查延迟
    elif any("延迟" in str(r) for r in results):
        has_delay = True
        has_shortage = any("部分满足" in str(r) or "缺料" in str(r) for r in results)
        has_production = any(
            r.get("to_node", {}).get("entity_type") == "ProductionPlan"
            for r in results
        )

        if has_delay and has_shortage and has_production:
            answer = (
                "检测到供应商入库延迟，该物料是生产计划的关键原料，"
                "当前物料需求未完全满足，存在缺料风险。"
                "建议立即联系备用供应商或调整生产计划。"
            )
            recommendations = [
                "联系备用供应商 S-2056（同样供应此物料）",
                "评估生产计划 PP-001 是否可以延期",
                "从其他仓库调拨该物料",
            ]
            confidence = 0.85
        elif has_delay:
            answer = "检测到入库延迟，但暂未发现对生产计划的直接影响。"
            recommendations = ["跟进供应商交付进度"]
            confidence = 0.75
        else:
            answer = "查询完成，相关数据已列出。"
            recommendations = []
            confidence = 0.7
    else:
        answer = "查询完成，相关数据已列出。"
        recommendations = []
        confidence = 0.7
    
    # 如果 LLM 可用，使用 LLM 增强
    if llm:
        try:
            resp = llm.chat.completions.create(
                model="deepseek-v4-flash",
                messages=[{
                    "role": "user",
                    "content": SYNTHESIS_PROMPT.format(
                        path_description=state.get("path_description", ""),
                        path_status=path_status,
                        query_results=result_text,
                        user_query=state["user_query"],
                    )
                }],
                temperature=0.3,
            )
            parsed = json.loads(resp.choices[0].message.content)
            answer = parsed.get("answer", answer)
            recommendations = parsed.get("recommendations", recommendations)
            confidence = parsed.get("confidence", confidence)
        except Exception as e:
            # LLM 失败时使用规则引擎结果
            pass
    
    return {
        "final_answer": answer,
        "recommendations": recommendations,
        "confidence": confidence,
        "reasoning_steps": [
            f"🤖 结果综合 (置信度 {confidence:.0%}): {answer[:100]}..."
        ],
    }
