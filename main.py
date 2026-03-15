"""
main.py — KokZeka Kök Zeka Uyarı Sistemi MVP
FastAPI uygulaması: tüm modülleri orkestre eder, HTTP endpoint'lerini sunar.

Başlatmak için:
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, field_validator

from config import settings
from weather import get_forecast_for_city, CITY_COORDINATES
from ai_engine import generate_advice
from notifier import send_alert

# ── Loglama ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("kokzeka.main")

# ── FastAPI uygulaması ────────────────────────────────────────────────────────
app = FastAPI(
    title="Kök Zeka Uyarı Sistemi",
    description="Tarım don uyarı sistemi — Türkçe AI destekli",
    version="1.0.0",
)

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

# Replit ve benzeri platformlar için entry point
if __name__ == "__main__":
    import uvicorn, os
    port = int(os.getenv("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)

# ── Ürün bilgi tabanını yükle ─────────────────────────────────────────────────
_CROPS_PATH = settings.crops_json_path
try:
    CROPS: dict = json.loads(_CROPS_PATH.read_text(encoding="utf-8"))
    logger.info("%d ürün bilgi tabanından yüklendi.", len(CROPS))
except FileNotFoundError:
    logger.critical("crops.json bulunamadı: %s", _CROPS_PATH)
    sys.exit(1)


# ── Pydantic Modelleri ────────────────────────────────────────────────────────

class AlertRequest(BaseModel):
    city: str
    crop: str

    @field_validator("city")
    @classmethod
    def normalize_city(cls, v: str) -> str:
        return v.lower().strip()

    @field_validator("crop")
    @classmethod
    def normalize_crop(cls, v: str) -> str:
        return v.lower().strip()


class HourlyWeather(BaseModel):
    time: str
    temp_c: float
    humidity_pct: int
    wind_kmh: float
    description: str


class AlertResponse(BaseModel):
    alert: bool
    city: str
    crop: str
    min_temp_c: float
    threshold_c: float
    message: Optional[str] = None          # LLM önerisi (sadece alert=True'da)
    telegram_sent: bool = False
    hourly_forecast: list[HourlyWeather]   # Arayüzde gösterilecek


# ── Endpoint'ler ──────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    """Demo web arayüzünü serve eder."""
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "cities": list(CITY_COORDINATES.keys()),
            "crops": {k: v["isim"] for k, v in CROPS.items()},
        },
    )


@app.post("/check-alert", response_model=AlertResponse)
async def check_alert(body: AlertRequest) -> AlertResponse:
    """
    Ana analiz endpoint'i.

    1. Hava tahminini çek
    2. Kritik eşikle karşılaştır
    3. Risk varsa → Gemini'den öneri al → Telegram'a gönder
    4. Sonucu döndür
    """
    # ── Ürün kontrolü ────────────────────────────────────────────────────────
    crop_data = CROPS.get(body.crop)
    if crop_data is None:
        raise HTTPException(
            status_code=422,
            detail=f"Bilinmeyen ürün: '{body.crop}'. "
                   f"Geçerli seçenekler: {list(CROPS.keys())}",
        )

    threshold_c: float = crop_data["kritik_esik"]
    crop_name: str = crop_data["isim"]
    evre: str = crop_data["evre"]
    onlem: str = crop_data["onlem"]

    # ── Hava tahmini ─────────────────────────────────────────────────────────
    try:
        forecast = await get_forecast_for_city(body.city)
    except Exception as exc:
        logger.error("Hava tahmini alınamadı: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Hava durumu servisi geçici olarak kullanılamıyor. Lütfen tekrar deneyin.",
        ) from exc

    # ── Saatlik veriyi serileştir (UI için) ──────────────────────────────────
    hourly_weather = [
        HourlyWeather(
            time=p.dt.strftime("%d/%m %H:%M"),
            temp_c=p.temp_c,
            humidity_pct=p.humidity_pct,
            wind_kmh=p.wind_kmh,
            description=p.description,
        )
        for p in forecast.hourly
    ]

    # ── Eşik kontrolü — burada LLM'e gitme kararı verilir ───────────────────
    is_alert = forecast.min_temp_c <= threshold_c

    if not is_alert:
        logger.info(
            "Don riski yok: min_sıcaklık=%.1f°C eşik=%.1f°C ürün=%s",
            forecast.min_temp_c,
            threshold_c,
            crop_name,
        )
        return AlertResponse(
            alert=False,
            city=forecast.city,
            crop=crop_name,
            min_temp_c=forecast.min_temp_c,
            threshold_c=threshold_c,
            hourly_forecast=hourly_weather,
        )

    # ── Don riski var → LLM'den öneri al ─────────────────────────────────────
    logger.warning(
        "⚠️  Don riski tespit edildi: %.1f°C <= %.1f°C (eşik) | %s @ %s",
        forecast.min_temp_c,
        threshold_c,
        crop_name,
        body.city,
    )

    # En soğuk saat noktasındaki nem ve rüzgar bilgisini al
    coldest_point = min(forecast.hourly, key=lambda p: p.temp_c)

    try:
        advice_result = await generate_advice(
            crop_key=body.crop,
            crop_name=crop_name,
            evre=evre,
            onlem=onlem,
            min_temp_c=forecast.min_temp_c,
            humidity_pct=coldest_point.humidity_pct,
            wind_kmh=coldest_point.wind_kmh,
            threshold_c=threshold_c,
            forecast_time=forecast.min_temp_time,
            city=forecast.city,
        )
        advice_text = advice_result.advice_text
    except Exception as exc:
        logger.error("Gemini yanıt hatası: %s", exc)
        # LLM hata verirse sistem çökmez; yedek mesaj kullanılır
        advice_text = (
            f"{crop_name} bahçenizde bu gece don riski var ({forecast.min_temp_c:.1f}°C). "
            f"Lütfen {onlem} önlemini alın."
        )

    # ── Telegram bildirimi (opsiyonel) ───────────────────────────────────────
    notif = await send_alert(
        crop_name=crop_name,
        city=forecast.city,
        min_temp_c=forecast.min_temp_c,
        threshold_c=threshold_c,
        advice=advice_text,
    )

    return AlertResponse(
        alert=True,
        city=forecast.city,
        crop=crop_name,
        min_temp_c=forecast.min_temp_c,
        threshold_c=threshold_c,
        message=advice_text,
        telegram_sent=notif.sent,
        hourly_forecast=hourly_weather,
    )


class FeedbackRequest(BaseModel):
    city: str
    crop: str
    rating: str   # "helpful" | "false_alarm"


@app.post("/feedback")
async def submit_feedback(body: FeedbackRequest) -> JSONResponse:
    """Kullanıcı geri bildirimini loglar."""
    emoji = "✅" if body.rating == "helpful" else "❌"
    logger.info(
        "%s Geri bildirim: şehir=%s ürün=%s değerlendirme=%s",
        emoji, body.city, body.crop, body.rating,
    )
    return JSONResponse({"ok": True})


@app.get("/crops")
async def list_crops() -> JSONResponse:
    """Desteklenen ürün listesini döndürür."""
    return JSONResponse({
        k: {"isim": v["isim"], "evre": v["evre"], "kritik_esik": v["kritik_esik"]}
        for k, v in CROPS.items()
    })


@app.get("/health")
async def health_check() -> JSONResponse:
    """Kubernetes / uptime probe için sağlık noktası."""
    return JSONResponse({"status": "ok", "service": "Kök Zeka Uyarı Sistemi"})
