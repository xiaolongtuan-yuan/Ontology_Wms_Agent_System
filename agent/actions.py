# agent/actions.py
"""操作执行层 — 实体创建/更新/方法调用 + 危险操作分级确认

设计目标：
1. 让 Agent 能自主创建/更新实体、执行业务操作
2. 危险操作分级：safe(自动执行) / caution(建议确认) / dangerous(必须确认)
3. 操作审计日志记录
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional
from datetime import datetime, date
from domain.base import DomainEntity


# ── 操作危险等级 ──
SAFE = "safe"           # 只读或日志操作，自动执行
CAUTION = "caution"     # 数据修改，建议确认
DANGEROUS = "dangerous" # 不可逆操作（取消/删除），必须确认

DANGER_LEVELS = {
    "get_status": SAFE,
    "is_low_stock": SAFE,
    "get_shortage": SAFE,
    "confirm": CAUTION,
    "cancel": DANGEROUS,
    "close": DANGEROUS,
    "delete": DANGEROUS,
    "reserve": CAUTION,
    "release": CAUTION,
    "increase": CAUTION,
    "decrease": CAUTION,
    "lock": CAUTION,
    "unlock": CAUTION,
    "pick": CAUTION,
    "ship": CAUTION,
    "execute": DANGEROUS,
    "resolve": CAUTION,
}

# ── 实体类型 → dataclass 构造器映射（延迟加载）
_TYPE_REGISTRY = {}


def _get_type_registry() -> Dict[str, type]:
    if not _TYPE_REGISTRY:
        from domain.models import ALL_ENTITIES
        for cls in ALL_ENTITIES:
            _TYPE_REGISTRY[cls.__name__] = cls
    return _TYPE_REGISTRY


class ActionRegistry:
    """操作注册表：创建/更新实体 + 方法调用"""

    def __init__(self, graph_store):
        self.store = graph_store
        self._audit_log: List[Dict[str, Any]] = []

    def create_entity(self, entity_type: str, **properties) -> str:
        """创建并同步新实体"""
        registry = _get_type_registry()
        cls = registry.get(entity_type)
        if cls is None:
            return f"创建失败：未知实体类型 {entity_type}。可用: {', '.join(sorted(registry.keys())[:10])}..."

        try:
            from domain.enums import Status, PlanStatus, InboundStatus, ReqStatus
            if "status" in properties and isinstance(properties["status"], str):
                status_map = {
                    "active": Status.ACTIVE, "ACTIVE": Status.ACTIVE,
                    "draft": Status.ACTIVE, "scheduled": PlanStatus.SCHEDULED,
                    "pending": InboundStatus.PENDING, "delayed": InboundStatus.DELAYED,
                    "partial": ReqStatus.PARTIAL,
                }
                if properties["status"] in status_map:
                    properties["status"] = status_map[properties["status"]]

            instance = cls(**properties)
        except TypeError as e:
            return f"创建失败：参数不匹配 {e}。请提供正确的字段值。"

        self.store.sync_entity(instance)
        self._log("create_entity", {
            "entity_type": entity_type,
            "key": instance.instance_key,
            "properties": properties,
        })
        return f"✅ 已创建 {instance.instance_key} ({entity_type})"

    def update_entity(self, key: str, **properties) -> str:
        """更新实体属性"""
        g = self.store.get_graph()
        if not g.has_node(key):
            return f"更新失败：实例 {key} 不存在。可先用 search_fuzzy 检索。"

        entity_type = g.nodes[key].get("entity_type", "Unknown")
        for k, v in properties.items():
            g.nodes[key][k] = v

        self._log("update_entity", {"key": key, "updates": properties})
        updates = ", ".join(f"{k}={v}" for k, v in properties.items())
        return f"✅ 已更新 {key}: {updates}"

    def execute_action(self, key: str, action: str,
                       params: Optional[Dict] = None,
                       confirm: bool = False) -> str:
        """在指定实体上执行方法"""
        danger = DANGER_LEVELS.get(action, CAUTION)

        if danger == DANGEROUS and not confirm:
            return (
                f"⚠️ 操作 '{action}' (on {key}) 是【不可逆操作】, 需要用户二次确认。\n"
                f"请确认是否执行？若确认，请再次调用时设置 confirm=True。"
            )

        g = self.store.get_graph()
        if not g.has_node(key):
            return f"操作失败：实例 {key} 不存在。"

        entity_type = g.nodes[key].get("entity_type", "Unknown")
        params = params or {}

        if action == "cancel":
            g.nodes[key]["status"] = "CANCELLED"
            result = f"✅ 已取消 {key}, 状态更新为 CANCELLED"
        elif action == "confirm":
            g.nodes[key]["status"] = "COMPLETED"
            result = f"✅ 已确认 {key}, 状态更新为 COMPLETED"
        elif action == "close":
            g.nodes[key]["status"] = "CLOSED"
            result = f"✅ 已关闭 {key}"
        elif action == "resolve":
            g.nodes[key]["is_resolved"] = True
            result = f"✅ 已解决 {key} 告警"
        elif action == "lock":
            g.nodes[key]["status"] = "LOCKED"
            result = f"✅ 已锁定 {key}"
        elif action == "unlock":
            g.nodes[key]["status"] = "FREE"
            result = f"✅ 已解锁 {key}"
        elif action == "get_status":
            status = g.nodes[key].get("status", "UNKNOWN")
            result = f"{key} 当前状态: {status}"
        elif action == "is_low_stock":
            qty = g.nodes[key].get("available_qty", 0)
            safety = g.nodes[key].get("safety_stock", 0)
            result = f"{key} 可用 {qty}, 安全库存 {safety}. 低库存: {qty <= safety}"
        elif action == "reserve":
            qty = int(params.get("qty", 0))
            avail = g.nodes[key].get("available_qty", 0)
            if qty > avail:
                result = f"⚠️ 预留失败: 可用量 {avail} < 需求量 {qty}"
            else:
                g.nodes[key]["available_qty"] = avail - qty
                g.nodes[key]["reserved_qty"] = g.nodes[key].get("reserved_qty", 0) + qty
                result = f"✅ 已预留 {key} 数量 {qty}"
        elif action == "release":
            qty = int(params.get("qty", 0))
            reserved = g.nodes[key].get("reserved_qty", 0)
            if qty > reserved:
                result = f"⚠️ 释放失败: 预留量 {reserved} < 释放量 {qty}"
            else:
                g.nodes[key]["reserved_qty"] = reserved - qty
                g.nodes[key]["available_qty"] = g.nodes[key].get("available_qty", 0) + qty
                result = f"✅ 已释放 {key} 数量 {qty}"
        elif action == "increase":
            qty = int(params.get("qty", 0))
            g.nodes[key]["quantity"] = g.nodes[key].get("quantity", 0) + qty
            g.nodes[key]["available_qty"] = g.nodes[key].get("available_qty", 0) + qty
            result = f"✅ 已增加 {key} 库存 +{qty}"
        elif action == "decrease":
            qty = int(params.get("qty", 0))
            avail = g.nodes[key].get("available_qty", 0)
            if qty > avail:
                result = f"⚠️ 扣减失败: 可用量 {avail} < 扣减量 {qty}"
            else:
                g.nodes[key]["quantity"] = g.nodes[key].get("quantity", 0) - qty
                g.nodes[key]["available_qty"] = avail - qty
                result = f"✅ 已扣减 {key} 库存 -{qty}"
        else:
            result = f"未知操作 '{action}' on {key}。可用: cancel/confirm/close/resolve/get_status/is_low_stock/reserve/release/increase/decrease"

        self._log("execute_action", {
            "key": key, "action": action, "params": params,
            "danger_level": danger,
        })
        return result

    def propose_action(self, key: str, action: str,
                       params: Optional[Dict] = None) -> str:
        """提议一个操作，不执行，返回操作描述供用户确认"""
        danger = DANGER_LEVELS.get(action, CAUTION)
        detail = f"在 {key} 上执行 {action}"
        if params:
            detail += f", 参数: {params}"
        level_tag = {"safe": "🟢", "caution": "🟡", "dangerous": "🔴"}.get(danger, "⚪")
        return (
            f"【操作提议】{level_tag} {detail}\n"
            f"危险等级: {danger}\n"
            f"如需执行此操作，请回复'确认 {action} {key}'。"
        )

    def _log(self, operation: str, detail: Dict):
        entry = {
            "timestamp": datetime.now().isoformat() if isinstance(datetime.now, type) else str(date.today()),
            "operation": operation,
            "detail": detail,
        }
        self._audit_log.append(entry)

    def get_audit_log(self, limit: int = 10) -> List[Dict]:
        return self._audit_log[-limit:]
