# Twiggy Genie

Order food from any AI assistant over MCP. Built for India AI Open, Round 2 (AI Engineer, Build).

## Run it locally

```bash
cp .env.example .env      # then add your Gemini key to .env
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install --prefer-binary -r requirements.txt
uvicorn app.main:app --port 8000 --env-file ../.env
```

Needs Python 3.11 or newer. In a second terminal, start the web page and open http://localhost:5173:

```bash
cd frontend
npm install
npm run dev
```

The database is created and filled from the dataset on first start. API docs: http://localhost:8000/docs

Tests: `python -m pytest -q`

## Put it online

The `Dockerfile` builds the web page and the backend into one server, so one link has everything:
the page at `/`, the API at `/api` and the MCP server at `/mcp`.

1. Create a free Postgres database on [Neon](https://neon.com) and copy its connection string.
2. On [Render](https://render.com), create a **Web Service** from this repo. It finds the `Dockerfile`.
3. Set the health check path to `/health`, and add the environment variables `DATABASE_URL` (from Neon),
   `GEMINI_API_KEY` and, if you want a complaints link, `SUPPORT_EMAIL`.

## Get a test token

```bash
curl -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

## Connect an MCP client

Run `npx @modelcontextprotocol/inspector`, choose **Streamable HTTP**, use the URL
`http://localhost:8000/mcp`, and add the header `Authorization: Bearer <token>`.

## Feature status

| Requirement | Status |
|---|---|
| M1 Auth and profile | Done |
| M2 Commerce API and simulator | Done, not deployed yet |
| M3 MCP server | Done, not deployed yet |
| M4 Genie agent | API done (`POST /api/chat`), and web chat done |
| M5 Guardrails in code | Done for the API, MCP and Genie |
| M6 Evals | To do |
| G1 Streaming replies with a tool-call trace | Done |
| G3 Live order tracking in the chat (SSE) | Done |
| Bonus: voice ordering, speech in and out | Done, in browsers that support it (not Firefox) |

## Choices worth knowing

- Totals are dish prices only. The dataset has no taxes or delivery fees.
- `is_open` decides whether a restaurant takes orders. `open_hours` is only shown.
- Without exact coordinates, delivery is timed from the city centre.
- Restaurant descriptions are never sent to an AI model, because some contain prompt injections.
- Orders above ₹2,000 or over the user's budget need a second confirmation id.
- Food photos show the kind of dish, not the restaurant's own plate, because the dataset has none.
  Photographers and licences are listed in `frontend/public/photo-credits.html`.
- The delivery address is never sent to Gemini.
- Genie shows up to 3 dishes to choose from, unless the user picked one or said "you choose". The cards
  are filled in by code, which checks diet and allergies again.
- Genie is told the names of the 46 foods on sale, so it doesn't search for things Twiggy doesn't have.
- If one Gemini model is busy or breaks off, a second one answers. `GEMINI_MODELS` sets the order.
- Genie can't empty a bag to switch restaurants until the user has been asked. That is checked in code.
- After an order, a message like "make it two" could mean that order or a new one, so Genie asks.
- A delivered order can be reviewed. The profile has the order history and customer concerns, which are
  saved with the order. The dataset has no restaurant emails, so the email button writes to `SUPPORT_EMAIL`
  with the restaurant's name filled in. Leave `SUPPORT_EMAIL` out to hide the button.
- "I want to complain" or "how do I reach them" shows a card with the same two choices in the chat. There
  are no phone numbers in the dataset, so Genie says so and never makes one up.
- Voice uses the browser's own speech tools. Chrome sends the sound to Google to turn it into text. A
  spoken yes goes through the same check in code as a typed one.
- The order simulator rests when no order is on the way, so the free database can sleep.
- Two extra MCP tools: `update_cart_item` sets an exact quantity ("make it two"), and `update_profile`
  saves lasting facts such as an allergy.
- An AI assistant can make a profile stricter, never looser. Removing an allergy, relaxing a diet or
  raising the budget needs the profile page.

## AI usage log

| Date | Tool | Used for |
|---|---|---|
| 25 Dec 2026 | Claude | Wrote the first version of the backend, MCP server and tests |
| 25 Dec 2026 | Claude Code | Set up the project, planned Genie, wrote the "clear yes" check, the chat table and their tests |
| 25 Dec 2026 | Claude Code | Wrote `genie.py` (the loop between Gemini and the MCP tools) and its tests |
| 25 Dec 2026 | Claude Code | Wrote the yes lock in `genie.py` and tests that try to break it |
| 25 Dec 2026 | Claude Code | Wrote `update_profile`, the "stricter, never looser" rule and their tests; fixed the setup steps |
| 25 Dec 2026 | Claude Code | Fixed search matching dishes by restaurant name; wrote the streaming chat endpoint and its tests |
| 25 Dec 2026 | Claude Code | Built the React page (login, sign-up, chat, bag). Colours and layout ideas came from a Google AI Studio restaurant template |
| 25 Dec 2026 | Claude Code | Built the profile page |
| 25 Dec 2026 | Claude Code | Added food photos from Wikimedia Commons and the changing backdrop; kept the delivery address away from Gemini |
| 25 Dec 2026 | Claude Code | Added the 3 option cards, the "current order or a new one?" question, live order status, reviews and the complaints email, with tests |
| 26 Dec 2026 | Claude Code | Made one server for the page, API and MCP, wrote the `Dockerfile`, and let the simulator rest |
| 26 Dec 2026 | Claude Code | Added voice ordering |
| 26 Dec 2026 | Claude Code | Fixed problems found by chatting on the live site: "chapathi" gave odd results, replies broke off when Gemini was busy, earlier options couldn't be chosen, and Choose could add a dish with a similar name |
| 26 Dec 2026 | Claude Code | Added order history and customer concerns to the profile, and a contact card in the chat |
