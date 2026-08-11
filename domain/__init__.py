# domain/__init__.py
from .models import (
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
from .enums import *
from .base import DomainEntity

__all__ = [
    # 实体
    'Warehouse', 'Zone', 'Location', 'ProductCategory', 'Product',
    'Supplier', 'Customer', 'Carrier', 'User',
    'ProductionLine', 'ProductionPlan', 'MaterialRequirement', 'BOM',
    'PurchaseOrder', 'InboundOrder', 'InboundItem', 'QualityInspection',
    'Inventory', 'Batch', 'Pallet',
    'SalesOrder', 'OutboundOrder', 'OutboundItem',
    'TransferOrder', 'TransferItem', 'InventoryCheck', 'CheckItem',
    'Shipment', 'Equipment', 'StatusLog', 'Alert',
    'ALL_ENTITIES', 'DomainEntity',
]
