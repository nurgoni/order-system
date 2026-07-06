from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Header, status
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.core.database import get_db
from app.schemas.order import OrderResponse, OrderCreate
from app.services.order_service import OrderService, InsufficientStockError, OrderServiceError, OrderNotFoundError, InvalidStateTransitionError

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order(
    data: OrderCreate,
    background_task: BackgroundTasks,

    # Header Idempotency Key opsional. Kalau client kirim, kita pakai untuk dedup.
    # Convention: Idempotency Key adalah HTTP header standard untuk pattern ini
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db)
):
    """
    Buat order baru

    Flow:
    1. Validasi input (otomatis oleh Pydantic).
    2. Service handle: idempotency, stock check, reservation, audit log
    3. Schedule background task untuk kirim email konfirmasi
    4. return response - user tidak perlu tunggu email selesai dikirim.
    """
    service = OrderService(db)

    try:
        order = await service.create_order(data, idempotency_key=idempotency_key)
    except InsufficientStockError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except OrderServiceError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    
    # === bakcground task ===
    # setelah response dikirim ke client, FastAPI akan jalankan task ini.
    # user tidak perlu tunggu email selesai dikirim.
    # background_task.add_task(
    #     NotificationService.send_order_confirmation,
    #     order.order_number,
    #     order.customer_email
    # )

    return order


@router.get("/{order_number}", response_model=OrderResponse)
async def get_order(order_number: str, db: AsyncSession = Depends(get_db)):
    service = OrderService(db)
    try:
        return await service.get_by_order_number(order_number)
    except OrderNotFoundError:
        raise HTTPException(status_code=404, detail="order not found")
    

@router.post("/{order_number}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_number: str,
    reason: str = "",
    db: AsyncSession = Depends(get_db)
):
    """
    
    """
    service = OrderService(db)
    try:
        return await service.cancel_order(order_number, reason)
    except OrderNotFoundError:
        raise HTTPException(status_code=404, detail="order not found")
    except InvalidStateTransitionError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    

@router.post("/{order_number}/ship", response_model=OrderResponse)
async def ship_order(
    order_number: str,
    background_task: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    Endpoint untuk admin - mark order as shipped.
    """
    service = OrderService(db)

    try: 
        order = await service.ship_order(order_number)
    except OrderNotFoundError:
        raise HTTPException(status_code=404, detail="order not found")
    except InvalidStateTransitionError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    
    # background_task.add_task(
    #     NotificationService.send_shipping_notification,
    #     order.order_number,
    #     order.customer_email
    # )
    return order


@router.post("/{order_number}/deliver", response_model=OrderResponse)
async def deliver_order(order_number: str, db: AsyncSession = Depends(get_db)):
    service = OrderService(db)
    try:
        return await service.deliver_order(order_number)
    except OrderNotFoundError:
        raise HTTPException(status_code=404, detail="order not found")
    except InvalidStateTransitionError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
