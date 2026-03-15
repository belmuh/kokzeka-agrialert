"""
weather.py — KokZeka AgriAlert MVP
OpenWeatherMap /forecast endpoint'inden saatlik tahmin verisi çeker.
Sadece ham veri döndürür — karar vermez, sadece ölçer.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import httpx

from config import settings

logger = logging.getLogger(__name__)

OPENWEATHER_FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"

# Desteklenen şehirler — koordinat eşleme tablosu
CITY_COORDINATES: dict[str, tuple[float, float]] = {
    "malatya":  (38.3552, 38.3095),
    "ordu":     (40.9839, 37.8764),
    "antalya":  (36.8969, 30.7133),
    "mersin":   (36.8000, 34.6333),
}


@dataclass(frozen=True)
class HourlyPoint:
    """Tek bir tahmin noktasının saf değer nesnesi."""
    dt: datetime          # UTC zaman damgası
    temp_c: float         # Sıcaklık (°C)
    humidity_pct: int     # Nem (%)
    wind_kmh: float       # Rüzgar hızı (km/s)
    description: str      # "clear sky", "light rain" vb.


@dataclass(frozen=True)
class ForecastResult:
    """Tek bir analiz isteğinin döndürdüğü tahmin özeti."""
    city: str
    lat: float
    lon: float
    hourly: list[HourlyPoint]   # Önümüzdeki N saat
    min_temp_c: float           # Tahmin penceresinin minimum sıcaklığı
    min_temp_time: datetime     # Minimum sıcaklığın gerçekleşeceği saat


def get_coordinates(city: str) -> tuple[float, float]:
    """
    Şehir adından koordinat döndürür.
    Bilinmeyen şehirler için varsayılan konumu (Malatya) kullanır.
    """
    key = city.lower().strip()
    coords = CITY_COORDINATES.get(key)
    if coords is None:
        logger.warning(
            "Bilinmeyen şehir '%s', varsayılan konum kullanılıyor: Malatya", city
        )
        return settings.default_lat, settings.default_lon
    return coords


async def get_hourly_forecast(lat: float, lon: float) -> ForecastResult:
    """
    Verilen koordinat için OpenWeatherMap'ten saatlik tahmin çeker.

    Args:
        lat: Enlem
        lon: Boylam

    Returns:
        ForecastResult: Saatlik tahmin listesi ve minimum sıcaklık özeti

    Raises:
        httpx.HTTPStatusError: API yanıt hata kodu döndürürse
        httpx.RequestError: Ağ bağlantısı kurulamazsa
    """
    params = {
        "lat": lat,
        "lon": lon,
        "appid": settings.openweather_api_key,
        "units": "metric",   # Celsius
        "lang": "tr",
        "cnt": settings.forecast_hours // 3,  # OWM 3 saatlik adımlarla verir
    }

    logger.info("Hava tahmini alınıyor: lat=%.4f lon=%.4f", lat, lon)

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(OPENWEATHER_FORECAST_URL, params=params)
        response.raise_for_status()

    data = response.json()
    city_name: str = data.get("city", {}).get("name", "Bilinmeyen")

    hourly: list[HourlyPoint] = []
    for item in data.get("list", []):
        point = HourlyPoint(
            dt=datetime.fromtimestamp(item["dt"], tz=timezone.utc),
            temp_c=round(item["main"]["temp"], 1),
            humidity_pct=item["main"]["humidity"],
            wind_kmh=round(item["wind"]["speed"] * 3.6, 1),  # m/s → km/h
            description=item["weather"][0].get("description", ""),
        )
        hourly.append(point)

    if not hourly:
        raise ValueError("OpenWeatherMap boş tahmin listesi döndürdü.")

    # En düşük sıcaklık noktasını bul
    coldest = min(hourly, key=lambda p: p.temp_c)

    logger.info(
        "Tahmin alındı: %s, %d nokta, min_sıcaklık=%.1f°C @ %s",
        city_name,
        len(hourly),
        coldest.temp_c,
        coldest.dt.strftime("%H:%M UTC"),
    )

    return ForecastResult(
        city=city_name,
        lat=lat,
        lon=lon,
        hourly=hourly,
        min_temp_c=coldest.temp_c,
        min_temp_time=coldest.dt,
    )


async def get_forecast_for_city(city: str) -> ForecastResult:
    """Şehir adıyla kolayca çağrılabilen yardımcı fonksiyon."""
    lat, lon = get_coordinates(city)
    return await get_hourly_forecast(lat, lon)
