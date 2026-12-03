from __future__ import annotations

import io
from datetime import date

from PIL import Image

from weather_wardrobe.models import (
    DayWeatherSummary,
    OutfitAdvice,
    SlotSummary,
    WeatherAlerts,
)
from weather_wardrobe.services.card_renderer import CARD_WIDTH, render_forecast_card


def _make_summary(
    *,
    weather_code: int = 61,
    condition_text: str = "Небольшой дождь",
    umbrella: bool = True,
    snow: bool = False,
    wind: bool = True,
    swing: bool = True,
    high_uv: bool = False,
) -> DayWeatherSummary:
    slot = SlotSummary(
        label="День",
        hour=14,
        temp=8.0,
        apparent_temp=5.0,
        weather_code=weather_code,
        condition_text=condition_text,
        condition_emoji="🌦",
        wind_speed_ms=9.5 if wind else 3.0,
        precip_prob=80 if umbrella else 10,
    )
    return DayWeatherSummary(
        city_name="Берлин, Германия",
        target_date=date(2026, 12, 3),
        timezone="Europe/Berlin",
        active_start_hour=8,
        active_end_hour=21,
        morning=slot.model_copy(
            update={"label": "Утро", "hour": 8, "temp": 2.0, "precip_prob": 25}
        ),
        day=slot,
        evening=slot.model_copy(
            update={"label": "Вечер", "hour": 21, "temp": 4.0, "precip_prob": 65}
        ),
        temp_min=2.0,
        temp_max=8.0,
        feels_min=0.0,
        feels_max=5.0,
        feels_avg=3.0,
        max_wind_ms=11.0 if wind else 3.0,
        max_gusts_ms=15.0 if wind else 5.0,
        max_precip_prob=80 if umbrella else 10,
        total_precip_mm=3.2 if umbrella else 0.0,
        total_snow_cm=1.5 if snow else 0.0,
        max_uv=6.5 if high_uv else 1.5,
        avg_humidity=78,
        alerts=WeatherAlerts(
            umbrella_required=umbrella,
            rain_window="14:00–17:00" if umbrella else None,
            snow_or_ice_risk=snow,
            strong_wind=wind,
            big_temp_swing=swing,
            temp_swing_delta=8.0 if swing else 3.0,
            high_uv=high_uv,
        ),
    )


def test_render_forecast_card_produces_valid_png_across_regimes() -> None:
    advice = OutfitAdvice(
        headline="Холодно и дождь",
        top="Тёплая кофта",
        outerwear="Зимняя куртка",
        bottom="Обычные штаны (без подштанников)",
        footwear="Зимние ботинки (непромокаемые)",
        accessories=["☂️ Зонт (дождь 14:00–17:00)", "🧣 Шарф"],
        pro_tip="Дождь около 14:00–17:00 — не забудь зонт.",
    )

    for code, cond, umb, snow, wind, swing, uv in (
        (61, "Небольшой дождь", True, False, True, True, False),
        (0, "Ясно", False, False, False, False, True),
        (73, "Снег", False, True, True, False, False),
        (95, "Гроза", True, False, True, False, False),
        (45, "Туман", False, False, False, False, False),
    ):
        png_bytes = render_forecast_card(
            _make_summary(
                weather_code=code,
                condition_text=cond,
                umbrella=umb,
                snow=snow,
                wind=wind,
                swing=swing,
                high_uv=uv,
            ),
            advice,
            is_tomorrow=(code == 0),
        )
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        with Image.open(io.BytesIO(png_bytes)) as im:
            assert im.width == CARD_WIDTH
            assert im.height > 650
            assert im.mode == "RGB"
