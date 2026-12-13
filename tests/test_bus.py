"""Tests for the bus-session sensor and stop discovery."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.displayd.const import DOMAIN

from .conftest import BASE_URL, STOPS, calls, register_displayd


async def test_bus_sensor_reports_session(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """The Bus sensor shows the active board and its session detail."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    bus = hass.states.get("sensor.pixoo_64_bus")
    assert bus.state == "home"
    assert bus.attributes["until"] == "2026-12-12T17:00:00Z"
    assert bus.attributes["last_paint"] == "2026-12-12T16:31:00Z"
    assert bus.attributes["clock_offset_ms"] == -40
    assert bus.attributes["delivery"] == "push"
    assert bus.attributes["boards"] == ["home"]


async def test_bus_sensor_off_without_session(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """With no session running the sensor reads 'off' but keeps the boards."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    mock_displayd.clear_requests()
    register_displayd(
        mock_displayd,
        bus_status={
            "device": "pixoo-64",
            "active": False,
            "overlay": "composite",
            "boards": ["home"],
            "clock_offset_ms": 0,
        },
    )
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    bus = hass.states.get("sensor.pixoo_64_bus")
    assert bus.state == "off"
    assert bus.attributes["boards"] == ["home"]
    assert "until" not in bus.attributes


async def test_bus_sensor_unavailable_when_displayd_errors(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """A failing bus status poll makes the sensor unavailable, not broken."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    mock_displayd.clear_requests()
    # Registered first so it wins over register_displayd's default 200.
    mock_displayd.get(f"{BASE_URL}/v1/devices/pixoo-64/bus", status=503)
    register_displayd(mock_displayd)
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get("sensor.pixoo_64_bus").state == "unavailable"


async def test_find_stops_returns_stops(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """displayd.find_stops forwards the coordinate and returns the stops."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    response = await hass.services.async_call(
        DOMAIN,
        "find_stops",
        {"latitude": 47.6062, "longitude": -122.3321, "radius": 500},
        blocking=True,
        return_response=True,
    )
    assert response == STOPS
    stop_calls = [url for _, url, _ in calls(mock_displayd) if "/v1/bus/stops" in url]
    assert len(stop_calls) == 1
    assert "lat=47.6062" in stop_calls[0]
    assert "lon=-122.3321" in stop_calls[0]
    assert "radius=500" in stop_calls[0]


async def test_find_stops_default_radius(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """Without a radius displayd applies its own default; none is sent."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    response = await hass.services.async_call(
        DOMAIN,
        "find_stops",
        {"panel": "pixoo-64", "latitude": 47.6062, "longitude": -122.3321},
        blocking=True,
        return_response=True,
    )
    assert response == STOPS
    stop_calls = [url for _, url, _ in calls(mock_displayd) if "/v1/bus/stops" in url]
    assert len(stop_calls) == 1
    assert "radius" not in stop_calls[0]


async def test_find_stops_validates_coordinates(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """Missing or out-of-range coordinates fail before any HTTP call."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "find_stops", {"latitude": 47.6062}, blocking=True
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "find_stops",
            {"latitude": 91, "longitude": -122.3321},
            blocking=True,
        )
    assert not any("/v1/bus/stops" in url for _, url, _ in calls(mock_displayd))


async def test_find_stops_reports_displayd_error(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """No transit key configured surfaces as HomeAssistantError."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    mock_displayd.clear_requests()
    register_displayd(mock_displayd, stops_status=404)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "find_stops",
            {"latitude": 47.6062, "longitude": -122.3321},
            blocking=True,
            return_response=True,
        )
