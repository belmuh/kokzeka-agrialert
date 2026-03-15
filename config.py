"""
config.py — KokZeka AgriAlert MVP
Tüm ayarlar ve API key'ler burada, sadece env var üzerinden okunur.
Asla bu dosyaya gerçek key yazmayın — .env.example'a bakın.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# .env dosyası varsa yükle (production'da gerçek env var'lar kullanılır)
load_dotenv()

BASE_DIR = Path(__file__).parent


def _require(key: str) -> str:
    """Zorunlu env var'ı oku; yoksa erken ve net hata ver."""
    value = os.getenv(key)
    if not value:
        raise EnvironmentError(
            f"Zorunlu ortam değişkeni eksik: '{key}'\n"
            f".env.example dosyasını kopyalayın: cp .env.example .env"
        )
    return value


def _optional(key: str, default: str = "") -> str:
    return os.getenv(key, default)


@dataclass(frozen=True)
class AppConfig:
    # ── API Keys ──────────────────────────────────────────────────────────────
    openweather_api_key: str
    anthropic_api_key: str

    # Telegram — opsiyonel; ayarlanmamışsa bildirim sessizce atlanır
    telegram_bot_token: str
    telegram_chat_id: str

    # ── Varsayılan Konum (demo: Malatya) ─────────────────────────────────────
    default_lat: float
    default_lon: float

    # ── Tahmin Penceresi ─────────────────────────────────────────────────────
    # Kaç saatlik tahmin verisi çekilsin (OpenWeatherMap 3h adımlarla verir)
    forecast_hours: int

    # ── Veri Yolları ─────────────────────────────────────────────────────────
    crops_json_path: Path

    # ── LLM Ayarları ─────────────────────────────────────────────────────────
    anthropic_model: str
    llm_max_tokens: int

    @classmethod
    def from_env(cls) -> "AppConfig":
        return cls(
            openweather_api_key=_require("OPENWEATHERMAP_API_KEY"),
            anthropic_api_key=_require("ANTHROPIC_API_KEY"),
            telegram_bot_token=_optional("TELEGRAM_BOT_TOKEN"),
            telegram_chat_id=_optional("TELEGRAM_CHAT_ID"),
            default_lat=float(_optional("DEFAULT_LAT", "38.3552")),   # Malatya
            default_lon=float(_optional("DEFAULT_LON", "38.3095")),
            forecast_hours=int(_optional("FORECAST_HOURS", "12")),
            crops_json_path=BASE_DIR / "data" / "crops.json",
            anthropic_model=_optional("ANTHROPIC_MODEL", "claude-haiku-4-5-20251001"),
            llm_max_tokens=int(_optional("LLM_MAX_TOKENS", "256")),
        )


# Uygulama genelinde tek örnek — modüller bunu import eder
settings = AppConfig.from_env()
