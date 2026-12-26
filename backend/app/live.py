"""Live order status, pushed to the browser as server-sent events."""
import asyncio
import json
from collections.abc import AsyncIterator

from starlette.concurrency import run_in_threadpool

from . import commerce
from .config import SUPPORT_EMAIL
from .db import SessionLocal
from .models import User
from .schemas import OrderOut

CHECK_SECONDS = 2


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _order_now(user_id: int, order_id: str) -> OrderOut:
    with SessionLocal() as db:
        return commerce.track_order(db, db.get(User, user_id), order_id)


async def follow_order(user_id: int, order_id: str) -> AsyncIterator[str]:
    """One event each time the status changes, until the order is delivered or cancelled."""
    status = None
    while status not in ("DELIVERED", "CANCELLED"):
        order = await run_in_threadpool(_order_now, user_id, order_id)
        if order.status != status:
            status = order.status
            yield sse({"type": "order", "order": order.model_dump(), "support_email": SUPPORT_EMAIL})
        else:
            await asyncio.sleep(CHECK_SECONDS)
    yield sse({"type": "done"})
