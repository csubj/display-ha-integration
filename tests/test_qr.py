"""Tests for displayd.send_qr: payload grouping and validation."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
)

from custom_components.displayd.const import DOMAIN

from .conftest import body


@pytest.fixture
async def setup(hass: HomeAssistant, setup_integration, mock_displayd):
    """Set the integration up and return the mock."""
    entry = setup_integration
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return mock_displayd


async def test_send_qr_text(hass: HomeAssistant, setup):
    """A URL or any string is forwarded as the text payload."""
    await hass.services.async_call(
        DOMAIN,
        "send_qr",
        {
            "panel": "pixoo-64",
            "text": "https://example.com/guest",
            "ecc": "Q",
            "duration_seconds": 3600,
            "brightness": 70,
        },
        blocking=True,
    )
    assert body(setup, "POST", "/qr") == {
        "text": "https://example.com/guest",
        "ecc": "Q",
        "duration_seconds": 3600,
        "brightness": 70,
    }


async def test_send_qr_wifi(hass: HomeAssistant, setup):
    """Wi-Fi fields become the nested wifi payload displayd takes."""
    await hass.services.async_call(
        DOMAIN,
        "send_qr",
        {
            "panel": "pixoo-64",
            "wifi_ssid": "HCF-Guest",
            "wifi_password": "guestwifi2026",
            "wifi_auth": "WPA",
            "wifi_hidden": False,
        },
        blocking=True,
    )
    assert body(setup, "POST", "/qr") == {
        "wifi": {
            "ssid": "HCF-Guest",
            "password": "guestwifi2026",
            "auth": "WPA",
            "hidden": False,
        }
    }


async def test_send_qr_other_payloads(hass: HomeAssistant, setup):
    """Contact, tel, sms, email and geo are grouped into their payloads."""
    cases = [
        (
            {"contact_name": "Doe,John", "contact_tel": "+15550109999"},
            {
                "contact": {
                    "name": "Doe,John",
                    "org": None,
                    "tel": "+15550109999",
                    "email": None,
                    "url": None,
                    "address": None,
                }
            },
        ),
        ({"tel": "+15550109999"}, {"tel": "+15550109999"}),
        (
            {"sms_number": "+15550109999", "sms_message": "on my way"},
            {"sms": {"number": "+15550109999", "message": "on my way"}},
        ),
        (
            {"email_to": "john@example.com", "email_subject": "Hi"},
            {"email": {"to": "john@example.com", "subject": "Hi", "body": ""}},
        ),
        (
            {"latitude": 47.6205, "longitude": -122.3493, "geo_label": "Space Needle"},
            {
                "geo": {
                    "latitude": 47.6205,
                    "longitude": -122.3493,
                    "label": "Space Needle",
                }
            },
        ),
    ]
    for data, want in cases:
        await hass.services.async_call(
            DOMAIN, "send_qr", {"panel": "pixoo-64", **data}, blocking=True
        )
        assert body(setup, "POST", "/qr") == want


async def test_send_qr_validation(hass: HomeAssistant, setup):
    """A call must name exactly one payload, and the parts must be complete."""
    cases = [
        {},
        {"text": "a", "tel": "5550109999"},
        {"wifi_password": "x"},
        {"sms_message": "hi"},
        {"email_subject": "hi"},
        {"latitude": 47.6},
    ]
    for data in cases:
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN, "send_qr", {"panel": "pixoo-64", **data}, blocking=True
            )


async def test_send_qr_unsupported_panel(hass: HomeAssistant, setup):
    """An Awtrix panel answers 501, which surfaces as an error."""
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "send_qr",
            {"panel": "tc002", "text": "https://example.com"},
            blocking=True,
        )


async def test_send_qr_targets_every_panel(hass: HomeAssistant, setup):
    """Without a target the service runs against every panel, reporting all."""
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN, "send_qr", {"text": "https://example.com"}, blocking=True
        )
    assert "tc002" in str(err.value)


async def test_service_is_registered(hass: HomeAssistant, setup):
    """The service exists as soon as an entry is set up."""
    assert hass.services.has_service(DOMAIN, "send_qr")
