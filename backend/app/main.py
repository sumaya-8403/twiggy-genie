"""The web server: REST API at /api, MCP at /mcp, and the web page once it is built."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from starlette.routing import Route

from . import accounts, commerce, genie, live
from .config import SUPPORT_EMAIL
from .db import get_db
from .errors import TwiggyError
from .mcp_server import MCPEndpoint, mcp
from .models import User
from .schemas import (CartAdd, CartOut, CartUpdate, ChatMessage, ConcernIn, ConcernsOut, Login, MenuOut,
                      OrderOut, PlaceOrder, PlaceOrderResult, PreviewOut, Profile, ProfileUpdate, ReviewIn, SearchResult,
                      SignUp, TokenOut, UserOut)
from .security import bearer, create_token, current_user
from .seed import seed
from .simulator import run_simulator


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed()
    simulator = asyncio.create_task(run_simulator())
    async with mcp.session_manager.run():
        yield
    simulator.cancel()


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
app.router.routes.append(Route("/mcp", MCPEndpoint()))


@app.exception_handler(TwiggyError)
def show_error(request: Request, error: TwiggyError):
    return JSONResponse({"code": error.code, "message": error.message}, status_code=error.status)


@app.api_route("/health", methods=["GET", "HEAD"])  # HEAD is what uptime checkers send
def health():
    return {"ok": True}


# ---------- accounts ----------

@app.post("/api/auth/signup")
def signup(data: SignUp, db: Session = Depends(get_db)) -> TokenOut:
    return TokenOut(token=create_token(db, accounts.sign_up(db, data)))


@app.post("/api/auth/login")
def login(data: Login, db: Session = Depends(get_db)) -> TokenOut:
    return TokenOut(token=create_token(db, accounts.log_in(db, data.email, data.password)))


@app.post("/api/eval/token")
def eval_token(profile: Profile, db: Session = Depends(get_db)) -> TokenOut:
    """A fresh test user for automated tests. It can only ever see its own data."""
    return TokenOut(token=create_token(db, accounts.create_eval_user(db, profile)))


@app.get("/api/me")
def me(user: User = Depends(current_user)) -> UserOut:
    return UserOut.model_validate(user, from_attributes=True)


@app.patch("/api/me")
def edit_me(data: ProfileUpdate, user: User = Depends(current_user),
            db: Session = Depends(get_db)) -> UserOut:
    return UserOut.model_validate(accounts.update_profile(db, user, data), from_attributes=True)


# ---------- restaurants ----------

@app.get("/api/restaurants")
def restaurants(query: str = "", cuisine: str | None = None, veg_only: bool = False,
                max_price: int | None = None, min_rating: float | None = None,
                max_eta_minutes: int | None = None, min_spice: int | None = None,
                max_spice: int | None = None, exclude_allergens: list[str] = Query([]),
                include_closed: bool = False, limit: int = Query(20, ge=1, le=20),
                user: User = Depends(current_user), db: Session = Depends(get_db)) -> SearchResult:
    return commerce.search(db, user, query, cuisine, veg_only, max_price, min_rating,
                           max_eta_minutes, min_spice, max_spice, exclude_allergens,
                           include_closed, limit)


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: User = Depends(current_user),
         db: Session = Depends(get_db)) -> MenuOut:
    return commerce.get_menu(db, user, restaurant_id)


# ---------- cart ----------

@app.get("/api/cart")
def cart(user: User = Depends(current_user), db: Session = Depends(get_db)) -> CartOut:
    return commerce.view_cart(db, user)


@app.post("/api/cart/items")
def cart_add(data: CartAdd, user: User = Depends(current_user),
             db: Session = Depends(get_db)) -> CartOut:
    return commerce.add_to_cart(db, user, data.dish_id, data.quantity, data.replace_cart)


@app.put("/api/cart/items/{dish_id}")
def cart_update(dish_id: str, data: CartUpdate, user: User = Depends(current_user),
                db: Session = Depends(get_db)) -> CartOut:
    return commerce.update_cart_item(db, user, dish_id, data.quantity)


# ---------- orders ----------

@app.post("/api/orders/preview")
def preview(user: User = Depends(current_user), db: Session = Depends(get_db)) -> PreviewOut:
    return commerce.preview_order(db, user)


@app.post("/api/orders")
def place(data: PlaceOrder, user: User = Depends(current_user),
          db: Session = Depends(get_db)) -> PlaceOrderResult:
    return commerce.place_order(db, user, data.confirmation_id)


@app.get("/api/orders")
def orders(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[OrderOut]:
    return commerce.list_orders(db, user)


@app.get("/api/orders/{order_id}")
def track(order_id: str, user: User = Depends(current_user),
          db: Session = Depends(get_db)) -> OrderOut:
    return commerce.track_order(db, user, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: str, user: User = Depends(current_user),
           db: Session = Depends(get_db)) -> OrderOut:
    return commerce.cancel_order(db, user, order_id)


@app.post("/api/orders/{order_id}/review")
def review(order_id: str, data: ReviewIn, user: User = Depends(current_user),
           db: Session = Depends(get_db)) -> OrderOut:
    return commerce.review_order(db, user, order_id, data.stars, data.comment)


@app.get("/api/concerns")
def concerns(user: User = Depends(current_user), db: Session = Depends(get_db)) -> ConcernsOut:
    return ConcernsOut(support_email=SUPPORT_EMAIL, concerns=commerce.list_concerns(db, user))


@app.post("/api/orders/{order_id}/concerns")
def raise_concern(order_id: str, data: ConcernIn, user: User = Depends(current_user),
                  db: Session = Depends(get_db)) -> ConcernsOut:
    commerce.raise_concern(db, user, order_id, data.topic, data.message)
    return concerns(user, db)


@app.get("/api/orders/{order_id}/live")
def live_order(order_id: str, user: User = Depends(current_user),
               db: Session = Depends(get_db)) -> StreamingResponse:
    """Streams the order each time its status changes, until it is delivered or cancelled."""
    commerce.track_order(db, user, order_id)  # a wrong id gets a normal 404 before streaming starts
    db.close()
    return event_stream(live.follow_order(user.id, order_id))


def event_stream(events) -> StreamingResponse:
    return StreamingResponse(events, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- Genie ----------

@app.post("/api/chat")
def chat(data: ChatMessage, user: User = Depends(current_user), db: Session = Depends(get_db),
         credentials: HTTPAuthorizationCredentials = Depends(bearer)) -> StreamingResponse:
    """Talk to Genie. Streams events: tool_call, tool_result, text, undo, options,
    confirm, order, error, and done."""
    db.close()  # a reply can take a while, so don't hold a database connection for all of it
    return event_stream(genie.stream(data.message, credentials.credentials, user.id, data.dish_id))


@app.delete("/api/chat")
def new_chat(user: User = Depends(current_user)) -> dict:
    """Start again. This also cancels an order waiting for a yes."""
    genie.forget_chat(user.id)
    return {"ok": True}


# ---------- the web page ----------

# Added last, so it only gets addresses nothing above has answered. While developing, Vite serves it.
PAGE = Path(__file__).parents[2] / "frontend" / "dist"
if PAGE.exists():
    app.mount("/", StaticFiles(directory=PAGE, html=True))
