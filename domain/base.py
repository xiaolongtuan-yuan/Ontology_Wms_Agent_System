# domain/base.py
"""领域实体基类 — 自动注册到 InstancePool + 提供序列化能力"""
import dataclasses
from typing import Any, Dict


class DomainEntity:
    """
    所有领域实体的基类。
    
    功能：
    1. 自动注册到全局 InstancePool（如果已导入）
    2. to_dict() 序列化为字典（用于 Neo4j/NetworkX 同步）
    3. from_dict() 反序列化
    """

    def __post_init__(self):
        """dataclass 初始化后自动注册"""
        try:
            from pool.instance_pool import InstancePool
            InstancePool.register(self)
        except ImportError:
            pass  # pool 模块尚未加载时跳过

    def to_dict(self) -> Dict[str, Any]:
        """序列化为字典 — 只取基础类型字段，过滤对象引用"""
        result = {}
        for f in dataclasses.fields(self):
            val = getattr(self, f.name)
            if isinstance(val, (str, int, float, bool, type(None))):
                result[f.name] = val
            elif hasattr(val, 'value'):  # Enum
                result[f.name] = val.value
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DomainEntity":
        """从字典反序列化"""
        field_types = {f.name: f.type for f in dataclasses.fields(cls)}
        kwargs = {}
        for k, v in data.items():
            if k in field_types:
                kwargs[k] = v
        return cls(**kwargs)

    @property
    def entity_type(self) -> str:
        return self.__class__.__name__

    @property
    def instance_key(self) -> str:
        """唯一实例键，格式: ClassName:id"""
        entity_id = getattr(self, 'id', None) or \
                    getattr(self, f'{self.__class__.__name__.lower()}_id', None) or \
                    id(self)
        return f"{self.entity_type}:{entity_id}"

    def __repr__(self):
        return f"<{self.instance_key}>"
