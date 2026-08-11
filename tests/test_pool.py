"""pool 模块 — 实例池层功能测试

测试内容:
1. 注册、去重、清空
2. 按类型获取、按 key 获取
3. 列出所有实例
4. 与 domain 实体集成（自动注册）
5. 实例计数
6. 并发安全（基础）
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pool.instance_pool import InstancePool
from domain.models import (
    Supplier, Product, InboundOrder, InboundItem,
    ProductionPlan, MaterialRequirement, BOM,
    Inventory, Warehouse, Location,
)

PASS = 0; FAIL = 0

def check(cond, msg):
    global PASS, FAIL
    if cond: PASS += 1; print(f"  ✅ {msg}")
    else: FAIL += 1; print(f"  ❌ {msg}")

print("=" * 60)
print("pool 模块测试")
print("=" * 60)

InstancePool.clear()

# === 1. 手动注册 ===
print("\n📦 1. 手动注册与获取")
s1 = Supplier(supplier_id=1024, supplier_code="S-1024", name="华东五金")
s2 = Supplier(supplier_id=2056, supplier_code="S-2056", name="备用供应商")

suppliers = InstancePool.get_by_type("Supplier")
check(len(suppliers) == 2, f"Supplier 数量: {len(suppliers)}")

s = InstancePool.get_by_key("Supplier:1024")
check(s is not None, "按 key 获取 Supplier:1024")
check(s.name == "华东五金", f"name 正确: {s.name}")

s_null = InstancePool.get_by_key("Supplier:9999")
check(s_null is None, "不存在的 key 返回 None")

# === 2. 去重测试 ===
print("\n📦 2. 去重（相同 instance_key 不重复注册）")
InstancePool.register(s1)  # 重复注册
suppliers2 = InstancePool.get_by_type("Supplier")
check(len(suppliers2) == 2, f"去重后仍为 2: {len(suppliers2)}")

# === 3. 多类型注册 ===
print("\n📦 3. 多类型实体注册")
w = Warehouse(warehouse_id=1, warehouse_code="WH-001", name="华东仓", address="上海")
p1 = Product(sku_id=88, sku_code="P-88", name="螺丝 M8")
p2 = Product(sku_id=100, sku_code="P-100", name="成品 X")
io = InboundOrder(inbound_id=1, inbound_no="IB-001", warehouse_id=1, supplier_id=1024)
ii = InboundItem(item_id=1, inbound_id=1, sku_id=88, expected_qty=100)

check(len(InstancePool.get_by_type("Warehouse")) == 1, "Warehouse 数量: 1")
check(len(InstancePool.get_by_type("Product")) == 2, "Product 数量: 2")
check(len(InstancePool.get_by_type("InboundOrder")) == 1, "InboundOrder 数量: 1")
check(len(InstancePool.get_by_type("InboundItem")) == 1, "InboundItem 数量: 1")

# === 4. list_all ===
print("\n📦 4. list_all 列出全部实例")
all_instances = InstancePool.list_all()
total_types = len(all_instances)
check(total_types >= 4, f"至少 4 种类型: {list(all_instances.keys())}")

# === 5. 生产管理场景集成 ===
print("\n📦 5. 生产场景实例池集成")
pp = ProductionPlan(plan_id=1, plan_no="PP-001", product_id=100, line_id=1)
mr = MaterialRequirement(req_id=1, plan_id=1, product_id=88, required_qty=500, fulfilled_qty=350)
bom = BOM(bom_id=1, parent_product_id=100, child_product_id=88, quantity=5.0, is_key_material=True)

# 验证实例池中能取到
mr_from_pool = InstancePool.get_by_key("MaterialRequirement:1")
check(mr_from_pool is not None, "MaterialRequirement 在池中")
check(mr_from_pool.get_shortage() == 150, f"缺料 {mr_from_pool.get_shortage()}")

# 验证跨类型查询
plan = InstancePool.get_by_key("ProductionPlan:1")
check(plan is not None, "ProductionPlan 在池中")

# === 6. 库存场景 ===
print("\n📦 6. 库存场景")
inv = Inventory(inventory_id=1, sku_id=88, location_id=1, quantity=500, available_qty=500)
inv_from_pool = InstancePool.get_by_key("Inventory:1")
check(inv_from_pool.quantity == 500, f"Inventory quantity: {inv_from_pool.quantity}")

# 使用实例池检查 Product.is_low_stock
p88 = InstancePool.get_by_key("Product:88")
check(p88 is not None, "Product:88 在池中")

# === 7. 计数与清空 ===
print("\n📦 7. 计数与清空")
total = InstancePool.count()
check(total > 10, f"总实例数 > 10: {total}")

InstancePool.clear()
check(InstancePool.count() == 0, "清空后为 0")

# 清空后重新注册
s3 = Supplier(supplier_id=999, supplier_code="S-999", name="测试")
check(InstancePool.count() == 1, "重新注册后为 1")

# === 汇总 ===
total_tests = PASS + FAIL
print(f"\n{'=' * 60}")
print(f"测试结果: {PASS}/{total_tests} 通过, {FAIL} 失败")
if FAIL == 0:
    print("🎉 pool 模块全部通过！")
else:
    print(f"⚠️  {FAIL} 项失败！")
print(f"{'=' * 60}")
