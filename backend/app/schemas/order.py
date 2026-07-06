from datetime import datetime
from pydantic import BaseModel, EmailStr, Field, ConfigDict
from typing import List, Optional

from app.models.order import OrderStatus


# === product ===
class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    price: float = Field(..., gt=0)     # gt=0 artinya harus > 0 (greater than)
    stock: int = Field(..., ge=0)       # ge=0 artinya harus >= 0 (grater than or equal)


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True) # allow konversi dari SQLAlchemy model

    id: int
    name: str
    price: float
    stock: int
    available_stock: int    # compute property dari model


# === Order ===
class OrderItemCreate(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0)


class OrderCreate(BaseModel):
    customer_email: EmailStr
    items: list[OrderItemCreate] = Field(..., min_length=1)


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    
    product_id: int
    product_name: str
    unit_price: float
    quantity: int
    subtotal: float


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_number: str
    customer_email: str
    status: OrderStatus
    total_amount: float
    items: List[OrderItemResponse]
    
    created_at: datetime
    payment_deadline: datetime
    paid_at: Optional[datetime] = None
    shipped_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
