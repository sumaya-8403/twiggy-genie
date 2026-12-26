"""Moves orders through their lifecycle on a timer.

The next status depends only on the time since the order was placed. So if a free host sleeps
and wakes up, orders catch up instead of getting stuck.
"""
import asyncio
import logging
import threading
import time

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .config import SIM_STEPS
from .db import SessionLocal
from .models import Order

LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE = ["PLACED", "ACCEPTED"]  # once cooking starts it is too late


def status_after(seconds: float) -> str:
    return LIFECYCLE[sum(seconds >= step for step in SIM_STEPS)]


def advance_order(db: Session, order: Order) -> None:
    if order.status not in LIFECYCLE[:-1]:
        return  # delivered or cancelled
    status = status_after(time.time() - order.placed_at)
    if status != order.status:
        # Only if nobody (such as a cancel) changed the status first.
        db.execute(update(Order).where(Order.id == order.id, Order.status == order.status)
                   .values(status=status))
        db.commit()
        db.refresh(order)


# Set while orders may be on the way. When none are, we leave the database alone, because a free
# Neon database only sleeps, and saves its monthly hours, if nothing asks it anything.
orders_moving = threading.Event()
orders_moving.set()  # after a restart, check once for orders that were already on the way


def advance_all() -> None:
    orders_moving.clear()  # before looking, so an order placed meanwhile sets it again
    with SessionLocal() as db:
        for order in db.scalars(select(Order).where(Order.status.in_(LIFECYCLE[:-1]))).all():
            advance_order(db, order)
            if order.status in LIFECYCLE[:-1]:
                orders_moving.set()


async def run_simulator() -> None:
    while True:
        if orders_moving.is_set():
            try:
                await asyncio.to_thread(advance_all)
            except Exception:
                logging.exception("Simulator step failed; trying again")
                orders_moving.set()
        await asyncio.sleep(5)
