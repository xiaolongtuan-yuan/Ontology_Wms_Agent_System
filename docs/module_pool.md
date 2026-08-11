# 模块 2：pool — 实例池层

## 概述

InstancePool 是 ABox（实例层）的轻量内存注册中心。所有领域实体在 `__post_init__` 时自动注册到全局池中，使 Agent 可以通过 `instance_key` 查找任意实体并调用其业务方法。

## 文件结构

```
pool/
├── __init__.py          # 模块导出
└── instance_pool.py     # InstancePool 类
```

## 核心 API

```python
# 注册（自动调用）
InstancePool.register(obj)

# 查询
InstancePool.get_by_type("Supplier")        # → List[Supplier]
InstancePool.get_by_key("Supplier:1024")    # → Supplier | None

# 管理
InstancePool.list_all()                     # → Dict[str, List[str]]
InstancePool.count()                        # → int
InstancePool.clear()                        # → None
```

## 设计原则

### 1. 自动注册（无侵入）
实体在 `__post_init__` 中调用 `InstancePool.register(self)`，对业务代码透明。

### 2. 按 instance_key 去重
相同 `ClassName:id` 的实体不会重复注册，避免内存膨胀。

### 3. 实例索引存到图数据库节点
```
Neo4j 节点属性:
{
  instance_key: "Supplier:1024",
  supplier_code: "S-1024",
  name: "华东五金",
  _pool_key: "Supplier:1024"    ← 索引回 InstancePool
}
```

当 Agent 需要操作实体时：
1. Neo4j 查询返回 `instance_key`
2. `InstancePool.get_by_key(key)` 取回 Python 对象
3. 调用对象方法如 `supplier.activate()`

## 与图数据库的关系

```
┌──────────────────────────────────┐
│         InstancePool             │
│  (内存索引)                       │
│                                  │
│  Supplier:1024 → <Supplier obj>  │
│  Product:88    → <Product obj>   │
│  Inventory:1   → <Inventory obj> │
└──────────┬───────────────────────┘
           │ instance_key
           ▼
┌──────────────────────────────────┐
│       Neo4j / NetworkX           │
│  (图结构)                        │
│                                  │
│  [Supplier:1024]──SUPPLIES──▶[Product:88]  │
│  [Product:88]  ←─BOM_PARENT──[Product:100] │
└──────────────────────────────────┘
```

## 测试结果

```
测试结果: 18/18 通过, 0 失败
🎉 pool 模块全部通过！
```

测试覆盖：
- 手动注册与按类型/key 查询
- 去重机制
- 多类型实体管理
- 与 domain 实体的自动注册集成
- 计数与清空
