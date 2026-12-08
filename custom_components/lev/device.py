"""One Lev: what it reported, its settings, and what it shows next."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import logging
import os
from pathlib import Path
import random
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from PIL import Image
from homeassistant.const import STATE_ON
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.event import async_track_point_in_utc_time, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACTION_NONE,
    ACTIONS,
    API_PREFIX,
    ART_EARLY,
    CONF_ART_FOLDER,
    CONF_MODEL,
    CONF_SCHEDULE,
    CONF_SERIAL,
    DEFAULT_ART_FOLDER,
    DEFAULT_ART_MINUTES,
    DEFAULT_REFRESH_MINUTES,
    DOMAIN,
    FORMAT_GRAY4,
    FORMATS,
    IMAGE_EXTENSIONS,
    IMAGE_SCAN_INTERVAL,
    KIND_ART,
    KIND_DASHBOARD,
    MANUFACTURER,
    MIN_SLEEP,
    MODE_ART,
    MODE_AUTOMATIC,
    MODE_DASHBOARD,
    MODEL,
    MODES,
    ONLINE_GRACE,
    ROTATION_SHUFFLE,
    ROTATIONS,
    ROTATIONS_DEG,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    STORAGE_VERSION,
)
from .render import encode, render_art, render_today, to_png
from .screen_data import async_today_data

_LOGGER = logging.getLogger(__name__)

PREVIEW_TTL = 60  # seconds a rendered preview is reused
FRAMES_KEPT = 3

DEFAULTS: dict[str, Any] = {
    # Reported by the Lev.
    "battery": None,
    "charging": None,
    "rssi": None,
    "version": None,
    "last_seen": None,
    "next_wake": None,
    "showing": None,
    "width": SCREEN_WIDTH,
    "height": SCREEN_HEIGHT,
    "format": FORMAT_GRAY4,
    "rotate": 0,
    # Settings.
    "mode": MODE_AUTOMATIC,
    "rotation": ROTATION_SHUFFLE,
    "art_image": None,
    "art_changed": None,
    "refresh_minutes": DEFAULT_REFRESH_MINUTES,
    "art_minutes": DEFAULT_ART_MINUTES,
    "pending_action": ACTION_NONE,
}


@dataclass
class Frame:
    """A screen ready to send: framebuffer bytes plus a PNG of the same picture."""

    id: str
    kind: str
    data: bytes
    png: bytes
    fmt: str
    width: int
    height: int
    rotate: int
    created: datetime


def _int(value: Any, low: int, high: int) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if low <= number <= high else None


class LevDevice:
    """State and behaviour of one paired Lev."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Set up from a config entry; call async_setup before use."""
        self.hass = hass
        self.entry = entry
        self.device_id: str = entry.unique_id or ""
        self.state: dict[str, Any] = dict(DEFAULTS)
        self.images: list[str] = []
        self.frame: Frame | None = None  # the last frame handed to the Lev
        self._frames: OrderedDict[str, Frame] = OrderedDict()
        self._art_cache: tuple[tuple, Frame] | None = None
        self._preview: tuple[float, tuple, bytes] | None = None
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._listeners: list[CALLBACK_TYPE] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._online_unsub: CALLBACK_TYPE | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ lifecycle

    async def async_setup(self) -> None:
        """Load saved state and start watching the art folder."""
        if stored := await self._store.async_load():
            self.state.update({k: v for k, v in stored.items() if k in DEFAULTS})
        await self.async_refresh_images()
        self._unsubs.append(
            async_track_time_interval(
                self.hass, self._async_scan_images, timedelta(seconds=IMAGE_SCAN_INTERVAL)
            )
        )
        self._schedule_online_check()

    async def async_unload(self) -> None:
        """Stop timers and flush state to disk."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._online_unsub:
            self._online_unsub()
            self._online_unsub = None
        await self._store.async_save(self.state)

    async def async_remove(self) -> None:
        """Delete saved state (the entry is being removed)."""
        await self._store.async_remove()

    @callback
    def async_add_listener(self, update: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call update whenever anything changes. Returns the remover."""
        self._listeners.append(update)

        @callback
        def remove() -> None:
            self._listeners.remove(update)

        return remove

    @callback
    def _changed(self, save: bool = True) -> None:
        if save:
            self._store.async_delay_save(lambda: self.state, 5)
        self._preview = None
        for update in list(self._listeners):
            update()

    # ------------------------------------------------------------------ device info

    @property
    def device_info(self) -> DeviceInfo:
        """Device registry entry for this Lev."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.device_id)},
            connections={(CONNECTION_NETWORK_MAC, self.device_id)},
            name="Lev",
            manufacturer=MANUFACTURER,
            model=MODEL,
            model_id=self.entry.data.get(CONF_MODEL),
            serial_number=self.entry.data.get(CONF_SERIAL),
            sw_version=self.state.get("version"),
        )

    # ------------------------------------------------------------------ readings

    def _time(self, key: str) -> datetime | None:
        value = self.state.get(key)
        return dt_util.parse_datetime(value) if isinstance(value, str) else None

    @property
    def last_seen(self) -> datetime | None:
        """When the Lev last woke up and checked in."""
        return self._time("last_seen")

    @property
    def next_wake(self) -> datetime | None:
        """When the Lev said it would wake up next."""
        return self._time("next_wake")

    @property
    def online(self) -> bool:
        """True until the Lev misses its expected wake by ONLINE_GRACE."""
        next_wake = self.next_wake
        return next_wake is not None and dt_util.utcnow() <= next_wake + timedelta(seconds=ONLINE_GRACE)

    @callback
    def _schedule_online_check(self) -> None:
        if self._online_unsub:
            self._online_unsub()
            self._online_unsub = None
        if (next_wake := self.next_wake) is None:
            return
        deadline = next_wake + timedelta(seconds=ONLINE_GRACE + 1)
        if deadline > dt_util.utcnow():

            @callback
            def late(_now: datetime) -> None:
                self._online_unsub = None
                self._changed(save=False)

            self._online_unsub = async_track_point_in_utc_time(self.hass, late, deadline)

    # ------------------------------------------------------------------ settings

    @callback
    def async_set(self, key: str, value: Any) -> None:
        """Change a setting; it applies on the next wake."""
        if key == "mode" and value not in MODES:
            raise ValueError(value)
        if key == "rotation" and value not in ROTATIONS:
            raise ValueError(value)
        if key == "pending_action" and value not in ACTIONS:
            raise ValueError(value)
        if key == "art_image":
            if value not in self.images:
                raise ValueError(value)
            self.state["art_changed"] = dt_util.utcnow().isoformat()
        self.state[key] = value
        self._changed()

    @callback
    def async_next_art(self) -> None:
        """Switch to another random picture now."""
        self._pick_art(dt_util.utcnow(), force=True)
        self._changed()

    # ------------------------------------------------------------------ art folder

    @property
    def art_dir(self) -> Path:
        """Folder the pictures come from, inside the local media folder."""
        media = self.hass.config.media_dirs.get("local") or self.hass.config.path("media")
        return Path(media) / self.entry.options.get(CONF_ART_FOLDER, DEFAULT_ART_FOLDER)

    def _scan(self) -> list[str]:
        folder = self.art_dir
        folder.mkdir(parents=True, exist_ok=True)
        return sorted(
            e.name
            for e in os.scandir(folder)
            if e.is_file() and not e.name.startswith(".") and Path(e.name).suffix.lower() in IMAGE_EXTENSIONS
        )

    async def async_refresh_images(self) -> None:
        """Re-read the art folder."""
        try:
            images = await self.hass.async_add_executor_job(self._scan)
        except OSError as err:
            _LOGGER.warning("Cannot read the art folder %s: %s", self.art_dir, err)
            images = []
        if images != self.images:
            self.images = images
            self._changed(save=False)

    async def _async_scan_images(self, _now: datetime) -> None:
        await self.async_refresh_images()

    # ------------------------------------------------------------------ the plan

    def current_kind(self) -> str:
        """Dashboard or art, from the mode, the work schedule and whether there is art."""
        mode = self.state["mode"]
        if mode == MODE_DASHBOARD:
            return KIND_DASHBOARD
        if mode == MODE_ART:
            return KIND_ART if self.images else KIND_DASHBOARD
        schedule = self.entry.options.get(CONF_SCHEDULE)
        state = self.hass.states.get(schedule) if schedule else None
        if state is None or state.state == STATE_ON or not self.images:
            return KIND_DASHBOARD
        return KIND_ART

    def _pick_art(self, now: datetime, force: bool = False) -> None:
        """Keep the current picture, or move to a random other one when it is due."""
        images = self.images
        if not images:
            return
        current = self.state["art_image"]
        changed = self._time("art_changed")
        if current in images and not force:
            if changed is None:  # first wake with this picture: start its clock
                self.state["art_changed"] = now.isoformat()
                return
            if self.state["rotation"] != ROTATION_SHUFFLE:
                return
            if (now - changed).total_seconds() < self.state["art_minutes"] * 60 - ART_EARLY:
                return
        choices = [i for i in images if i != current] or images
        self.state["art_image"] = random.choice(choices)
        self.state["art_changed"] = now.isoformat()

    def _sleep_seconds(self, kind: str, now: datetime) -> int:
        sleep = self.state["refresh_minutes"] * 60
        if kind == KIND_ART and self.state["rotation"] == ROTATION_SHUFFLE and len(self.images) > 1:
            changed = self._time("art_changed") or now
            left = self.state["art_minutes"] * 60 - (now - changed).total_seconds()
            sleep = min(sleep, max(left, MIN_SLEEP))
        if self.state["mode"] == MODE_AUTOMATIC and (schedule := self.entry.options.get(CONF_SCHEDULE)):
            state = self.hass.states.get(schedule)
            next_event = state.attributes.get("next_event") if state else None
            if isinstance(next_event, str):
                next_event = dt_util.parse_datetime(next_event)
            if isinstance(next_event, datetime):
                switch_in = (next_event - now).total_seconds() + 30
                if switch_in > 0:
                    sleep = min(sleep, switch_in)
        return int(max(sleep, MIN_SLEEP))

    def _geometry(self) -> tuple[int, int, str, int]:
        return (self.state["width"], self.state["height"], self.state["format"], self.state["rotate"])

    def _take_report(self, body: dict[str, Any], now: datetime) -> None:
        state = self.state
        battery = _int(body.get("battery"), 0, 100)
        state["battery"] = battery if battery is not None else state["battery"]
        if isinstance(body.get("charging"), bool):
            state["charging"] = body["charging"]
        state["rssi"] = _int(body.get("rssi"), -120, 0)
        state["last_seen"] = now.isoformat()
        if (width := _int(body.get("width"), 100, 4096)) and (height := _int(body.get("height"), 100, 4096)):
            state["width"], state["height"] = width, height
        if body.get("format") in FORMATS:
            state["format"] = body["format"]
        if (rotate := _int(body.get("rotate"), 0, 270)) in ROTATIONS_DEG:
            state["rotate"] = rotate
        version = str(body["version"])[:32] if body.get("version") else None
        if version and version != state["version"]:
            state["version"] = version
            registry = dr.async_get(self.hass)
            if device := registry.async_get_device(identifiers={(DOMAIN, self.device_id)}):
                registry.async_update_device(device.id, sw_version=version)
        if error := body.get("error"):
            _LOGGER.warning("Lev %s reported: %s", self.device_id, str(error)[:300])

    async def async_wake(self, body: dict[str, Any]) -> dict[str, Any]:
        """The Lev woke up. Returns the plan: what to show and how long to sleep."""
        async with self._lock:
            now = dt_util.utcnow()
            self._take_report(body, now)
            await self.async_refresh_images()
            kind = self.current_kind()
            if kind == KIND_ART:
                self._pick_art(now)
            sleep = self._sleep_seconds(kind, now)
            try:
                frame = await self._async_frame(kind)
            except Exception:
                _LOGGER.exception("Could not draw the %s screen", kind)
                frame = self.frame
            self.state["next_wake"] = (now + timedelta(seconds=sleep)).isoformat()
            self.state["showing"] = kind
            action = self.state["pending_action"]
            self.state["pending_action"] = ACTION_NONE
            if frame is not None:
                self.frame = frame
            self._schedule_online_check()
            self._changed()

        plan: dict[str, Any] = {
            "sleep": sleep,
            "action": action,
            "time": int(now.timestamp()),
        }
        if frame is not None:
            plan.update(
                frame=frame.id,
                frame_url=f"{API_PREFIX}/frame/{frame.id}",
                frame_size=len(frame.data),
                format=frame.fmt,
                width=frame.width,
                height=frame.height,
                rotate=frame.rotate,
            )
        return plan

    def get_frame(self, frame_id: str) -> Frame | None:
        """A frame handed out by a recent wake."""
        return self._frames.get(frame_id)

    # ------------------------------------------------------------------ drawing

    def _art_name(self) -> str | None:
        if self.state["art_image"] in self.images:
            return self.state["art_image"]
        return self.images[0] if self.images else None

    async def _async_image(self, kind: str, width: int, height: int) -> Image.Image:
        if kind == KIND_ART and (name := self._art_name()):
            path = str(self.art_dir / name)
            return await self.hass.async_add_executor_job(render_art, path, width, height)
        data = await async_today_data(self.hass, dict(self.entry.options), self.state["battery"])
        return await self.hass.async_add_executor_job(render_today, data, width, height)

    async def _async_frame(self, kind: str) -> Frame:
        width, height, fmt, rotate = self._geometry()
        art_key: tuple | None = None
        if kind == KIND_ART and (name := self._art_name()):
            path = self.art_dir / name
            mtime = await self.hass.async_add_executor_job(lambda: path.stat().st_mtime_ns)
            art_key = (str(path), mtime, width, height, fmt, rotate)
            if self._art_cache and self._art_cache[0] == art_key:
                return self._remember(self._art_cache[1])
        image = await self._async_image(kind, width, height)

        def pack() -> tuple[bytes, bytes]:
            return encode(image, fmt, rotate), to_png(image)

        data, png = await self.hass.async_add_executor_job(pack)
        frame = Frame(
            id=hashlib.sha1(data).hexdigest()[:16],
            kind=kind,
            data=data,
            png=png,
            fmt=fmt,
            width=width,
            height=height,
            rotate=rotate,
            created=dt_util.utcnow(),
        )
        if art_key is not None:
            self._art_cache = (art_key, frame)
        return self._remember(frame)

    def _remember(self, frame: Frame) -> Frame:
        self._frames[frame.id] = frame
        self._frames.move_to_end(frame.id)
        while len(self._frames) > FRAMES_KEPT:
            self._frames.popitem(last=False)
        return frame

    async def async_preview_png(self) -> bytes:
        """What the Lev would show if it woke now (no side effects)."""
        kind = self.current_kind()
        key = (kind, self._art_name(), self.state["width"], self.state["height"])
        if self._preview and self._preview[1] == key and time.monotonic() - self._preview[0] < PREVIEW_TTL:
            return self._preview[2]
        image = await self._async_image(kind, self.state["width"], self.state["height"])
        png = await self.hass.async_add_executor_job(to_png, image)
        self._preview = (time.monotonic(), key, png)
        return png
