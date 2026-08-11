# graph/seed.py
"""种子数据生成器 — 为测试创建完整的仓储物流场景实例"""
from datetime import datetime, date, timedelta
from typing import Dict, List, Any

from domain.models import (
    Warehouse, Zone, Location, ProductCategory, Product,
    Supplier, Customer, Carrier, User,
    ProductionLine, ProductionPlan, MaterialRequirement, BOM,
    PurchaseOrder, InboundOrder, InboundItem, QualityInspection,
    Inventory, Batch, Pallet,
    SalesOrder, OutboundOrder, OutboundItem,
    TransferOrder, TransferItem, InventoryCheck, CheckItem,
    Shipment, Equipment, StatusLog, Alert,
)
from domain.enums import (
    WarehouseType, ZoneType, LocationType, LocationStatus,
    InboundStatus, OutboundStatus, POStatus, BatchStatus,
    PlanStatus, ReqStatus, ShipmentStatus, ItemStatus,
    Severity, AlertType, Role, Condition,
)
from pool.instance_pool import InstancePool


def generate_seed_data() -> Dict[str, Any]:
    """
    生成完整的种子数据。
    
    核心场景：供应商 S-1024 的物料 P-88 延迟 3 天，
    影响生产计划 PP-001（成品 P-100 需要 P-88）。
    """
    InstancePool.clear()
    entities: Dict[str, List] = {}
    relations: List = []  # (src_entity, tgt_entity, rel_type, props)

    def add(collection: str, entity):
        entities.setdefault(collection, []).append(entity)
        return entity

    def relate(src, tgt, rel_type: str, **props):
        relations.append((src, tgt, rel_type, props))

    # ── 仓库/库区/库位 ──
    wh = add("warehouses", Warehouse(warehouse_id=1, warehouse_code="WH-001",
        name="华东中心仓", address="上海市浦东新区", area=50000, type=WarehouseType.NORMAL))

    zone_r = add("zones", Zone(zone_id=1, zone_code="Z-R01", name="收货区", 
        zone_type=ZoneType.RECEIVING, warehouse_id=1))
    zone_s = add("zones", Zone(zone_id=2, zone_code="Z-S01", name="存储区A",
        zone_type=ZoneType.STORAGE, warehouse_id=1))
    zone_p = add("zones", Zone(zone_id=3, zone_code="Z-P01", name="拣货区",
        zone_type=ZoneType.PICKING, warehouse_id=1))

    relate(wh, zone_r, "HAS_ZONE")
    relate(wh, zone_s, "HAS_ZONE")
    relate(wh, zone_p, "HAS_ZONE")

    locs = []
    for i in range(1, 6):
        loc = Location(location_id=i, location_code=f"A-01-0{i}-01",
            location_type=LocationType.SHELF, zone_id=2, capacity=1000)
        add("locations", loc)
        locs.append(loc)
        relate(zone_s, loc, "HAS_LOCATION")

    # ── 产品/类别 ──
    cat = add("categories", ProductCategory(category_id=1, category_code="C-ELE", name="电子元件"))
    sub_cat = add("categories", ProductCategory(category_id=2, category_code="C-ELE-SCR", 
        name="螺丝类", parent_id=1, level=2))
    relate(cat, sub_cat, "HAS_SUBCATEGORY")

    p88 = add("products", Product(sku_id=88, sku_code="P-88", name="M8不锈钢螺丝",
        category_id=2, unit="个", weight=0.01, safety_stock=200, min_stock=500,
        storage_condition=Condition.DRY))
    p100 = add("products", Product(sku_id=100, sku_code="P-100", name="电子控制面板X",
        category_id=1, unit="台", weight=2.5, safety_stock=10, min_stock=50))
    p99 = add("products", Product(sku_id=99, sku_code="P-99", name="M6不锈钢螺丝",
        category_id=2, unit="个", weight=0.008, safety_stock=100))

    relate(p88, sub_cat, "BELONGS_TO_CATEGORY")
    relate(p100, cat, "BELONGS_TO_CATEGORY")
    relate(p99, sub_cat, "BELONGS_TO_CATEGORY")

    # ── 供应商 ──
    s1024 = add("suppliers", Supplier(supplier_id=1024, supplier_code="S-1024",
        name="华东五金供应有限公司", contact_person="张工", phone="13800001024",
        lead_time=5))
    s2056 = add("suppliers", Supplier(supplier_id=2056, supplier_code="S-2056",
        name="备用五金供应有限公司", contact_person="李工", phone="13800002056", 
        lead_time=3))
    s3012 = add("suppliers", Supplier(supplier_id=3012, supplier_code="S-3012",
        name="华南标准件", lead_time=7))

    relate(s1024, p88, "SUPPLIES")
    relate(s2056, p88, "SUPPLIES")
    relate(s3012, p99, "SUPPLIES")

    # ── 客户/承运商 ──
    c1 = add("customers", Customer(customer_id=1, customer_code="C-001", 
        name="小明电子科技有限公司", phone="13900000001"))
    car = add("carriers", Carrier(carrier_id=1, carrier_code="SF-001", 
        name="顺丰速运"))

    # ── 用户 ──
    admin = add("users", User(user_id=1, username="admin", real_name="系统管理员", 
        role=Role.ADMIN))
    op = add("users", User(user_id=2, username="operator", real_name="仓库操作员", 
        role=Role.OPERATOR))

    # ── 生产线 ──
    line = add("lines", ProductionLine(line_id=1, line_code="L001", 
        name="组装线1号", warehouse_id=1, capacity=2000))
    relate(line, wh, "LOCATED_AT")

    # ── BOM（物料清单） ──
    bom1 = add("boms", BOM(bom_id=1, parent_product_id=100, child_product_id=88, 
        quantity=5.0, level=1, is_key_material=True))
    relate(p100, p88, "BOM_PARENT", quantity=5.0)

    # ── 生产计划 + 物料需求 ──
    pp1 = add("plans", ProductionPlan(plan_id=1, plan_no="PP-001", product_id=100,
        line_id=1, planned_qty=200, start_date=date(2026, 8, 11), 
        end_date=date(2026, 8, 18), status=PlanStatus.SCHEDULED, priority=1))
    relate(pp1, line, "EXECUTED_ON")
    relate(pp1, p100, "PRODUCES")

    mr1 = add("requirements", MaterialRequirement(req_id=1, plan_id=1, 
        product_id=88, required_qty=500, fulfilled_qty=350, 
        required_date=date(2026, 8, 12), status=ReqStatus.PARTIAL))
    relate(pp1, mr1, "HAS_REQUIREMENT")
    relate(mr1, p88, "REQUIRES")

    # ── 采购订单 ──
    po = add("pos", PurchaseOrder(po_id=1, po_no="PO-20260801-001", 
        supplier_id=1024, status=POStatus.PARTIAL_RECEIVED, 
        expected_date=date(2026, 8, 3), total_amount=50000))
    relate(s1024, po, "HAS_PO")

    # ── 入库单（延迟！）──
    io1 = add("inbounds", InboundOrder(inbound_id=1, inbound_no="IB-20260801-001",
        warehouse_id=1, supplier_id=1024, po_id=1, 
        status=InboundStatus.DELAYED, expected_date=date(2026, 8, 3),
        delay_days=3))
    relate(io1, wh, "RECEIVED_AT")
    relate(io1, po, "REFERENCES_PO")
    relate(s1024, io1, "FROM_SUPPLIER")

    ii1 = add("inbound_items", InboundItem(item_id=1, inbound_id=1, sku_id=88,
        expected_qty=500, actual_qty=0, batch_no="B-20260801",
        target_location_id=1, status=ItemStatus.PENDING))
    relate(io1, ii1, "CONTAINS")
    relate(ii1, p88, "OF_PRODUCT")

    # ── 质检 ──
    qi = add("inspections", QualityInspection(inspection_id=1, 
        inspection_no="QI-001", inbound_id=1, inbound_item_id=1, inspector_id=2))
    relate(ii1, qi, "INSPECTED_BY")

    # ── 批次 ──
    b1 = add("batches", Batch(batch_id=1, batch_no="B-20260715", sku_id=88,
        supplier_id=1024, production_date=date(2026, 7, 15),
        expiry_date=date(2027, 7, 15), status=BatchStatus.ACTIVE))
    relate(b1, p88, "BATCH_OF")

    b2 = add("batches", Batch(batch_id=2, batch_no="B-20260601", sku_id=88,
        supplier_id=2056, production_date=date(2026, 6, 1),
        expiry_date=date(2027, 6, 1), status=BatchStatus.ACTIVE))
    relate(b2, p88, "BATCH_OF")

    # ── 库存（现有库存，不含延迟部分）──
    inv1 = add("inventories", Inventory(inventory_id=1, sku_id=88, location_id=1,
        batch_id=1, quantity=350, available_qty=350))
    relate(inv1, p88, "STOCKS")
    relate(inv1, locs[0], "STORED_AT")
    relate(inv1, b1, "BELONGS_TO_BATCH")

    inv2 = add("inventories", Inventory(inventory_id=2, sku_id=88, location_id=2,
        batch_id=2, quantity=200, available_qty=200))
    relate(inv2, p88, "STOCKS")
    relate(inv2, locs[1], "STORED_AT")
    relate(inv2, b2, "BELONGS_TO_BATCH")

    inv3 = add("inventories", Inventory(inventory_id=3, sku_id=100, location_id=3,
        quantity=30, available_qty=30))

    # ── 出库订单 ──
    so = add("sos", SalesOrder(so_id=1, so_no="SO-20260805-001", customer_id=1,
        status=__import__('domain.enums', fromlist=['SOStatus']).SOStatus.CONFIRMED))
    relate(c1, so, "PLACES_SO")

    oo = add("outbounds", OutboundOrder(outbound_id=1, outbound_no="OB-20260805-001",
        warehouse_id=1, customer_id=1, so_id=1, status=OutboundStatus.PENDING))
    relate(oo, wh, "SHIPPED_FROM")
    relate(oo, so, "REFERENCES_SO")
    relate(c1, oo, "PLACES")

    oi = add("outbound_items", OutboundItem(item_id=1, outbound_id=1, sku_id=100,
        qty=20, status=ItemStatus.PENDING))
    relate(oo, oi, "CONTAINS")
    relate(oi, p100, "OF_PRODUCT")

    # ── 运输单 ──
    ship = add("shipments", Shipment(shipment_id=1, tracking_no="SF1234567890",
        carrier_id=1, related_order_id=1, origin="上海", destination="杭州",
        status=ShipmentStatus.IN_TRANSIT))
    relate(car, ship, "HANDLES")
    relate(ship, oo, "SHIPS")

    # ── 设备 ──
    fkl = add("equipment", Equipment(equipment_id=1, equipment_code="FKL-001",
        warehouse_id=1))
    relate(fkl, wh, "LOCATED_AT")

    # ── 状态日志 ──
    log = add("logs", StatusLog(log_id=1, entity_type="InboundOrder", entity_id=1,
        from_status="PENDING", to_status="DELAYED", operator_id=1,
        remark="供应商通知延迟3天"))
    relate(log, io1, "LOGS_STATUS_OF")

    # ── 告警 ──
    alert = add("alerts", Alert(alert_id=1, alert_type=AlertType.DELAY,
        severity=Severity.CRITICAL, related_entity_type="InboundOrder",
        related_entity_id=1, title="入库延迟", 
        message="供应商 S-1024 的入库单 IB-20260801-001 延迟 3 天，影响生产计划 PP-001"))
    relate(alert, io1, "ALERTS_ON")

    # ── 托盘 ──
    plt = add("pallets", Pallet(pallet_id=1, pallet_code="PLT-001",
        location_id=1))

    return {
        "entities": entities,
        "relations": relations,
        "summary": {
            "total_entities": InstancePool.count(),
            "total_relations": len(relations),
            "scenario": "供应商 S-1024 延迟 3 天 → 影响生产计划 PP-001",
        }
    }
