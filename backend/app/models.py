"""Database tables."""
import time

from sqlalchemy import JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

# All times are unix seconds, which behave the same in SQLite and Postgres.


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str | None]  # empty for eval users, who cannot log in
    name: Mapped[str]
    diet: Mapped[str]
    allergens: Mapped[list] = mapped_column(JSON, default=list)
    budget: Mapped[int | None]
    city: Mapped[str]
    address: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]


class Token(Base):
    __tablename__ = "tokens"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[float]


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    description: Mapped[str]  # untrusted text: never sent to an AI model
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]
    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list] = mapped_column(JSON)
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]
    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("user_id", "dish_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    quantity: Mapped[int]
    dish: Mapped[Dish] = relationship()


class Confirmation(Base):
    """Created by preview_order, spent by place_order."""
    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    fingerprint: Mapped[str]  # exactly what the user was shown
    second_ask: Mapped[bool] = mapped_column(default=False)
    expires_at: Mapped[float]
    used_at: Mapped[float | None]


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    status: Mapped[str] = mapped_column(default="PLACED", index=True)
    total: Mapped[int]
    address: Mapped[str]
    eta_minutes: Mapped[int]
    placed_at: Mapped[float] = mapped_column(default=time.time)
    restaurant: Mapped[Restaurant] = relationship()
    items: Mapped[list["OrderItem"]] = relationship(order_by="OrderItem.id")
    review: Mapped["Review | None"] = relationship()


class Review(Base):
    """One per order, so reviewing again replaces the old one."""
    __tablename__ = "reviews"
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    stars: Mapped[int]
    comment: Mapped[str]
    created_at: Mapped[float] = mapped_column(default=time.time)


class OrderItem(Base):
    """Name and price are copied so a later menu change can't rewrite history."""
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    name: Mapped[str]
    price: Mapped[int]
    quantity: Mapped[int]


class Concern(Base):
    """Something that went wrong with an order, reported from the profile page."""
    __tablename__ = "concerns"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    topic: Mapped[str]
    message: Mapped[str]
    created_at: Mapped[float] = mapped_column(default=time.time)
    order: Mapped[Order] = relationship()


class Chat(Base):
    """One Genie conversation per user. Kept in the database so a server restart loses nothing."""
    __tablename__ = "chats"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    # The preview the user was just shown. Only their very next message can say yes to it.
    pending_confirmation_id: Mapped[str | None]
