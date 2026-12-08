import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.order_service import OrderService

logger = logging.getLogger(__name__)


async def expire_pending_orders_job(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """
    Task-scoped: setiap eksekusi job membuat session sendiri dari sessionmaker
    yang process-scoped. Sessionmaker diterima sebagai argumen, bukan diimport
    sebagai global — global itu sudah tidak ada sejak Phase 01.
    """
    async with sessionmaker() as session:
        service = OrderService(session)
        try:
            count = await service.expire_pending_orders()
            if count > 0:
                logger.info(f"expired {count} pending orders")
        except Exception as e:
            logger.error(f"error expiring orders: {e}")
            await session.rollback()


def setup_scheduler(sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncIOScheduler:
    """
    setup scheduler dengan job-job yang perlu jalan periodic.
    """
    scheduler = AsyncIOScheduler()

    scheduler.add_job(
        expire_pending_orders_job,
        trigger=IntervalTrigger(minutes=1),  # setiap 1 menit
        kwargs={"sessionmaker": sessionmaker},
        id="expire_pending_orders_job",
        name="Expire pending orders past deadline",
        replace_existing=True,
    )

    return scheduler
