from datetime import datetime
from sqlalchemy import String, Integer, Numeric, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Product(Base):
    """
    Kenapa ada stock dan reserved_stock terpisah?

    Untuk mencegah overselling. Ketika user A bikin order untuk 5 unit, stock belum benar-benar berkurang
    (siapa tau dia gak jadi bayar), tapi user B juga gak bisa beli barang yang sama
    karena available stock-nya berkurang.
    """
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    price: Mapped[float] = mapped_column(Numeric(10, 2))
    stock: Mapped[int] = mapped_column(Integer, default=0)              # total stock fisik di gudang
    reserved_stock: Mapped[int] = mapped_column(Integer, default=0)     # jumlah yang sudah di-hold oleh order yang belum dibayar

    # version digunakan untuk OPTIMISTIC LOCKING.
    # Setiap update, version bertambah 1. Kalau 2 transactions concurrent
    # update produk yang sama, hanya 1 yang berhasil - yang lain dapat error
    # dan harus retry. Ini mencegah lost update 
    version: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    @property
    def available_stock(self) -> int:
        return self.stock - self.reserved_stock 
