# Flight Agent

Chat-driven flight search. FastAPI + Jinja2, LLM via OpenRouter (tool calling), live fares from an Apify Google Flights actor.

![Flight results](image_2.png)

## Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add your keys
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. Leave `USE_MOCK=true` while building the UI, then set it to `false` to hit Apify.

## Structure

- `app/agent.py`: system prompt, tool schema, tool-calling loop
- `app/flights.py`: Apify call, output trimming, 15 min cache, mock data
- `app/db.py`: chat session storage (SQLAlchemy, SQLite or Postgres)
- `app/main.py`: routes (`/`, `/api/chat`, `/api/sessions`)
- `app/templates`, `app/static`: Jinja2 page, CSS, vanilla JS

## Chat sessions (memory)

Every conversation is saved, including the agent's tool calls and flight results, so follow-ups
like "which one was nonstop?" or "same trip for 3 people" work without repeating yourself.
Chats appear in the sidebar and survive page reloads (the chat id is in the URL as `?c=...`).

- Storage: a local SQLite file `chat.db` by default, no setup needed.
- Postgres: set `DATABASE_URL=postgresql+asyncpg://user:password@host:5432/flight_agent`.
  Tables are created automatically on startup.
- Each browser gets an anonymous id cookie and only sees its own chats. Replace `owner_id()`
  in `app/main.py` with a real user id when you add login.
- `HISTORY_LIMIT` (default 40) caps how many stored messages are sent to the model per turn.

## Notes

- Scraping Google Flights is against Google's ToS. Fine for a portfolio demo; use a licensed API (Duffel, Amadeus) for anything commercial.
- Check the actor docs for the meaning of `tripType` and `travelClass` before exposing them.
