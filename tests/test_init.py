"""Tests for setting up displayd and driving it from Home Assistant."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr

from custom_components.displayd.const import DOMAIN

from .conftest import BASE_URL, body, calls, register_displayd


async def test_setup_creates_entities(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """Every panel becomes a device with its entities."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.pixoo_64_connectivity").state == "on"
    assert hass.states.get("binary_sensor.tc002_connectivity").state == "on"

    showing = hass.states.get("sensor.pixoo_64_showing")
    assert showing.state == "rain-day"
    assert showing.attributes["daylight"] == "day"
    assert "ufo-attack" in showing.attributes["specials"]
    assert showing.attributes["delivery"] == "push"
    assert showing.attributes["fallback_reason"] == "fetch timeout"

    bus = hass.states.get("sensor.pixoo_64_bus")
    assert bus.state == "home"
    assert bus.attributes["boards"] == ["home"]
    assert bus.attributes["data_age_seconds"] == 12.5
    # The panel without bus boards gets no Bus sensor.
    assert hass.states.get("sensor.tc002_bus") is None

    assert hass.states.get("number.pixoo_64_brightness").state == "unknown"
    assert hass.states.get("button.pixoo_64_clear") is not None

    special = hass.states.get("select.pixoo_64_special")
    assert special.state == "off"
    assert "ufo-attack" in special.attributes["options"]
    assert "christmas" in special.attributes["options"]

    # The panel without an idle loop gets no Special select.
    assert hass.states.get("select.tc002_special") is None

    notify_entities = hass.states.async_entity_ids("notify")
    assert len(notify_entities) == 2


async def test_clear_button(hass: HomeAssistant, setup_integration, mock_displayd):
    """Pressing Clear calls displayd's clear route."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.pixoo_64_clear"},
        blocking=True,
    )
    assert any(
        url == f"{BASE_URL}/v1/devices/pixoo-64/clear"
        for _, url, _ in calls(mock_displayd)
    )


async def test_brightness_number(hass: HomeAssistant, setup_integration, mock_displayd):
    """Setting brightness calls displayd and updates the entity."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.pixoo_64_brightness", "value": 42},
        blocking=True,
    )
    assert body(mock_displayd, "POST", "/brightness") == {"percent": 42}
    assert hass.states.get("number.pixoo_64_brightness").state == "42"


async def test_send_text_service(hass: HomeAssistant, setup_integration, mock_displayd):
    """displayd.send_text forwards every option to displayd."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        DOMAIN,
        "send_text",
        {
            "panel": "pixoo-64",
            "text": "Bin night",
            "color": "#00FF00",
            "align": "center",
            "scroll": True,
            "speed": 80,
            "duration_seconds": 300,
        },
        blocking=True,
    )
    assert body(mock_displayd, "POST", "/text") == {
        "text": "Bin night",
        "color": "#00FF00",
        "align": "center",
        "scroll": True,
        "speed": 80,
        "duration_seconds": 300,
    }


async def test_service_targets_all_panels_by_default(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """A call without a target reaches every panel."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(DOMAIN, "clear", {}, blocking=True)
    urls = {url for _, url, _ in calls(mock_displayd)}
    assert f"{BASE_URL}/v1/devices/pixoo-64/clear" in urls
    assert f"{BASE_URL}/v1/devices/tc002/clear" in urls


async def test_service_targets_one_device(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """Targeting a panel's Home Assistant device resolves to its name."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = dr.async_get(hass)
    device = next(
        d
        for d in registry.devices.values()
        if (DOMAIN, f"{entry.entry_id}:pixoo-64") in d.identifiers
    )

    await hass.services.async_call(
        DOMAIN,
        "set_brightness",
        {"device_id": device.id, "percent": 10},
        blocking=True,
    )
    posts = [url for method, url, _ in calls(mock_displayd) if method == "POST"]
    assert posts == [f"{BASE_URL}/v1/devices/pixoo-64/brightness"]


async def test_special_select_triggers(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """Selecting a condition triggers it with the configured duration."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.pixoo_64_special", "option": "ufo-attack"},
        blocking=True,
    )
    assert body(mock_displayd, "POST", "/idle/special") == {
        "condition": "ufo-attack",
        "duration_minutes": 30,
    }

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.pixoo_64_special", "option": "off"},
        blocking=True,
    )
    assert any(
        method == "DELETE" and url.endswith("/idle/special")
        for method, url, _ in calls(mock_displayd)
    )


async def test_notify_entity_sends_text(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """notify.send_message draws text on the panel."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    notify_entity = next(
        entity_id
        for entity_id in hass.states.async_entity_ids("notify")
        if "pixoo_64" in entity_id
    )
    await hass.services.async_call(
        "notify",
        "send_message",
        {"entity_id": notify_entity, "message": "Dinner"},
        blocking=True,
    )
    assert body(mock_displayd, "POST", "/text") == {"text": "Dinner"}


async def test_service_rejects_unknown_panel(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """A typo in the panel name fails loudly."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "clear", {"panel": "nope"}, blocking=True
        )


async def test_action_reports_panel_error(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """A panel error surfaces as HomeAssistantError."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    mock_displayd.clear_requests()
    register_displayd(mock_displayd, text_status=503)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "send_text",
            {"panel": "pixoo-64", "text": "hello"},
            blocking=True,
        )


async def test_unload_removes_services(
    hass: HomeAssistant, setup_integration, mock_displayd
):
    """Unloading the entry removes the domain's actions."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.services.has_service(DOMAIN, "send_text")

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not hass.services.has_service(DOMAIN, "send_text")
