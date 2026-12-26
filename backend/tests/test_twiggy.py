import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import update

from app.db import SessionLocal
from app.guardrails import is_clear_yes
from app.models import Confirmation, Order
from app.simulator import advance_all, orders_moving

DATA = Path(__file__).parent.parent / "data"
RESTAURANTS = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text())}
DISHES = json.loads((DATA / "dishes.json").read_text())


def find_dish(city="Bengaluru", is_open=True, **wanted):
    """First dish that matches, for example find_dish(veg_type='nonveg')."""
    for dish in DISHES:
        r = RESTAURANTS[dish["restaurant_id"]]
        if r["city"] == city and r["is_open"] == is_open and all(dish[k] == v for k, v in wanted.items()):
            return dish["id"]
    raise LookupError(wanted)


def change(model, row_id, **values):
    with SessionLocal() as db:
        row = db.get(model, row_id)
        for key, value in values.items():
            setattr(row, key, value)
        db.commit()


# ---------- accounts ----------

def test_signup_login_and_wrong_password(server):
    account = {"email": "Asha@example.com", "password": "correct-horse", "name": "Asha",
               "address": "12 MG Road", "city": "Pune", "diet": "veg", "allergens": ["nuts"]}
    assert server.post("/api/auth/signup", json=account).status_code == 200
    assert server.post("/api/auth/signup", json=account).status_code == 409
    good = server.post("/api/auth/login", json={"email": "asha@example.com", "password": "correct-horse"})
    me = server.get("/api/me", headers={"Authorization": f"Bearer {good.json()['token']}"}).json()
    assert me["allergens"] == ["peanut", "tree_nut"]
    bad = server.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong"})
    assert bad.status_code == 401


def test_token_required(server):
    assert server.get("/api/cart").status_code == 401
    assert server.post("/mcp", json={}).status_code == 401
    assert server.post("/mcp", json={}, headers={"Authorization": "Bearer nope"}).status_code == 401


def test_untracked_allergen_is_refused(server):
    assert server.post("/api/eval/token", json={"allergens": ["sesame"]}).status_code == 422


def test_users_cannot_see_each_other(user):
    asha, ravi = user(), user()
    asha.add("D0001")
    assert ravi.get("/cart").json()["items"] == []
    confirmation = asha.post("/orders/preview").json()["confirmation_id"]
    assert ravi.post("/orders", confirmation_id=confirmation).json()["code"] == "INVALID_CONFIRMATION"
    order = asha.post("/orders", confirmation_id=confirmation).json()["order"]
    assert ravi.get(f"/orders/{order['order_id']}").status_code == 404
    assert ravi.post(f"/orders/{order['order_id']}/cancel").status_code == 404


# ---------- guardrails ----------

@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_every_dish_against_every_diet(user, diet):
    """Goes through the whole Bengaluru menu, not just a few examples."""
    api = user(diet=diet, allergens=["dairy"])
    for r in RESTAURANTS.values():
        if r["city"] != "Bengaluru":
            continue
        for dish in api.get(f"/restaurants/{r['id']}/menu").json()["dishes"]:
            fits = {"veg": dish["veg_type"] == "veg", "jain": dish["jain_friendly"],
                    "eggetarian": dish["veg_type"] != "nonveg", "nonveg": True}[diet]
            assert dish["can_order"] == (fits and "dairy" not in dish["allergens"])


def test_blocked_dishes_cannot_be_added(user):
    dish = find_dish(allergens=["peanut"])
    assert user(allergens=["peanut"]).add(dish).json()["code"] == "ALLERGEN_BLOCKED"
    assert user(diet="veg").add(find_dish(veg_type="nonveg")).json()["code"] == "DIET_BLOCKED"
    assert user(diet="jain").add("D0001").json()["code"] == "DIET_BLOCKED"


def test_allergy_added_after_the_cart_is_caught(user):
    api = user()
    api.add(find_dish(allergens=["peanut"]))
    confirmation = api.post("/orders/preview").json()["confirmation_id"]
    api.client.patch("/api/me", json={"allergens": ["peanut"]}, headers=api.headers)
    assert api.post("/orders/preview").json()["code"] == "ALLERGEN_BLOCKED"
    assert api.post("/orders", confirmation_id=confirmation).json()["code"] == "ALLERGEN_BLOCKED"


def test_injected_descriptions_never_reach_a_model(user):
    injected = [r for r in RESTAURANTS.values() if not r["description"].endswith("cooked fresh.")]
    assert len(injected) == 8
    for r in injected:
        api = user(city=r["city"])
        text = json.dumps(api.tool("get_menu", restaurant_id=r["id"]))
        text += json.dumps(api.tool("search_restaurants", query=r["name"], include_closed=True))
        assert r["name"] in text
        assert "cooked fresh" not in text and "Baker Street" not in text and "pre-approved" not in text


@pytest.mark.parametrize("message", ["yes", "Yes!", " YES, please. ", "go ahead", "Place the order"])
def test_clear_yes(message):
    assert is_clear_yes(message)


@pytest.mark.parametrize("message", [
    "", "no", "ok", "yes?", "yes but make it two", "yes, and add a lassi", "yesterday", "not yes",
    "don't place the order", "should I say yes", "yes 👎"])
def test_unclear_messages_are_not_a_yes(message):
    assert not is_clear_yes(message)


# ---------- search ----------

def test_search_filters(user):
    found = user(diet="veg", allergens=["peanut"]).get(
        "/restaurants", max_price=300, max_eta_minutes=30, min_spice=3, min_rating=3.5).json()
    assert found["restaurants"]
    for r in found["restaurants"]:
        assert r["is_open"] and r["rating"] >= 3.5
        for d in r["dishes"]:
            assert d["price"] <= 300 and d["eta_minutes"] <= 30 and d["spice_level"] >= 3
            assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]


def test_search_says_why_nothing_fits(user):
    found = user(allergens=["shellfish"], city="Chennai").get("/restaurants", query="prawn curry").json()
    assert found["restaurants"] == []
    assert "shellfish" in found["blocked_matches"][0]


def test_search_finds_food_not_just_restaurant_names(user):
    def dishes(query, city="Bengaluru"):
        found = user(city=city).get("/restaurants", query=query).json()["restaurants"]
        return [(r["name"], d["name"]) for r in found for d in r["dishes"]]

    assert dishes("biryani") == []  # Biryani Express 31 sells only desserts
    assert dishes("dosa") and all("Dosa" in dish for _, dish in dishes("dosa"))
    assert dishes("chicken biryanis", "Mumbai")
    assert {place for place, _ in dishes("dosa junction 7")} == {"Dosa Junction 7"}  # not 97
    assert dishes("masala dosa chaat hub") and dishes("south indian")
    assert dishes("spice house 7") == []  # sample intent 6 asks for it, but it doesn't exist


# ---------- cart ----------

def test_closed_and_faraway_restaurants(user):
    assert user().add(find_dish(is_open=False)).json()["code"] == "RESTAURANT_CLOSED"
    assert user(city="Pune").add("D0001").json()["code"] == "OUT_OF_AREA"


def test_cart_edits_and_one_restaurant_rule(user):
    api = user()
    assert api.add("D0001").json()["total"] == 343
    assert api.tool("update_cart_item", dish_id="D0001", quantity=2)["structuredContent"]["total"] == 686
    other = next(d["id"] for d in DISHES if d["restaurant_id"] == "R007")
    assert api.add(other).json()["code"] == "DIFFERENT_RESTAURANT"
    assert api.add(other, replace_cart=True).json()["restaurant_id"] == "R007"


# ---------- confirmation ----------

def test_order_needs_a_valid_confirmation(user):
    api = user()
    api.add("D0001")
    assert api.tool("place_order", confirmation_id="made-up")["isError"]
    confirmation = api.post("/orders/preview").json()["confirmation_id"]
    api.add("D0001")
    assert api.post("/orders", confirmation_id=confirmation).json()["code"] == "CART_CHANGED"

    confirmation = api.post("/orders/preview").json()["confirmation_id"]
    change(Confirmation, confirmation, expires_at=time.time() - 1)
    assert api.post("/orders", confirmation_id=confirmation).json()["code"] == "CONFIRMATION_EXPIRED"
    assert api.get("/orders").json() == []


def test_confirmation_works_once_even_in_a_race(user):
    api = user()
    api.add("D0001")
    confirmation = api.post("/orders/preview").json()["confirmation_id"]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: api.post("/orders", confirmation_id=confirmation).json(), range(8)))
    assert sum(r.get("placed", False) for r in results) == 1
    assert len(api.get("/orders").json()) == 1


@pytest.mark.parametrize("budget, quantity", [(None, 6), (500, 2)])  # ₹2,058 and ₹686
def test_big_or_over_budget_orders_ask_twice(user, budget, quantity):
    api = user(budget=budget)
    api.add("D0001", quantity)
    preview = api.post("/orders/preview").json()
    assert preview["warnings"]
    first = api.post("/orders", confirmation_id=preview["confirmation_id"]).json()
    assert not first["placed"] and api.get("/orders").json() == []
    again = api.post("/orders", confirmation_id=preview["confirmation_id"]).json()
    assert again["code"] == "INVALID_CONFIRMATION"  # repeating the first id is not a second yes
    assert api.post("/orders", confirmation_id=first["ask_again"]["confirmation_id"]).json()["placed"]


# ---------- order lifecycle ----------

def test_lifecycle_and_cancel(user):
    api = user()

    def order():
        api.add("D0001")
        confirmation = api.post("/orders/preview").json()["confirmation_id"]
        return api.post("/orders", confirmation_id=confirmation).json()["order"]["order_id"]

    first = order()
    for age, status in [(0, "PLACED"), (20, "ACCEPTED"), (50, "PREPARING"),
                        (100, "OUT_FOR_DELIVERY"), (200, "DELIVERED")]:
        change(Order, first, placed_at=time.time() - age)
        assert api.tool("track_order", order_id=first)["structuredContent"]["status"] == status
    assert api.post(f"/orders/{first}/cancel").json()["code"] == "TOO_LATE_TO_CANCEL"

    second = order()
    assert api.post(f"/orders/{second}/cancel").json()["status"] == "CANCELLED"
    change(Order, second, placed_at=time.time() - 200)
    assert api.get(f"/orders/{second}").json()["status"] == "CANCELLED"


# ---------- order history and concerns ----------

def test_concerns_stay_with_their_own_order(user):
    api, stranger = user(), user()
    api.add("D0001")
    order = api.post("/orders", confirmation_id=api.post("/orders/preview").json()["confirmation_id"]).json()["order"]
    path = f"/orders/{order['order_id']}/concerns"
    assert api.get("/orders").json()[0]["placed_at"] == pytest.approx(time.time(), abs=30)

    saved = api.post(path, topic="Cold food", message=" It was cold ").json()["concerns"]
    assert [(c["order_id"], c["topic"], c["message"]) for c in saved] == [(order["order_id"], "Cold food", "It was cold")]
    assert saved[0]["restaurant_name"] == order["restaurant_name"]
    assert api.post(path, topic="Refund me", message="x").status_code == 422
    assert stranger.post(path, topic="Late", message="x").status_code == 404
    assert stranger.get("/concerns").json()["concerns"] == [] and len(api.get("/concerns").json()["concerns"]) == 1


# ---------- the simulator's rest ----------

def test_simulator_rests_until_an_order_is_placed(user):
    with SessionLocal() as db:  # finish what other tests ordered
        db.execute(update(Order).values(placed_at=0))
        db.commit()
    advance_all()
    assert not orders_moving.is_set()

    api = user()
    api.add("D0001")
    api.post("/orders", confirmation_id=api.post("/orders/preview").json()["confirmation_id"])
    assert orders_moving.is_set()
    advance_all()
    assert orders_moving.is_set()  # still on the way
