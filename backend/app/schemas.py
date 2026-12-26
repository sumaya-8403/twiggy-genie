"""Typed inputs and outputs, shared by the REST API and the MCP tools."""
from typing import Literal

from pydantic import BaseModel, Field


class Profile(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int | None = Field(None, gt=0)


class SignUp(Profile):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(min_length=1, max_length=80)
    address: str = Field(min_length=3, max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)


class Login(BaseModel):
    email: str
    password: str


class ProfileUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=80)
    diet: str | None = None
    allergens: list[str] | None = None
    city: str | None = None
    address: str | None = Field(None, min_length=3, max_length=300)
    budget: int | None = Field(None, gt=0)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)


class UserOut(BaseModel):
    email: str
    name: str
    diet: str
    allergens: list[str]
    budget: int | None
    city: str
    address: str


class TokenOut(BaseModel):
    token: str


class DishOut(BaseModel):
    id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int = Field(description="Prep time plus travel time to the user")
    can_order: bool = Field(description="False if it breaks the user's diet or allergies")
    blocked_reason: str | None = None


class DishOption(DishOut):
    restaurant_name: str


class RestaurantOut(BaseModel):
    id: str
    name: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    distance_km: float


class RestaurantMatch(RestaurantOut):
    dishes: list[DishOut] = Field(description="Best matching dishes this user can eat")


class SearchResult(BaseModel):
    restaurants: list[RestaurantMatch]
    blocked_matches: list[str] = Field(
        description="Dishes that matched but were left out for this user's safety, and why")


class MenuOut(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]


class CartLine(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int
    line_total: int


class CartOut(BaseModel):
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartLine] = []
    total: int = 0
    eta_minutes: int | None = None


class PreviewOut(BaseModel):
    confirmation_id: str
    expires_in_seconds: int
    cart: CartOut
    delivery_address: str
    warnings: list[str] = Field(description="Tell the user about each of these")
    next_step: str


class OrderOut(BaseModel):
    order_id: str
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    restaurant_name: str
    items: list[CartLine]
    total: int
    delivery_address: str
    eta_minutes: int
    can_cancel: bool
    placed_at: float = Field(description="Unix time in seconds")
    stars: int | None = Field(None, description="The user's review, once they leave one")


class PlaceOrderResult(BaseModel):
    placed: bool
    order: OrderOut | None = None
    ask_again: PreviewOut | None = Field(
        None, description="Set when the user must approve a second time before the order is placed")


class CartAdd(BaseModel):
    dish_id: str
    quantity: int = Field(1, ge=1, le=20)
    replace_cart: bool = False


class CartUpdate(BaseModel):
    quantity: int = Field(ge=0, le=20)


class ReviewIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str = Field("", max_length=500)


class ConcernIn(BaseModel):
    topic: Literal["Late", "Cold food", "Wrong item", "Missing item", "Allergy or diet problem", "Something else"]
    message: str = Field(min_length=1, max_length=1000)


class ConcernOut(ConcernIn):
    order_id: str
    restaurant_name: str
    created_at: float


class ConcernsOut(BaseModel):
    support_email: str  # empty if none is set
    concerns: list[ConcernOut]


class PlaceOrder(BaseModel):
    confirmation_id: str


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    dish_id: str | None = Field(None, max_length=20, description="Set when the user taps Choose on a dish")
