from datetime import datetime
from sqlalchemy import String, Integer, DateTime, ForeignKey, Enum, JSON, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.order import OrderStatus


class OrderEvent(Base):
    """
    Audit trail untuk order.

    Best practice di sistem real: SEMUA perubahan state harus di log.
    Kalau ada bug atau dispute dengan customer, log ini menyelamatkanmu.
    """
    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)

    from_status: Mapped[OrderStatus | None] = mapped_column(Enum(OrderStatus), nullable=True)
    to_status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus))

    # konteks tamabahan: siapa yang trigger, kenapa, dll
    triggered_by: Mapped[str] = mapped_column(String(100))  # "customer", "system", "admin", "webhook"
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ProcessedWebhook(Base):
    """
    Track webhook yang sudah di-process untuk IDEMPOTENCY

    Payment gateway sering retry webhook (kalau response kita lambat / timeout).
    Tanpa ini, 1 pembayaran bisa diproses 2x.
    """
    __tablename__="processed_webhook"

    id: Mapped[int] = mapped_column(primary_key=True)

    # event_id dari payment gateway - biasanya unique per event
    event_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    event_type: Mapped[str] = mapped_column(String(50))
    processed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
