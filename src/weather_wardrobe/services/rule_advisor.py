from __future__ import annotations

from weather_wardrobe.models import DayWeatherSummary, OutfitAdvice, UserProfile


def _fmt_temp(value: float) -> str:
    rounded = int(round(value))
    if rounded > 0:
        return f"+{rounded}°"
    return f"{rounded}°"


class RuleBasedAdvisor:
    """Zero-dependency deterministic outfit advisor using simple warmth categories."""

    def advise(
        self,
        summary: DayWeatherSummary,
        user: UserProfile,
    ) -> OutfitAdvice:
        eff_avg = summary.feels_avg + user.comfort_offset
        eff_min = summary.feels_min + user.comfort_offset
        alerts = summary.alerts

        if eff_avg <= -10:
            headline = "Сильный мороз"
            outerwear = "Самая тёплая зимняя куртка"
            top = "Тёплая кофта + термобельё"
            bottom = "Тёплые штаны + подштанники"
            footwear = "Зимние тёплые ботинки"
        elif eff_avg <= -3:
            headline = "Морозно"
            outerwear = "Зимняя куртка"
            top = "Тёплая кофта"
            bottom = "Штаны + подштанники"
            footwear = "Зимние ботинки"
        elif eff_avg <= 3:
            headline = "Холодно"
            outerwear = "Зимняя куртка"
            top = "Тёплая кофта" if eff_avg <= 0 else "Лёгкая кофта"
            bottom = (
                "Штаны (подштанники по желанию)"
                if eff_min <= -2
                else "Обычные штаны (без подштанников)"
            )
            footwear = "Зимние ботинки"
        elif eff_avg <= 8:
            headline = "Прохладно"
            outerwear = "Осенняя куртка"
            top = "Тёплая кофта" if eff_avg <= 5 else "Лёгкая кофта"
            bottom = "Обычные штаны (без подштанников)"
            footwear = "Осенние ботинки или тёплые кроссовки"
        elif eff_avg <= 14:
            headline = "Свежо"
            outerwear = "Лёгкая куртка"
            top = "Лёгкая кофта"
            bottom = "Обычные штаны"
            footwear = "Кроссовки"
        elif eff_avg <= 19:
            headline = "Умеренно тепло"
            outerwear = "Лёгкая куртка на утро/вечер" if eff_min < 12 else "Не нужна"
            top = "Футболка + лёгкая кофта"
            bottom = "Обычные штаны"
            footwear = "Кроссовки"
        elif eff_avg <= 24:
            headline = "Тепло"
            outerwear = "Лёгкая кофта на вечер" if eff_min < 15 else "Не нужна"
            top = "Футболка"
            bottom = "Лёгкие штаны"
            footwear = "Лёгкие кроссовки"
        else:
            headline = "Жарко"
            outerwear = "Не нужна"
            top = "Лёгкая футболка"
            bottom = "Шорты или лёгкие штаны"
            footwear = "Лёгкие кроссовки или сандалии"

        accessories: list[str] = []

        if alerts.umbrella_required:
            rain_label = f" (дождь {alerts.rain_window})" if alerts.rain_window else ""
            accessories.append(f"☂️ Зонт{rain_label}")

            if eff_avg > 23:
                footwear = "Непромокаемая обувь"
            else:
                footwear = f"{footwear} (непромокаемые)"
            if outerwear == "Не нужна":
                outerwear = "Лёгкий дождевик"

        if alerts.snow_or_ice_risk and "нескользящ" not in footwear.lower():
            footwear = f"{footwear} (нескользящие)"

        if alerts.strong_wind:
            if outerwear == "Не нужна":
                outerwear = "Ветровка от ветра"
            elif "ветр" not in outerwear.lower():
                outerwear = f"{outerwear} (от ветра)"
            if eff_avg <= 13:
                accessories.append("🧣 Шарф")

        if eff_avg <= 0:
            accessories.extend(["🧶 Шапка", "🧤 Перчатки"])
            if not any("шарф" in item.lower() for item in accessories):
                accessories.append("🧣 Шарф")
        elif eff_avg <= 5:
            accessories.append("🧶 Лёгкая шапка")

        if alerts.high_uv:
            accessories.append("🕶 Очки и SPF")

        if alerts.big_temp_swing:
            m_feels = _fmt_temp(summary.morning.apparent_temp)
            d_feels = _fmt_temp(summary.day.apparent_temp)
            e_feels = _fmt_temp(summary.evening.apparent_temp)
            pro_tip = (
                f"Перепад {alerts.temp_swing_delta:g}°C "
                f"(утро {m_feels}, день {d_feels}, вечер {e_feels}) — одевайся слоями."
            )
        elif alerts.umbrella_required and alerts.rain_window:
            pro_tip = f"Дождь около {alerts.rain_window} — не забудь зонт."
        elif alerts.strong_wind:
            pro_tip = f"Ветер до {summary.max_wind_ms:.0f} м/с — лучше закрытый ворот."
        elif alerts.heat_risk:
            pro_tip = "Жарко: выбирай лёгкие ткани и бери воду."
        else:
            pro_tip = "Спокойная погода — одевайся по ощущениям."

        return OutfitAdvice(
            headline=headline,
            top=top,
            outerwear=outerwear,
            bottom=bottom,
            footwear=footwear,
            accessories=accessories,
            pro_tip=pro_tip,
            source="rules",
            model_name=None,
        )
