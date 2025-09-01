from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime


class ProductBase(BaseModel):
    sku: str = Field(..., min_length=1, max_length=100)
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    category_id: int
    base_price: float = Field(..., gt=0)
    weight: Optional[float] = None
    volume: Optional[float] = None
    min_stock_level: int = Field(default=0, ge=0)


class ProductCreate(ProductBase):
    pass


class Product(ProductBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class OrderItemCreate(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0)


class OrderItem(OrderItemCreate):
    id: int
    order_id: int
    unit_price: float
    total_price: float
    status: str

    class Config:
        from_attributes = True


class OrderBase(BaseModel):
    customer_id: int
    warehouse_id: Optional[int] = None


class OrderCreate(OrderBase):
    pass


class Order(OrderBase):
    id: int
    order_number: str
    status: str
    total_amount: float
    discount_amount: float
    final_amount: float
    created_at: datetime
    updated_at: datetime
    items: List[OrderItem] = []

    class Config:
        from_attributes = True


class CustomerBase(BaseModel):
    name: str
    legal_name: Optional[str] = None
    inn: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    customer_type: str = "individual"
    discount: float = Field(default=0, ge=0, le=100)
    credit_limit: float = Field(default=0, ge=0)


class CustomerCreate(CustomerBase):
    pass


class Customer(CustomerBase):
    id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class StockAvailability(BaseModel):
    product_id: int
    warehouse_id: int
    available_quantity: int
    total_quantity: int
    reserved_quantity: int

    class Config:
        from_attributes = True


class TopProduct(BaseModel):
    product_id: int
    product_name: str
    category_name: str
    total_sold: int
    total_revenue: float

    class Config:
        from_attributes = True


class ErrorResponse(BaseModel):
    detail: str