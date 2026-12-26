"""Genie tested with a scripted Gemini, so no API key is needed. The MCP server is the real one."""
import asyncio
import json
import time
from types import SimpleNamespace

import httpx2
import pytest
from google.genai import errors, types

from app import genie
from app.db import SessionLocal
from app.errors import TwiggyError
from app.main import app
from app.models import Order
from app.security import user_from_token
from .test_twiggy import DISHES, RESTAURANTS, change


class FakeGemini:
    """Gives scripted replies in order, and records everything it was sent."""

    def __init__(self):
        self.script, self.seen = [], []
        self.aio = SimpleNamespace(models=self)

    async def generate_content_stream(self, model, contents, config):
        self.seen.append(SimpleNamespace(model=model, contents=list(contents), config=config))
        parts = self.script.pop(0)
        if isinstance(parts, Exception):
            raise parts

        async def chunks():
            for part in parts:  # one part per chunk, like a real stream
                if isinstance(part, Exception):
                    raise part
                yield types.GenerateContentResponse(
                    candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))])
        return chunks()

    def everything_seen(self):
        return "".join(c.model_dump_json() for s in self.seen for c in s.contents) + "".join(
            str(s.config.system_instruction) for s in self.seen)


def say(text):
    return [types.Part(text=text)]


def use(tool, **arguments):
    return [types.Part(function_call=types.FunctionCall(name=tool, args=arguments),
                       thought_signature=b"\xff\x00\xfe")]


@pytest.fixture
def gemini(monkeypatch):
    fake = FakeGemini()
    monkeypatch.setattr(genie, "gemini_client", lambda: fake)
    # Reach /mcp inside this process instead of over the network.
    monkeypatch.setattr(genie, "http_client", lambda token: httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), headers={"Authorization": f"Bearer {token}"}))
    return fake


def chat(api, *messages, dish_id=None):
    """Send messages. Several at once means they arrive together, like a double click."""
    token = api.headers["Authorization"].removeprefix("Bearer ")
    with SessionLocal() as db:
        user_id = user_from_token(db, token).id

    async def collect(message):
        return [event async for event in genie.reply(message, token, user_id, dish_id)]

    async def send_all():
        return await asyncio.gather(*map(collect, messages), return_exceptions=True)
    results = api.client.portal.call(send_all)
    if len(messages) > 1:
        return results
    if isinstance(results[0], Exception):
        raise results[0]
    return results[0]


def previewed(user, gemini, quantity=1, **profile):
    """A user who has just been shown a preview and asked for a yes."""
    api = user(**profile)
    api.add("D0001", quantity)
    gemini.script = [use("preview_order"), say("One dosa, a classic.")]
    api.shown = chat(api, "checkout")[-1]["text"]
    return api


def open_in(dish, city):
    restaurant = RESTAURANTS[dish["restaurant_id"]]
    return restaurant["city"] == city and restaurant["is_open"]


def orders(api):
    return api.get("/orders").json()


def test_search_then_reply(user, gemini):
    gemini.script = [use("search_restaurants", min_spice=3, max_price=300), say("Try this one!")]
    events = chat(user(diet="veg", allergens=["peanut"]), "something spicy under 300")
    assert [e["type"] for e in events] == ["tool_call", "tool_result", "text"]
    dish = events[1]["result"]["restaurants"][0]["dishes"][0]
    assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
    assert dish["id"] in gemini.seen[1].contents[-1].model_dump_json()  # Gemini got the result
    assert "cooked fresh" not in gemini.everything_seen()  # but no restaurant descriptions


def test_gemini_is_never_offered_place_order(user, gemini):
    gemini.script = [say("Hi!")]
    chat(user(), "hello")
    names = {f.name for f in gemini.seen[0].config.tools[0].function_declarations}
    assert "place_order" not in names and {"search_restaurants", "preview_order"} <= names


def test_gemini_cannot_place_an_order_anyway(user, gemini):
    api = user()
    api.add("D0001")
    confirmation = api.post("/orders/preview").json()["confirmation_id"]
    gemini.script = [use("place_order", confirmation_id=confirmation), say("I need your yes first.")]
    events = chat(api, "order it now")
    assert "error" in events[1]["result"]
    assert api.get("/orders").json() == []


def test_confirmation_id_is_hidden(user, gemini):
    api = user()
    api.add("D0001")
    gemini.script = [use("preview_order"), say("Reply yes to order.")]
    events = chat(api, "checkout")
    assert events[1]["result"]["cart"]["total"] == 343
    assert "cnf_" not in json.dumps(events) + gemini.everything_seen()
    assert "City centre" not in gemini.everything_seen()  # nor does Gemini get the address
    assert "City centre" in events[-1]["text"] and events[-1]["dishes"] == ["Mysore Masala Dosa"]


def test_multi_turn_edit(user, gemini):
    api = user()
    gemini.script = [use("add_to_cart", dish_id="D0001"), say("Added one dosa.")]
    chat(api, "add a masala dosa")
    gemini.script = [use("update_cart_item", dish_id="D0001", quantity=2), say("Now two.")]
    chat(api, "make it two")
    assert api.get("/cart").json()["total"] == 686

    second_turn = gemini.seen[2]
    assert second_turn.contents[0].parts[0].text == "add a masala dosa"  # it remembers
    assert second_turn.contents[1].parts[0].thought_signature == b"\xff\x00\xfe"  # saved unharmed
    assert "Mysore Masala Dosa" in second_turn.config.system_instruction  # it sees the cart


def test_blocked_dish_is_explained_not_added(user, gemini):
    api = user(diet="jain")
    gemini.script = [use("add_to_cart", dish_id="D0001"), say("That isn't Jain.")]
    events = chat(api, "add the masala dosa")
    assert "DIET_BLOCKED" in events[1]["result"]["error"]
    assert api.get("/cart").json()["items"] == []


@pytest.mark.parametrize("script, model_calls", [
    ([use("view_cart")] * 20, genie.MAX_STEPS),  # never stops calling tools
    ([[]], 1)])  # says nothing at all
def test_a_stuck_model_still_ends_with_a_reply(user, gemini, script, model_calls):
    gemini.script = list(script)
    assert "got stuck" in chat(user(), "hello")[-1]["text"]
    assert len(gemini.seen) == model_calls


# ---------- the yes lock ----------

def test_yes_in_the_next_message_places_the_order(user, gemini):
    api = previewed(user, gemini)
    assert "₹343" in api.shown and api.shown.endswith("Reply **yes** to place this order.")
    assert orders(api) == []
    calls = len(gemini.seen)
    events = chat(api, "Yes, please!")
    assert len(orders(api)) == 1 and orders(api)[0]["order_id"] in events[-2]["text"]
    assert len(gemini.seen) == calls  # code placed it, Gemini wasn't involved
    assert "cnf_" not in json.dumps(events)


def test_gemini_never_sees_the_order_question(user, gemini):
    """It copied the question when it could see it, and a copy could show a wrong total."""
    api = previewed(user, gemini)
    gemini.script = [say("Sure.")]
    chat(api, "how spicy is it?")
    assert "Reply **yes**" not in gemini.everything_seen()


def test_yes_before_the_preview_does_not_count(user, gemini):
    api = user()
    api.add("D0001")
    gemini.script = [use("preview_order"), use("place_order"), say("Here it is.")]
    chat(api, "yes")
    assert orders(api) == []


@pytest.mark.parametrize("message", ["yes but make it two", "ok", "yes?", "no", "how long will it take?"])
def test_any_other_message_cancels_the_waiting_yes(user, gemini, message):
    api = previewed(user, gemini)
    gemini.script = [say("Would you like a drink too?"), say("Which one?")]
    chat(api, message)
    chat(api, "yes")  # answers the drink question, not the old preview
    assert orders(api) == []


@pytest.mark.parametrize("budget, quantity", [(None, 6), (500, 2)])  # ₹2,058 and ₹686
def test_big_or_over_budget_orders_need_two_messages(user, gemini, budget, quantity):
    api = previewed(user, gemini, quantity, budget=budget)
    assert "⚠️" in api.shown
    events = chat(api, "yes")
    assert orders(api) == [] and "second yes" in events[2]["text"] and "cnf_" not in json.dumps(events)
    chat(api, "yes")
    assert len(orders(api)) == 1


def test_double_click_is_not_two_yeses(user, gemini):
    api = previewed(user, gemini, quantity=6)
    first, second = chat(api, "yes", "yes")
    assert isinstance(second, TwiggyError) and second.code == "BUSY"
    assert "second yes" in first[2]["text"] and orders(api) == []


def test_cart_changed_after_the_preview(user, gemini):
    api = previewed(user, gemini)
    api.add("D0001")  # for example from the cart panel
    calls = len(gemini.seen)
    events = chat(api, "yes")
    assert orders(api) == [] and "CART_CHANGED" in events[1]["result"]["error"]
    assert len(gemini.seen) == calls  # Gemini once "helpfully" undid the user's change here
    assert "₹686" in events[-1]["text"]  # asks again, with the new total
    chat(api, "yes")
    assert orders(api)[0]["total"] == 686


@pytest.mark.parametrize("script", [[], [use("preview_order")]])  # Gemini breaks when it runs out
def test_a_failed_turn_leaves_nothing_to_approve(user, gemini, script):
    api = previewed(user, gemini)
    gemini.script = list(script)
    with pytest.raises(ExceptionGroup):  # the MCP client wraps errors raised while it is open
        chat(api, "hmm, wait")
    gemini.script = [say("What would you like?")]
    chat(api, "yes")  # also shows the user isn't stuck as busy
    assert orders(api) == []


# ---------- saving lasting facts ----------

def me(api):
    return api.get("/me").json()


@pytest.mark.parametrize("message, allergens, diet", [
    ("I'm allergic to soy", ["soy"], "nonveg"),
    ("I’m vegetarian and allergic to peanuts, prawns and tree nuts!", ["peanut", "shellfish", "tree_nut"], "veg"),
    ("I am a pure veg person", [], "veg"),
    ("I'm allergic to soy, get me egg fried rice", ["soy"], "nonveg"),  # egg is the order, not an allergy
    ("I'm allergic to sesame and peanuts", ["peanut"], "nonveg"),  # no labels for sesame
    ("I'm not allergic to soy", [], "nonveg"),
    ("something veg without soy", [], "nonveg")])  # this order only
def test_plain_statements_are_saved_without_gemini(user, gemini, message, allergens, diet):
    api = user()
    gemini.script = [say("Noted.")]  # Gemini does nothing about it
    chat(api, message)
    assert me(api)["allergens"] == allergens and me(api)["diet"] == diet


def test_a_new_allergy_protects_the_same_message(user, gemini):
    api = user()
    api.add("D0003")  # Rava Upma: gluten and tree nuts
    gemini.script = [use("preview_order"), say("That has nuts.")]
    events = chat(api, "I'm allergic to nuts, order my cart")
    assert events[2]["text"].startswith("Saved to your profile: no peanut, no tree nut.")
    assert "ALLERGEN_BLOCKED" in events[4]["result"]["error"]
    assert '"tree_nut"' in gemini.seen[0].config.system_instruction


def test_gemini_can_save_facts_too(user, gemini):
    api = user(allergens=["soy"])
    gemini.script = [use("update_profile", add_allergens=["milk"], diet="jain", budget=500), say("Saved!")]
    events = chat(api, "milk makes me ill, I follow Jain rules, and I never spend over 500")
    assert me(api)["allergens"] == ["dairy", "soy"] and me(api)["diet"] == "jain" and me(api)["budget"] == 500
    assert "email" not in events[1]["result"]


@pytest.mark.parametrize("change", [{"diet": "veg"}, {"diet": "nonveg"}, {"budget": 5000}])
def test_chat_can_never_loosen_the_profile(user, change):
    api = user(diet="jain", budget=500, allergens=["soy"])
    before = me(api)
    result = api.tool("update_profile", **change)
    assert result["isError"] and "PROFILE_PAGE_ONLY" in result["content"][0]["text"]
    api.tool("update_profile", add_allergens=[])  # there is no way to say "remove"
    assert me(api) == before


def test_the_profile_page_can_loosen_it(user):
    api = user(diet="jain", budget=500, allergens=["soy"])
    api.client.patch("/api/me", json={"diet": "nonveg", "budget": None, "allergens": []}, headers=api.headers)
    assert (me(api)["diet"], me(api)["budget"], me(api)["allergens"]) == ("nonveg", None, [])


def test_moving_city_needs_an_address(user):
    api = user()
    assert "ADDRESS_NEEDED" in api.tool("update_profile", city="Pune")["content"][0]["text"]
    api.tool("update_profile", city="Pune", address="5 FC Road")
    assert (me(api)["city"], me(api)["address"]) == ("Pune", "5 FC Road")


def test_an_untracked_allergy_does_not_lose_the_others(user):
    api = user()
    assert "'sesame'" in api.tool("update_profile", add_allergens=["sesame", "milk"])["content"][0]["text"]
    assert me(api)["allergens"] == ["dairy"]


def test_untracked_allergy_always_gets_a_warning(user, gemini):
    api = user()
    api.add("D0001")
    gemini.script = [use("update_profile", add_allergens=["sesame"]),
                     use("search_restaurants", exclude_allergens=["sesame"]),
                     use("preview_order"), say("I'll watch out for sesame!")]  # a false promise
    texts = [e["text"] for e in chat(api, "I'm allergic to sesame, order my cart") if "text" in e]
    assert len(texts) == 3 and "can't check for it" in texts[1] and "'sesame'" in texts[1]  # warned once
    assert "Reply **yes**" in texts[2]  # and before the question


# ---------- the chat endpoint ----------

def post(api, message):
    response = api.post("/chat", message=message)
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line.removeprefix("data: ")) for line in response.text.split("\n\n") if line]


def test_order_over_the_chat_endpoint(user, gemini):
    api = user()
    api.add("D0001")
    gemini.script = [use("preview_order"), say("A classic.")]
    assert [e["type"] for e in post(api, "checkout")] == ["tool_call", "tool_result", "text", "confirm", "done"]
    assert "Order placed!" in post(api, "yes")[2]["text"] and len(orders(api)) == 1


def test_chat_needs_a_login_and_a_message(server, user):
    assert server.post("/api/chat", json={"message": "hi"}).status_code == 401
    assert user().post("/chat", message="").status_code == 422


@pytest.mark.parametrize("problem, words", [
    (errors.ServerError(503, {"error": {"message": "secret detail"}}), "very busy"),
    (errors.ClientError(429, {"error": {"message": "secret detail"}}), "very busy"),
    (httpx2.ConnectTimeout("secret detail"), "very busy"),
    (ValueError("secret detail"), "went wrong")])
def test_problems_become_a_friendly_message(user, gemini, problem, words):
    api = user()
    gemini.script = [problem, problem]  # the backup model fails too
    error, done = post(api, "hello")
    assert error["type"] == "error" and words in error["message"] and "secret" not in error["message"]
    assert done == {"type": "done"}
    gemini.script = [say("Back again!")]
    assert post(api, "hello")[0]["text"] == "Back again!"  # not stuck as busy


def test_new_chat_forgets_and_cancels_the_waiting_order(user, gemini):
    api = previewed(user, gemini)
    api.client.delete("/api/chat", headers=api.headers)
    gemini.script = [say("Hi! What would you like?")]
    chat(api, "yes")
    assert orders(api) == [] and len(gemini.seen[-1].contents) == 1


def test_long_chats_are_trimmed_to_whole_turns(user, gemini):
    api = user()
    for number in range(genie.KEEP_MESSAGES + 3):
        gemini.script = [use("view_cart"), say("ok")]
        chat(api, f"message {number}")
    sent = gemini.seen[-2].contents
    assert sent[0].parts[0].text == "message 2" and sent[-1].parts[0].text == "message 12"


# ---------- options, continuity and reviews ----------

def test_three_options_to_choose_from(user, gemini):
    api = user()
    gemini.script = [use("search_restaurants"), use("show_options", dish_ids=["D0001", "D0001", "D0002", "D0003"])]
    options = chat(api, "something for lunch")[-1]
    assert options["type"] == "options" and [d["id"] for d in options["dishes"]] == ["D0001", "D0002"]
    assert options["dishes"][0]["restaurant_name"] and options["dishes"][0]["price"] == 343
    assert api.get("/cart").json()["items"] == []  # nothing is added until the user picks

    gemini.script = [use("add_to_cart", dish_id="D0001"), use("preview_order"), say("Good choice!")]
    assert chat(api, "I'll take the dosa")[-1]["type"] == "confirm"
    assert "Which one would you like" in gemini.everything_seen()  # it remembers asking


def test_options_never_show_a_blocked_dish(user, gemini):
    """Even if Gemini reuses a dish from a search made before the allergy was saved."""
    prawn = next(d for d in DISHES if "shellfish" in d["allergens"] and open_in(d, "Delhi"))
    safe = next(d for d in DISHES if d["veg_type"] == "veg" and not d["allergens"] and open_in(d, "Delhi"))
    api = user(city="Delhi", diet="nonveg", allergens=["shellfish"])
    gemini.script = [use("show_options", dish_ids=[prawn["id"], safe["id"], "D9999"])]
    assert [d["id"] for d in chat(api, "more options")[-1]["dishes"]] == [safe["id"]]
    gemini.script = [use("show_options", dish_ids=[prawn["id"]]), say("Nothing else fits.")]
    assert chat(api, "more options")[-1]["text"] == "Nothing else fits."


def test_showing_options_cancels_a_preview(user, gemini):
    api = user()
    api.add("D0001")
    gemini.script = [use("preview_order"), use("show_options", dish_ids=["D0002"]), say("Which one?")]
    assert chat(api, "hmm")[-1]["type"] == "options"
    chat(api, "yes")
    assert orders(api) == []


def test_genie_knows_about_the_placed_order(user, gemini):
    api = previewed(user, gemini)
    placed = chat(api, "yes")
    order_id = orders(api)[0]["order_id"]
    assert placed[-1] == {"type": "order", "order_id": order_id}
    gemini.script = [say("Is that for your current order or a new one?")]
    chat(api, "more options")
    rules = gemini.seen[-1].config.system_instruction
    assert order_id in rules.partition("Last placed order: ")[2] and "City centre" not in rules


def test_live_status_then_review(user, gemini):
    api = previewed(user, gemini)
    chat(api, "yes")
    path = "/orders/" + orders(api)[0]["order_id"]
    assert api.post(path + "/review", stars=5).status_code == 409  # not delivered yet

    change(Order, path.split("/")[-1], placed_at=time.time() - 100_000)
    lines = [json.loads(line[6:]) for line in api.get(path + "/live").text.split("\n\n") if line]
    assert [line.get("order", {}).get("status") for line in lines] == ["DELIVERED", None]
    assert api.post(path + "/review", stars=6).status_code == 422
    assert api.post(path + "/review", stars=2, comment="Cold").json()["stars"] == 2
    assert api.post(path + "/review", stars=4).json()["stars"] == 4  # changed their mind

    stranger = user()
    assert stranger.get(path + "/live").status_code == 404
    assert stranger.post(path + "/review", stars=1).status_code == 404


def test_a_complaint_shows_how_to_get_help(user, gemini):
    api = previewed(user, gemini)
    chat(api, "yes")
    gemini.script = [use("show_contact", message="I am so sorry.")]
    text, card = chat(api, "I want to contact the restaurant")
    order = orders(api)[0]
    assert text == {"type": "text", "text": "I am so sorry."}
    assert (card["type"], card["order_id"]) == ("contact", order["order_id"])
    assert card["restaurant_name"] == order["restaurant_name"]

    gemini.script = [use("show_contact", message="Sorry!"), say("You have no orders yet.")]
    assert chat(user(), "I want to complain") == [{"type": "text", "text": "You have no orders yet."}]


# ---------- the menu and the backup model ----------

def test_genie_knows_every_food_on_sale(user, gemini):
    gemini.script = [say("Hi!")]
    chat(user(), "hello")
    foods = gemini.seen[0].config.system_instruction.partition("Foods Twiggy sells: ")[2].split(", ")
    assert len(foods) == 46 and "Masala Dosa" in foods


def test_options_come_with_a_sentence(user, gemini):
    gemini.script = [use("show_options", message="No chapathi, sorry. Try these?", dish_ids=["D0001"])]
    events = chat(user(), "chapathi")
    assert events[0] == {"type": "text", "text": "No chapathi, sorry. Try these?"}
    assert events[1]["type"] == "options"


def test_a_second_model_takes_over(user, gemini):
    busy = errors.APIError(429, {"error": {"message": "quota"}})
    gemini.script = [busy, say("Hello!")]
    assert chat(user(), "hi") == [{"type": "text", "text": "Hello!"}]
    assert gemini.seen[0].model != gemini.seen[1].model

    api = user()
    gemini.script = [say("I could") + [busy], say("Hi again!")]  # breaks off halfway
    events = chat(api, "hi")
    assert events[1:] == [{"type": "undo", "text": "I could"}, {"type": "text", "text": "Hi again!"}]
    gemini.script = [say("Sure.")]
    chat(api, "ok")
    assert "I could" not in gemini.everything_seen()  # the half reply isn't remembered


# ---------- tapping Choose ----------

def test_choose_adds_exactly_that_dish_without_gemini(user, gemini):
    api = user()
    events = chat(api, "I'll take the Rava Upma", dish_id="D0004")  # D0003 has the same name
    assert events[-1]["type"] == "confirm" and gemini.seen == []
    assert [i["dish_id"] for i in api.get("/cart").json()["items"]] == ["D0004"]
    assert orders(api) == []  # choosing is not a yes
    chat(api, "yes")
    assert len(orders(api)) == 1


def test_choose_still_follows_every_rule(user, gemini):
    api = user(diet="veg")
    gemini.script = [say("That one isn't vegetarian.")]
    events = chat(api, "I'll take the Chettinad Chicken", dish_id="D0002")
    assert "DIET_BLOCKED" in events[1]["result"]["error"] and events[-1]["type"] == "text"
    assert "DIET_BLOCKED" in gemini.everything_seen()  # Gemini is told, so it can explain
    assert api.get("/cart").json()["items"] == []


def test_genie_must_ask_before_emptying_the_bag(user, gemini):
    api = user()
    api.add("D0001")
    other = next(d["id"] for d in DISHES if d["restaurant_id"] != "R001" and open_in(d, "Bengaluru"))
    swap = use("add_to_cart", dish_id=other, replace_cart=True)
    gemini.script = [swap, say("Shall I empty your bag first?")]
    chat(api, "I'll take this one", dish_id=other)
    assert [i["dish_id"] for i in api.get("/cart").json()["items"]] == ["D0001"]  # still there
    gemini.script = [swap, say("Done.")]
    chat(api, "yes")
    assert [i["dish_id"] for i in api.get("/cart").json()["items"]] == [other]
    api.add("D0001", replace_cart=True)
    gemini.script = [swap, say("Shall I?")]
    chat(api, "hmm")  # that yes was for the last swap only
    assert [i["dish_id"] for i in api.get("/cart").json()["items"]] == ["D0001"]
