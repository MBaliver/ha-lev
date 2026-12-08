# Lev e-ink frame

A Home Assistant integration that turns a Saraiva Lev (Bookeen Cybook, 6" e-ink)
into a wall frame. During work hours it shows a dashboard with the date, the
weather, your home and your agenda. The rest of the time it shows art from your
media folder.

The Lev sleeps between updates and wakes on its own clock, so a charge lasts for
weeks. Home Assistant decides what it shows and draws every screen itself, so the
Lev only copies pixels to its panel.

## What you get

One device, **Lev**, with:

| Entity | What it does |
|---|---|
| Show | Automatic (dashboard during work hours, art otherwise), Dashboard, or Art |
| Picture, Picture rotation, Next picture | Which picture art mode shows, shuffled or fixed |
| Check-in interval, Picture interval | How often the Lev wakes, and how long a picture stays |
| On next check-in | One-off requests: USB drive mode, ADB, open the original reader, restart |
| Battery, Charging, Wi-Fi signal | As reported on each check-in |
| Last check-in, Next check-in, Connection | Whether the Lev is keeping to its schedule |
| Showing, Screen, Preview | What is on the Lev now, and what it would show if it woke now |

Changes apply on the Lev's next check-in. **Preview** shows the result right away.

## Install

1. In HACS, open the menu › **Custom repositories**, add this repository as an
   **Integration**, then download **Lev e-ink frame**.
2. Restart Home Assistant.
3. Prepare the Lev (see below). When it shows a pairing code, Home Assistant shows
   **Discovered: Lev** under Settings › Devices & services. Open it and type the
   code. You can also go to **Add integration › Lev e-ink frame** and type the code
   there.

## Set up the dashboard

Settings › Devices & services › Lev e-ink frame › **Configure**:

- **Work hours**: a Schedule helper. In Automatic mode it switches the Lev between
  the dashboard and art.
- **Weather**: a weather entity, for the current conditions and the five-day
  forecast.
- **Calendars**: events in the next 30 days.
- **Home**: any entities, one tile each. **Lights** adds a tile that counts lights
  that are on. **People** adds a tile with who is at home.
- **Art folder**: a folder inside Media › My media (default `lev`). Upload
  pictures there. Portrait pictures look best. They are cropped to fill the screen
  and dithered to the panel's 16 greys.

The screen follows Home Assistant's language (English or Portuguese).

## The Lev side

The firmware for the Lev lives in [`device/`](device/): build it with `device/build.sh`, copy `lev-painel` and `wifi.sh` to `/mnt/fat/lev/`, write `/mnt/fat/lev.txt` (`ssid=`, `psk=`, `ha=http://<ip>:8123`) and install `device/boordr` as `/mnt/app/boordr` (keep the original). It
replaces the Lev's reader app with a small program that wakes, talks to Home
Assistant, updates the panel and goes back to sleep. The conversation is
documented in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Development

```sh
python -m venv .venv && .venv/bin/pip install pytest-homeassistant-custom-component
.venv/bin/pytest
```

## Licenses

Code: MIT. Bundled fonts: [Noto Sans](custom_components/lev/fonts/OFL.txt) (SIL
Open Font License 1.1) and [Material Design Icons](custom_components/lev/fonts/MDI-LICENSE.txt)
(Pictogrammers Free License).
