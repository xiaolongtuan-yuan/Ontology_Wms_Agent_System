# 模块 1：domain — 领域模型层

## 概述

领域模型层是整个 WMS Agent 系统的基石，定义了所有 31 个业务实体的数据结构与行为。这些实体是 TBox（术语层）的 Python 表示，也是后续所有模块（InstancePool、GraphStore、Agent）的依赖基础。

## 文件结构

```
domain/
├── __init__.py      # 模块导出
├── base.py          # DomainEntity 基类
├── enums.py         # 34 个枚举类型
└── models.py        # 31 个领域实体 dataclass
```

## 实体分类

| 层级 | 数量 | 实体 |
|------|------|------|
| 基础数据 | 9 | Warehouse, Zone, Location, ProductCategory, Product, Supplier, Customer, Carrier, User |
| 生产管理 | 4 | ProductionLine, ProductionPlan, MaterialRequirement, BOM |
| 入库管理 | 4 | PurchaseOrder, InboundOrder, InboundItem, QualityInspection |
| 库存管理 | 3 | Inventory, Batch, Pallet |
| 出库管理 | 3 | SalesOrder, OutboundOrder, OutboundItem |
| 库内作业 | 4 | TransferOrder, TransferItem, InventoryCheck, CheckItem |
| 物流设备 | 2 | Shipment, Equipment |
| 监控告警 | 2 | StatusLog, Alert |

## 核心设计原则

### 1. DomainEntity 基类
所有实体继承自 `DomainEntity`，获得以下能力：
- **自动注册**：`__post_init__` 自动调用 `InstancePool.register(self)`
- **全局唯一键**：`instance_key` 属性返回 `"ClassName:id"` 格式
- **序列化**：`to_dict()` / `from_dict()` 用于图数据库同步

### 2. 枚举驱动
所有状态、类型字段使用 Enum 而非魔术字符串，确保：
- 类型安全（IDE 自动补全）
- 约束检查（只能赋值为预定义值）
- 中文化值（UI 友好显示）

### 3. 三维度库存模型
```
Inventory = Location × Product(SKU) × Batch
```
每个 Inventory 实例关联一个库位、一个 SKU、一个批次，是库存管理的原子单位。

### 4. 单据-明细组合模式
```
InboundOrder  ──1:N──▶ InboundItem
OutboundOrder ──1:N──▶ OutboundItem
TransferOrder ──1:N──▶ TransferItem
InventoryCheck──1:N──▶ CheckItem
```

### 5. 业务方法内聚
每个实体封装自己的业务逻辑：
- `Inventory.reserve(qty)` / `release(qty)` / `increase(qty)` / `decrease(qty)`
- `ProductionPlan.is_affected_by(product_id)` — 判断某原料短缺是否影响该计划
- `MaterialRequirement.get_shortage()` / `is_urgent()`
- `Batch.is_expired()` / `get_remaining_days()`
- `CheckItem.confirm_diff()` — 计算盘点差异

## 关键实体详解

### BOM（物料清单）
```
BOM(parent_product_id=100, child_product_id=88, quantity=5.0, is_key_material=True)
```
表示成品 P-100 需要 5 单位原料 P-88。`BOM_PARENT` 自反关系是 Agent 多跳推理的第 4 跳。

### ProductionPlan + MaterialRequirement
```
ProductionPlan(plan_id=1, plan_no="PP-001", product_id=100, start_date=date(2026,8,11))
  → MaterialRequirement(req_id=1, plan_id=1, product_id=88, required_qty=500, fulfilled_qty=350)
```
这是"供应商延迟影响生产"查询链路的关键——从 Supplier 经 6 跳到 ProductionPlan。

## 测试结果

```
测试结果: 60/60 通过, 0 失败
🎉 domain 模块全部通过！
```

测试覆盖：
- 31 个实体实例化
- 枚举默认值与映射
- 业务方法正确性
- to_dict/from_dict 序列化往返
- instance_key 生成
- 集成场景（生产计划受原料影响）

## 依赖

- 无外部依赖（仅 Python 标准库 `dataclasses`, `enum`, `datetime`, `typing`）
- 弱依赖 `pool.instance_pool`（`__post_init__` 中 import，不存在时静默跳过）
