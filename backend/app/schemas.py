from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


def _non_empty(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty")
    return cleaned


class LoginPayload(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class ProductCreate(BaseModel):
    productId: str = Field(min_length=1)
    sku: Optional[str] = None
    name: str = Field(min_length=1)
    category: str = "General"
    unitPrice: float = Field(default=0.0, ge=0)
    reorderLevel: int = Field(default=0, ge=0)

    @field_validator("productId", "name")
    @classmethod
    def check_required_str(cls, v: str, info):
        return _non_empty(v, info.field_name)

    @field_validator("sku")
    @classmethod
    def check_optional_sku(cls, v: Optional[str]):
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class ProductUpdate(BaseModel):
    productId: Optional[str] = None
    sku: Optional[str] = None
    name: Optional[str] = None
    category: Optional[str] = None
    unitPrice: Optional[float] = Field(default=None, ge=0)
    reorderLevel: Optional[int] = Field(default=None, ge=0)

    @field_validator("productId", "name")
    @classmethod
    def check_opt_non_empty(cls, v: Optional[str], info):
        if v is None:
            return None
        return _non_empty(v, info.field_name)

    @field_validator("sku")
    @classmethod
    def check_opt_sku(cls, v: Optional[str]):
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class WarehouseCreate(BaseModel):
    warehouseId: str = Field(min_length=1)
    name: str = Field(min_length=1)
    city: str = ""
    location: str = ""
    capacity: int = Field(default=0, ge=0)

    @field_validator("warehouseId", "name")
    @classmethod
    def check_required_str(cls, v: str, info):
        return _non_empty(v, info.field_name)


class WarehouseUpdate(BaseModel):
    warehouseId: Optional[str] = None
    name: Optional[str] = None
    city: Optional[str] = None
    location: Optional[str] = None
    capacity: Optional[int] = Field(default=None, ge=0)


class SupplierCreate(BaseModel):
    supplierId: str = Field(min_length=1)
    name: str = Field(min_length=1)
    contact: str = ""
    leadTimeDays: int = Field(default=0, ge=0)

    @field_validator("supplierId", "name")
    @classmethod
    def check_required_str(cls, v: str, info):
        return _non_empty(v, info.field_name)


class SupplierUpdate(BaseModel):
    supplierId: Optional[str] = None
    name: Optional[str] = None
    contact: Optional[str] = None
    leadTimeDays: Optional[int] = Field(default=None, ge=0)


class WarehouseStockCreate(BaseModel):
    warehouseId: str = Field(min_length=1)
    productId: str = Field(min_length=1)
    quantity: int = Field(ge=0)
    reservedQty: int = Field(default=0, ge=0)

    @field_validator("warehouseId", "productId")
    @classmethod
    def check_ids(cls, v: str, info):
        return _non_empty(v, info.field_name)

    @model_validator(mode="after")
    def check_reserved_le_quantity(self):
        if self.reservedQty > self.quantity:
            raise ValueError("reservedQty cannot exceed quantity")
        return self


class WarehouseStockUpdate(BaseModel):
    warehouseId: Optional[str] = None
    productId: Optional[str] = None
    quantity: Optional[int] = Field(default=None, ge=0)
    reservedQty: Optional[int] = Field(default=None, ge=0)


class SalesOrderItem(BaseModel):
    productId: str = Field(min_length=1)
    qty: int = Field(ge=1)

    @field_validator("productId")
    @classmethod
    def check_pid(cls, v: str):
        return _non_empty(v, "productId")


class SalesOrderCreate(BaseModel):
    salesOrderId: Optional[str] = None
    warehouseId: str = Field(min_length=1)
    items: list[SalesOrderItem] = Field(min_length=1)
    status: Literal["pending", "confirmed", "completed"] = "completed"
    orderDate: Optional[str] = None
    notes: str = ""

    @field_validator("warehouseId")
    @classmethod
    def check_wh(cls, v: str):
        return _non_empty(v, "warehouseId")


class SalesOrderStatusUpdate(BaseModel):
    status: Literal["pending", "confirmed", "completed", "cancelled"]


class PurchaseOrderItem(BaseModel):
    productId: str = Field(min_length=1)
    qty: int = Field(ge=1)
    unitCost: float = Field(default=0.0, ge=0)

    @field_validator("productId")
    @classmethod
    def check_pid(cls, v: str):
        return _non_empty(v, "productId")


class PurchaseOrderCreate(BaseModel):
    purchaseOrderId: Optional[str] = None
    supplierId: str = Field(min_length=1)
    warehouseId: str = Field(min_length=1)
    items: list[PurchaseOrderItem] = Field(min_length=1)
    status: Literal["pending", "ordered"] = "ordered"
    orderDate: Optional[str] = None
    expectedDeliveryDate: Optional[str] = None
    notes: str = ""

    @field_validator("supplierId", "warehouseId")
    @classmethod
    def check_ids(cls, v: str, info):
        return _non_empty(v, info.field_name)


class PurchaseReceiveItem(BaseModel):
    productId: str = Field(min_length=1)
    qty: int = Field(ge=1)


class PurchaseReceivePayload(BaseModel):
    items: Optional[list[PurchaseReceiveItem]] = None
    notes: str = ""


class TransferItem(BaseModel):
    productId: str = Field(min_length=1)
    qty: int = Field(ge=1)

    @field_validator("productId")
    @classmethod
    def check_pid(cls, v: str):
        return _non_empty(v, "productId")


class TransferPayload(BaseModel):
    fromWarehouseId: str = Field(min_length=1)
    toWarehouseId: str = Field(min_length=1)
    items: list[TransferItem] = Field(min_length=1)
    notes: str = ""

    @field_validator("fromWarehouseId", "toWarehouseId")
    @classmethod
    def check_wh(cls, v: str, info):
        return _non_empty(v, info.field_name)


class TransactionDemoPayload(BaseModel):
    mode: Literal["commit", "rollback"] = "rollback"
    fromWarehouseId: Optional[str] = None
    toWarehouseId: Optional[str] = None
    productId: Optional[str] = None
    qty: int = Field(default=5, ge=1)
