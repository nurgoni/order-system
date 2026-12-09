import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.container import AppContainer, build_order_service

logger = logging.getLogger(__name__)


async def expire_pending_orders_job(container: AppContainer) -> None:
    """
    Task-scoped: setiap eksekusi job membuat session sendiri dari container
    yang process-scoped. Service dirakit lewat factory yang SAMA dengan yang
    dipakai HTTP (build_order_service), jadi tidak ada dua cara merakitnya.
    """
    async with container.sessionmaker() as session:
        service = build_order_service(session, container)
        try:
            count = await service.expire_pending_orders()
            if count > 0:
                logger.info(f"expired {count} pending orders")
        except Exception as e:
            logger.error(f"error expiring orders: {e}")
            await session.rollback()


def setup_scheduler(container: AppContainer) -> AsyncIOScheduler:
    """
    setup scheduler dengan job-job yang perlu jalan periodic.
    """
    scheduler = AsyncIOScheduler()

    scheduler.add_job(
        expire_pending_orders_job,
        trigger=IntervalTrigger(minutes=1),  # setiap 1 menit
        kwargs={"container": container},
        id="expire_pending_orders_job",
        name="Expire pending orders past deadline",
        replace_existing=True,
    )

    return scheduler
