"""Safety rules in plain code. No AI model is involved, so no prompt can talk them round."""
import re

from .errors import TwiggyError
from .models import Dish, User

ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}

# Everyday words mapped to the dataset's allergen names.
ALIASES = {
    "milk": ["dairy"], "lactose": ["dairy"], "wheat": ["gluten"], "soya": ["soy"],
    "peanuts": ["peanut"], "groundnut": ["peanut"], "eggs": ["egg"],
    "nut": ["peanut", "tree_nut"], "nuts": ["peanut", "tree_nut"],
    "tree_nuts": ["tree_nut"], "cashew": ["tree_nut"], "almond": ["tree_nut"],
    "cashews": ["tree_nut"], "almonds": ["tree_nut"],
    "prawn": ["shellfish"], "prawns": ["shellfish"], "shrimp": ["shellfish"], "crab": ["shellfish"],
}
DIETS = {
    "veg": "veg", "vegetarian": "veg", "jain": "jain", "eggetarian": "eggetarian",
    "nonveg": "nonveg", "non-veg": "nonveg", "non_veg": "nonveg",
}
STRICTNESS = ["nonveg", "eggetarian", "veg", "jain"]  # each diet allows less than the one before


def clean_diet(diet: str) -> str:
    try:
        return DIETS[diet.strip().lower()]
    except KeyError:
        raise TwiggyError("UNKNOWN_DIET", "Diet must be veg, jain, eggetarian or nonveg.", 422)


def tracked_names(allergen: str) -> list[str]:
    """The dataset's names for an everyday word, or [] if the menu has no labels for it."""
    name = allergen.strip().lower().replace(" ", "_").replace("-", "_")
    names = ALIASES.get(name, [name])
    return names if set(names) <= ALLERGENS else []


def clean_allergens(allergens: list[str]) -> list[str]:
    """Refuse an allergen we have no data on: accepting it would be a false promise of safety."""
    result = set()
    for raw in allergens:
        names = tracked_names(raw)
        if not names:
            raise TwiggyError(
                "UNKNOWN_ALLERGEN",
                f"Not saved: the menu has no '{raw}' labels, so Twiggy can't check for it. Please ask the "
                f"restaurant before ordering. Tracked: {', '.join(sorted(ALLERGENS))}.", 422)
        result.update(names)
    return sorted(result)


def blocked_reason(user: User, dish: Dish, extra_allergens: list[str] = []) -> tuple[str, str] | None:
    """Return (code, message) if this user must not have this dish, else None."""
    found = sorted((set(user.allergens) | set(extra_allergens)) & set(dish.allergens))
    if found:
        return "ALLERGEN_BLOCKED", f"{dish.name} contains {', '.join(found)}, which this user avoids."

    allowed = {
        "veg": dish.veg_type == "veg",
        "jain": dish.veg_type == "veg" and dish.jain_friendly,
        "eggetarian": dish.veg_type in ("veg", "egg"),
        "nonveg": True,
    }[user.diet]
    if not allowed:
        return "DIET_BLOCKED", f"{dish.name} does not fit this user's {user.diet} diet."
    return None


def check_dish(user: User, dish: Dish) -> None:
    if reason := blocked_reason(user, dish):
        raise TwiggyError(*reason)


# The whole message must be one of these, so "yes but make it two" is not a yes.
CLEAR_YES = {
    "yes", "yeah", "yep", "haan", "yes please", "yes go ahead", "go ahead", "confirm",
    "yes confirm", "confirm order", "place order", "place the order", "yes place it",
    "yes place the order", "yes order it",
}


def is_clear_yes(message: str) -> bool:
    """True only for a plain yes. Anything unclear is a no: asking again costs less than a wrong order."""
    words = " ".join(message.lower().replace(",", " ").split())
    return words.strip(" .!") in CLEAR_YES


# ---------- profile changes made by chatting ----------

JOINERS = {",", "&", "and", "or", "the", "all"}  # words that hold a list of allergens together


def is_stricter(diet: str, than: str) -> bool:
    return STRICTNESS.index(diet) > STRICTNESS.index(than)


def check_not_looser(user: User, diet: str | None, budget: int | None) -> None:
    """Chat may add protection but never remove it: one misheard word must not switch off a rule."""
    if diet and is_stricter(user.diet, than=diet):
        raise TwiggyError("PROFILE_PAGE_ONLY", f"NOT changed. Chat can't relax a diet; the user can do "
                                               "it on their profile page. Until then only "
                                               f"{user.diet} dishes can be ordered.", 409)
    if budget and user.budget and budget > user.budget:
        raise TwiggyError("PROFILE_PAGE_ONLY", f"NOT changed. The budget stays ₹{user.budget}. Chat can't "
                                               "raise it; the user can do it on their profile page.", 409)


def stated_limits(message: str, user: User) -> dict:
    """New limits the user states plainly, such as "I'm vegetarian and allergic to soy and nuts".

    A safety net, so these are saved even if the AI model forgets to do it. It only knows simple
    sentences; the model handles the rest.
    """
    text = message.lower().replace("’", "'").replace("tree nut", "tree_nut")
    limits = {}

    found = set()
    for listed in re.findall(r"(?<!not )\ballergic to ([\w ,&]+)", text):
        words = re.findall(r"\w+|[,&]", listed)
        for word, following in zip(words, words[1:] + [""]):
            if names := tracked_names(word):
                found.update(names)
            elif word not in JOINERS and following not in JOINERS:
                break  # the list is over: "allergic to soy, get me egg rice" is not about eggs
    if new := sorted(found - set(user.allergens)):
        limits["add_allergens"] = new

    diet = re.search(r"\bi(?:'m| am) (?:a |pure |strictly )*(vegetarian|veg|jain|eggetarian)\b", text)
    if diet and is_stricter(DIETS[diet[1]], than=user.diet):
        limits["diet"] = DIETS[diet[1]]
    return limits
