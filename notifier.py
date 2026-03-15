"""
notifier.py — KokZeka AgriAlert MVP
Telegram Bot API aracılığıyla don uyarısı bildirimlerini iletir.
TELEGRAM_BOT_TOKEN veya TELEGRAM_CHAT_ID ayarlanmamışsa sessizce atlanır.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import httpx

from config import settings

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}"


def _is_configured() -> bool:
    """Telegram ayarları tamamlanmış mı kontrol eder."""
    return bool(settings.telegram_bot_token and settings.telegram_chat_id)


def _build_url(endpoint: str) -> str:
    base = TELEGRAM_API_BASE.format(token=settings.telegram_bot_token)
    return f"{base}/{endpoint}"


@dataclass
class NotificationResult:
    sent: bool
    message_id: Optional[int] = None
    reason: str = ""          # Gönderilmediyse neden


async def send_alert(
    crop_name: str,
    city: str,
    min_temp_c: float,
    threshold_c: float,
    advice: str,
) -> NotificationResult:
    """
    Telegram'a don uyarısı mesajı gönderir.
    [✅ Önlem Aldım] / [❌ Alamıyorum] butonları eklenir.

    Telegram ayarları eksikse loglama yapıp sessizce döner.
    """
    if not _is_configured():
        logger.info("Telegram ayarlanmamış — bildirim atlandı.")
        return NotificationResult(sent=False, reason="Telegram ayarlanmamış")

    risk_delta = round(min_temp_c - threshold_c, 1)
    emoji = "🔴" if risk_delta < -2 else "🟠"

    text = (
        f"{emoji} *DON UYARISI — {city.upper()}*\n\n"
        f"🌡️ Beklenen min. sıcaklık: *{min_temp_c:.1f}°C*\n"
        f"⚠️ Kritik eşik ({crop_name}): *{threshold_c:.1f}°C*\n"
        f"📉 Sapma: *{risk_delta:+.1f}°C*\n\n"
        f"💬 *Öneri:*\n{advice}\n\n"
        f"_KokZeka AgriAlert_"
    )

    # Inline klavye butonları — çiftçi geri bildirimi
    reply_markup = {
        "inline_keyboard": [[
            {"text": "✅ Önlem Aldım",  "callback_data": f"action_taken:{crop_name}"},
            {"text": "❌ Alamıyorum",   "callback_data": f"cannot_act:{crop_name}"},
        ]]
    }

    payload = {
        "chat_id": settings.telegram_chat_id,
        "text": text,
        "parse_mode": "Markdown",
        "reply_markup": reply_markup,
    }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.post(_build_url("sendMessage"), json=payload)
            response.raise_for_status()

        data = response.json()
        message_id: int = data["result"]["message_id"]
        logger.info("Telegram bildirimi gönderildi: message_id=%d", message_id)
        return NotificationResult(sent=True, message_id=message_id)

    except httpx.HTTPStatusError as exc:
        logger.error("Telegram HTTP hatası: %s", exc.response.text)
        return NotificationResult(sent=False, reason=str(exc))
    except httpx.RequestError as exc:
        logger.error("Telegram bağlantı hatası: %s", exc)
        return NotificationResult(sent=False, reason=str(exc))
