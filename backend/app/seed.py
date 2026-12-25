"""Load the Twiggy dataset once, into an empty database."""
import json
from pathlib import Path

from sqlalchemy import insert, select

from .db import Base, SessionLocal, engine
from .models import Dish, Restaurant

DATA = Path(__file__).parent.parent / "data"


def seed():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.scalar(select(Restaurant.id).limit(1)):
            return
        db.execute(insert(Restaurant), json.loads((DATA / "restaurants.json").read_text()))
        db.execute(insert(Dish), json.loads((DATA / "dishes.json").read_text()))
        db.commit()
