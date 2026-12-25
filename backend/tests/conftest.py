import os
import tempfile

# Must run before the app is imported. Tests use a new SQLite file, never your DATABASE_URL.
# Set TEST_DATABASE_URL to run them on Postgres instead.
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["SIM_STEPS"] = "15,45,90,150"

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def server():
    with TestClient(app) as client:
        yield client


class Api:
    """A signed-in test user."""

    def __init__(self, client, **profile):
        self.client = client
        token = client.post("/api/eval/token", json={"city": "Bengaluru"} | profile).json()["token"]
        self.headers = {"Authorization": f"Bearer {token}"}

    def get(self, path, **params):
        return self.client.get(f"/api{path}", params=params, headers=self.headers)

    def post(self, path, **body):
        return self.client.post(f"/api{path}", json=body, headers=self.headers)

    def add(self, dish_id, quantity=1, **more):
        return self.post("/cart/items", dish_id=dish_id, quantity=quantity, **more)

    def tool(self, name, **arguments):
        """Call an MCP tool over HTTP, as a real client would."""
        return self.client.post("/mcp", headers=self.headers | {
            "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": name, "arguments": arguments}}).json()["result"]


@pytest.fixture
def user(server):
    return lambda **profile: Api(server, **profile)
