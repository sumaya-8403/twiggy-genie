"""Genie tested with a scripted Gemini, so no API key is needed. The MCP server is the real one."""
import json
from types import SimpleNamespace

import httpx2
import pytest
from google.genai import types

from app import genie
from app.db import SessionLocal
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


def chat(api, message):
    token = api.headers["Authorization"].removeprefix("Bearer ")
    with SessionLocal() as db:
        user = user_from_token(db, token)

    async def collect():
        return [event async for event in genie.reply(message, token, user)]
    return api.client.portal.call(collect)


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
