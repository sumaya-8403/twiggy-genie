"""Creating and updating users."""
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import CITY_CENTRES
from .errors import TwiggyError
from .guardrails import check_not_looser, clean_allergens, clean_diet, tracked_names
from .models import User
from .schemas import Profile, ProfileUpdate, SignUp
from .security import hasher, password_matches


def clean_city(city: str) -> str:
    for name in CITY_CENTRES:
        if name.lower() == city.strip().lower():
            return name
    raise TwiggyError("UNKNOWN_CITY", f"Twiggy delivers in {', '.join(CITY_CENTRES)}.", 422)


def _new_user(profile: Profile, **fields) -> User:
    city = clean_city(profile.city)
    lat, lng = CITY_CENTRES[city]
    fields = {"lat": lat, "lng": lng} | {k: v for k, v in fields.items() if v is not None}
    return User(diet=clean_diet(profile.diet), allergens=clean_allergens(profile.allergens),
                budget=profile.budget, city=city, **fields)


def sign_up(db: Session, data: SignUp) -> User:
    email = data.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise TwiggyError("EMAIL_TAKEN", "That email already has an account.", 409)
    user = _new_user(data, email=email, password_hash=hasher.hash(data.password), name=data.name,
                     address=data.address, lat=data.lat, lng=data.lng)
    db.add(user)
    db.commit()
    return user


def log_in(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.lower()))
    if not password_matches(user.password_hash if user else None, password):
        raise TwiggyError("BAD_LOGIN", "Wrong email or password.", 401)
    return user


def create_eval_user(db: Session, profile: Profile) -> User:
    user = _new_user(profile, email=f"eval-{secrets.token_hex(8)}@test.twiggy", name="Eval user",
                     address=f"City centre, {clean_city(profile.city)}")
    db.add(user)
    db.commit()
    return user


def update_profile(db: Session, user: User, data: ProfileUpdate) -> User:
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if value is None and field != "budget":  # only the budget may be cleared
            continue
        if field == "diet":
            value = clean_diet(value)
        elif field == "allergens":
            value = clean_allergens(value)
        elif field == "city":
            value = clean_city(value)
            if value != user.city and changes.get("lat") is None:
                user.lat, user.lng = CITY_CENTRES[value]
        setattr(user, field, value)
    db.commit()
    return user


def update_profile_from_chat(db: Session, user: User, add_allergens: list[str], diet: str | None,
                             budget: int | None, city: str | None, address: str | None) -> User:
    """For AI assistants. They can make the profile stricter, never looser."""
    check_not_looser(user, clean_diet(diet) if diet else None, budget)
    if city and clean_city(city) != user.city and not address:
        raise TwiggyError("ADDRESS_NEEDED", "Ask for the full address in the new city too.")
    known = [name for name in add_allergens if tracked_names(name)]
    changes = {"allergens": user.allergens + known, "diet": diet, "budget": budget,
               "city": city, "address": address}
    update_profile(db, user, ProfileUpdate(**{k: v for k, v in changes.items() if v}))
    clean_allergens(add_allergens)  # everything else is saved by now; this reports an unknown one
    return user
