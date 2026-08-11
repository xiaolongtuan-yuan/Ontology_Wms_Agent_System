# domain/models.py
"""仓储管理系统 — 31 个领域实体 (基于 UML v2 本体对象图谱)"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, date
from typing import List, Optional

from .base import DomainEntity
from .enums import (
    WarehouseType, ZoneType, LocationType, LocationStatus,
    Status, CustomerType, ServiceType, InboundType, InboundStatus,
    OutboundType, OutboundStatus, POStatus, SOStatus,
    TransferStatus, CheckType, CheckStatus, ShipmentStatus,
    BatchStatus, PalletType, PalletStatus, PlanStatus, ReqStatus,
    InspectionResult, EquipmentType, EquipmentStatus, ItemStatus,
    Severity, AlertType, Role, OrderType, Condition,
)


# ==================== 基础数据层 (9 个实体) ====================

@dataclass
class Warehouse(DomainEntity):
    warehouse_id: int
    warehouse_code: str
    name: str
    address: str
    area: float = 0.0
    type: WarehouseType = WarehouseType.NORMAL
    contact_person: str = ""
    phone: str = ""
    status: Status = Status.ACTIVE
    create_time: datetime = field(default_factory=datetime.now)

    @property
    def id(self): return self.warehouse_id

    def get_total_capacity(self) -> float: return self.area
    def get_utilization_rate(self) -> float: return 0.0


@dataclass
class Zone(DomainEntity):
    zone_id: int
    zone_code: str
    name: str
    zone_type: ZoneType = ZoneType.STORAGE
    warehouse_id: int = 0
    temperature: float = 25.0
    humidity: float = 50.0

    @property
    def id(self): return self.zone_id

    def is_full(self) -> bool: return False


@dataclass
class Location(DomainEntity):
    location_id: int
    location_code: str
    barcode: str = ""
    location_type: LocationType = LocationType.SHELF
    zone_id: int = 0
    capacity: float = 0.0
    length: float = 0.0
    width: float = 0.0
    height: float = 0.0
    status: LocationStatus = LocationStatus.FREE

    @property
    def id(self): return self.location_id

    def is_available(self) -> bool: return self.status == LocationStatus.FREE
    def lock(self): self.status = LocationStatus.LOCKED
    def unlock(self): self.status = LocationStatus.FREE


@dataclass
class ProductCategory(DomainEntity):
    category_id: int
    category_code: str
    name: str
    parent_id: Optional[int] = None
    level: int = 1

    @property
    def id(self): return self.category_id

    def get_full_path(self) -> str: return self.name


@dataclass
class Product(DomainEntity):
    sku_id: int
    sku_code: str
    name: str
    category_id: int = 0
    unit: str = "个"
    spec: str = ""
    barcode: str = ""
    weight: float = 0.0
    volume: float = 0.0
    shelf_life: int = 0
    storage_condition: Condition = Condition.NORMAL
    min_stock: int = 0
    max_stock: int = 0
    safety_stock: int = 0
    status: Status = Status.ACTIVE

    @property
    def id(self): return self.sku_id

    def is_low_stock(self) -> bool:
        from pool.instance_pool import InstancePool
        total = 0
        for inv in InstancePool.get_by_type("Inventory"):
            if getattr(inv, 'sku_id', None) == self.sku_id:
                total += inv.quantity
        return total <= self.safety_stock


@dataclass
class Supplier(DomainEntity):
    supplier_id: int
    supplier_code: str
    name: str
    contact_person: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    bank_account: str = ""
    tax_id: str = ""
    status: Status = Status.ACTIVE
    lead_time: int = 0
    cooperation_date: Optional[date] = None

    @property
    def id(self): return self.supplier_id


@dataclass
class Customer(DomainEntity):
    customer_id: int
    customer_code: str
    name: str
    contact_person: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    customer_type: CustomerType = CustomerType.RETAIL
    credit_level: str = "A"
    status: Status = Status.ACTIVE

    @property
    def id(self): return self.customer_id


@dataclass
class Carrier(DomainEntity):
    carrier_id: int
    carrier_code: str
    name: str
    contact_person: str = ""
    phone: str = ""
    service_type: ServiceType = ServiceType.EXPRESS
    tracking_url: str = ""
    status: Status = Status.ACTIVE

    @property
    def id(self): return self.carrier_id


@dataclass
class User(DomainEntity):
    user_id: int
    username: str
    real_name: str = ""
    role: Role = Role.OPERATOR
    department: str = ""
    phone: str = ""
    status: Status = Status.ACTIVE
    last_login: Optional[datetime] = None

    @property
    def id(self): return self.user_id

    def has_permission(self, perm: str) -> bool: return True


# ==================== 生产管理层 (4 个实体) ====================

@dataclass
class ProductionLine(DomainEntity):
    line_id: int
    line_code: str
    name: str
    warehouse_id: int = 0
    capacity: float = 0.0
    status: Status = Status.ACTIVE

    @property
    def id(self): return self.line_id


@dataclass
class ProductionPlan(DomainEntity):
    plan_id: int
    plan_no: str
    product_id: int
    line_id: int
    planned_qty: int = 0
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    status: PlanStatus = PlanStatus.SCHEDULED
    priority: int = 0

    @property
    def id(self): return self.plan_id

    def is_affected_by(self, shortage_product_id: int) -> bool:
        """检查某个原料短缺是否会影响本生产计划"""
        from pool.instance_pool import InstancePool
        for mr in InstancePool.get_by_type("MaterialRequirement"):
            if getattr(mr, 'plan_id', None) == self.plan_id and \
               getattr(mr, 'product_id', None) == shortage_product_id:
                return mr.is_urgent()
        return False


@dataclass
class MaterialRequirement(DomainEntity):
    req_id: int
    plan_id: int
    product_id: int
    required_qty: int = 0
    fulfilled_qty: int = 0
    required_date: Optional[date] = None
    status: ReqStatus = ReqStatus.PENDING
    urgency_level: int = 0

    @property
    def id(self): return self.req_id

    def get_shortage(self) -> int:
        return max(0, self.required_qty - self.fulfilled_qty)

    def is_urgent(self) -> bool:
        return self.get_shortage() > 0


@dataclass
class BOM(DomainEntity):
    bom_id: int
    parent_product_id: int
    child_product_id: int
    quantity: float = 1.0
    level: int = 1
    is_key_material: bool = False

    @property
    def id(self): return self.bom_id


# ==================== 入库管理层 (4 个实体) ====================

@dataclass
class PurchaseOrder(DomainEntity):
    po_id: int
    po_no: str
    supplier_id: int
    status: POStatus = POStatus.DRAFT
    create_time: datetime = field(default_factory=datetime.now)
    expected_date: Optional[date] = None
    creator_id: int = 0
    total_amount: float = 0.0
    remark: str = ""

    @property
    def id(self): return self.po_id


@dataclass
class InboundOrder(DomainEntity):
    inbound_id: int
    inbound_no: str
    warehouse_id: int
    supplier_id: int
    po_id: Optional[int] = None
    inbound_type: InboundType = InboundType.PURCHASE
    status: InboundStatus = InboundStatus.PENDING
    expected_date: Optional[date] = None
    actual_date: Optional[date] = None
    creator_id: int = 0
    delay_days: int = 0
    create_time: datetime = field(default_factory=datetime.now)
    remark: str = ""

    @property
    def id(self): return self.inbound_id

    def confirm(self):
        self.status = InboundStatus.COMPLETED
        self.actual_date = date.today()

    def close(self):
        if self.status != InboundStatus.COMPLETED:
            self.status = InboundStatus.CANCELLED


@dataclass
class InboundItem(DomainEntity):
    item_id: int
    inbound_id: int
    sku_id: int
    expected_qty: int = 0
    actual_qty: int = 0
    batch_no: str = ""
    production_date: Optional[date] = None
    expiry_date: Optional[date] = None
    target_location_id: int = 0
    status: ItemStatus = ItemStatus.PENDING

    @property
    def id(self): return self.item_id

    def validate_qty(self) -> bool: return self.actual_qty >= 0


@dataclass
class QualityInspection(DomainEntity):
    inspection_id: int
    inspection_no: str
    inbound_id: int
    inbound_item_id: int
    inspector_id: int = 0
    result: InspectionResult = InspectionResult.PENDING
    defect_qty: int = 0
    inspection_time: Optional[datetime] = None
    notes: str = ""

    @property
    def id(self): return self.inspection_id


# ==================== 库存管理层 (3 个实体) ====================

@dataclass
class Inventory(DomainEntity):
    inventory_id: int
    sku_id: int
    location_id: int
    batch_id: int = 0
    quantity: int = 0
    available_qty: int = 0
    reserved_qty: int = 0
    locked_qty: int = 0
    last_update_time: datetime = field(default_factory=datetime.now)

    @property
    def id(self): return self.inventory_id

    def reserve(self, qty: int):
        if qty <= self.available_qty:
            self.available_qty -= qty
            self.reserved_qty += qty

    def release(self, qty: int):
        if qty <= self.reserved_qty:
            self.reserved_qty -= qty
            self.available_qty += qty

    def increase(self, qty: int):
        self.quantity += qty
        self.available_qty += qty

    def decrease(self, qty: int):
        if qty <= self.available_qty:
            self.quantity -= qty
            self.available_qty -= qty


@dataclass
class Batch(DomainEntity):
    batch_id: int
    batch_no: str
    sku_id: int
    supplier_id: int = 0
    production_date: Optional[date] = None
    expiry_date: Optional[date] = None
    receive_date: Optional[date] = None
    status: BatchStatus = BatchStatus.ACTIVE

    @property
    def id(self): return self.batch_id

    def is_expired(self) -> bool:
        if self.expiry_date:
            return date.today() > self.expiry_date
        return False

    def get_remaining_days(self) -> int:
        if self.expiry_date:
            return (self.expiry_date - date.today()).days
        return 9999


@dataclass
class Pallet(DomainEntity):
    pallet_id: int
    pallet_code: str
    pallet_type: PalletType = PalletType.WOODEN
    location_id: int = 0
    status: PalletStatus = PalletStatus.FREE
    capacity: int = 0

    @property
    def id(self): return self.pallet_id


# ==================== 出库管理层 (3 个实体) ====================

@dataclass
class SalesOrder(DomainEntity):
    so_id: int
    so_no: str
    customer_id: int
    status: SOStatus = SOStatus.DRAFT
    create_time: datetime = field(default_factory=datetime.now)
    expected_date: Optional[date] = None
    ship_to_address: str = ""
    total_amount: float = 0.0
    remark: str = ""

    @property
    def id(self): return self.so_id


@dataclass
class OutboundOrder(DomainEntity):
    outbound_id: int
    outbound_no: str
    warehouse_id: int
    customer_id: int
    so_id: Optional[int] = None
    outbound_type: OutboundType = OutboundType.SALES
    status: OutboundStatus = OutboundStatus.PENDING
    expected_date: Optional[date] = None
    actual_date: Optional[date] = None
    creator_id: int = 0
    ship_to_address: str = ""
    create_time: datetime = field(default_factory=datetime.now)

    @property
    def id(self): return self.outbound_id

    def confirm(self):
        self.status = OutboundStatus.COMPLETED
        self.actual_date = date.today()


@dataclass
class OutboundItem(DomainEntity):
    item_id: int
    outbound_id: int
    sku_id: int
    qty: int = 0
    picked_qty: int = 0
    shipped_qty: int = 0
    source_location_id: int = 0
    batch_id: int = 0
    status: ItemStatus = ItemStatus.PENDING

    @property
    def id(self): return self.item_id

    def pick(self, qty: int): self.picked_qty += qty
    def ship(self, qty: int): self.shipped_qty += qty


# ==================== 库内作业层 (4 个实体) ====================

@dataclass
class TransferOrder(DomainEntity):
    transfer_id: int
    transfer_no: str
    warehouse_id: int
    from_location_id: int = 0
    to_location_id: int = 0
    status: TransferStatus = TransferStatus.PENDING
    creator_id: int = 0
    create_time: datetime = field(default_factory=datetime.now)
    execute_time: Optional[datetime] = None

    @property
    def id(self): return self.transfer_id

    def execute(self):
        self.status = TransferStatus.COMPLETED
        self.execute_time = datetime.now()


@dataclass
class TransferItem(DomainEntity):
    item_id: int
    transfer_id: int
    sku_id: int
    batch_id: int = 0
    qty: int = 0
    status: ItemStatus = ItemStatus.PENDING

    @property
    def id(self): return self.item_id


@dataclass
class InventoryCheck(DomainEntity):
    check_id: int
    check_no: str
    warehouse_id: int
    zone_id: int = 0
    check_type: CheckType = CheckType.FULL
    status: CheckStatus = CheckStatus.PLANNED
    planned_date: Optional[date] = None
    actual_date: Optional[date] = None
    creator_id: int = 0

    @property
    def id(self): return self.check_id


@dataclass
class CheckItem(DomainEntity):
    item_id: int
    check_id: int
    location_id: int
    sku_id: int
    batch_id: int = 0
    system_qty: int = 0
    actual_qty: int = 0
    diff_qty: int = 0
    status: ItemStatus = ItemStatus.PENDING

    @property
    def id(self): return self.item_id

    def confirm_diff(self):
        self.diff_qty = self.actual_qty - self.system_qty


# ==================== 物流与设备层 (2 个实体) ====================

@dataclass
class Shipment(DomainEntity):
    shipment_id: int
    tracking_no: str
    carrier_id: int
    related_order_type: OrderType = OrderType.OUTBOUND
    related_order_id: int = 0
    origin: str = ""
    destination: str = ""
    status: ShipmentStatus = ShipmentStatus.CREATED
    estimated_delivery: Optional[datetime] = None
    actual_delivery: Optional[datetime] = None
    create_time: datetime = field(default_factory=datetime.now)

    @property
    def id(self): return self.shipment_id

    def confirm_delivery(self):
        self.status = ShipmentStatus.DELIVERED
        self.actual_delivery = datetime.now()


@dataclass
class Equipment(DomainEntity):
    equipment_id: int
    equipment_code: str
    equipment_type: EquipmentType = EquipmentType.FORKLIFT
    model: str = ""
    warehouse_id: int = 0
    status: EquipmentStatus = EquipmentStatus.IDLE
    last_maintenance: Optional[date] = None
    next_maintenance: Optional[date] = None

    @property
    def id(self): return self.equipment_id


# ==================== 监控告警层 (2 个实体) ====================

@dataclass
class StatusLog(DomainEntity):
    log_id: int = 0
    entity_type: str = ""
    entity_id: int = 0
    from_status: str = ""
    to_status: str = ""
    timestamp: datetime = field(default_factory=datetime.now)
    operator_id: int = 0
    remark: str = ""

    @property
    def id(self): return self.log_id


@dataclass
class Alert(DomainEntity):
    alert_id: int
    alert_type: AlertType = AlertType.DELAY
    severity: Severity = Severity.INFO
    related_entity_type: str = ""
    related_entity_id: int = 0
    title: str = ""
    message: str = ""
    is_resolved: bool = False
    create_time: datetime = field(default_factory=datetime.now)

    @property
    def id(self): return self.alert_id

    def resolve(self): self.is_resolved = True


# ==================== 实体注册清单 ====================
ALL_ENTITIES = [
    Warehouse, Zone, Location, ProductCategory, Product,
    Supplier, Customer, Carrier, User,
    ProductionLine, ProductionPlan, MaterialRequirement, BOM,
    PurchaseOrder, InboundOrder, InboundItem, QualityInspection,
    Inventory, Batch, Pallet,
    SalesOrder, OutboundOrder, OutboundItem,
    TransferOrder, TransferItem, InventoryCheck, CheckItem,
    Shipment, Equipment, StatusLog, Alert,
]
