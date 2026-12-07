#!/usr/bin/env python3
"""Clima actual y pronostico de Ibarra (Open-Meteo, sin clave ni dependencias).

Uso:
  weather.py          -> texto
  weather.py --json   -> JSON crudo
"""
import sys
import json
import urllib.request
import urllib.parse

LAT, LON = 0.3517, -78.1223
TZ = "America/Guayaquil"
CODES = {
    0: "despejado", 1: "mayormente despejado", 2: "parcialmente nublado", 3: "nublado",
    45: "niebla", 48: "niebla helada", 51: "llovizna ligera", 53: "llovizna",
    55: "llovizna fuerte", 61: "lluvia ligera", 63: "lluvia", 65: "lluvia fuerte",
    80: "chubascos", 81: "chubascos", 82: "chubascos fuertes", 95: "tormenta",
    96: "tormenta con granizo", 99: "tormenta fuerte",
}


def fetch():
    q = urllib.parse.urlencode({
        "latitude": LAT, "longitude": LON, "timezone": TZ,
        "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": 3,
    })
    with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?" + q, timeout=20) as r:
        return json.load(r)


def main():
    try:
        d = fetch()
    except Exception as e:
        print("ERROR clima:", e, file=sys.stderr)
        sys.exit(1)
    if "--json" in sys.argv:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return
    c = d.get("current", {})
    print(f"Ibarra: {c.get('temperature_2m')}°C, {CODES.get(c.get('weather_code'), '?')}, "
          f"humedad {c.get('relative_humidity_2m')}%, viento {c.get('wind_speed_10m')} km/h, "
          f"lluvia {c.get('precipitation')} mm")
    daily = d.get("daily", {})
    for i, day in enumerate(daily.get("time", [])):
        print(f"  {day}: {daily['temperature_2m_min'][i]}–{daily['temperature_2m_max'][i]}°C, "
              f"prob. lluvia {daily['precipitation_probability_max'][i]}%")


if __name__ == "__main__":
    main()
