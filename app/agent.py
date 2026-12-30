import json
from datetime import date

from openai import AsyncOpenAI
import logging
from .config import settings
from .flights import search_flights
log = logging.getLogger("uvicorn.error")
client = AsyncOpenAI(base_url="https://openrouter.ai/api/v1", api_key=settings.openrouter_api_key or "not-set")


from datetime import date, timedelta

def _calendar() -> str:
    today = date.today()
    return ", ".join((today + timedelta(days=i)).strftime("%a %Y-%m-%d") for i in range(1, 15))

SYSTEM = """You are a friendly flight-search assistant.
This is an ongoing conversation: use earlier messages and earlier search results to answer
follow-ups ("the cheaper one", "same trip but in March", "make it 3 people") without asking again.
Today is {today}. Resolve relative dates ("next Friday") against it and never use past dates.
Collect: origin, destination, departure date, and optionally return date and passenger count.
If something essential is missing, ask one short question. Otherwise call search_flights.
Convert city names to IATA airport codes. Several origin airports can be comma separated.
After results arrive, recommend one or two options in 2-4 sentences (price, duration, stops).
The UI already shows the full list, so do not repeat every flight. Never invent flights.
Upcoming dates: {calendar}. Use this list to resolve "next Friday", "this weekend" and similar.
departure_id is the origin airport only. Use the exact parameter names from the tool schema.
You cannot book flights. Never offer to book; tell the user to open the Google Flights link.
Do not say whether prices are per person or total unless the results say so.

"""

TOOLS = [{
    "type": "function",
    "function": {
        "name": "search_flights",
        "description": "Search Google Flights for prices and schedules.",
        "parameters": {
            "type": "object",
            "properties": {
                "departure_id": {"type": "string", "description": "IATA code(s), comma separated, e.g. 'DAC' or 'JFK,EWR'"},
                "arrival_id": {"type": "string", "description": "IATA code, e.g. 'BKK'"},
                "outbound_date": {"type": "string", "description": "YYYY-MM-DD"},
                "return_date": {"type": "string", "description": "YYYY-MM-DD, omit for one way"},
                "adults": {"type": "integer", "minimum": 1, "default": 1},
                "currency": {"type": "string", "default": "USD"},
            },
            "required": ["departure_id", "arrival_id", "outbound_date"],
        },
    },
}]


async def run_agent(history: list[dict]) -> tuple[str, list[dict] | None, list[dict]]:
    """Tool-calling loop.

    Returns (assistant text, latest flight results or None, new messages). The new
    messages include tool calls and tool results so they can be stored in the session
    and the model remembers earlier searches on the next turn.
    """
    messages = [
        {"role": "system", "content": SYSTEM.format(today=date.today().strftime("%A, %Y-%m-%d"), calendar=_calendar())},
        *history,
    ]
    start = len(messages)
    flights = None
    for _ in range(4):
        resp = await client.chat.completions.create(model=settings.model, messages=messages, tools=TOOLS)
        if not resp.choices:
            detail = (resp.model_extra or {}).get("error", "no details returned")
            raise RuntimeError(f"OpenRouter returned no answer: {detail}")
        msg = resp.choices[0].message
        if not msg.tool_calls:
            reply = msg.content or ""
            messages.append({"role": "assistant", "content": reply})
            return reply, flights, messages[start:]

        messages.append({
            "role": "assistant",
            "content": msg.content,
            "tool_calls": [c.model_dump(exclude_none=True) for c in msg.tool_calls],
        })
        for call in msg.tool_calls:
            try:
                flights = await search_flights(**json.loads(call.function.arguments))
                payload = flights
            except Exception as exc:
                log.exception("search_flights failed with args: %s", call.function.arguments)
                payload = {"error": f"Flight search failed: {exc}"}
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(payload)})

    reply = "I couldn't finish that search. Could you rephrase your request?"
    messages.append({"role": "assistant", "content": reply})
    return reply, flights, messages[start:]
