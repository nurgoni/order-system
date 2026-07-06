import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.core.database import AsyncSessionLocal
from app.services.order_service import OrderService


logger = logging.getLogger(__name__)


async def expire_pending_orders_job():
    """
    
    """
    async with AsyncSessionLocal() as session:
        service = OrderService(session)
        try:
            count = await service.expire_pending_orders()
            if count > 0:
                logger.info(f"expired {count} pending orders")
        except Exception as e:
            logger.error(f"error expiring orders: {e}")
            await session.rollback()


def setup_scheduler() -> AsyncIOScheduler:
    """
    setup scheduler dengan job-job yang perlu jalan periodic.
    """
    scheduler = AsyncIOScheduler()

    scheduler.add_job(
        expire_pending_orders_job,
        trigger=IntervalTrigger(minutes=1),  # setiap 1 menit
        id="expire_pending_orders_job",
        name="Expire pending orders past deadline",
        replace_existing=True
    )

    return scheduler
