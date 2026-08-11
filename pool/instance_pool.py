# pool/instance_pool.py
"""全局实例池 — 所有领域实体的运行时注册中心"""
from typing import Dict, List, Any


class InstancePool:
    _instances: Dict[str, List[Any]] = {}

    @classmethod
    def register(cls, obj):
        """注册一个领域实体实例"""
        entity_type = obj.__class__.__name__
        if entity_type not in cls._instances:
            cls._instances[entity_type] = []
        # 防止重复注册（按 instance_key 去重）
        existing_keys = {getattr(x, 'instance_key', '') for x in cls._instances[entity_type]}
        if obj.instance_key not in existing_keys:
            cls._instances[entity_type].append(obj)

    @classmethod
    def get_by_type(cls, entity_type: str) -> List[Any]:
        """按类型获取所有实例"""
        return cls._instances.get(entity_type, [])

    @classmethod
    def get_by_key(cls, key: str) -> Any:
        """按 instance_key 获取实例"""
        for instances in cls._instances.values():
            for obj in instances:
                if getattr(obj, 'instance_key', '') == key:
                    return obj
        return None

    @classmethod
    def list_all(cls) -> Dict[str, List[str]]:
        """列出所有实例的 key"""
        result = {}
        for entity_type, instances in cls._instances.items():
            result[entity_type] = [getattr(o, 'instance_key', str(o)) for o in instances]
        return result

    @classmethod
    def clear(cls):
        """清空所有实例"""
        cls._instances.clear()

    @classmethod
    def count(cls) -> int:
        """实例总数"""
        return sum(len(v) for v in cls._instances.values())
