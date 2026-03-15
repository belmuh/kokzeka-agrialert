"""
ai_engine.py — KokZeka AgriAlert MVP
Anthropic Claude ile don uyarısı danışmanlık metni üretir.
Ham meteo veriyi çiftçinin anlayacağı Türkçe eyleme çevirir.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

import anthropic

from config import settings

logger = logging.getLogger(__name__)

_client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)

SYSTEM_PROMPT = (
    "Sen deneyimli bir Türk tarım danışmanısın. "
    "Cevaplarını her zaman Türkçe ver. "
    "Teknik jargon kullanma, basit ve doğrudan konuş. "
    "Çiftçiye ne yapması gerektiğini net söyle."
)


@dataclass(frozen=True)
class AdviceResult:
    advice_text: str
    crop: str
    min_temp_c: float
    threshold_c: float
    risk_delta: float


async def generate_advice(
    crop_key: str,
    crop_name: str,
    evre: str,
    onlem: str,
    min_temp_c: float,
    humidity_pct: int,
    wind_kmh: float,
    threshold_c: float,
    forecast_time: datetime,
    city: str,
) -> AdviceResult:
    risk_delta = round(min_temp_c - threshold_c, 1)
    local_hour = forecast_time.strftime("%H:%M")

    user_message = (
        f"{city}'da {evre.lower()} evresindeki {crop_name} bahçesinde "
        f"gece saat {local_hour} civarında sıcaklık {min_temp_c:.1f}°C'ye düşecek "
        f"(kritik eşik: {threshold_c:.1f}°C). "
        f"Nem %{humidity_pct}, rüzgar {wind_kmh:.1f} km/s. "
        f"Önerilen temel önlem türü: {onlem}.\n\n"
        f"Çiftçiye şu an yapması gerekenleri, teknik terim kullanmadan, "
        f"tam olarak 2 cümleyle anlat. "
        f"İlk cümle riski açıklasın, ikinci cümle somut eylemi söylesin."
    )

    logger.info(
        "Claude'a istek gönderiliyor: ürün=%s sıcaklık=%.1f°C eşik=%.1f°C",
        crop_name, min_temp_c, threshold_c,
    )

    response = await _client.messages.create(
        model=settings.anthropic_model,
        max_tokens=settings.llm_max_tokens,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )

    advice_text = response.content[0].text.strip()
    logger.info("Claude yanıtı alındı: %d karakter", len(advice_text))

    return AdviceResult(
        advice_text=advice_text,
        crop=crop_name,
        min_temp_c=min_temp_c,
        threshold_c=threshold_c,
        risk_delta=risk_delta,
    )
