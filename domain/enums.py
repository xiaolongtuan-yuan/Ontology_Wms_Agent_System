# domain/enums.py
"""仓储管理系统 — 所有枚举类型定义"""
from enum import Enum


class WarehouseType(Enum):
    NORMAL = "常温"
    COLD = "冷链"
    HAZARD = "危险品"


class ZoneType(Enum):
    RECEIVING = "收货区"
    STORAGE = "存储区"
    PICKING = "拣货区"
    SHIPPING = "发货区"
    RETURN = "退货区"
    INSPECTION = "质检区"


class LocationType(Enum):
    SHELF = "货架位"
    FLOOR = "地面位"
    PALLET = "托盘位"


class LocationStatus(Enum):
    FREE = "空闲"
    OCCUPIED = "占用"
    LOCKED = "锁定"


class Status(Enum):
    ACTIVE = "启用"
    INACTIVE = "停用"
    DELETED = "已删除"


class CustomerType(Enum):
    RETAIL = "零售"
    WHOLESALE = "批发"
    ENTERPRISE = "企业"


class ServiceType(Enum):
    EXPRESS = "快递"
    LTL = "零担"
    FTL = "整车"
    COLD_CHAIN = "冷链"


class InboundType(Enum):
    PURCHASE = "采购入库"
    RETURN = "退货入库"
    TRANSFER = "调拨入库"
    PRODUCTION = "生产入库"


class InboundStatus(Enum):
    PENDING = "待收货"
    RECEIVING = "收货中"
    DELAYED = "延迟"
    PARTIAL = "部分收货"
    COMPLETED = "已完成"
    CANCELLED = "已取消"


class OutboundType(Enum):
    SALES = "销售出库"
    RETURN_TO_SUPPLIER = "退货出库"
    TRANSFER = "调拨出库"
    PRODUCTION_PICK = "生产领料"


class OutboundStatus(Enum):
    PENDING = "待发货"
    ALLOCATING = "分配中"
    PICKING = "拣货中"
    PACKING = "打包中"
    SHIPPED = "已发货"
    COMPLETED = "已完成"
    CANCELLED = "已取消"


class POStatus(Enum):
    DRAFT = "草稿"
    SUBMITTED = "已提交"
    APPROVED = "已审批"
    PARTIAL_RECEIVED = "部分收货"
    COMPLETED = "已完成"
    CANCELLED = "已取消"


class SOStatus(Enum):
    DRAFT = "草稿"
    CONFIRMED = "已确认"
    PROCESSING = "处理中"
    SHIPPED = "已发货"
    COMPLETED = "已完成"
    CANCELLED = "已取消"


class TransferStatus(Enum):
    PENDING = "待执行"
    IN_PROGRESS = "执行中"
    COMPLETED = "已完成"
    CANCELLED = "已取消"


class CheckType(Enum):
    FULL = "全盘"
    SPOT = "抽盘"
    CYCLE = "循环盘点"


class CheckStatus(Enum):
    PLANNED = "已计划"
    IN_PROGRESS = "盘点中"
    COMPLETED = "已完成"
    ADJUSTED = "已调整"


class ShipmentStatus(Enum):
    CREATED = "已创建"
    PICKED_UP = "已揽收"
    IN_TRANSIT = "运输中"
    OUT_FOR_DELIVERY = "派送中"
    DELIVERED = "已签收"
    EXCEPTION = "异常"


class BatchStatus(Enum):
    ACTIVE = "有效"
    EXPIRED = "已过期"
    QUARANTINED = "已隔离"
    DEPLETED = "已耗尽"


class PalletType(Enum):
    WOODEN = "木托盘"
    PLASTIC = "塑料托盘"
    METAL = "金属托盘"
    CONTAINER = "容器"


class PalletStatus(Enum):
    FREE = "空闲"
    IN_USE = "使用中"
    DAMAGED = "损坏"


class PlanStatus(Enum):
    SCHEDULED = "已排程"
    IN_PROGRESS = "生产中"
    COMPLETED = "已完成"
    PAUSED = "已暂停"
    CANCELLED = "已取消"


class ReqStatus(Enum):
    PENDING = "待满足"
    PARTIAL = "部分满足"
    FULFILLED = "已满足"
    SHORTAGE = "缺料"


class InspectionResult(Enum):
    PASS = "合格"
    FAIL = "不合格"
    PENDING = "待检"


class EquipmentType(Enum):
    FORKLIFT = "叉车"
    SCANNER = "扫描枪"
    AGV = "自动导引车"
    CONVEYOR = "传送带"


class EquipmentStatus(Enum):
    IDLE = "空闲"
    IN_USE = "使用中"
    MAINTENANCE = "维修中"
    OFFLINE = "离线"


class ItemStatus(Enum):
    PENDING = "待处理"
    PROCESSING = "处理中"
    COMPLETED = "已完成"
    CANCELLED = "已取消"


class Severity(Enum):
    INFO = "信息"
    WARNING = "警告"
    CRITICAL = "严重"


class AlertType(Enum):
    DELAY = "延迟"
    SHORTAGE = "缺料"
    QUALITY = "质量问题"
    EXPIRY = "临期"
    OVERSTOCK = "超储"
    SYSTEM = "系统异常"


class Role(Enum):
    ADMIN = "管理员"
    OPERATOR = "操作员"
    MANAGER = "经理"
    VIEWER = "查看者"


class OrderType(Enum):
    INBOUND = "入库"
    OUTBOUND = "出库"


class Condition(Enum):
    NORMAL = "常温"
    COOL = "冷藏"
    FREEZE = "冷冻"
    DRY = "干燥"
