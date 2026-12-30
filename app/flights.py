"""Flight search tool. Keeps the Apify actor behind one function so it can be
swapped for Duffel / SerpApi later without touching the agent."""
import time
from urllib.parse import quote
from datetime import date
import httpx

from .config import settings


CACHE_TTL = 15 * 60
_cache: dict[tuple, tuple[float, list]] = {}

MOCK = [
    {"price": 149, "currency": "USD", "totalDurationMins": 356, "stopCount": 0, "airlines": ["Delta"],
     "isBestFlight": True, "priceLevel": "low",
     "legs": [{"departureAirportCode": "JFK", "departureTime": "2026-12-15 08:00",
               "arrivalAirportCode": "LAX", "arrivalTime": "2026-12-15 11:56"}]},
    {"price": 212, "currency": "USD", "totalDurationMins": 505, "stopCount": 1, "airlines": ["United"],
     "priceLevel": "typical",
     "legs": [{"departureAirportCode": "JFK", "departureTime": "2026-12-15 06:15",
               "arrivalAirportCode": "ORD", "arrivalTime": "2026-12-15 07:50"},
              {"departureAirportCode": "ORD", "departureTime": "2026-12-15 09:10",
               "arrivalAirportCode": "LAX", "arrivalTime": "2026-12-15 11:40"}]},
]


def _link(dep: str, arr: str, date: str) -> str:
    q = quote(f"Flights from {dep} to {arr} on {date}")
    return f"https://www.google.com/travel/flights?q={q}"


def _trim(f: dict, fallback_date: str) -> dict:
    """Keep only what the LLM and the UI need."""
    legs = f.get("legs") or [{}]
    first, last = legs[0], legs[-1]
    dep, arr = first.get("departureAirportCode", ""), last.get("arrivalAirportCode", "")
    return {
        "price": f.get("price"),
        "currency": f.get("currency"),
        "duration_mins": f.get("totalDurationMins"),
        "stops": f.get("stopCount"),
        "airlines": f.get("airlines", []),
        "from": dep,
        "to": arr,
        "departs": first.get("departureTime"),
        "arrives": last.get("arrivalTime"),
        "price_level": f.get("priceLevel"),
        "best": f.get("isBestFlight", False),
        "link": _link(dep, arr, f.get("outboundDate") or fallback_date),
    }


async def search_flights(
    departure_id: str,
    arrival_id: str,
    outbound_date: str,
    return_date: str | None = None,
    adults: int = 1,
    currency: str = "USD",
    max_items: int = 8,
) -> list[dict]:
    
    if date.fromisoformat(outbound_date) < date.today():
        raise ValueError(f"outbound_date {outbound_date} is in the past")
    key = (departure_id, arrival_id, outbound_date, return_date, adults, currency)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]

    if settings.use_mock:
        raw = MOCK
    else:
        payload = {
            "departureId": departure_id,
            "arrivalId": arrival_id,
            "outboundDate": outbound_date,
            "adults": adults,
            "currency": currency,
            "maxItems": max_items,
        }
        if return_date:
            # tripType 1 = round trip in the sample input. Verify in the actor docs.
            payload.update(returnDate=return_date, tripType="1")
        url = f"https://api.apify.com/v2/acts/{settings.apify_actor_id}/run-sync-get-dataset-items"
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(url, params={"token": settings.apify_token}, json=payload)
            if r.status_code >= 400:
                raise RuntimeError(f"Apify {r.status_code}: {r.text[:300]}")
            raw = r.json()
    results = [_trim(f, outbound_date) for f in raw]
    results = [r for r in results if r["price"] is not None]
    results.sort(key=lambda r: r["price"])
    results = results[:max_items]
    _cache[key] = (time.time(), results)
    return results
