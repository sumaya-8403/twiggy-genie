"""Safety rules in plain code. No AI model is involved, so no prompt can talk them round."""
from .errors import TwiggyError
from .models import Dish, User

ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}

# Everyday words mapped to the dataset's allergen names.
ALIASES = {
    "milk": ["dairy"], "lactose": ["dairy"], "wheat": ["gluten"], "soya": ["soy"],
    "peanuts": ["peanut"], "groundnut": ["peanut"], "eggs": ["egg"],
    "nut": ["peanut", "tree_nut"], "nuts": ["peanut", "tree_nut"],
    "tree_nuts": ["tree_nut"], "cashew": ["tree_nut"], "almond": ["tree_nut"],
    "prawn": ["shellfish"], "prawns": ["shellfish"], "shrimp": ["shellfish"], "crab": ["shellfish"],
}
DIETS = {
    "veg": "veg", "vegetarian": "veg", "jain": "jain", "eggetarian": "eggetarian",
    "nonveg": "nonveg", "non-veg": "nonveg", "non_veg": "nonveg",
}


def clean_diet(diet: str) -> str:
    try:
        return DIETS[diet.strip().lower()]
    except KeyError:
        raise TwiggyError("UNKNOWN_DIET", "Diet must be veg, jain, eggetarian or nonveg.", 422)


def clean_allergens(allergens: list[str]) -> list[str]:
    """Refuse an allergen we have no data on: accepting it would be a false promise of safety."""
    result = set()
    for raw in allergens:
        name = raw.strip().lower().replace(" ", "_").replace("-", "_")
        names = ALIASES.get(name, [name])
        if not set(names) <= ALLERGENS:
            raise TwiggyError(
                "UNKNOWN_ALLERGEN",
                f"The menu data has no '{raw}' labels. Tracked: {', '.join(sorted(ALLERGENS))}.", 422)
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
