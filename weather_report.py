"""Weather via Open-Meteo (free, no API key)."""
from __future__ import annotations

import requests

from ._util import log

_CODES = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
    82: "violent showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm",
    96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
}


def _locate_by_ip():
    r = requests.get("http://ip-api.com/json/?fields=status,city,country,countryCode,lat,lon", timeout=6).json()
    if r.get("status") != "success":
        raise RuntimeError("could not detect your location")
    return r["lat"], r["lon"], f"{r['city']}, {r['country']}", r["countryCode"]


def _geocode(city: str):
    parts = [p.strip() for p in city.split(",") if p.strip()]
    r = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                     params={"name": parts[0], "count": 5, "language": "en"}, timeout=8).json()
    results = r.get("results") or []
    if not results:
        raise RuntimeError(f"I couldn't find a place called {city}")
    best = results[0]
    for hit in results:
        hay = f"{hit.get('admin1', '')} {hit.get('country', '')} {hit.get('country_code', '')}".lower()
        if len(parts) > 1 and any(p.lower() in hay for p in parts[1:]):
            best = hit
            break
    label = ", ".join(x for x in (best["name"], best.get("admin1"), best.get("country")) if x)
    return best["latitude"], best["longitude"], label, best.get("country_code", "")


def weather_action(parameters=None, player=None, **_) -> str:
    city = ((parameters or {}).get("city") or "").strip()
    try:
        lat, lon, label, cc = _geocode(city) if city else _locate_by_ip()
        imperial = cc == "US"
        r = requests.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 3,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "temperature_unit": "fahrenheit" if imperial else "celsius",
            "wind_speed_unit": "mph" if imperial else "kmh",
        }, timeout=8).json()
    except Exception as e:
        return f"Weather lookup failed: {e}"

    t_unit, w_unit = ("°F", "mph") if imperial else ("°C", "km/h")
    c, d = r["current"], r["daily"]
    now = (f"{label}: {c['temperature_2m']:.0f}{t_unit}, feels like {c['apparent_temperature']:.0f}, "
           f"{_CODES.get(c['weather_code'], 'unknown conditions')}, humidity {c['relative_humidity_2m']}%, "
           f"wind {c['wind_speed_10m']:.0f} {w_unit}.")
    today = (f" Today: high {d['temperature_2m_max'][0]:.0f}, low {d['temperature_2m_min'][0]:.0f}, "
             f"{d['precipitation_probability_max'][0]}% chance of rain.")
    tmr = (f" Tomorrow: {_CODES.get(d['weather_code'][1], '')}, high {d['temperature_2m_max'][1]:.0f}, "
           f"low {d['temperature_2m_min'][1]:.0f}.")
    log(player, f"SYS: weather for {label}")
    return now + today + tmr
