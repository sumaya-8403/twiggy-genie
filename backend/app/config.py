"""Settings, read from environment variables."""
import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./twiggy.db")
# Neon and Supabase give a plain postgresql:// URL; SQLAlchemy needs the driver name too.
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

TOKEN_DAYS = 30
CONFIRMATION_MINUTES = 10
HIGH_VALUE_LIMIT = 2000  # rupees: above this we ask the user a second time

SIM_STEPS = [int(s) for s in os.getenv("SIM_STEPS", "15,45,90,150").split(",")]

# Travel time = straight-line distance x ROAD_FACTOR, ridden at RIDER_KMPH.
ROAD_FACTOR = 1.3
RIDER_KMPH = 25

# Used as the delivery location when the user gives no exact coordinates.
CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

# Where users are told to send complaints. Shown to everyone, so use an address you are happy to share.
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "")

# Genie, the chat agent.
# Tried in order. Each model has its own limit, so the second takes over when the first is busy.
GEMINI_MODELS = os.getenv("GEMINI_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite").split(",")
MCP_URL = os.getenv("MCP_URL", f"http://127.0.0.1:{os.getenv('PORT', '8000')}/mcp")
