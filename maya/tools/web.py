"""Web search, weather and time."""
from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import quote
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from ..registry import I, S, Tool

_WEATHER = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog",
            51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain",
            65: "heavy rain", 71: "light snow", 73: "snow", 75: "heavy snow", 80: "showers",
            81: "showers", 82: "violent showers", 95: "thunderstorm", 96: "thunderstorm with hail",
            99: "thunderstorm with hail"}


def _get_json(url: str) -> dict:
    with urlopen(url, timeout=8) as resp:
        return json.loads(resp.read().decode("utf-8"))


def find_place(location: str, fetch=_get_json) -> dict | None:
    """The geocoder wants a bare city name: 'Ulwe, India' must be split."""
    city, _, hint = location.partition(",")
    data = fetch("https://geocoding-api.open-meteo.com/v1/search"
                 f"?name={quote(city.strip())}&count=5&language=en&format=json")
    results = data.get("results") or []
    hint = hint.strip().lower()
    for r in results:
        if hint and hint in (str(r.get("country", "")).lower(), str(r.get("admin1", "")).lower(),
                             str(r.get("country_code", "")).lower()):
            return r
    return results[0] if results else None


def build(cfg) -> list[Tool]:
    def web_search(query: str, max_results: int = 4):
        if not cfg.tavily_key:
            return {"error": "TAVILY_API_KEY is missing in .env"}
        from tavily import TavilyClient
        res = TavilyClient(api_key=cfg.tavily_key).search(
            query=query, max_results=max(1, min(max_results, 6)), include_answer=True)
        return {"answer": res.get("answer"), "results": [
            {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": (r.get("content") or "")[:400]}
            for r in res.get("results", [])]}

    def get_weather(location: str = ""):
        place = find_place(location or cfg.location)
        if not place:
            return {"error": f"Could not find '{location or cfg.location}'"}
        wx = _get_json("https://api.open-meteo.com/v1/forecast"
                       f"?latitude={place['latitude']}&longitude={place['longitude']}&timezone=auto&forecast_days=2"
                       "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
                       "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max")
        cur, day = wx.get("current", {}), wx.get("daily", {})
        return {"location": f"{place.get('name')}, {place.get('country', '')}",
                "now_c": cur.get("temperature_2m"), "feels_like_c": cur.get("apparent_temperature"),
                "humidity_pct": cur.get("relative_humidity_2m"), "wind_kmh": cur.get("wind_speed_10m"),
                "sky": _WEATHER.get(cur.get("weather_code"), "unknown"),
                "today_and_tomorrow": {"max_c": day.get("temperature_2m_max"), "min_c": day.get("temperature_2m_min"),
                                       "rain_chance_pct": day.get("precipitation_probability_max")}}

    def get_time(timezone: str = ""):
        name = timezone or cfg.timezone
        try:
            now = datetime.now(ZoneInfo(name))
        except Exception:
            return {"error": f"Unknown timezone '{name}'. Use an IANA name like Asia/Kolkata."}
        return {"timezone": name, "date": now.strftime("%Y-%m-%d"), "day": now.strftime("%A"),
                "time": now.strftime("%I:%M %p")}

    return [
        Tool("web_search", "Search the web for current news and facts.", web_search,
             {"query": S(), "max_results": I("1 to 6")}, ("query",), background=True, planner=True, reads_outside=True),
        Tool("get_weather", "Current weather and 2-day outlook for a place.", get_weather,
             {"location": S("City, optionally with country")}, background=True, planner=True),
        Tool("get_time", "Current date and time.", get_time, {"timezone": S("IANA name")}, planner=True),
    ]
