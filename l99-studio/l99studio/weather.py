"""Weather from Open-Meteo (free, no API key)."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Optional

UA = {"User-Agent": "L99Studio/0.1"}

# WMO weather code -> the keyboard's own condition codes (protocol.WEATHER_CONDITIONS):
# 0 cloudy, 1 clear, 2 light snow, 3 thunder, 4 rain, 5 heavy snow.
def wmo_to_condition(code: int) -> int:
    if code in (0, 1):
        return 1
    if code in (71, 77, 85):
        return 2
    if code in (73, 75, 86):
        return 5
    if code >= 95:
        return 3
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return 4
    return 0


WMO_TEXT = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog",
            51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
            71: "Light snow", 73: "Snow", 75: "Heavy snow", 80: "Showers", 81: "Showers",
            82: "Heavy showers", 95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}


def _get(url: str, timeout: float = 10) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def geocode(city: str) -> Optional[tuple[str, float, float]]:
    q = urllib.parse.urlencode({"name": city, "count": 1, "format": "json"})
    data = _get(f"https://geocoding-api.open-meteo.com/v1/search?{q}")
    res = (data.get("results") or [None])[0]
    if not res:
        return None
    label = ", ".join(x for x in (res.get("name"), res.get("country")) if x)
    return label, float(res["latitude"]), float(res["longitude"])


def fetch(lat: float, lon: float) -> dict:
    q = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min",
        "timezone": "auto", "forecast_days": 1,
    })
    data = _get(f"https://api.open-meteo.com/v1/forecast?{q}")
    cur, daily = data["current"], data["daily"]
    code = int(cur["weather_code"])
    return {
        "air_temp": cur["temperature_2m"],
        "humidity": cur["relative_humidity_2m"],
        "day_high": daily["temperature_2m_max"][0],
        "night_low": daily["temperature_2m_min"][0],
        "wmo": code,
        "text": WMO_TEXT.get(code, f"Code {code}"),
    }
