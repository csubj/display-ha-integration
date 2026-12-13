"""Fixtures for the displayd integration tests."""

from __future__ import annotations

import json
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.displayd.const import CONF_TOKEN, CONF_URL, DOMAIN

BASE_URL = "http://displayd.test:8080"

DEVICES: dict[str, Any] = {
    "devices": [
        {"name": "pixoo-64", "kind": "pixoo", "online": True},
        {"name": "tc002", "kind": "awtrix", "online": True},
    ]
}

IDLE_STATUS: dict[str, Any] = {
    "device": "pixoo-64",
    "showing": "rain-day",
    "daylight": "day",
    "holiday": "",
    "holidays": ["christmas", "halloween"],
    "specials": ["ufo-attack", "kraken"],
    "delivery": "push",
    "fallback_reason": "fetch timeout",
    "hosted_backoff_until": "2026-12-07T05:10:00Z",
}

BUS_STATUS: dict[str, Any] = {
    "device": "pixoo-64",
    "active": True,
    "board": "home",
    "until": "2026-12-12T17:00:00Z",
    "last_paint": "2026-12-12T16:31:00Z",
    "data_age_seconds": 12.5,
    "clock_offset_ms": -40,
    "overlay": "composite",
    "boards": ["home"],
    "delivery": "push",
}

STOPS: dict[str, Any] = {
    "stops": [
        {
            "id": "1_22630",
            "name": "35th Ave SW & SW Elmgrove St",
            "direction": "N",
            "lat": 47.561,
            "lon": -122.376,
            "routes": ["21"],
        }
    ]
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom integrations in every test."""
    yield


@pytest.fixture(autouse=True)
def expected_lingering_timers() -> bool:
    """The coordinator keeps a timer between refreshes."""
    return True


def register_displayd(
    aioclient_mock,
    *,
    text_status: int = 200,
    bus_status: dict[str, Any] | None = None,
    stops_status: int = 200,
):
    """Register displayd's read and write routes against the mock."""
    aioclient_mock.get(f"{BASE_URL}/healthz", json={"status": "ok"})
    aioclient_mock.get(f"{BASE_URL}/v1/devices", json=DEVICES)
    aioclient_mock.get(f"{BASE_URL}/v1/devices?probe=1", json=DEVICES)
    aioclient_mock.get(f"{BASE_URL}/v1/devices/pixoo-64/idle", json=IDLE_STATUS)
    aioclient_mock.get(
        f"{BASE_URL}/v1/devices/tc002/idle", status=404, json={"error": "no idle loop"}
    )
    aioclient_mock.get(
        f"{BASE_URL}/v1/devices/pixoo-64/bus",
        json=BUS_STATUS if bus_status is None else bus_status,
    )
    aioclient_mock.get(
        f"{BASE_URL}/v1/devices/tc002/bus", status=404, json={"error": "no bus boards"}
    )
    aioclient_mock.get(
        f"{BASE_URL}/v1/bus/stops",
        status=stops_status,
        json=(
            STOPS
            if stops_status == 200
            else {"error": "stop discovery needs a transit key and bus_boards"}
        ),
    )
    for panel in ("pixoo-64", "tc002"):
        base = f"{BASE_URL}/v1/devices/{panel}"
        aioclient_mock.post(
            f"{base}/text",
            status=text_status,
            json=(
                {"error": "panel unreachable"}
                if text_status != 200
                else {"device": panel, "status": "displayed"}
            ),
        )
        aioclient_mock.post(
            f"{base}/clear", json={"device": panel, "status": "cleared"}
        )
        aioclient_mock.post(
            f"{base}/brightness", json={"device": panel, "percent": 100}
        )
        aioclient_mock.post(f"{base}/gif", json={"device": panel, "status": "playing"})
        aioclient_mock.post(f"{base}/frames", json={"device": panel, "frames": 1})
        aioclient_mock.post(
            f"{base}/qr",
            status=501 if panel == "tc002" else 200,
            json=(
                {"error": 'device "tc002" cannot upload frames'}
                if panel == "tc002"
                else {"device": panel, "status": "displayed", "modules": 29}
            ),
        )
        aioclient_mock.post(
            f"{base}/idle/special", json={"device": panel, "showing": "ufo-attack-day"}
        )
        aioclient_mock.delete(
            f"{base}/idle/special", json={"device": panel, "showing": "rain-day"}
        )
        aioclient_mock.post(f"{base}/bus", json={"device": panel, "board": "home"})
        aioclient_mock.delete(f"{base}/bus", json={"device": panel, "stopped": True})
    return aioclient_mock


@pytest.fixture
def mock_displayd(aioclient_mock):
    """Stub displayd."""
    return register_displayd(aioclient_mock)


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry pointing at the stub."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="displayd (displayd.test)",
        data={CONF_URL: BASE_URL, CONF_TOKEN: None},
        options={},
        entry_id="01JDISPLAYD0000000000000000",
    )


@pytest.fixture
def setup_integration(hass, mock_displayd, config_entry):
    """Add and set up the integration."""
    config_entry.add_to_hass(hass)
    return config_entry


def calls(aioclient_mock) -> list[tuple[str, str, Any]]:
    """Return the recorded calls as (method, url, body) triples."""
    return [
        (method.upper(), str(url), data)
        for method, url, data, _headers in aioclient_mock.mock_calls
    ]


def body(aioclient_mock, method: str, path_fragment: str = "") -> Any:
    """Return the last JSON body sent to a matching call, if any."""
    for call_method, url, data in reversed(calls(aioclient_mock)):
        if call_method.upper() != method.upper():
            continue
        if path_fragment and path_fragment not in url:
            continue
        if not data:
            return None
        if isinstance(data, dict):
            return data
        raw = data.decode() if isinstance(data, bytes) else data
        return json.loads(raw) if raw else None
    return None
