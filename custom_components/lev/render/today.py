"""The "today" screen: date, weather, forecast, home and agenda.

Laid out for the Lev's 758 x 1024 portrait panel and scaled for other sizes.
Blocks whose data is missing (no weather, no calendars...) are left out and the
rest moves up.
"""

from __future__ import annotations

from datetime import date, datetime
import math

from PIL import Image, ImageDraw

from .common import BLACK, DARK, WHITE, draw_icon, draw_text, fit_font, font, text_width, to_levels
from .i18n import WEATHER_ICONS, strings
from .model import Event, Tile, TodayData

BASE_WIDTH = 758


def _deg(value: float | None) -> str:
    return "–" if value is None else f"{round(value)}°"


def _event_day(start: datetime | date) -> date:
    return start.date() if isinstance(start, datetime) else start


def _relative(day: date, today: date, t: dict) -> str:
    n = (day - today).days
    if n <= 0:
        return t["today"]
    if n == 1:
        return t["tomorrow"]
    if n < 7:
        return t["weekdays"][day.weekday()]
    return t["in_days"].format(n=n)


def render_today(data: TodayData, width: int, height: int) -> Image.Image:
    """Draw the screen and return it as a 16-level image."""
    t = strings(data.lang)
    s = width / BASE_WIDTH

    def px(v: float) -> int:
        return max(round(v * s), 1)

    img = Image.new("L", (width, height), WHITE)
    d = ImageDraw.Draw(img)
    margin = px(34)
    inner = width - 2 * margin
    now = data.now
    today = now.date()

    def rule(y: int, thickness: int) -> None:
        d.rectangle((margin, y, width - margin - 1, y + thickness - 1), fill=BLACK)

    # Header: weekday and date on the left, current weather on the right.
    y = px(24)
    draw_text(d, margin, y + px(30), t["weekdays"][now.weekday()].upper(), font("bold", px(28)), spacing=px(4))
    date_str = t["date"].format(month=t["months"][now.month - 1], day=now.day)
    if data.weather is not None:
        w = data.weather
        temp = _deg(w.temperature)
        temp_font = font("regular", px(92))
        temp_w = draw_text(d, width - margin, y + px(112), temp, temp_font, align="r")
        icon_size = px(96)
        draw_icon(d, width - margin - temp_w - px(14) - icon_size / 2, y + px(78), WEATHER_ICONS.get(w.condition), icon_size)
        date_max = inner - temp_w - icon_size - px(40)
    else:
        date_max = inner
    date_font = fit_font("black", px(70), px(44), date_str, date_max)
    draw_text(d, margin, y + px(106), date_str, date_font, max_width=date_max)
    y += px(128)

    if data.weather is not None:
        w = data.weather
        parts = [t["conditions"].get(w.condition, w.condition.replace("-", " ").capitalize())]
        today_fc = next((f for f in data.forecast if f.day == today), None)
        if today_fc is not None and today_fc.high is not None:
            parts.append(f"{_deg(today_fc.high)} / {_deg(today_fc.low)}")
        if w.humidity is not None:
            parts.append(f"{t['humidity']} {round(w.humidity)}%")
        draw_text(d, margin, y + px(26), " · ".join(parts), font("regular", px(26)), fill=DARK, max_width=inner)
        y += px(46)

    rule(y, px(3))
    y += px(3)

    # Five-day forecast.
    days = [f for f in data.forecast if f.day > today][:5]
    if days:
        col = inner / len(days) if len(days) > 4 else inner / 5
        for i, f in enumerate(days):
            cx = margin + col * (i + 0.5)
            draw_text(d, cx, y + px(44), t["weekdays_short"][f.day.weekday()], font("bold", px(25)), align="m", spacing=px(2))
            draw_icon(d, cx, y + px(96), WEATHER_ICONS.get(f.condition), px(72))
            hi, lo = _deg(f.high), _deg(f.low)
            hi_font, lo_font = font("bold", px(31)), font("regular", px(31))
            gap = px(8)
            total = hi_font.getlength(hi) + gap + lo_font.getlength(lo)
            x0 = cx - total / 2
            draw_text(d, x0, y + px(164), hi, hi_font)
            draw_text(d, x0 + hi_font.getlength(hi) + gap, y + px(164), lo, lo_font, fill=DARK)
            if f.precipitation:
                p = f.precipitation
                amount = f"{p:.1f}" if p < 10 else f"{round(p)}"
                draw_text(d, cx, y + px(194), f"{amount} {data.precipitation_unit}", font("regular", px(20)), fill=DARK, align="m")
        y += px(212)
        rule(y, px(2))
        y += px(2)

    # Home: two columns of tiles. Wide tiles, and an odd last one, take a whole row.
    if data.tiles:
        y += px(14)
        row_h = px(84)
        col_w = (inner - px(20)) / 2
        for tile, row, column, full in _grid(data.tiles):
            x = margin + column * (col_w + px(20))
            top = y + row * row_h
            w_avail = (inner if full else col_w) - px(70)
            draw_icon(d, x + px(26), top + px(40), tile.icon, px(50))
            label, label_font = tile.label.upper(), font("medium", px(19))
            if text_width(label, label_font, px(1)) <= w_avail:
                draw_text(d, x + px(66), top + px(28), label, label_font, fill=DARK, spacing=px(1))
            else:
                draw_text(d, x + px(66), top + px(28), label, label_font, fill=DARK, max_width=w_avail)
            value_font = font("bold", px(38))
            vw = draw_text(d, x + px(66), top + px(72), tile.value, value_font, max_width=w_avail - (px(60) if tile.unit else 0))
            if tile.unit:
                draw_text(d, x + px(66) + vw + px(4), top + px(72), tile.unit, font("regular", px(25)), fill=DARK)
        y += (max(r for _, r, _, _ in _grid(data.tiles)) + 1) * row_h + px(6)
        rule(y, px(2))
        y += px(2)

    footer_top = height - px(52)

    # Agenda: as many upcoming events as fit above the footer.
    if data.events is not None:
        y += px(18)
        row_h = px(92)
        if not data.events:
            draw_text(d, margin, y + px(30), t["no_events"], font("regular", px(26)), fill=DARK, max_width=inner)
        for ev in data.events:
            if y + px(74) > footer_top - px(10):
                break
            _draw_event(d, ev, margin, y, inner, today, t, px)
            y += row_h

    # Footer: when this was drawn, and the Lev's battery.
    rule(footer_top, px(2))
    base = height - px(16)
    small = font("regular", px(20))
    draw_text(d, margin, base, f"{t['updated']} {now:%H:%M}", small, fill=DARK)
    battery = "–" if data.battery is None else f"{data.battery}%"
    bw = draw_text(d, width - margin, base, f"Lev {battery}", small, fill=DARK, align="r")
    level = data.battery if data.battery is not None else -1
    battery_icon = (
        "battery-unknown" if level < 0
        else "battery" if level >= 95
        else f"battery-{max(10, round(level / 10) * 10)}"
    )
    draw_icon(d, width - margin - bw - px(16), base - px(8), battery_icon, px(24), fill=DARK)

    return to_levels(img)


def _grid(tiles: list[Tile]) -> list[tuple[Tile, int, int, bool]]:
    """Place tiles on a two-column grid: (tile, row, column, spans both columns)."""
    placed: list[tuple[Tile, int, int, bool]] = []
    row = column = 0

    def widen_last() -> None:  # a tile left alone on its row gets the whole row
        tile, r, _, _ = placed[-1]
        placed[-1] = (tile, r, 0, True)

    for tile in tiles:
        if tile.wide:
            if column:
                widen_last()
                row, column = row + 1, 0
            placed.append((tile, row, 0, True))
            row += 1
            continue
        placed.append((tile, row, column, False))
        row, column = (row + 1, 0) if column else (row, 1)
    if column:
        widen_last()
    return placed


def _draw_event(d: ImageDraw.ImageDraw, ev: Event, margin: int, y: int, inner: int, today: date, t: dict, px) -> None:
    day = _event_day(ev.start)
    box_w, box_h = px(76), px(74)
    d.rounded_rectangle((margin, y, margin + box_w, y + box_h), radius=px(10), outline=BLACK, width=px(3))
    cx = margin + box_w / 2
    draw_text(d, cx, y + px(25), t["months_short"][day.month - 1], font("black", px(15)), align="m", spacing=px(2))
    draw_text(d, cx, y + px(62), str(day.day), font("black", px(34)), align="m")
    x = margin + box_w + px(18)
    w_avail = inner - box_w - px(18)
    draw_text(d, x, y + px(34), ev.summary, font("bold", px(29)), max_width=w_avail)
    parts = [_relative(day, today, t)]
    if not ev.all_day and isinstance(ev.start, datetime):
        parts.append(f"{ev.start:%H:%M}")
    if ev.calendar:
        parts.append(ev.calendar)
    draw_text(d, x, y + px(66), " · ".join(parts), font("regular", px(21)), fill=DARK, max_width=w_avail)
