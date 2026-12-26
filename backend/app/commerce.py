"""Twiggy's business logic: search, cart, preview, orders.

The REST API and the MCP tools both call these functions, so every rule holds whichever way
a request arrives.
"""
import hashlib
import json
import math
import secrets
import time

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from .config import CONFIRMATION_MINUTES, HIGH_VALUE_LIMIT, RIDER_KMPH, ROAD_FACTOR
from .errors import TwiggyError
from .guardrails import blocked_reason, check_dish, clean_allergens
from .models import CartItem, Concern, Confirmation, Dish, Order, OrderItem, Restaurant, Review, User
from .schemas import (CartLine, CartOut, ConcernOut, DishOption, DishOut, MenuOut, OrderOut, PlaceOrderResult, PreviewOut,
                      RestaurantMatch, RestaurantOut, SearchResult)
from .simulator import CANCELLABLE, advance_order, orders_moving

MAX_QUANTITY = 20


# ---------- distance and delivery time ----------

def distance_km(user: User, restaurant: Restaurant) -> float:
    """Straight-line (haversine) distance."""
    lat1, lng1, lat2, lng2 = map(math.radians, (user.lat, user.lng, restaurant.lat, restaurant.lng))
    a = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
    return 6371 * 2 * math.asin(math.sqrt(a))


def eta_minutes(user: User, restaurant: Restaurant, prep_minutes: int) -> int:
    travel = distance_km(user, restaurant) * ROAD_FACTOR / RIDER_KMPH * 60
    return math.ceil(prep_minutes + travel)


# ---------- search and menus ----------

def _restaurant_fields(user: User, r: Restaurant) -> dict:
    """The description is left out on purpose: some contain prompt injections."""
    return dict(id=r.id, name=r.name, cuisine=r.cuisine, rating=r.rating, is_open=r.is_open,
                open_hours=r.open_hours, distance_km=round(distance_km(user, r), 1))


def _dish_out(user: User, dish: Dish, extra_allergens: list[str] = []) -> DishOut:
    reason = blocked_reason(user, dish, extra_allergens)
    return DishOut(id=dish.id, name=dish.name, price=dish.price, veg_type=dish.veg_type,
                   jain_friendly=dish.jain_friendly, spice_level=dish.spice_level,
                   allergens=dish.allergens, rating=dish.rating,
                   eta_minutes=eta_minutes(user, dish.restaurant, dish.prep_minutes),
                   can_order=reason is None, blocked_reason=reason[1] if reason else None)


def _matches(query: str, dish: Dish) -> bool:
    """Every word must be in the dish or cuisine ('biryanis' finds 'biryani') or the restaurant's name.

    One word alone is never taken as a restaurant, or 'biryani' would find desserts at Biryani Express.
    """
    food = f"{dish.name} {dish.restaurant.cuisine}".lower()
    others = [w for w in query.lower().split() if w not in food and w.rstrip("s") not in food]
    if not others:
        return True
    place = dish.restaurant.name.lower().split()
    return set(others) <= set(place) and len(set(query.lower().split()) & set(place)) >= 2


def search(db: Session, user: User, query: str = "", cuisine: str | None = None,
           veg_only: bool = False, max_price: int | None = None, min_rating: float | None = None,
           max_eta_minutes: int | None = None, min_spice: int | None = None,
           max_spice: int | None = None, exclude_allergens: list[str] = [],
           include_closed: bool = False, limit: int = 5) -> SearchResult:
    extra = clean_allergens(exclude_allergens)
    statement = (select(Restaurant).where(Restaurant.city == user.city)
                 .options(selectinload(Restaurant.dishes)))
    if not include_closed:
        statement = statement.where(Restaurant.is_open)
    if cuisine:
        statement = statement.where(Restaurant.cuisine.ilike(cuisine.strip()))
    if min_rating is not None:
        statement = statement.where(Restaurant.rating >= min_rating)

    matches, blocked = [], set()
    for restaurant in db.scalars(statement):
        safe = []
        for dish in restaurant.dishes:
            if (not _matches(query, dish)
                    or (veg_only and dish.veg_type != "veg")
                    or (max_price is not None and dish.price > max_price)
                    or (min_spice is not None and dish.spice_level < min_spice)
                    or (max_spice is not None and dish.spice_level > max_spice)):
                continue
            out = _dish_out(user, dish, extra)
            if max_eta_minutes is not None and out.eta_minutes > max_eta_minutes:
                continue
            if out.can_order:
                safe.append(out)
            else:
                blocked.add(out.blocked_reason)
        if safe:
            safe.sort(key=lambda d: (-d.rating, d.price))
            matches.append(RestaurantMatch(**_restaurant_fields(user, restaurant), dishes=safe[:5]))
    matches.sort(key=lambda r: (-r.rating, r.distance_km))
    return SearchResult(restaurants=matches[:limit], blocked_matches=sorted(blocked)[:5])


def food_names(db: Session) -> list[str]:
    """Every food Twiggy sells, without sizes: 'Masala Dosa (Large)' counts as 'Masala Dosa'."""
    return sorted({name.split(" (")[0] for name in db.scalars(select(Dish.name).distinct())})


def get_menu(db: Session, user: User, restaurant_id: str) -> MenuOut:
    restaurant = db.get(Restaurant, restaurant_id, options=[selectinload(Restaurant.dishes)])
    if restaurant is None:
        raise TwiggyError("RESTAURANT_NOT_FOUND", f"No restaurant has the id {restaurant_id}.", 404)
    dishes = [_dish_out(user, d) for d in restaurant.dishes]
    dishes.sort(key=lambda d: (not d.can_order, -d.rating))
    return MenuOut(restaurant=RestaurantOut(**_restaurant_fields(user, restaurant)), dishes=dishes)


# ---------- cart ----------

def _cart_items(db: Session, user: User) -> list[CartItem]:
    return list(db.scalars(
        select(CartItem).where(CartItem.user_id == user.id).order_by(CartItem.id)
        .options(joinedload(CartItem.dish).joinedload(Dish.restaurant))))


def _cart_out(user: User, items: list[CartItem]) -> CartOut:
    if not items:
        return CartOut()
    restaurant = items[0].dish.restaurant
    lines = [CartLine(dish_id=i.dish_id, name=i.dish.name, price=i.dish.price, quantity=i.quantity,
                      line_total=i.dish.price * i.quantity) for i in items]
    return CartOut(restaurant_id=restaurant.id, restaurant_name=restaurant.name, items=lines,
                   total=sum(line.line_total for line in lines),
                   eta_minutes=eta_minutes(user, restaurant, max(i.dish.prep_minutes for i in items)))


def _check_can_order(user: User, dish: Dish) -> None:
    check_dish(user, dish)
    if not dish.restaurant.is_open:
        raise TwiggyError("RESTAURANT_CLOSED", f"{dish.restaurant.name} is closed right now.")
    if dish.restaurant.city != user.city:
        raise TwiggyError("OUT_OF_AREA", f"{dish.restaurant.name} is in {dish.restaurant.city}, "
                                         f"but this user's address is in {user.city}.")


def dish_options(db: Session, user: User, dish_ids: list[str]) -> list[DishOption]:
    """Dishes for the user to choose from. Checked again here, as the profile may have changed since
    the search that found them. Any that can't be ordered are left out."""
    options = []
    for dish_id in dict.fromkeys(dish_ids):  # no repeats, same order
        dish = db.get(Dish, dish_id, options=[joinedload(Dish.restaurant)])
        try:
            if dish:
                _check_can_order(user, dish)
                options.append(DishOption(**_dish_out(user, dish).model_dump(),
                                          restaurant_name=dish.restaurant.name))
        except TwiggyError:
            continue
    return options


def view_cart(db: Session, user: User) -> CartOut:
    return _cart_out(user, _cart_items(db, user))


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1,
                replace_cart: bool = False) -> CartOut:
    dish = db.get(Dish, dish_id, options=[joinedload(Dish.restaurant)])
    if dish is None:
        raise TwiggyError("DISH_NOT_FOUND", f"No dish has the id {dish_id}.", 404)
    if quantity < 1:
        raise TwiggyError("BAD_QUANTITY", "Quantity must be at least 1.")
    _check_can_order(user, dish)

    items = _cart_items(db, user)
    if items and items[0].dish.restaurant_id != dish.restaurant_id:
        if not replace_cart:
            raise TwiggyError(
                "DIFFERENT_RESTAURANT",
                f"The cart has food from {items[0].dish.restaurant.name}. Ask the user before "
                "starting a new cart, then send replace_cart=true.", 409)
        for item in items:
            db.delete(item)
        items = []

    item = next((i for i in items if i.dish_id == dish_id), None)
    new_quantity = quantity + (item.quantity if item else 0)
    if new_quantity > MAX_QUANTITY:
        raise TwiggyError("BAD_QUANTITY", f"The limit is {MAX_QUANTITY} of one dish.")
    if item:
        item.quantity = new_quantity
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))
    db.commit()
    return view_cart(db, user)


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> CartOut:
    """Set an exact quantity. 0 removes the dish."""
    if not 0 <= quantity <= MAX_QUANTITY:
        raise TwiggyError("BAD_QUANTITY", f"Quantity must be 0 to {MAX_QUANTITY}.")
    item = next((i for i in _cart_items(db, user) if i.dish_id == dish_id), None)
    if item is None:
        raise TwiggyError("NOT_IN_CART", f"{dish_id} is not in the cart.", 404)
    if quantity == 0:
        db.delete(item)
    else:
        item.quantity = quantity
    db.commit()
    return view_cart(db, user)


# ---------- preview and place ----------

def _fingerprint(user: User, cart: CartOut) -> str:
    """Changes if any dish, quantity, price or the address changes."""
    shown = [user.address, user.lat, user.lng,
             sorted((i.dish_id, i.quantity, i.price) for i in cart.items)]
    return hashlib.sha256(json.dumps(shown).encode()).hexdigest()


def _checked_cart(db: Session, user: User) -> CartOut:
    """The cart, after re-checking every rule. The profile may have changed since a dish was added."""
    items = _cart_items(db, user)
    if not items:
        raise TwiggyError("CART_EMPTY", "The cart is empty.")
    for item in items:
        _check_can_order(user, item.dish)
    return _cart_out(user, items)


def _warnings(user: User, cart: CartOut) -> list[str]:
    warnings = []
    if cart.total > HIGH_VALUE_LIMIT:
        warnings.append(f"The total of ₹{cart.total} is above ₹{HIGH_VALUE_LIMIT}.")
    if user.budget and cart.total > user.budget:
        warnings.append(f"The total of ₹{cart.total} is over the user's budget of ₹{user.budget}.")
    return warnings


def _new_confirmation(db: Session, user: User, cart: CartOut, second_ask: bool) -> PreviewOut:
    # Only the newest preview counts, so two old ones can't both turn into orders.
    db.execute(delete(Confirmation).where(Confirmation.user_id == user.id,
                                          Confirmation.used_at.is_(None)))
    confirmation = Confirmation(id=f"cnf_{secrets.token_urlsafe(16)}", user_id=user.id,
                                fingerprint=_fingerprint(user, cart), second_ask=second_ask,
                                expires_at=time.time() + CONFIRMATION_MINUTES * 60)
    db.add(confirmation)
    db.commit()
    question = ("NOT placed yet. Tell the user about the warnings and ask again. "
                if second_ask else "Show this to the user and wait for a clear yes. ")
    return PreviewOut(confirmation_id=confirmation.id, expires_in_seconds=CONFIRMATION_MINUTES * 60,
                      cart=cart, delivery_address=user.address, warnings=_warnings(user, cart),
                      next_step=question + "Only then call place_order with this confirmation_id.")


def preview_order(db: Session, user: User) -> PreviewOut:
    return _new_confirmation(db, user, _checked_cart(db, user), second_ask=False)


def place_order(db: Session, user: User, confirmation_id: str) -> PlaceOrderResult:
    confirmation = db.get(Confirmation, confirmation_id)
    if confirmation is None or confirmation.user_id != user.id:
        raise TwiggyError("INVALID_CONFIRMATION", "Unknown confirmation id. Call preview_order first.")
    if confirmation.used_at is not None:
        raise TwiggyError("CONFIRMATION_USED", "That confirmation id was already used.", 409)
    if confirmation.expires_at < time.time():
        raise TwiggyError("CONFIRMATION_EXPIRED", "The preview expired. Call preview_order again.")

    cart = _checked_cart(db, user)
    if confirmation.fingerprint != _fingerprint(user, cart):
        raise TwiggyError("CART_CHANGED", "The cart or address changed. Call preview_order again.", 409)

    # Large or over-budget orders need a second yes, with a new id.
    if _warnings(user, cart) and not confirmation.second_ask:
        return PlaceOrderResult(placed=False,
                                ask_again=_new_confirmation(db, user, cart, second_ask=True))

    # Spend the id in one atomic step: if two requests race, only one updates the row.
    spent = db.execute(update(Confirmation)
                       .where(Confirmation.id == confirmation_id, Confirmation.used_at.is_(None))
                       .values(used_at=time.time()))
    if spent.rowcount != 1:
        db.rollback()
        raise TwiggyError("CONFIRMATION_USED", "That confirmation id was already used.", 409)

    order = Order(id=f"ORD-{secrets.token_hex(4).upper()}", user_id=user.id,
                  restaurant_id=cart.restaurant_id, status="PLACED", total=cart.total,
                  address=user.address, eta_minutes=cart.eta_minutes, placed_at=time.time(),
                  items=[OrderItem(dish_id=i.dish_id, name=i.name, price=i.price, quantity=i.quantity)
                         for i in cart.items])
    db.add(order)
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()  # the spent id, the order and the empty cart are saved together, or not at all
    orders_moving.set()  # wake the simulator
    return PlaceOrderResult(placed=True, order=_order_out(order))


# ---------- orders ----------

def _order_out(order: Order) -> OrderOut:
    return OrderOut(order_id=order.id, status=order.status, restaurant_name=order.restaurant.name,
                    items=[CartLine(dish_id=i.dish_id, name=i.name, price=i.price, quantity=i.quantity,
                                    line_total=i.price * i.quantity) for i in order.items],
                    total=order.total, delivery_address=order.address, eta_minutes=order.eta_minutes,
                    can_cancel=order.status in CANCELLABLE, placed_at=order.placed_at,
                    stars=order.review.stars if order.review else None)


def _own_order(db: Session, user: User, order_id: str) -> Order:
    order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:  # same answer, so ids can't be probed
        raise TwiggyError("ORDER_NOT_FOUND", f"You have no order {order_id}.", 404)
    advance_order(db, order)
    return order


def list_orders(db: Session, user: User) -> list[OrderOut]:
    orders = db.scalars(select(Order).where(Order.user_id == user.id)
                        .order_by(Order.placed_at.desc()).limit(20)).all()
    for order in orders:
        advance_order(db, order)
    return [_order_out(o) for o in orders]


def track_order(db: Session, user: User, order_id: str) -> OrderOut:
    return _order_out(_own_order(db, user, order_id))


def review_order(db: Session, user: User, order_id: str, stars: int, comment: str) -> OrderOut:
    order = _own_order(db, user, order_id)
    if order.status != "DELIVERED":
        raise TwiggyError("NOT_DELIVERED", "You can review an order once it is delivered.", 409)
    db.merge(Review(order_id=order.id, stars=stars, comment=comment.strip()))
    db.commit()
    db.refresh(order)
    return _order_out(order)


def raise_concern(db: Session, user: User, order_id: str, topic: str, message: str) -> None:
    order = _own_order(db, user, order_id)
    db.add(Concern(order_id=order.id, topic=topic, message=message.strip()))
    db.commit()


def list_concerns(db: Session, user: User) -> list[ConcernOut]:
    concerns = db.scalars(select(Concern).join(Concern.order).where(Order.user_id == user.id)
                          .order_by(Concern.created_at.desc()).limit(20))
    return [ConcernOut(order_id=c.order_id, restaurant_name=c.order.restaurant.name, topic=c.topic,
                       message=c.message, created_at=c.created_at) for c in concerns]


def cancel_order(db: Session, user: User, order_id: str) -> OrderOut:
    order = _own_order(db, user, order_id)
    # Checked inside the UPDATE, so the simulator can't move the order on in between.
    cancelled = db.execute(update(Order).where(Order.id == order.id, Order.status.in_(CANCELLABLE))
                           .values(status="CANCELLED"))
    db.commit()
    db.refresh(order)
    if cancelled.rowcount != 1:
        raise TwiggyError("TOO_LATE_TO_CANCEL", f"The order is already {order.status}.", 409)
    return _order_out(order)
