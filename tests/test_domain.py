"""domain 模块 — 领域模型层功能测试

测试内容:
1. 所有 31 个实体能否正常实例化
2. 枚举值正确性
3. 业务方法（reserve/release、is_expired、is_urgent 等）
4. to_dict / from_dict 序列化/反序列化
5. instance_key 生成
6. 整体实体数量
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 先创建占位 InstancePool 避免 __post_init__ 报错
import pool.instance_pool as ip
ip.InstancePool._instances = {}
ip.InstancePool.register = lambda obj: ip.InstancePool._instances.setdefault(obj.__class__.__name__, []).append(obj)
ip.InstancePool.get_by_type = lambda t: ip.InstancePool._instances.get(t, [])

from datetime import datetime, date

from domain.models import (
    Warehouse, Zone, Location, ProductCategory, Product,
    Supplier, Customer, Carrier, User,
    ProductionLine, ProductionPlan, MaterialRequirement, BOM,
    PurchaseOrder, InboundOrder, InboundItem, QualityInspection,
    Inventory, Batch, Pallet,
    SalesOrder, OutboundOrder, OutboundItem,
    TransferOrder, TransferItem, InventoryCheck, CheckItem,
    Shipment, Equipment, StatusLog, Alert,
    ALL_ENTITIES,
)
from domain.enums import (
    WarehouseType, InboundStatus, OutboundStatus, BatchStatus,
    PlanStatus, ReqStatus, ShipmentStatus, AlertType, Severity,
)

PASS = 0
FAIL = 0

def check(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {msg}")
    else:
        FAIL += 1
        print(f"  ❌ {msg}")

print("=" * 60)
print("domain 模块测试")
print("=" * 60)

# === 1. 实体总数 ===
print("\n📦 1. 实体总数")
check(len(ALL_ENTITIES) == 31, f"应有 31 个实体，实际 {len(ALL_ENTITIES)}")

# === 2. 基础数据层实体实例化 ===
print("\n📦 2. 基础数据层 (9 个实体)")

w = Warehouse(warehouse_id=1, warehouse_code="WH-001", name="华东中心仓", address="上海市浦东新区")
check(w.warehouse_code == "WH-001", "Warehouse 实例化")
check(w.instance_key == "Warehouse:1", f"instance_key: {w.instance_key}")
check(w.type == WarehouseType.NORMAL, "枚举默认值")

z = Zone(zone_id=1, zone_code="Z-A01", name="收货区", zone_type=__import__('domain.enums', fromlist=['ZoneType']).ZoneType.RECEIVING)
check(z.zone_code == "Z-A01", "Zone 实例化")

from domain.enums import ZoneType
z2 = Zone(zone_id=2, zone_code="Z-B01", name="存储区", zone_type=ZoneType.STORAGE)
check(z2.zone_type == ZoneType.STORAGE, "Zone 存储区")

loc = Location(location_id=1, location_code="A-01-01-01", zone_id=1)
check(loc.is_available(), "Location 初始空闲")
loc.lock()
check(not loc.is_available(), "Location lock()")
loc.unlock()
check(loc.is_available(), "Location unlock()")

cat = ProductCategory(category_id=1, category_code="C001", name="电子产品")
check(cat.get_full_path() == "电子产品", "ProductCategory")

p = Product(sku_id=1, sku_code="P-001", name="螺丝 M8", min_stock=10, safety_stock=5)
check(p.sku_code == "P-001", "Product 实例化")

s = Supplier(supplier_id=1024, supplier_code="S-1024", name="华东五金供应", lead_time=3)
check(s.supplier_code == "S-1024", "Supplier 实例化")
check(s.instance_key == "Supplier:1024", f"Supplier instance_key: {s.instance_key}")

c = Customer(customer_id=1, customer_code="C-001", name="小明电子")
check(c.customer_code == "C-001", "Customer 实例化")

car = Carrier(carrier_id=1, carrier_code="SF-001", name="顺丰速运")
check(car.name == "顺丰速运", "Carrier 实例化")

u = User(user_id=1, username="admin", role="admin")
check(u.instance_key == "User:1", "User 实例化")

# === 3. 生产管理层实体 ===
print("\n📦 3. 生产管理层 (4 个实体)")

pl = ProductionLine(line_id=1, line_code="L001", name="组装线1号")
check(pl.line_code == "L001", "ProductionLine 实例化")

pp = ProductionPlan(plan_id=1, plan_no="PP-001", product_id=100, line_id=1,
                    planned_qty=1000, start_date=date(2026, 8, 11), status=PlanStatus.SCHEDULED)
check(pp.plan_no == "PP-001", "ProductionPlan 实例化")
check(pp.status == PlanStatus.SCHEDULED, "生产计划状态")

mr = MaterialRequirement(req_id=1, plan_id=1, product_id=88, required_qty=500, fulfilled_qty=350,
                         required_date=date(2026, 8, 12), status=ReqStatus.PARTIAL)
check(mr.get_shortage() == 150, f"MaterialRequirement 缺口应为 150，实际 {mr.get_shortage()}")
check(mr.is_urgent(), "缺料应为紧急")

bom = BOM(bom_id=1, parent_product_id=100, child_product_id=88, quantity=5.0, is_key_material=True)
check(bom.parent_product_id == 100, "BOM 实例化")
check(bom.quantity == 5.0, "BOM 用量比 5:1")
check(bom.is_key_material, "BOM 关键物料标记")

# === 4. 入库管理层实体 ===
print("\n📦 4. 入库管理层 (4 个实体)")

po = PurchaseOrder(po_id=1, po_no="PO-001", supplier_id=1024)
check(po.instance_key == "PurchaseOrder:1", "PurchaseOrder 实例化")

io = InboundOrder(inbound_id=1, inbound_no="IB-001", warehouse_id=1, supplier_id=1024,
                  status=InboundStatus.DELAYED, delay_days=3)
check(io.status == InboundStatus.DELAYED, "InboundOrder DELAYED 状态")
check(io.delay_days == 3, "InboundOrder 延迟天数")
io.confirm()
check(io.status == InboundStatus.COMPLETED, "InboundOrder confirm()")

ii = InboundItem(item_id=1, inbound_id=1, sku_id=88, expected_qty=100, actual_qty=0, batch_no="B-001")
check(ii.expected_qty == 100, "InboundItem 预期数量")
check(ii.validate_qty(), "InboundItem validate_qty()")

qi = QualityInspection(inspection_id=1, inspection_no="QI-001", inbound_id=1, inbound_item_id=1)
check(qi.result.value == "待检", f"QualityInspection 初始状态: {qi.result.value}")

# === 5. 库存管理层实体 ===
print("\n📦 5. 库存管理层 (3 个实体)")

inv = Inventory(inventory_id=1, sku_id=88, location_id=1, quantity=500, available_qty=500)
check(inv.quantity == 500, "Inventory 实例化")
inv.reserve(100)
check(inv.reserved_qty == 100 and inv.available_qty == 400, f"Inventory reserve(): available={inv.available_qty}, reserved={inv.reserved_qty}")
inv.release(50)
check(inv.available_qty == 450, f"Inventory release(): available={inv.available_qty}")
inv.increase(200)
check(inv.quantity == 700, f"库存增加 200，当前 {inv.quantity}")

batch = Batch(batch_id=1, batch_no="B-240801", sku_id=88, expiry_date=date(2027, 8, 1))
check(not batch.is_expired(), "Batch 未过期")
rem = batch.get_remaining_days()
check(rem > 0, f"Batch 剩余 {rem} 天")
expired_batch = Batch(batch_id=99, batch_no="B-E0001", sku_id=99, expiry_date=date(2020, 1, 1))
check(expired_batch.is_expired(), "Batch 已过期")

pal = Pallet(pallet_id=1, pallet_code="PLT-001", status=__import__('domain.enums', fromlist=['PalletStatus']).PalletStatus.FREE)
check(pal.instance_key == "Pallet:1", "Pallet 实例化")

# === 6. 出库管理层实体 ===
print("\n📦 6. 出库管理层 (3 个实体)")

so = SalesOrder(so_id=1, so_no="SO-001", customer_id=1)
check(so.so_no == "SO-001", "SalesOrder 实例化")

oo = OutboundOrder(outbound_id=1, outbound_no="OB-001", warehouse_id=1, customer_id=1)
check(oo.outbound_no == "OB-001", "OutboundOrder 实例化")

oi = OutboundItem(item_id=1, outbound_id=1, sku_id=100, qty=200)
oi.pick(100)
check(oi.picked_qty == 100, f"OutboundItem pick(): {oi.picked_qty}")
oi.ship(50)
check(oi.shipped_qty == 50, f"OutboundItem ship(): {oi.shipped_qty}")

# === 7. 库内作业层实体 ===
print("\n📦 7. 库内作业层 (4 个实体)")

to = TransferOrder(transfer_id=1, transfer_no="TF-001", warehouse_id=1, from_location_id=1, to_location_id=2)
check(to.transfer_no == "TF-001", "TransferOrder 实例化")
to.execute()
check(to.status.value == "已完成", f"TransferOrder 执行后: {to.status.value}")

ti = TransferItem(item_id=1, transfer_id=1, sku_id=88, qty=100)
check(ti.qty == 100, "TransferItem 实例化")

ic = InventoryCheck(check_id=1, check_no="CK-001", warehouse_id=1, check_type=__import__('domain.enums', fromlist=['CheckType']).CheckType.FULL)
check(ic.instance_key == "InventoryCheck:1", "InventoryCheck 实例化")

ci = CheckItem(item_id=1, check_id=1, location_id=1, sku_id=88, system_qty=500, actual_qty=495)
ci.confirm_diff()
check(ci.diff_qty == -5, f"盘点差异应为 -5，实际 {ci.diff_qty}")

# === 8. 物流与设备层实体 ===
print("\n📦 8. 物流与设备层 (2 个实体)")

ship = Shipment(shipment_id=1, tracking_no="SF123456", carrier_id=1, origin="上海", destination="北京")
check(ship.tracking_no == "SF123456", "Shipment 实例化")
ship.confirm_delivery()
check(ship.status == ShipmentStatus.DELIVERED, "Shipment 确认签收")

eq = Equipment(equipment_id=1, equipment_code="FKL-001", equipment_type=__import__('domain.enums', fromlist=['EquipmentType']).EquipmentType.FORKLIFT)
check(eq.equipment_code == "FKL-001", "Equipment 实例化")

# === 9. 监控告警层实体 ===
print("\n📦 9. 监控告警层 (2 个实体)")

log = StatusLog(log_id=1, entity_type="InboundOrder", entity_id=1, from_status="PENDING", to_status="DELAYED")
check(log.entity_type == "InboundOrder", "StatusLog 实例化")

alert = Alert(alert_id=1, alert_type=AlertType.DELAY, severity=Severity.CRITICAL,
              related_entity_type="InboundOrder", related_entity_id=1, title="入库延迟")
check(alert.severity == Severity.CRITICAL, "Alert 严重级别")
alert.resolve()
check(alert.is_resolved, "Alert resolve()")

# === 10. 序列化测试 ===
print("\n📦 10. 序列化/反序列化")

d = s.to_dict()
check(d["supplier_code"] == "S-1024", "to_dict 字段正确")
check("name" in d, "to_dict 含 name")

s2 = Supplier.from_dict(d)
check(s2.supplier_code == "S-1024", "from_dict 还原 supplier_code 正确")
check(s2.name == "华东五金供应", "from_dict 还原 name 正确")

# === 11. 关键业务场景 ===
print("\n📦 11. 业务场景集成")

check(pp.is_affected_by(88), "生产计划 PP-001 受 P-88 影响")  # MR 关联了 plan_id=1, product_id=88
check(not pp.is_affected_by(999), "生产计划 PP-001 不受 P-999 影响")

# === 结果汇总 ===
total = PASS + FAIL
print(f"\n{'=' * 60}")
print(f"测试结果: {PASS}/{total} 通过, {FAIL} 失败")
if FAIL == 0:
    print("🎉 domain 模块全部通过！")
else:
    print(f"⚠️  {FAIL} 项失败！")
print(f"{'=' * 60}")
