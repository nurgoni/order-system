import enum
import uuid
from datetime import datetime

from sqlalchemy import String, Integer, Numeric, DateTime, ForeignKey, Enum, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class OrderStatus(str, enum.Enum):
    """
    
    """
    PENDING = "pending"     # baru dibuat, menunggu pembayaran
    PAID = "paid"           # sudah dibayar
    SHIPPED = "shipped"     # sudah dikirim
    DELIVERED = "delivered" # sudah sampai (terminal)
    CANCELLED = "cancelled" # dibatalkan (terminal)
    EXPIRED = "expired"     # tidak dibayar dalam waktu yang ditentukan (terminal)


# Definisi transisi yang VALID
# Key = status sekarang, Value = status yang boleh dituju dari status itu.
# Ini disebut "transition table" pattern.
VALID_TRANSITION = {
    OrderStatus.PENDING: {OrderStatus.PAID, OrderStatus.CANCELLED, OrderStatus.EXPIRED},
    OrderStatus.PAID: {OrderStatus.SHIPPED, OrderStatus.CANCELLED},
    OrderStatus.SHIPPED: {OrderStatus.DELIVERED},

    # status terminal - tidak bisa transisi kemana-mana
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
    OrderStatus.EXPIRED: set()
}


class Order(Base):
    __tablename__="orders"

    id: Mapped[int] = mapped_column(primary_key=True)

    # order_number = ID public (yang ditunjukkan ke user).
    # Pakai UUID supaya tidak bisa ditebak (kalau pakai sequential ID,
    # user bisa tahu ada berapa banyak order yang ada dalam sistem).
    order_number: Mapped[str] = mapped_column(
        String(36), unique=True, default=lambda: str(uuid.uuid4()), index=True
    )

    customer_email: Mapped[str] = mapped_column(String(255))
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus), default=OrderStatus.PENDING, index=True
    )
    total_amount: Mapped[float] = mapped_column(Numeric(10, 2))

    # IDEMPOTENCY KEY - supaya request yang sama tidak menghasilkan 2 order.
    # Client mengirim key unik (biasanya UUID), kalau ada order dengan key yang sama,
    # return order yang sudah ada, bukan bikin baru.
    idempotency_key: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True, index=True
    )

    # Timestamp untuk berbagai event - berguna untuk audit & analytics
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Deadline pembayaran. Kalau lewat ini dan masih PENDING -> auto expired
    payment_deadline: Mapped[datetime] = mapped_column(DateTime)

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )

    def can_transition_to(self, new_status: OrderStatus) -> bool:
        """
        check apakah transisi dari status sekrng ke status baru itu valid.
        """
        return new_status in VALID_TRANSITION.get(self.status, set())
    

class OrderItem(Base):
    """
    Snapshot item ketika order dibuat.

    PENTING: Kita simpan harga disini, bukan referensi ke product.price.
    Kenapa? Kalau besok harga produk berubah, harga di order lama
    tidak boleh ikut berubah. Order adalah snapshot historis
    """

    __tablename__="order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))

    # snapshot data - disimpan saat order dibuat, immutable
    product_name: Mapped[str] = mapped_column(String(200))
    unit_price: Mapped[float] = mapped_column(Numeric(10, 2))
    quantity: Mapped[int] = mapped_column(Integer)
    subtotal: Mapped[float] = mapped_column(Numeric(10, 2))

    order: Mapped["Order"] = relationship(back_populates="items")
