"""Words drawn on the e-ink screen, in the languages the screen supports."""

from __future__ import annotations

from typing import Any

STRINGS: dict[str, dict[str, Any]] = {
    "en": {
        "weekdays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "weekdays_short": ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"],
        "months": [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ],
        "months_short": [
            "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
        ],
        "date": "{month} {day}",
        "humidity": "Humidity",
        "today": "Today",
        "tomorrow": "Tomorrow",
        "in_days": "in {n} days",
        "updated": "Updated",
        "no_events": "No events in the next 30 days",
        "at_home": "At home",
        "nobody": "Nobody",
        "lights": "Lights",
        "all_off": "All off",
        "n_on": "{n} on",
        "on": "On",
        "off": "Off",
        "home": "Home",
        "away": "Away",
        "open": "Open",
        "closed": "Closed",
        "locked": "Locked",
        "unlocked": "Unlocked",
        "conditions": {
            "clear-night": "Clear",
            "cloudy": "Cloudy",
            "exceptional": "Alert",
            "fog": "Fog",
            "hail": "Hail",
            "lightning": "Thunderstorm",
            "lightning-rainy": "Thunderstorm",
            "partlycloudy": "Partly cloudy",
            "pouring": "Heavy rain",
            "rainy": "Rain",
            "snowy": "Snow",
            "snowy-rainy": "Sleet",
            "sunny": "Sunny",
            "windy": "Windy",
            "windy-variant": "Windy",
        },
        "hvac": {
            "auto": "Auto",
            "cool": "Cool",
            "dry": "Dry",
            "fan_only": "Fan",
            "heat": "Heat",
            "heat_cool": "Auto",
        },
    },
    "pt": {
        "weekdays": [
            "Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira",
            "Sexta-feira", "Sábado", "Domingo",
        ],
        "weekdays_short": ["SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM"],
        "months": [
            "janeiro", "fevereiro", "março", "abril", "maio", "junho",
            "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
        ],
        "months_short": [
            "JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ",
        ],
        "date": "{day} de {month}",
        "humidity": "Umidade",
        "today": "Hoje",
        "tomorrow": "Amanhã",
        "in_days": "em {n} dias",
        "updated": "Atualizado",
        "no_events": "Nenhum evento nos próximos 30 dias",
        "at_home": "Em casa",
        "nobody": "Ninguém",
        "lights": "Luzes",
        "all_off": "Todas apagadas",
        "n_on": "{n} acesa(s)",
        "on": "Ligado",
        "off": "Desligado",
        "home": "Em casa",
        "away": "Fora",
        "open": "Aberto",
        "closed": "Fechado",
        "locked": "Trancado",
        "unlocked": "Destrancado",
        "conditions": {
            "clear-night": "Céu limpo",
            "cloudy": "Nublado",
            "exceptional": "Alerta",
            "fog": "Neblina",
            "hail": "Granizo",
            "lightning": "Trovoadas",
            "lightning-rainy": "Tempestade",
            "partlycloudy": "Parcialmente nublado",
            "pouring": "Chuva forte",
            "rainy": "Chuva",
            "snowy": "Neve",
            "snowy-rainy": "Neve e chuva",
            "sunny": "Ensolarado",
            "windy": "Ventania",
            "windy-variant": "Ventania",
        },
        "hvac": {
            "auto": "Auto",
            "cool": "Resfriar",
            "dry": "Desumidificar",
            "fan_only": "Ventilar",
            "heat": "Aquecer",
            "heat_cool": "Auto",
        },
    },
}

WEATHER_ICONS = {
    "clear-night": "weather-night",
    "cloudy": "weather-cloudy",
    "exceptional": "alert-circle-outline",
    "fog": "weather-fog",
    "hail": "weather-hail",
    "lightning": "weather-lightning",
    "lightning-rainy": "weather-lightning-rainy",
    "partlycloudy": "weather-partly-cloudy",
    "pouring": "weather-pouring",
    "rainy": "weather-rainy",
    "snowy": "weather-snowy",
    "snowy-rainy": "weather-snowy-rainy",
    "sunny": "weather-sunny",
    "windy": "weather-windy",
    "windy-variant": "weather-windy-variant",
}


def screen_language(ha_language: str | None) -> str:
    """Pick the screen language from Home Assistant's."""
    return "pt" if (ha_language or "").lower().startswith("pt") else "en"


def strings(lang: str) -> dict[str, Any]:
    """Return the strings for a screen language."""
    return STRINGS.get(lang, STRINGS["en"])
