from pydantic import BaseModel, ConfigDict, Field


class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    price: float = Field(..., gt=0)  # gt=0 artinya harus > 0 (greater than)
    stock: int = Field(..., ge=0)  # ge=0 artinya harus >= 0 (greater than or equal)


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # allow konversi dari SQLAlchemy model

    id: int
    name: str
    price: float
    stock: int
    available_stock: int  # computed property dari model
