"""Pairing, waking, frames, art and options, end to end through the HTTP API."""

from http import HTTPStatus
from pathlib import Path

from PIL import Image
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.lev.const import (
    CONF_ART_FOLDER,
    CONF_TOKEN,
    CONF_TOKEN_DELIVERED,
    DOMAIN,
)

MAC = "aa:bb:cc:dd:ee:ff"
FRAME_BYTES = 758 * 1024 // 2


async def _client(hass: HomeAssistant, hass_client_no_auth):
    # The test client freezes the router; Home Assistant's own does not, so load the
    # image component (which registers a view) before the client exists.
    assert await async_setup_component(hass, "image", {})
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    return await hass_client_no_auth()


async def _pair(hass: HomeAssistant, client, code: str = "123456") -> str:
    """Pair through the discovery card, return the token."""
    resp = await client.post("/api/lev/pair", json={"id": MAC.upper(), "code": code, "model": "CYBOY4F-SA"})
    assert resp.status == HTTPStatus.ACCEPTED
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert len(flows) == 1
    assert flows[0]["context"]["source"] == config_entries.SOURCE_INTEGRATION_DISCOVERY
    flow_id = flows[0]["flow_id"]

    result = await hass.config_entries.flow.async_configure(flow_id, {"code": "000000"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_code"}

    result = await hass.config_entries.flow.async_configure(flow_id, {"code": f" {code[:3]} {code[3:]} "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == MAC
    await hass.async_block_till_done()

    resp = await client.post("/api/lev/pair", json={"id": MAC, "code": code})
    assert resp.status == HTTPStatus.OK
    body = await resp.json()
    assert body["status"] == "paired"
    return body["token"]


def _entity(hass: HomeAssistant, domain: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{MAC}_{key}")
    assert entity_id, f"{domain} {key}"
    return entity_id


async def test_pair_wake_and_frame(hass: HomeAssistant, hass_client_no_auth) -> None:
    """A new Lev pairs, checks in, downloads its frame."""
    client = await _client(hass, hass_client_no_auth)
    token = await _pair(hass, client)
    entry = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, MAC)
    assert entry.data[CONF_TOKEN_DELIVERED] is True
    auth = {"Authorization": f"Bearer {token}"}

    resp = await client.post("/api/lev/wake", json={"battery": 80}, headers={"Authorization": "Bearer nope"})
    assert resp.status == HTTPStatus.UNAUTHORIZED

    resp = await client.post(
        "/api/lev/wake",
        json={"battery": 80, "charging": False, "rssi": -55, "version": "0.1.0"},
        headers=auth,
    )
    assert resp.status == HTTPStatus.OK
    plan = await resp.json()
    assert plan["action"] == "none"
    assert plan["sleep"] == 15 * 60
    assert plan["frame_size"] == FRAME_BYTES
    assert plan["format"] == "gray4"
    await hass.async_block_till_done()

    assert hass.states.get(_entity(hass, "sensor", "battery")).state == "80"
    assert hass.states.get(_entity(hass, "sensor", "showing")).state == "dashboard"
    assert hass.states.get(_entity(hass, "binary_sensor", "online")).state == "on"
    assert hass.states.get(_entity(hass, "binary_sensor", "charging")).state == "off"
    assert hass.states.get(_entity(hass, "sensor", "wifi_signal")).state == "-55"

    resp = await client.get(plan["frame_url"])
    assert resp.status == HTTPStatus.UNAUTHORIZED
    resp = await client.get(plan["frame_url"], headers=auth)
    assert resp.status == HTTPStatus.OK
    assert len(await resp.read()) == FRAME_BYTES
    assert resp.headers["X-Lev-Width"] == "758"
    resp = await client.get("/api/lev/frame/doesnotexist", headers=auth)
    assert resp.status == HTTPStatus.NOT_FOUND

    # A one-off request goes out once, then resets.
    action = _entity(hass, "select", "next_wake_action")
    await hass.services.async_call("select", "select_option", {"entity_id": action, "option": "usb"}, blocking=True)
    plan = await (await client.post("/api/lev/wake", json={}, headers=auth)).json()
    assert plan["action"] == "usb"
    await hass.async_block_till_done()
    assert hass.states.get(action).state == "none"

    # The Lev can ask for 8-bit frames.
    plan = await (await client.post("/api/lev/wake", json={"format": "gray8"}, headers=auth)).json()
    assert plan["frame_size"] == FRAME_BYTES * 2


async def test_pair_by_typing_code(hass: HomeAssistant, hass_client_no_auth) -> None:
    """Adding the integration by hand finds the Lev by its code."""
    client = await _client(hass, hass_client_no_auth)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "654321"})
    assert result["errors"] == {"base": "code_not_found"}

    resp = await client.post("/api/lev/pair", json={"id": MAC, "code": "654321"})
    assert resp.status == HTTPStatus.ACCEPTED
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "654321"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    # The discovery card for the same Lev went away.
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)


async def test_repair_after_reset(hass: HomeAssistant, hass_client_no_auth) -> None:
    """A paired Lev that lost its token asks again; the user confirms; the old token dies."""
    client = await _client(hass, hass_client_no_auth)
    old = await _pair(hass, client)

    resp = await client.post("/api/lev/pair", json={"id": MAC, "code": "111222"})
    assert resp.status == HTTPStatus.ACCEPTED
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [config_entries.SOURCE_REAUTH]
    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {"code": "111222"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()

    body = await (await client.post("/api/lev/pair", json={"id": MAC, "code": "111222"})).json()
    assert body["status"] == "paired"
    assert body["token"] != old
    resp = await client.post("/api/lev/wake", json={}, headers={"Authorization": f"Bearer {old}"})
    assert resp.status == HTTPStatus.UNAUTHORIZED
    resp = await client.post("/api/lev/wake", json={}, headers={"Authorization": f"Bearer {body['token']}"})
    assert resp.status == HTTPStatus.OK


async def test_ignored_lev(hass: HomeAssistant, hass_client_no_auth) -> None:
    """A Lev the user ignored is told so."""
    MockConfigEntry(domain=DOMAIN, unique_id=MAC, source=config_entries.SOURCE_IGNORE).add_to_hass(hass)
    client = await _client(hass, hass_client_no_auth)
    resp = await client.post("/api/lev/pair", json={"id": MAC, "code": "123456"})
    assert resp.status == HTTPStatus.FORBIDDEN


async def test_bad_pair_requests(hass: HomeAssistant, hass_client_no_auth) -> None:
    """Garbage is refused."""
    client = await _client(hass, hass_client_no_auth)
    for body in ({"id": "nope", "code": "123456"}, {"id": MAC, "code": "12"}, [1, 2]):
        resp = await client.post("/api/lev/pair", json=body)
        assert resp.status == HTTPStatus.BAD_REQUEST
    resp = await client.post("/api/lev/pair", data=b"not json")
    assert resp.status == HTTPStatus.BAD_REQUEST


async def test_art_mode(hass: HomeAssistant, hass_client_no_auth, media_dir: Path) -> None:
    """Pictures in media/lev are offered, shown and rotated."""
    folder = media_dir / "lev"
    folder.mkdir(parents=True)
    for name in ("a.png", "b.jpg"):
        Image.new("RGB", (300, 400), (200, 100, 50)).save(folder / name)
    (folder / "notes.txt").write_text("not a picture")

    client = await _client(hass, hass_client_no_auth)
    token = await _pair(hass, client)
    auth = {"Authorization": f"Bearer {token}"}
    picture = _entity(hass, "select", "art_image")
    assert hass.states.get(picture).attributes["options"] == ["a.png", "b.jpg"]

    mode = _entity(hass, "select", "mode")
    await hass.services.async_call("select", "select_option", {"entity_id": mode, "option": "art"}, blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": picture, "option": "b.jpg"}, blocking=True)
    plan = await (await client.post("/api/lev/wake", json={}, headers=auth)).json()
    await hass.async_block_till_done()
    assert hass.states.get(_entity(hass, "sensor", "showing")).state == "art"
    assert hass.states.get(picture).state == "b.jpg"
    assert plan["sleep"] <= 30 * 60

    # Same picture again: same frame id, so the Lev can skip the download.
    again = await (await client.post("/api/lev/wake", json={}, headers=auth)).json()
    assert again["frame"] == plan["frame"]

    await hass.services.async_call("button", "press", {"entity_id": _entity(hass, "button", "next_art")}, blocking=True)
    assert hass.states.get(picture).state == "a.png"

    # Preview and screen images render.
    for key in ("preview", "screen"):
        resp = await client.get(f"/api/image_proxy/{_entity(hass, 'image', key)}?token={hass.states.get(_entity(hass, 'image', key)).attributes['access_token']}")
        assert resp.status == HTTPStatus.OK, key
        assert (await resp.read())[:4] == b"\x89PNG"


async def test_options(hass: HomeAssistant, hass_client_no_auth) -> None:
    """The options flow checks the art folder."""
    client = await _client(hass, hass_client_no_auth)
    await _pair(hass, client)
    entry = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, MAC)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_ART_FOLDER: "../etc"})
    assert result["errors"] == {CONF_ART_FOLDER: "invalid_folder"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_ART_FOLDER: "/frames/", "people": ["person.someone"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result.get("errors")
    assert entry.options[CONF_ART_FOLDER] == "frames"


async def test_lan_only(hass: HomeAssistant, hass_client_no_auth) -> None:
    """Requests from outside the local network are refused (e.g. through a tunnel)."""
    from unittest.mock import patch

    client = await _client(hass, hass_client_no_auth)
    with patch("custom_components.lev.api.from_lan", return_value=False):
        for method, path in (("post", "/api/lev/pair"), ("post", "/api/lev/wake"), ("get", "/api/lev/frame/x")):
            resp = await getattr(client, method)(path, json={"id": MAC, "code": "123456"})
            assert resp.status == HTTPStatus.FORBIDDEN, path
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
