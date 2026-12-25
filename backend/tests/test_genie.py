"""Genie tested with a scripted Gemini, so no API key is needed. The MCP server is the real one."""
import asyncio
import json
from types import SimpleNamespace

import httpx2
import pytest
from google.genai import types

from app import genie
from app.db import SessionLocal
from app.errors import TwiggyError
from app.main import app
from app.security import user_from_token


class FakeGemini:
    """Gives scripted replies in order, and records everything it was sent."""

    def __init__(self):
        self.script, self.seen = [], []
        self.aio = SimpleNamespace(models=self)

    async def generate_content_stream(self, model, contents, config):
        self.seen.append(SimpleNamespace(contents=list(contents), config=config))
        parts = self.script.pop(0)

        async def chunks():
            for part in parts:  # one part per chunk, like a real stream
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


def chat(api, *messages):
    """Send messages. Several at once means they arrive together, like a double click."""
    token = api.headers["Authorization"].removeprefix("Bearer ")
    with SessionLocal() as db:
        user = user_from_token(db, token)

    async def collect(message):
        return [event async for event in genie.reply(message, token, user)]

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
    assert len(orders(api)) == 1 and orders(api)[0]["order_id"] in events[-1]["text"]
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
    gemini.script = [use("preview_order"), say("Your cart changed.")]
    events = chat(api, "yes")
    assert orders(api) == [] and "CART_CHANGED" in events[1]["result"]["error"]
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
